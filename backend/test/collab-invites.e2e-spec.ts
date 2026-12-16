import { INestApplication, Logger, ValidationPipe } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { JwtService } from '@nestjs/jwt';
import { Test } from '@nestjs/testing';
import { Prisma, UserRole } from '@prisma/client';
import { createHash, randomBytes } from 'node:crypto';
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
import { PrismaService } from '../src/prisma/prisma.service';

describe('Collab invites (HTTP)', () => {
  const tripId = '40fef7c2-d9a1-4966-94c7-e157596b5803';
  const otherTripId = '28b22585-8834-4698-8518-41b9b88ed89e';
  const inviteId = '222c6d5e-6431-43d7-ba5a-230d2d40be8f';
  const ownerId = 'abeecc68-4f7d-4efe-815f-5e5cb7e57981';
  const viewerId = '3c20d991-1355-475a-8c1b-af2c33adb7c8';
  const recipientId = '9d355908-bfba-4260-a280-23fa8f5f40d2';
  const tripPath = '/api/v1/trips/' + tripId + '/invites';
  const signingKey = 'collab-invites-http-test-only';
  const jwt = new JwtService({ secret: signingKey });
  const bearer = (id: string) => 'Bearer ' + jwt.sign({ sub: id });
  const acceptPath = (token: string) => '/api/v1/invites/' + token + '/accept';
  const members = new Map<string, UserRole>();
  const token = randomBytes(32).toString('base64url');
  const tokenHash = createHash('sha256').update(token).digest('hex');
  let app: INestApplication;
  let deleted: boolean;
  let membershipWrites: number;
  let invite: { role: UserRole; is_active: boolean; expires_at: Date };

  const tripInvite = {
    create: vi.fn(async ({ data }) => ({
      id: inviteId,
      is_active: true,
      ...data,
    })),
    findUnique: vi.fn(async ({ where }) => {
      if (where.invite_token) {
        return where.invite_token === tokenHash
          ? {
              ...invite,
              trip_id: tripId,
              trip: { owner_id: ownerId, is_deleted: deleted },
            }
          : null;
      }
      return where.id === inviteId && where.trip_id === tripId ? invite : null;
    }),
    update: vi.fn(async ({ data }) => {
      invite.is_active = data.is_active;
      return { id: inviteId, ...invite };
    }),
  };
  const tripMember = {
    createMany: vi.fn(async ({ data, skipDuplicates }) => {
      if (members.has(data.user_id) && skipDuplicates) return { count: 0 };
      members.set(data.user_id, data.role);
      membershipWrites++;
      return { count: 1 };
    }),
    findUniqueOrThrow: vi.fn(async ({ where }) => ({
      role: members.get(where.trip_id_user_id.user_id),
    })),
  };
  const transact = (
    callback: (tx: {
      tripInvite: typeof tripInvite;
      tripMember: typeof tripMember;
    }) => unknown,
  ) => Promise.resolve(callback({ tripInvite, tripMember }));
  const prisma = {
    user: { findUnique: vi.fn(async ({ where }) => ({ id: where.id })) },
    trip: {
      findFirst: vi.fn(async ({ where, select }) => {
        if (deleted) return null;
        const role = members.get(select.members.where.user_id);
        return {
          owner_id: ownerId,
          members: where.id === tripId && role ? [{ role }] : [],
        };
      }),
    },
    tripInvite,
    $transaction: vi.fn(transact),
  };

  beforeAll(async () => {
    const module = await Test.createTestingModule({ imports: [AppModule] })
      .overrideProvider(ConfigService)
      .useValue(new ConfigService({ JWT_SECRET: signingKey }))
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
    app.useGlobalFilters(new AllExceptionsFilter());
    app.useGlobalInterceptors(new TransformInterceptor());
    await app.init();
  });

  beforeEach(() => {
    vi.clearAllMocks();
    deleted = false;
    membershipWrites = 0;
    members.clear();
    members.set(viewerId, UserRole.VIEWER);
    invite = {
      role: UserRole.EDITOR,
      is_active: true,
      expires_at: new Date(Date.now() + 60_000),
    };
  });

  afterAll(async () => {
    await app?.close();
  });

  it('restricts link creation and management to the owner', async () => {
    const server = app.getHttpServer();
    await request(server).post(tripPath).send({}).expect(401);
    await request(server)
      .post(tripPath)
      .set('Authorization', bearer(viewerId))
      .send({})
      .expect(403);
    await request(server)
      .patch(tripPath + '/' + inviteId)
      .set('Authorization', bearer(viewerId))
      .send({ isActive: false })
      .expect(403);
    expect(tripInvite.create).not.toHaveBeenCalled();
    expect(tripInvite.update).not.toHaveBeenCalled();
  });

  it('stores only a digest and defaults to viewer for seven days', async () => {
    const startedAt = Date.now();
    const reply = await request(app.getHttpServer())
      .post(tripPath)
      .set('Authorization', bearer(ownerId))
      .send({})
      .expect(201);
    const data = reply.body.data;
    expect(data.role).toBe(UserRole.VIEWER);
    expect(data.token).toMatch(/^[A-Za-z0-9_-]{43}$/);
    expect(data).not.toHaveProperty('invite_token');
    const expiresAt = Date.parse(data.expiresAt);
    const lifetime = 7 * 24 * 60 * 60 * 1000;
    expect(expiresAt).toBeGreaterThanOrEqual(startedAt + lifetime);
    expect(expiresAt).toBeLessThanOrEqual(Date.now() + lifetime);
    expect(tripInvite.create).toHaveBeenCalledWith(
      expect.objectContaining({
        data: expect.objectContaining({
          invite_token: createHash('sha256').update(data.token).digest('hex'),
          trip: {
            connect: { id: tripId, owner_id: ownerId, is_deleted: false },
          },
        }),
      }),
    );
  });

  it('rejects owner roles and non-boolean state changes', async () => {
    const server = app.getHttpServer();
    const auth = bearer(ownerId);
    await request(server)
      .post(tripPath)
      .set('Authorization', auth)
      .send({ role: 'OWNER' })
      .expect(400);
    await request(server)
      .patch(tripPath + '/' + inviteId)
      .set('Authorization', auth)
      .send({ isActive: 'false' })
      .expect(400);
    expect(tripInvite.update).not.toHaveBeenCalled();
  });

  it('keeps link updates scoped, preserves expiry, and does not return the token', async () => {
    const server = app.getHttpServer();
    const auth = bearer(ownerId);
    await request(server)
      .patch('/api/v1/trips/' + otherTripId + '/invites/' + inviteId)
      .set('Authorization', auth)
      .send({ isActive: false })
      .expect(404);
    const expiresAt = invite.expires_at.toISOString();
    for (const isActive of [false, true]) {
      await request(server)
        .patch(tripPath + '/' + inviteId)
        .set('Authorization', auth)
        .send({ isActive })
        .expect(200)
        .expect(({ body }) => {
          expect(body.data).toEqual({
            id: inviteId,
            role: UserRole.EDITOR,
            expiresAt,
            isActive,
          });
        });
    }
    invite.expires_at = new Date(0);
    await request(server)
      .patch(tripPath + '/' + inviteId)
      .set('Authorization', auth)
      .send({ isActive: true })
      .expect(410);
  });

  it('redacts tokens on authentication, validation and server failures', async () => {
    const logger = vi
      .spyOn(Logger.prototype, 'error')
      .mockImplementation(() => {});
    try {
      const server = app.getHttpServer();
      const path = acceptPath(token);
      const auth = bearer(recipientId);
      const responses = [
        await request(server)
          .post(path + '?extra=' + token)
          .expect(401),
      ];
      responses.push(
        await request(server)
          .post(acceptPath('%zz'))
          .set('Authorization', auth)
          .expect(400),
      );
      prisma.$transaction.mockRejectedValueOnce(
        new Error('Sensitive URL ' + path),
      );
      responses.push(
        await request(server).post(path).set('Authorization', auth).expect(500),
      );
      for (const response of responses) {
        expect(response.body.path).toBe('/api/v1/invites/[redacted]/accept');
        expect(response.text).not.toContain(token);
        expect(response.text).not.toContain('%zz');
      }
      for (const suffix of ['', '/accept/typo']) {
        const response = await request(server)
          .post('/api/v1/invites/' + token + suffix + '?extra=' + token)
          .expect(404);
        expect(response.body.path).toBe('/api/v1/invites/[redacted]' + suffix);
        expect(response.text).not.toContain(token);
      }
      expect(logger.mock.calls).toHaveLength(5);
      expect(JSON.stringify(logger.mock.calls)).not.toContain(token);
      expect(JSON.stringify(logger.mock.calls)).not.toContain('%zz');
    } finally {
      logger.mockRestore();
    }
  });

  it('rejects expired, disabled, deleted-trip and unknown links', async () => {
    const server = app.getHttpServer();
    const auth = bearer(recipientId);
    await request(server)
      .post(acceptPath(randomBytes(32).toString('base64url')))
      .set('Authorization', auth)
      .expect(404);
    const expiresAt = invite.expires_at;
    invite.expires_at = new Date(0);
    await request(server)
      .post(acceptPath(token))
      .set('Authorization', auth)
      .expect(410);
    invite.expires_at = expiresAt;
    invite.is_active = false;
    await request(server)
      .post(acceptPath(token))
      .set('Authorization', auth)
      .expect(410);
    deleted = true;
    await request(server)
      .post(acceptPath(token))
      .set('Authorization', auth)
      .expect(404);
    expect(tripMember.createMany).not.toHaveBeenCalled();
  });

  it('is reusable and preserves the roles of existing members and the owner', async () => {
    const server = app.getHttpServer();
    const path = acceptPath(token);
    for (const [id, currentUserRole] of [
      [viewerId, UserRole.VIEWER],
      [recipientId, UserRole.EDITOR],
      [recipientId, UserRole.EDITOR],
      [ownerId, UserRole.OWNER],
    ]) {
      await request(server)
        .post(path)
        .set('Authorization', bearer(id))
        .expect(200)
        .expect(({ body }) => {
          expect(body.data).toEqual({ tripId, currentUserRole });
        });
    }
    expect(membershipWrites).toBe(1);
    expect(members.get(viewerId)).toBe(UserRole.VIEWER);
    expect(members.has(ownerId)).toBe(false);
  });

  it('handles concurrent accept and retries a serializable conflict', async () => {
    prisma.$transaction.mockRejectedValueOnce(
      new Prisma.PrismaClientKnownRequestError('Retry fixture', {
        code: 'P2034',
        clientVersion: 'test',
      }),
    );
    const server = app.getHttpServer();
    const authorization = bearer(recipientId);
    const send = () =>
      request(server)
        .post(acceptPath(token))
        .set('Authorization', authorization)
        .expect(200);
    const results = await Promise.all([send(), send()]);
    expect(results.map((result) => result.body.data)).toEqual([
      { tripId, currentUserRole: UserRole.EDITOR },
      { tripId, currentUserRole: UserRole.EDITOR },
    ]);
    expect(membershipWrites).toBe(1);
    expect(prisma.$transaction).toHaveBeenCalledTimes(3);
    expect(prisma.$transaction).toHaveBeenCalledWith(expect.any(Function), {
      isolationLevel: Prisma.TransactionIsolationLevel.Serializable,
    });
  });
});
