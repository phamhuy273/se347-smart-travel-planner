import { INestApplication, ValidationPipe } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { JwtService } from '@nestjs/jwt';
import { Test } from '@nestjs/testing';
import { Prisma, UserRole } from '@prisma/client';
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
import { AllExceptionsFilter } from '../src/common/filters/http-exception.filter';
import { TransformInterceptor } from '../src/common/interceptors/transform.interceptor';
import { PlacesService } from '../src/modules/places/places.service';
import { PrismaService } from '../src/prisma/prisma.service';

describe('Collab members (HTTP)', () => {
  const tripId = '40fef7c2-d9a1-4966-94c7-e157596b5803';
  const otherTripId = '28b22585-8834-4698-8518-41b9b88ed89e';
  const placeId = '3a64a4c5-b3be-4171-b760-a30e9c5a58f6';
  const ownerId = 'abeecc68-4f7d-4efe-815f-5e5cb7e57981';
  const editorId = '3901891b-94be-4784-917b-c41e0226fc23';
  const viewerId = '3c20d991-1355-475a-8c1b-af2c33adb7c8';
  const outsiderId = '9d355908-bfba-4260-a280-23fa8f5f40d2';
  const foreignMemberId = '2dd95572-991b-4c31-9d34-d06cb9c8d8de';
  const joinedAt = new Date('2026-10-01T00:00:00Z');
  const rosterPath = '/api/v1/trips/' + tripId + '/members';
  const signingKey = 'collab-http-test-only';
  const jwt = new JwtService({ secret: signingKey });
  const bearer = (id: string) => 'Bearer ' + jwt.sign({ sub: id });
  const user = (id: string) => ({
    id,
    full_name: 'Test member',
    avatar_url: null,
    email: 'fixture@example.test',
  });
  const accounts = new Map([
    ['owner@example.test', ownerId],
    ['editor@example.test', editorId],
    ['new@example.test', outsiderId],
  ]);
  const roles = new Map<string, UserRole>();
  let tripDeleted: boolean;
  let app: INestApplication;

  const places = { updatePlace: vi.fn().mockResolvedValue({ id: placeId }) };
  const missingRecord = () =>
    new Prisma.PrismaClientKnownRequestError('No matching member', {
      code: 'P2025',
      clientVersion: 'test',
    });

  function managedUser(where: Prisma.TripMemberWhereUniqueInput): string {
    const key = where.trip_id_user_id;
    if (
      !key ||
      key.trip_id !== tripId ||
      !roles.has(key.user_id) ||
      tripDeleted
    ) {
      throw missingRecord();
    }
    return key.user_id;
  }

  const prisma = {
    user: {
      findUnique: vi.fn(async ({ where }) => {
        const id = where.id ?? accounts.get(where.email);
        return id ? user(id) : null;
      }),
    },
    trip: {
      findFirst: vi.fn(async ({ where, select }) => {
        if (where.is_deleted !== false) return null;
        const callerId = select.members.where.user_id;
        if (where.id === otherTripId) {
          const member = {
            user: user(foreignMemberId),
            role: UserRole.VIEWER,
            joined_at: joinedAt,
          };
          return {
            owner_id: outsiderId,
            owner: user(outsiderId),
            members: !callerId || callerId === foreignMemberId ? [member] : [],
          };
        }
        if (where.id !== tripId || tripDeleted) return null;
        const role = roles.get(callerId);
        return {
          owner_id: ownerId,
          owner: user(ownerId),
          members: callerId
            ? role
              ? [{ role }]
              : []
            : [...roles].map(([id, memberRole]) => ({
                user: user(id),
                role: memberRole,
                joined_at: joinedAt,
              })),
        };
      }),
    },
    placeItem: {
      findUnique: vi.fn(async () => ({ trip_id: tripId })),
    },
    tripMember: {
      create: vi.fn(async ({ data }) => {
        const trip = data.trip.connect;
        const userId = data.user.connect.id;
        if (
          trip.id !== tripId ||
          trip.owner_id !== ownerId ||
          trip.is_deleted !== false ||
          tripDeleted
        ) {
          throw missingRecord();
        }
        if (roles.has(userId)) {
          throw new Prisma.PrismaClientKnownRequestError(
            'Duplicate membership',
            {
              code: 'P2002',
              clientVersion: 'test',
            },
          );
        }
        roles.set(userId, data.role);
        return { user: user(userId), role: data.role, joined_at: joinedAt };
      }),
      update: vi.fn(async ({ where, data }) => {
        const id = managedUser(where);
        roles.set(id, data.role);
        return { user: user(id), role: data.role, joined_at: joinedAt };
      }),
      delete: vi.fn(async ({ where }) => {
        roles.delete(managedUser(where));
        return { id: 'removed-membership' };
      }),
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
    app.useGlobalFilters(new AllExceptionsFilter());
    app.useGlobalInterceptors(new TransformInterceptor());
    await app.init();
  });

  beforeEach(() => {
    vi.clearAllMocks();
    tripDeleted = false;
    roles.clear();
    roles.set(editorId, UserRole.EDITOR);
    roles.set(viewerId, UserRole.VIEWER);
  });

  afterAll(async () => {
    await app?.close();
  });

  it.each([ownerId, editorId, viewerId])(
    'allows %s to see the roster without email',
    async (id) => {
      await request(app.getHttpServer())
        .get(rosterPath)
        .set('Authorization', bearer(id))
        .expect(200)
        .expect(({ body }) => {
          expect(body.data.members).toEqual([
            {
              userId: ownerId,
              fullName: 'Test member',
              avatarUrl: null,
              role: UserRole.OWNER,
              joinedAt: null,
            },
            {
              userId: editorId,
              fullName: 'Test member',
              avatarUrl: null,
              role: UserRole.EDITOR,
              joinedAt: joinedAt.toISOString(),
            },
            {
              userId: viewerId,
              fullName: 'Test member',
              avatarUrl: null,
              role: UserRole.VIEWER,
              joinedAt: joinedAt.toISOString(),
            },
          ]);
        });
      expect(prisma.trip.findFirst).toHaveBeenLastCalledWith(
        expect.objectContaining({
          select: expect.objectContaining({
            owner: { select: { id: true, full_name: true, avatar_url: true } },
          }),
        }),
      );
    },
  );

  it('rejects an anonymous caller, an outsider and a deleted trip', async () => {
    const server = app.getHttpServer();
    await request(server).get(rosterPath).expect(401);
    await request(server)
      .get(rosterPath)
      .set('Authorization', bearer(outsiderId))
      .expect(403);
    tripDeleted = true;
    await request(server)
      .get(rosterPath)
      .set('Authorization', bearer(ownerId))
      .expect(404);
  });

  it.each([editorId, viewerId])(
    'denies membership changes by %s',
    async (id) => {
      const path = rosterPath + '/' + editorId;
      const authorization = bearer(id);
      await request(app.getHttpServer())
        .patch(path)
        .set('Authorization', authorization)
        .send({ role: 'VIEWER' })
        .expect(403);
      await request(app.getHttpServer())
        .delete(path)
        .set('Authorization', authorization)
        .expect(403);
      expect(prisma.tripMember.update).not.toHaveBeenCalled();
      expect(prisma.tripMember.delete).not.toHaveBeenCalled();
    },
  );

  it.each([{ role: 'OWNER' }, { role: 'ADMIN' }, { role: null }, {}])(
    'rejects the invalid role body %j',
    async (body) => {
      await request(app.getHttpServer())
        .patch(rosterPath + '/' + editorId)
        .set('Authorization', bearer(ownerId))
        .send(body)
        .expect(400);
      expect(prisma.tripMember.update).not.toHaveBeenCalled();
    },
  );

  it('protects the owner even if a legacy membership row exists', async () => {
    roles.set(ownerId, UserRole.EDITOR);
    const path = rosterPath + '/' + ownerId;
    const authorization = bearer(ownerId);
    await request(app.getHttpServer())
      .patch(path)
      .set('Authorization', authorization)
      .send({ role: 'VIEWER' })
      .expect(403);
    await request(app.getHttpServer())
      .delete(path)
      .set('Authorization', authorization)
      .expect(403);
    expect(prisma.tripMember.update).not.toHaveBeenCalled();
    expect(prisma.tripMember.delete).not.toHaveBeenCalled();
  });

  it('keeps writes scoped to the requested trip', async () => {
    const authorization = bearer(ownerId);
    const server = app.getHttpServer();
    const foreignPath =
      '/api/v1/trips/' + otherTripId + '/members/' + foreignMemberId;
    await request(server)
      .get('/api/v1/trips/' + otherTripId + '/members')
      .set('Authorization', authorization)
      .expect(403);
    await request(server)
      .patch(foreignPath)
      .set('Authorization', authorization)
      .send({ role: 'EDITOR' })
      .expect(403);
    await request(server)
      .delete(foreignPath)
      .set('Authorization', authorization)
      .expect(403);
    expect(prisma.tripMember.update).not.toHaveBeenCalled();
    expect(prisma.tripMember.delete).not.toHaveBeenCalled();

    const missingPath = rosterPath + '/' + foreignMemberId;
    await request(server)
      .patch(missingPath)
      .set('Authorization', authorization)
      .send({ role: 'EDITOR' })
      .expect(404);
    await request(server)
      .delete(missingPath)
      .set('Authorization', authorization)
      .expect(404);
    for (const write of [prisma.tripMember.update, prisma.tripMember.delete]) {
      expect(write).toHaveBeenCalledWith(
        expect.objectContaining({
          where: expect.objectContaining({
            trip_id_user_id: { trip_id: tripId, user_id: foreignMemberId },
            trip: { owner_id: ownerId, is_deleted: false },
          }),
        }),
      );
    }
  });

  describe('adding a member by email', () => {
    const add = (actorId: string, body: Record<string, unknown>) =>
      request(app.getHttpServer())
        .post(rosterPath)
        .set('Authorization', bearer(actorId))
        .send(body);

    it('adds a registered user by normalized email and grants the assigned role', async () => {
      const server = app.getHttpServer();
      const token = bearer(outsiderId);
      await request(server)
        .get(rosterPath)
        .set('Authorization', token)
        .expect(403);

      await add(ownerId, { email: '  New@Example.Test  ', role: 'EDITOR' })
        .expect(201)
        .expect(({ body }) => {
          expect(body.data).toEqual({
            member: {
              userId: outsiderId,
              fullName: 'Test member',
              avatarUrl: null,
              role: 'EDITOR',
              joinedAt: joinedAt.toISOString(),
            },
          });
        });
      expect(prisma.user.findUnique).toHaveBeenCalledWith({
        where: { email: 'new@example.test' },
        select: { id: true },
      });
      await request(server)
        .get(rosterPath)
        .set('Authorization', token)
        .expect(200);
      await request(server)
        .patch('/api/v1/places/' + placeId)
        .set('Authorization', token)
        .send({ notes: 'new editor' })
        .expect(200);
    });

    it('requires the owner of the requested trip', async () => {
      const body = { email: 'new@example.test', role: 'VIEWER' };
      const server = app.getHttpServer();
      await request(server).post(rosterPath).send(body).expect(401);
      for (const id of [editorId, viewerId, outsiderId]) {
        await add(id, body).expect(403);
      }
      await request(server)
        .post('/api/v1/trips/' + otherTripId + '/members')
        .set('Authorization', bearer(ownerId))
        .send(body)
        .expect(403);
      tripDeleted = true;
      await add(ownerId, body).expect(404);
      expect(prisma.tripMember.create).not.toHaveBeenCalled();
    });

    it('rejects an unknown account and the owner as a target', async () => {
      await add(ownerId, {
        email: 'missing@example.test',
        role: 'VIEWER',
      }).expect(404);
      await add(ownerId, {
        email: 'OWNER@example.test',
        role: 'VIEWER',
      }).expect(403);
      expect(prisma.tripMember.create).not.toHaveBeenCalled();
    });

    it.each([
      { email: 'invalid', role: 'VIEWER' },
      { email: 'new@example.test', role: 'OWNER' },
      { email: 'new@example.test' },
    ])('rejects invalid invitation body %j', async (body) => {
      await add(ownerId, body).expect(400);
      expect(prisma.tripMember.create).not.toHaveBeenCalled();
    });

    it('rejects duplicate membership and leaves the current role intact', async () => {
      await add(ownerId, {
        email: 'editor@example.test',
        role: 'VIEWER',
      }).expect(409);
      expect(roles.get(editorId)).toBe(UserRole.EDITOR);
      expect(prisma.tripMember.update).not.toHaveBeenCalled();
    });

    it('creates only one membership when invitations race', async () => {
      const responses = await Promise.all([
        add(ownerId, { email: 'new@example.test', role: 'EDITOR' }),
        add(ownerId, { email: 'new@example.test', role: 'VIEWER' }),
      ]);
      expect(responses.map((reply) => reply.status).sort()).toEqual([201, 409]);
      const created = responses.find((reply) => reply.status === 201);
      expect(roles.get(outsiderId)).toBe(created?.body.data.member.role);
      expect(roles.size).toBe(3);
    });
  });

  it('applies updates and removal on the next request with the same token', async () => {
    const editorToken = bearer(editorId);
    const ownerToken = bearer(ownerId);
    const server = app.getHttpServer();
    const placePath = '/api/v1/places/' + placeId;
    const memberPath = rosterPath + '/' + editorId;

    await request(server)
      .patch(placePath)
      .set('Authorization', editorToken)
      .send({ notes: 'before' })
      .expect(200);
    await request(server)
      .patch(memberPath)
      .set('Authorization', ownerToken)
      .send({ role: 'VIEWER' })
      .expect(200)
      .expect(({ body }) => {
        expect(body.data.member).toEqual({
          userId: editorId,
          fullName: 'Test member',
          avatarUrl: null,
          role: UserRole.VIEWER,
          joinedAt: joinedAt.toISOString(),
        });
      });
    await request(server)
      .patch(placePath)
      .set('Authorization', editorToken)
      .send({ notes: 'after' })
      .expect(403);
    await request(server)
      .get(rosterPath)
      .set('Authorization', editorToken)
      .expect(200);

    await request(server)
      .delete(memberPath)
      .set('Authorization', ownerToken)
      .expect(200)
      .expect(({ body }) => {
        expect(body.data).toEqual({ userId: editorId, deleted: true });
      });
    await request(server)
      .get(rosterPath)
      .set('Authorization', editorToken)
      .expect(403);
  });
});
