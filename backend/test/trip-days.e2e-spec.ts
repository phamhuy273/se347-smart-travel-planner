import { INestApplication } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { JwtService } from '@nestjs/jwt';
import { Test } from '@nestjs/testing';
import { Prisma, UserRole } from '@prisma/client';
import { randomUUID } from 'node:crypto';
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

describe('Append trip day (HTTP)', () => {
  const tripId = '1edec3a3-fb67-442a-b1ed-5dd8b6c2314c';
  const path = '/api/v1/trips/' + tripId + '/days';
  const key = 'add-trip-day-test-only';
  const jwt = new JwtService({ secret: key });
  const bearer = (id: string) => 'Bearer ' + jwt.sign({ sub: id });
  const start = new Date('2026-12-30T00:00:00.000Z');
  const oneDay = 86_400_000;
  const memberRoles: Record<string, UserRole> = {
    editor: UserRole.EDITOR,
    viewer: UserRole.VIEWER,
  };
  type Day = { day_number: number; date: Date };
  type Transaction = {
    trip: {
      findFirst: typeof findTrip;
      update: typeof updateTrip;
    };
    tripDay: {
      aggregate: typeof aggregateDays;
      create: typeof createDay;
    };
  };

  let days: Day[];
  let end: Date;
  let deleted: boolean;
  let failTripUpdate: boolean;
  let version: number;
  let race:
    { pending: number; ready: Promise<void>; release: () => void } | undefined;
  let app: INestApplication;

  async function findTrip(args: {
    where: { id: string; is_deleted: boolean };
    select: { members: { where: { user_id: string } } };
  }) {
    if (args.where.id !== tripId || args.where.is_deleted !== false || deleted)
      return null;
    const role = memberRoles[args.select.members.where.user_id];
    return {
      owner_id: 'owner',
      start_date: start,
      end_date: end,
      members: role ? [{ role }] : [],
    };
  }

  const conflict = (code: string) =>
    new Prisma.PrismaClientKnownRequestError('Trip changed', {
      code,
      clientVersion: 'test',
    });

  async function createDay({ data }: { data: Day & { trip_id: string } }) {
    return { id: randomUUID(), created_at: start, ...data };
  }

  async function aggregateDays({ where }: { where: { trip_id: string } }) {
    if (where.trip_id !== tripId) throw new Error('Wrong trip');
    return {
      _max: days.length
        ? {
            day_number: Math.max(...days.map((item) => item.day_number)),
            date: new Date(
              Math.max(...days.map((item) => item.date.getTime())),
            ),
          }
        : { day_number: null, date: null },
    };
  }

  async function updateTrip({
    data,
  }: {
    where: { id: string };
    data: { end_date: Date };
  }) {
    if (failTripUpdate) throw new Error('Trip write failed');
    return data;
  }

  const prisma = {
    user: { findUnique: vi.fn(async ({ where }) => ({ id: where.id })) },
    $transaction: vi.fn(
      async (callback: (tx: Transaction) => Promise<unknown>) => {
        const revision = version;
        let pendingDay: Day | undefined;
        let pendingEnd: Date | undefined;
        const result = await callback({
          trip: {
            findFirst: findTrip,
            update: async (args) => {
              const updated = await updateTrip(args);
              pendingEnd = updated.end_date;
              return updated;
            },
          },
          tripDay: {
            aggregate: aggregateDays,
            create: async (args) => {
              const created = await createDay(args);
              pendingDay = created;
              return created;
            },
          },
        });
        if (race && race.pending > 0) {
          race.pending--;
          if (race.pending === 0) race.release();
          await race.ready;
        }
        if (version !== revision) throw conflict('P2034');
        if (pendingDay && pendingEnd) {
          days.push(pendingDay);
          end = pendingEnd;
          version++;
        }
        return result;
      },
    ),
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
    app.useGlobalInterceptors(new TransformInterceptor());
    await app.init();
  });

  beforeEach(() => {
    vi.clearAllMocks();
    days = [{ day_number: 1, date: start }];
    end = start;
    deleted = false;
    failTripUpdate = false;
    version = 0;
    race = undefined;
  });

  afterAll(async () => {
    await app?.close();
  });

  const append = (id: string) =>
    request(app.getHttpServer()).post(path).set('Authorization', bearer(id));

  it.each(['owner', 'editor'])(
    'appends and persists the next day for %s',
    async (actor) => {
      await append(actor)
        .expect(201)
        .expect(({ body }) => {
          expect(body.data).toMatchObject({
            id: expect.any(String),
            trip_id: tripId,
            day_number: 2,
            date: '2026-12-31T00:00:00.000Z',
            place_items: [],
          });
        });
      expect(days).toHaveLength(2);
      expect(end.toISOString()).toBe('2026-12-31T00:00:00.000Z');
      expect(prisma.$transaction).toHaveBeenCalledWith(expect.any(Function), {
        isolationLevel: Prisma.TransactionIsolationLevel.Serializable,
      });
    },
  );

  it('rejects anonymous callers, viewers, outsiders, and deleted trips', async () => {
    await request(app.getHttpServer()).post(path).expect(401);
    await append('viewer').expect(403);
    await append('outsider').expect(403);
    deleted = true;
    await append('owner').expect(404);
    expect(days).toHaveLength(1);
    expect(end).toEqual(start);
  });

  it('appends after both the latest stored date and the declared end', async () => {
    days.push({ day_number: 2, date: new Date(start.getTime() + 2 * oneDay) });
    end = new Date(start.getTime() + 4 * oneDay);
    await append('owner')
      .expect(201)
      .expect(({ body }) => {
        expect(body.data.day_number).toBe(3);
        expect(body.data.date).toBe('2027-01-04T00:00:00.000Z');
      });
    expect(end).toEqual(new Date(start.getTime() + 5 * oneDay));
  });

  it('allows day 365 and rejects an extension beyond the limit', async () => {
    end = new Date(start.getTime() + 363 * oneDay);
    days = [{ day_number: 364, date: end }];
    await append('owner')
      .expect(201)
      .expect(({ body }) => {
        expect(body.data.day_number).toBe(365);
      });
    await append('owner').expect(400);
    expect(days.map((day) => day.day_number)).toEqual([364, 365]);
    expect(end).toEqual(new Date(start.getTime() + 364 * oneDay));
  });

  it('keeps day and end date unchanged when the trip update fails', async () => {
    failTripUpdate = true;
    await append('owner').expect(500);
    expect(days).toEqual([{ day_number: 1, date: start }]);
    expect(end).toEqual(start);
  });

  it('retries concurrent appends without duplicate numbers or dates', async () => {
    let release!: () => void;
    const ready = new Promise<void>((resolve) => {
      release = resolve;
    });
    race = { pending: 2, ready, release };
    const replies = await Promise.all([
      append('owner').expect(201),
      append('editor').expect(201),
    ]);
    expect(replies.map(({ body }) => body.data.day_number).sort()).toEqual([
      2, 3,
    ]);
    expect(days.map((day) => day.date.toISOString())).toEqual([
      '2026-12-30T00:00:00.000Z',
      '2026-12-31T00:00:00.000Z',
      '2027-01-01T00:00:00.000Z',
    ]);
    expect(end).toEqual(new Date('2027-01-01T00:00:00.000Z'));
    expect(prisma.$transaction).toHaveBeenCalledTimes(3);
  });

  it('returns 409 without partial writes if a unique-day conflict persists', async () => {
    for (let attempt = 0; attempt < 5; attempt++) {
      prisma.$transaction.mockRejectedValueOnce(conflict('P2002'));
    }
    await append('owner').expect(409);
    expect(days).toHaveLength(1);
    expect(end).toEqual(start);
  });
});
