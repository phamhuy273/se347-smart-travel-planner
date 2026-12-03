import { INestApplication } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { JwtService } from '@nestjs/jwt';
import { Test } from '@nestjs/testing';
import { TripVisibility, UserRole } from '@prisma/client';
import request from 'supertest';
import {
  afterAll,
  beforeAll,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from 'vitest';
import { PlacesService } from '../src/modules/places/places.service';
import { AppModule } from '../src/app.module';
import { PrismaService } from '../src/prisma/prisma.service';

describe('Trip access (HTTP)', () => {
  const tripId = '9c63a96f-186b-476b-85db-0d06f2005658';
  const placeId = '70e18bf0-6321-4b90-97f0-f92c69b677d0';
  const otherTripId = 'cc8e2fe6-42c9-45d5-bc09-b3412c7eaa99';
  const otherPlaceId = 'cd963558-008e-4214-aaad-c1a1d6790946';
  const removedTripId = 'e884629b-8a0c-497d-a384-8a3ac8aa21e3';
  const removedPlaceId = 'cd963558-008e-4214-aaad-c1a1d6790947';
  const roles = new Map<string, UserRole>();
  const signingKey = 'trip-access-http-test-only';
  const jwt = new JwtService({ secret: signingKey });
  const bearer = (id: string) => 'Bearer ' + jwt.sign({ sub: id });
  let visibility: TripVisibility;
  let app: INestApplication;

  const places = {
    getTripItinerary: vi.fn((id: string, userId: string) =>
      new PlacesService(prisma as unknown as PrismaService).getTripItinerary(
        id,
        userId,
      ),
    ),
    getPlaceById: vi.fn().mockResolvedValue({ id: placeId }),
    updatePlace: vi.fn().mockResolvedValue({ id: placeId }),
    createPlace: vi.fn().mockResolvedValue({ id: placeId }),
    reorderPlace: vi.fn().mockResolvedValue({ id: placeId }),
    deletePlace: vi.fn().mockResolvedValue({ deleted: true }),
  };

  const prisma = {
    user: { findUnique: vi.fn(async ({ where }) => ({ id: where.id })) },
    trip: {
      findFirst: vi.fn(async ({ where, select, include }) => {
        if (where.is_deleted !== false || where.id === removedTripId)
          return null;
        const userId = (select ?? include)?.members?.where.user_id;
        const role = where.id === tripId && roles.get(userId);
        return {
          id: where.id,
          owner_id: where.id === tripId ? 'owner' : 'other-owner',
          visibility,
          members: role ? [{ role }] : [],
        };
      }),
      findUnique: vi.fn(async (args) => prisma.trip.findFirst(args)),
      update: vi.fn(async ({ data }) => ({ ...data })),
    },
    $transaction: vi.fn(async (work) => work(prisma)),
    tripDay: { findMany: vi.fn(async () => []) },
    placeItem: {
      findMany: vi.fn(async () => []),
      findUnique: vi.fn(async ({ where }) => ({
        trip_id:
          where.id === otherPlaceId
            ? otherTripId
            : where.id === removedPlaceId
              ? removedTripId
              : tripId,
      })),
    },
  };

  beforeAll(async () => {
    const module = await Test.createTestingModule({ imports: [AppModule] })
      .overrideProvider(ConfigService)
      .useValue(new ConfigService({ JWT_SECRET: signingKey }))
      .overrideProvider(PrismaService)
      .useValue(prisma)
      .overrideProvider(PlacesService)
      .useValue(places)
      .compile();
    app = module.createNestApplication();
    await app.init();
  });

  beforeEach(() => {
    vi.clearAllMocks();
    roles.clear();
    roles.set('editor', UserRole.EDITOR);
    roles.set('viewer', UserRole.VIEWER);
    visibility = TripVisibility.PRIVATE;
  });

  afterAll(async () => {
    await app?.close();
  });

  it('requires a valid JWT before looking up the trip', async () => {
    const path = '/trips/' + tripId + '/itinerary';
    await request(app.getHttpServer()).get(path).expect(401);
    await request(app.getHttpServer())
      .get(path)
      .set('Authorization', 'Bearer test')
      .expect(401);
    expect(prisma.trip.findFirst).not.toHaveBeenCalled();
    expect(prisma.$transaction).not.toHaveBeenCalled();
  });

  it.each(['owner', 'editor', 'viewer'])(
    'allows %s to read the itinerary',
    async (id) => {
      await request(app.getHttpServer())
        .get('/trips/' + tripId + '/itinerary')
        .set('Authorization', bearer(id))
        .expect(200);
      expect(places.getTripItinerary).toHaveBeenCalledWith(tripId, id);
    },
  );

  it.each([
    ['owner', 200],
    ['editor', 200],
    ['viewer', 403],
    ['outsider', 403],
  ])('enforces write permissions for %s', async (id, status) => {
    await request(app.getHttpServer())
      .patch('/places/' + placeId)
      .set('Authorization', bearer(id))
      .send({ notes: 'updated' })
      .expect(status);
    expect(places.updatePlace).toHaveBeenCalledTimes(status === 200 ? 1 : 0);
  });

  it.each([
    ['viewer', [403, 403, 403], 0],
    ['editor', [201, 200, 200], 1],
  ] as const)(
    'controls adding, reordering and deleting places for %s',
    async (role, codes, calls) => {
      const authorization = bearer(role);
      const server = app.getHttpServer();
      await request(server)
        .post('/trips/' + tripId + '/places')
        .set('Authorization', authorization)
        .send({ place_name: 'Test place', latitude: 0, longitude: 0 })
        .expect(codes[0]);
      await request(server)
        .patch('/places/' + placeId + '/reorder')
        .set('Authorization', authorization)
        .send({})
        .expect(codes[1]);
      await request(server)
        .delete('/places/' + placeId)
        .set('Authorization', authorization)
        .expect(codes[2]);

      expect(places.createPlace).toHaveBeenCalledTimes(calls);
      expect(places.reorderPlace).toHaveBeenCalledTimes(calls);
      expect(places.deletePlace).toHaveBeenCalledTimes(calls);
    },
  );

  it('rejects a place in another trip and a place in a deleted trip', async () => {
    await request(app.getHttpServer())
      .get('/places/' + otherPlaceId)
      .set('Authorization', bearer('editor'))
      .expect(403);
    await request(app.getHttpServer())
      .get('/places/' + removedPlaceId)
      .set('Authorization', bearer('owner'))
      .expect(404);
    expect(places.getPlaceById).not.toHaveBeenCalled();
  });

  it('rejects malformed IDs before querying the database', async () => {
    await request(app.getHttpServer())
      .get('/places/invalid-id')
      .set('Authorization', bearer('owner'))
      .expect(400);
    expect(prisma.placeItem.findUnique).not.toHaveBeenCalled();
  });

  it('checks current membership even while the same token is valid', async () => {
    const path = '/trips/' + tripId + '/itinerary';
    const authorization = bearer('editor');
    await request(app.getHttpServer())
      .get(path)
      .set('Authorization', authorization)
      .expect(200);
    roles.delete('editor');
    await request(app.getHttpServer())
      .get(path)
      .set('Authorization', authorization)
      .expect(403);
  });

  it('reserves OWNER for the owner_id field', async () => {
    roles.set('viewer', UserRole.OWNER);
    await request(app.getHttpServer())
      .patch('/trips/' + tripId)
      .set('Authorization', bearer('viewer'))
      .send({ visibility: 'PUBLIC' })
      .expect(403);
    await request(app.getHttpServer())
      .patch('/places/' + placeId)
      .set('Authorization', bearer('viewer'))
      .send({ notes: 'updated' })
      .expect(403);
  });

  it('preserves detail visibility and owner-only visibility updates', async () => {
    const path = '/trips/' + tripId;
    await request(app.getHttpServer())
      .get(path)
      .set('Authorization', bearer('outsider'))
      .expect(403);
    await request(app.getHttpServer())
      .get(path)
      .set('Authorization', bearer('viewer'))
      .expect(200)
      .expect(({ body }) => {
        expect(body.my_role).toBe(UserRole.VIEWER);
      });
    await request(app.getHttpServer())
      .patch(path)
      .set('Authorization', bearer('editor'))
      .send({ visibility: 'PUBLIC' })
      .expect(403);
    await request(app.getHttpServer())
      .patch(path)
      .set('Authorization', bearer('owner'))
      .send({ visibility: 'PUBLIC' })
      .expect(200);

    for (const value of [TripVisibility.PUBLIC, TripVisibility.UNLISTED]) {
      visibility = value;
      await request(app.getHttpServer()).get(path).expect(401);
      await request(app.getHttpServer())
        .get(path)
        .set('Authorization', bearer('outsider'))
        .expect(200)
        .expect(({ body }) => {
          expect(body.my_role).toBeNull();
        });
    }
  });
});
