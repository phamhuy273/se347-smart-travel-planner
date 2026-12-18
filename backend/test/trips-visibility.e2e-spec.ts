import { INestApplication, ValidationPipe } from '@nestjs/common';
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
import { AppModule } from '../src/app.module';
import { TransformInterceptor } from '../src/common/interceptors/transform.interceptor';
import { PrismaService } from '../src/prisma/prisma.service';

describe('Trips visibility and filters (HTTP)', () => {
  const tripId = 'bee13cc0-f759-49eb-9081-a82bdc0be163';
  const tripPath = '/api/v1/trips/' + tripId;
  const key = 'trip-visibility-test-only';
  const jwt = new JwtService({ secret: key });
  const bearer = (id: string) => 'Bearer ' + jwt.sign({ sub: id });
  const memberRoles: Record<string, UserRole> = {
    editor: UserRole.EDITOR,
    viewer: UserRole.VIEWER,
  };
  const stop = {
    id: '22968c9c-2272-45a0-b022-ee4d624bc453',
    trip_id: tripId,
    place_name: 'Test stop',
    notes: 'private booking reference',
    start_time: '09:00',
    duration_minutes: 45,
  };
  const unassigned = { id: 'test-draft', notes: 'draft notes' };
  let visibility: TripVisibility;
  let app: INestApplication;

  const prisma = {
    user: { findUnique: vi.fn(async ({ where }) => ({ id: where.id })) },
    trip: {
      findFirst: vi.fn(async ({ where, include, select }) => {
        if (where.id !== tripId || where.is_deleted !== false) return null;
        const role = memberRoles[(include ?? select)?.members.where.user_id];
        return {
          id: tripId,
          owner_id: 'owner',
          visibility,
          owner: { id: 'owner', full_name: 'Owner', avatar_url: null },
          days: [],
          members: role ? [{ role }] : [],
        };
      }),
      findUnique: vi.fn(async (args) => {
        const trip = await prisma.trip.findFirst(args);
        return (
          trip && {
            id: trip.id,
            visibility: trip.visibility,
            owner_id: trip.owner_id,
            members: trip.members,
          }
        );
      }),
      findMany: vi.fn(async () => []),
      update: vi.fn(async ({ data }) => {
        visibility = data.visibility ?? visibility;
        return { id: tripId, visibility };
      }),
    },
    $transaction: vi.fn(async (work) => work(prisma)),
    tripDay: {
      findMany: vi.fn(async (_args) => [
        { id: 'test-day', day_number: 1, place_items: [stop] },
      ]),
    },
    placeItem: {
      findMany: vi.fn(async () => [unassigned]),
      findUnique: vi.fn(async () => ({ trip_id: tripId })),
    },
  };

  beforeAll(async () => {
    const module = await Test.createTestingModule({ imports: [AppModule] })
      .overrideProvider(ConfigService)
      .useValue(new ConfigService({ JWT_SECRET: key }))
      .overrideProvider(PrismaService)
      .useValue(prisma)
      .compile();
    app = module.createNestApplication();
    app.useLogger(false);
    app.setGlobalPrefix('api/v1');
    app.useGlobalPipes(
      new ValidationPipe({
        whitelist: true,
        transform: true,
        forbidNonWhitelisted: true,
        transformOptions: { enableImplicitConversion: true },
      }),
    );
    app.useGlobalInterceptors(new TransformInterceptor());
    await app.init();
  });

  beforeEach(() => {
    vi.clearAllMocks();
    visibility = TripVisibility.PRIVATE;
  });

  afterAll(async () => {
    await app?.close();
  });

  it.each([
    ['owner', UserRole.OWNER],
    ['editor', UserRole.EDITOR],
    ['viewer', UserRole.VIEWER],
  ])(
    'returns both role fields for %s without exposing membership records',
    async (id, role) => {
      await request(app.getHttpServer())
        .get(tripPath)
        .set('Authorization', bearer(id))
        .expect(200)
        .expect(({ body }) => {
          expect(body.data).toMatchObject({
            id: tripId,
            my_role: role,
            currentUserRole: role,
            days: [],
            owner: { id: 'owner', full_name: 'Owner', avatar_url: null },
          });
          expect(body.data).not.toHaveProperty('members');
        });
    },
  );

  it.each(Object.values(TripVisibility))(
    'limits %s trip detail to the intended audience',
    async (value) => {
      visibility = value;
      const server = app.getHttpServer();
      const auth = bearer('outsider');
      await request(server).get(tripPath).expect(401);
      const response = await request(server)
        .get(tripPath)
        .set('Authorization', auth)
        .expect(value === TripVisibility.PRIVATE ? 403 : 200);
      if (value !== TripVisibility.PRIVATE) {
        expect(response.body.data.my_role).toBeNull();
        expect(response.body.data.currentUserRole).toBeNull();
      }
      await request(server)
        .get(tripPath + '/itinerary')
        .expect(401);
      const itinerary = await request(server)
        .get(tripPath + '/itinerary')
        .set('Authorization', auth)
        .expect(value === TripVisibility.PRIVATE ? 403 : 200);
      if (value === TripVisibility.PRIVATE) {
        expect(prisma.tripDay.findMany).not.toHaveBeenCalled();
      } else {
        expect(itinerary.body.data).toMatchObject({
          days: [
            {
              place_items: [
                {
                  id: stop.id,
                  place_name: stop.place_name,
                  notes: null,
                  start_time: null,
                  duration_minutes: null,
                },
              ],
            },
          ],
          unassigned_places: [],
          total_places: 1,
        });
        expect(itinerary.body.data.trip).not.toHaveProperty('members');
        expect(prisma.placeItem.findMany).not.toHaveBeenCalled();
        const stops =
          prisma.tripDay.findMany.mock.calls[0][0].include.place_items;
        expect(stops.where).toEqual({ trip_id: tripId });
        for (const privateField of [
          'notes',
          'start_time',
          'duration_minutes',
        ]) {
          expect(stops.select).not.toHaveProperty(privateField);
        }
        await request(server)
          .patch('/api/v1/places/' + stop.id)
          .set('Authorization', auth)
          .send({ notes: 'cannot write' })
          .expect(403);
        await request(server)
          .get(tripPath + '/members')
          .set('Authorization', auth)
          .expect(403);
      }
      await request(server)
        .get('/api/v1/places/22968c9c-2272-45a0-b022-ee4d624bc453')
        .set('Authorization', auth)
        .expect(403);
    },
  );

  it('preserves the full itinerary for existing members', async () => {
    visibility = TripVisibility.UNLISTED;
    await request(app.getHttpServer())
      .get(tripPath + '/itinerary')
      .set('Authorization', bearer('viewer'))
      .expect(200)
      .expect(({ body }) => {
        expect(body.data).toMatchObject({
          days: [{ place_items: [stop] }],
          unassigned_places: [unassigned],
          total_places: 2,
        });
        expect(body.data.trip).not.toHaveProperty('members');
      });
  });

  it('lets only the owner update visibility and validates all enum values', async () => {
    const server = app.getHttpServer();
    for (const actor of ['editor', 'viewer', 'outsider']) {
      await request(server)
        .patch(tripPath)
        .set('Authorization', bearer(actor))
        .send({ visibility: 'PUBLIC' })
        .expect(403);
    }
    for (const value of [null, 'INTERNAL']) {
      await request(server)
        .patch(tripPath)
        .set('Authorization', bearer('owner'))
        .send({ visibility: value })
        .expect(400);
    }
    expect(prisma.trip.update).not.toHaveBeenCalled();
    for (const value of Object.values(TripVisibility)) {
      await request(server)
        .patch(tripPath)
        .set('Authorization', bearer('owner'))
        .send({ visibility: value })
        .expect(200)
        .expect(({ body }) => {
          expect(body.data).toEqual({ id: tripId, visibility: value });
        });
    }
  });

  it('filters shared trips by active membership, exclusion of owned/deleted trips and search', async () => {
    prisma.trip.findMany.mockResolvedValueOnce([
      { id: tripId, owner_id: 'owner', members: [{ role: UserRole.EDITOR }] },
    ] as never);
    await request(app.getHttpServer())
      .get('/api/v1/trips?tab=shared&search=Beach')
      .set('Authorization', bearer('editor'))
      .expect(200)
      .expect(({ body }) =>
        expect(body.data).toEqual([{ id: tripId, owner_id: 'owner', my_role: UserRole.EDITOR }]),
      );
    expect(prisma.trip.findMany).toHaveBeenCalledWith(
      expect.objectContaining({
        where: {
          is_deleted: false,
          title: { contains: 'Beach', mode: 'insensitive' },
          owner_id: { not: 'editor' },
          members: {
            some: {
              user_id: 'editor',
              role: { in: [UserRole.EDITOR, UserRole.VIEWER] },
            },
          },
        },
        orderBy: { created_at: 'desc' },
      }),
    );
  });

  it('applies private-trip authorization to saved results and keeps unlisted out of discovery', async () => {
    const server = app.getHttpServer();
    const auth = bearer('viewer');
    const membership = {
      some: {
        user_id: 'viewer',
        role: { in: [UserRole.EDITOR, UserRole.VIEWER] },
      },
    };
    await request(server)
      .get('/api/v1/trips?tab=saved')
      .set('Authorization', auth)
      .expect(200);
    expect(prisma.trip.findMany).toHaveBeenLastCalledWith(
      expect.objectContaining({
        where: {
          is_deleted: false,
          bookmarks: { some: { user_id: 'viewer' } },
          OR: [
            { visibility: { not: TripVisibility.PRIVATE } },
            { owner_id: 'viewer' },
            { members: membership },
          ],
        },
      }),
    );
    await request(server)
      .get('/api/v1/trips?tab=all')
      .set('Authorization', auth)
      .expect(200);
    expect(prisma.trip.findMany).toHaveBeenLastCalledWith(
      expect.objectContaining({
        where: {
          is_deleted: false,
          OR: [
            { visibility: TripVisibility.PUBLIC },
            { owner_id: 'viewer' },
            { members: membership },
          ],
        },
      }),
    );
  });
});
