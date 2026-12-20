// Requires a disposable PostgreSQL database named explore_test.
// TEST_DATABASE_URL=postgresql://.../explore_test npm run test:explore:integration
require('reflect-metadata');
const assert = require('node:assert/strict');
const { before, after, describe, it } = require('node:test');
const { execFileSync } = require('node:child_process');
const { PrismaClient } = require('@prisma/client');
const { Test } = require('@nestjs/testing');
const { ValidationPipe } = require('@nestjs/common');
const { ConfigService } = require('@nestjs/config');
const { JwtService } = require('@nestjs/jwt');
const request = require('supertest');
const {
  ExploreController,
} = require('../dist/modules/explore/explore.controller');
const { ExploreService } = require('../dist/modules/explore/explore.service');
const { TripsController } = require('../dist/modules/trips/trips.controller');
const { TripsService } = require('../dist/modules/trips/trips.service');
const { PrismaService } = require('../dist/prisma/prisma.service');
const { JwtAuthGuard } = require('../dist/modules/auth/guards/jwt-auth.guard');
const { JwtStrategy } = require('../dist/modules/auth/strategies/jwt.strategy');

describe(
  'Explore HTTP + PostgreSQL integration',
  { skip: !process.env.TEST_DATABASE_URL },
  () => {
    let prisma,
      app,
      http,
      owner,
      visitor,
      stranger,
      token,
      ownerToken,
      strangerToken;
    let publicTrip, unlistedTrip, privateTrip, deletedTrip;
    const jwt = new JwtService({ secret: 'explore-integration-only' });
    const auth = (value = token) => ({ Authorization: `Bearer ${value}` });
    const tripData = (title, visibility = 'PUBLIC', days = 3) => ({
      owner_id: owner.id,
      title,
      destination: 'Đà Lạt',
      visibility,
      start_date: new Date('2026-01-01'),
      end_date: new Date(Date.UTC(2026, 0, days)),
    });

    before(async () => {
      const url = new URL(process.env.TEST_DATABASE_URL);
      assert.equal(
        url.pathname,
        '/explore_test',
        'Use a disposable database named explore_test',
      );
      execFileSync(
        process.execPath,
        [require.resolve('prisma/build/index.js'), 'migrate', 'deploy'],
        {
          env: { ...process.env, DATABASE_URL: url.toString() },
          stdio: 'pipe',
        },
      );
      prisma = new PrismaClient({ datasourceUrl: url.toString() });
      await prisma.$connect();
      const suffix = `${Date.now()}-${process.pid}`;
      owner = await prisma.user.create({
        data: {
          email: `owner-${suffix}@test.local`,
          full_name: 'Owner',
          password_hash: 'secret',
          verify_token: 'secret-token',
        },
      });
      visitor = await prisma.user.create({
        data: { email: `visitor-${suffix}@test.local`, full_name: 'Visitor' },
      });
      stranger = await prisma.user.create({
        data: { email: `stranger-${suffix}@test.local`, full_name: 'Stranger' },
      });
      token = jwt.sign({ sub: visitor.id });
      ownerToken = jwt.sign({ sub: owner.id });
      strangerToken = jwt.sign({ sub: stranger.id });
      publicTrip = await prisma.trip.create({
        data: {
          ...tripData('Public itinerary'),
          description: 'Description',
          cover_image_url: 'https://example.com/cover.jpg',
          days: {
            create: [1, 2, 3].map((day) => ({
              day_number: day,
              date: new Date(Date.UTC(2026, 0, day)),
            })),
          },
        },
        include: { days: { orderBy: { day_number: 'asc' } } },
      });
      await prisma.placeItem.createMany({
        data: [
          {
            trip_id: publicTrip.id,
            trip_day_id: publicTrip.days[1].id,
            place_name: 'Museum',
            latitude: 11.94,
            longitude: 108.44,
            formatted_address: 'Address',
            thumbnail_url: 'https://example.com/place.jpg',
            category: 'ATTRACTION',
            order_index: 2.5,
            start_time: '08:45',
            duration_minutes: 90,
            notes: 'Bring tickets',
          },
          {
            trip_id: publicTrip.id,
            trip_day_id: publicTrip.days[1].id,
            place_name: 'Lunch',
            latitude: 11.95,
            longitude: 108.45,
            order_index: 1.25,
            category: 'RESTAURANT',
          },
          {
            trip_id: publicTrip.id,
            trip_day_id: null,
            place_name: 'Pool',
            latitude: 10,
            longitude: 106,
            order_index: 8,
          },
        ],
      });
      unlistedTrip = await prisma.trip.create({
        data: tripData('Unlisted', 'UNLISTED'),
      });
      privateTrip = await prisma.trip.create({
        data: tripData('Private', 'PRIVATE'),
      });
      deletedTrip = await prisma.trip.create({
        data: { ...tripData('Deleted'), is_deleted: true },
      });
      for (const days of [1, 4, 7, 8]) {
        await prisma.trip.create({
          data: tripData(`Duration ${days}`, 'PUBLIC', days),
        });
      }
      const fixture = await Test.createTestingModule({
        controllers: [ExploreController, TripsController],
        providers: [
          ExploreService,
          TripsService,
          JwtAuthGuard,
          { provide: JwtService, useValue: jwt },
          { provide: ConfigService, useValue: new ConfigService({ JWT_SECRET: 'explore-integration-only' }) },
          { provide: PrismaService, useValue: prisma },
          {
            provide: JwtStrategy,
            useValue: new JwtStrategy(
              new ConfigService({ JWT_SECRET: 'explore-integration-only' }),
              prisma,
            ),
          },
        ],
      }).compile();
      app = fixture.createNestApplication();
      app.setGlobalPrefix('api/v1');
      app.useGlobalPipes(
        new ValidationPipe({
          whitelist: true,
          forbidNonWhitelisted: true,
          transform: true,
          transformOptions: { enableImplicitConversion: true },
        }),
      );
      await app.init();
      http = app.getHttpServer();
    });

    after(async () => {
      if (app) await app.close();
      if (prisma) {
        await prisma.user.deleteMany({
          where: {
            id: { in: [owner?.id, visitor?.id, stranger?.id].filter(Boolean) },
          },
        });
        await prisma.$disconnect();
      }
    });

    it('exposes PUBLIC explore and PUBLIC/UNLISTED itineraries anonymously without user secrets', async () => {
      const feed = await request(http).get('/api/v1/explore').expect(200);
      assert.equal(feed.body.total, 5);
      assert.ok(
        feed.body.items.every(
          (trip) => trip.visibility === 'PUBLIC' && !trip.is_deleted,
        ),
      );
      assert.deepEqual(Object.keys(feed.body.items[0].owner).sort(), [
        'avatar_url',
        'full_name',
        'id',
      ]);
      const detail = await request(http)
        .get(`/api/v1/trips/${publicTrip.id}/public`)
        .expect(200);
      assert.equal(detail.body.days.length, 3);
      assert.deepEqual(
        detail.body.days[1].place_items.map((place) => place.place_name),
        ['Lunch', 'Museum'],
      );
      assert.deepEqual(detail.body.unassigned_places, []);
      assert.equal(detail.body.place_items, undefined);
      assert.ok(detail.body.days.every(day => day.place_items.every(place => !('notes' in place))));
      await request(http)
        .get(`/api/v1/trips/${unlistedTrip.id}/public`)
        .expect(200);
      for (const trip of [privateTrip, deletedTrip]) {
        await request(http).get(`/api/v1/trips/${trip.id}/public`).expect(trip === privateTrip ? 403 : 404);
        await request(http)
          .get(`/api/v1/trips/${trip.id}/comments`)
          .expect(trip === privateTrip ? 403 : 404);
      }
      // The existing authenticated trip controller must stay protected.
      await request(http).get(`/api/v1/trips/${publicTrip.id}`).expect(401);
    });

    it('filters inclusive durations at 1/3/4/7/8 days and combines destination with pagination', async () => {
      for (const [duration, expected] of [
        ['short', 2],
        ['medium', 2],
        ['long', 1],
      ]) {
        const result = await request(http)
          .get('/api/v1/explore')
          .query({ duration, destination: 'đÀ lẠt', limit: 1, page: 2 })
          .expect(200);
        assert.equal(result.body.total, expected);
        assert.equal(result.body.items.length, expected > 1 ? 1 : 0);
      }
      const empty = await request(http)
        .get('/api/v1/explore')
        .query({ destination: "%' OR true --" })
        .expect(200);
      assert.equal(empty.body.total, 0);
      const newest = await request(http).get('/api/v1/explore?sort=newest').expect(200);
      assert.ok(
        new Date(newest.body.items[0].created_at) >=
          new Date(newest.body.items.at(-1).created_at),
      );
    });

    it('rejects invalid UUIDs, query values and unauthenticated mutations', async () => {
      for (const query of [
        { duration: '0-2' },
        { sort: 'unknown' },
        { page: 0 },
        { limit: 101 },
        { page: 1.5 },
        { page: 'no' },
        { extra: 'x' },
      ]) {
        await request(http).get('/api/v1/explore').query(query).expect(400);
      }
      await request(http).get('/api/v1/trips/invalid/public').expect(400);
      for (const route of ['like', 'bookmark', 'comments', 'clone']) {
        await request(http)
          .post(`/api/v1/trips/${publicTrip.id}/${route}`)
          .send({})
          .expect(401);
      }
      await request(http)
        .delete(`/api/v1/trips/${publicTrip.id}/comments/${publicTrip.id}`)
        .expect(401);
      await request(http)
        .post(`/api/v1/trips/${publicTrip.id}/like`)
        .set(auth('invalid'))
        .expect(401);
      for (const content of ['', '   ', 'x'.repeat(5001)]) {
        await request(http)
          .post(`/api/v1/trips/${publicTrip.id}/comments`)
          .set(auth())
          .send({ content })
          .expect(400);
      }
    });

    it('toggles likes/bookmarks, serializes concurrent toggles and ranks popular trips', async () => {
      const url = `/api/v1/trips/${publicTrip.id}`;
      const liked = await request(http)
        .post(`${url}/like`)
        .set(auth())
        .expect(200);
      assert.deepEqual(liked.body, { liked: true, likes_count: 1 });
      let ranked = await request(http)
        .get('/api/v1/explore?sort=popular')
        .expect(200);
      assert.equal(ranked.body.items[0].id, publicTrip.id);
      const unliked = await request(http)
        .post(`${url}/like`)
        .set(auth())
        .expect(200);
      assert.equal(unliked.body.liked, false);
      const simultaneous = await Promise.all([
        request(http).post(`${url}/like`).set(auth()),
        request(http).post(`${url}/like`).set(auth()),
      ]);
      assert.ok(simultaneous.every((response) => response.status === 200));
      assert.equal(
        await prisma.tripLike.count({ where: { trip_id: publicTrip.id } }),
        0,
      );
      for (const bookmarked of [true, false]) {
        const response = await request(http)
          .post(`${url}/bookmark`)
          .set(auth())
          .expect(200);
        assert.equal(response.body.bookmarked, bookmarked);
      }
      for (const trip of [privateTrip, deletedTrip]) {
        for (const route of ['like', 'bookmark', 'comments', 'clone']) {
          await request(http)
            .post(`/api/v1/trips/${trip.id}/${route}`)
            .set(auth())
            .send(route === 'comments' ? { content: 'Hello' } : {})
            .expect(trip === privateTrip ? 403 : 404);
        }
      }
    });

    it('lists comments publicly and enforces author/owner deletion and trip scoping', async () => {
      const url = `/api/v1/trips/${publicTrip.id}/comments`;
      const created = await request(http)
        .post(url)
        .set(auth())
        .send({ content: '  Nice trip  ' })
        .expect(201);
      assert.equal(created.body.content, 'Nice trip');
      assert.deepEqual(Object.keys(created.body.user).sort(), [
        'avatar_url',
        'full_name',
        'id',
      ]);
      const listed = await request(http).get(url).expect(200);
      assert.equal(listed.body.length, 1);
      await request(http)
        .delete(`${url}/${created.body.id}`)
        .set(auth(strangerToken))
        .expect(403);
      await request(http)
        .delete(`/api/v1/trips/${unlistedTrip.id}/comments/${created.body.id}`)
        .set(auth())
        .expect(404);
      await request(http).delete(`${url}/invalid`).set(auth()).expect(400);
      await request(http)
        .delete(`${url}/${created.body.id}`)
        .set(auth())
        .expect(200);
      const another = await request(http)
        .post(url)
        .set(auth())
        .send({ content: 'Owner can moderate' })
        .expect(201);
      await request(http)
        .delete(`${url}/${another.body.id}`)
        .set(auth(ownerToken))
        .expect(200);
      assert.equal(
        await prisma.tripComment.count({ where: { trip_id: publicTrip.id } }),
        0,
      );
    });

    it('deep copies into independent IDs, keeps the pool private and atomically counts concurrent clones', async () => {
      const original = await prisma.trip.findUnique({
        where: { id: publicTrip.id },
        include: { days: true, place_items: true },
      });
      const copies = await Promise.all([
        request(http).post(`/api/v1/trips/${publicTrip.id}/clone`).set(auth()),
        request(http).post(`/api/v1/trips/${publicTrip.id}/clone`).set(auth()),
      ]);
      for (const response of copies) {
        assert.equal(response.status, 201, JSON.stringify(response.body));
        const copy = await prisma.trip.findUniqueOrThrow({
          where: { id: response.body.id },
          include: { days: { include: { place_items: true } }, place_items: true },
        });
        assert.equal(copy.owner_id, visitor.id);
        assert.equal(copy.visibility, 'PRIVATE');
        assert.equal(copy.clone_count, 0);
        assert.equal(copy.source_trip_id, publicTrip.id);
        assert.notEqual(copy.id, publicTrip.id);
        assert.equal(copy.days.length, original.days.length);
        assert.equal(copy.place_items.length, 2);
        assert.ok(copy.place_items.every(p => p.trip_day_id && p.notes === null));
        for (const place of copy.place_items) {
          const source = original.place_items.find(
            (item) => item.place_name === place.place_name,
          );
          assert.notEqual(place.id, source.id);
          assert.equal(place.trip_id, copy.id);
          for (const field of [
            'place_name',
            'formatted_address',
            'latitude',
            'longitude',
            'thumbnail_url',
            'category',
            'start_time',
            'duration_minutes',
            'order_index',
          ]) {
            assert.equal(place[field], source[field]);
          }
          if (source.trip_day_id === null)
            assert.equal(place.trip_day_id, null);
          else {
            assert.notEqual(place.trip_day_id, source.trip_day_id);
            assert.equal(
              copy.days.find((day) => day.id === place.trip_day_id).day_number,
              original.days.find((day) => day.id === source.trip_day_id)
                .day_number,
            );
          }
        }
        assert.equal(
          await prisma.tripMember.count({ where: { trip_id: copy.id } }),
          0,
        );
        assert.equal(
          await prisma.tripLike.count({ where: { trip_id: copy.id } }),
          0,
        );
        assert.equal(
          await prisma.tripBookmark.count({ where: { trip_id: copy.id } }),
          0,
        );
        assert.equal(
          await prisma.tripComment.count({ where: { trip_id: copy.id } }),
          0,
        );
      }
      const updated = await prisma.trip.findUnique({
        where: { id: publicTrip.id },
      });
      assert.equal(updated.clone_count, original.clone_count + 2);
      const sorted = await request(http)
        .get('/api/v1/explore?sort=most_cloned')
        .expect(200);
      assert.equal(sorted.body.items[0].id, publicTrip.id);
      const firstPlace = await prisma.placeItem.findFirstOrThrow({
        where: { trip_id: copies[0].body.id },
      });
      await prisma.placeItem.update({
        where: { id: firstPlace.id },
        data: { notes: 'Changed clone only' },
      });
      const source = await prisma.placeItem.findUnique({
        where: {
          id: original.place_items.find(
            (place) => place.place_name === firstPlace.place_name,
          ).id,
        },
      });
      assert.notEqual(source.notes, 'Changed clone only');
      await request(http)
        .post(`/api/v1/trips/${unlistedTrip.id}/clone`)
        .set(auth())
        .expect(201);
    });

    it('resizes trip days with the date range and keeps places of removed days in the pool', async () => {
      const trip = await prisma.trip.create({
        data: {
          ...tripData('Resize', 'PRIVATE'),
          days: {
            create: [1, 2, 3].map((day) => ({
              day_number: day,
              date: new Date(Date.UTC(2026, 0, day)),
            })),
          },
        },
        include: { days: { orderBy: { day_number: 'asc' } } },
      });
      const place = (name, dayIndex, order_index) =>
        prisma.placeItem.create({
          data: {
            trip_id: trip.id,
            trip_day_id: dayIndex === null ? null : trip.days[dayIndex].id,
            place_name: name,
            latitude: 1,
            longitude: 2,
            order_index,
          },
        });
      await place('Pool first', null, 1000);
      await place('Day 1', 0, 1000);
      await place('Day 3', 2, 1000);
      await place('Day 2', 1, 5000);
      const patch = (body, status = 200) =>
        request(http)
          .patch(`/api/v1/trips/${trip.id}`)
          .set(auth(ownerToken))
          .send(body)
          .expect(status);
      const days = async () =>
        (
          await prisma.tripDay.findMany({
            where: { trip_id: trip.id },
            orderBy: { day_number: 'asc' },
          })
        ).map((day) => day.date.toISOString().slice(0, 10));

      await patch({ end_date: '2025-12-31' }, 400);
      await patch({ title: null }, 400);
      await patch({ title: '  ' }, 400);
      await patch({ start_date: null }, 400);
      assert.equal((await days()).length, 3);

      const shrunk = await patch({ start_date: '2026-02-28', end_date: '2026-02-28' });
      assert.equal(shrunk.body._count.days, 1);
      assert.equal(shrunk.body.owner.id, owner.id);
      assert.deepEqual(await days(), ['2026-02-28']);
      const pool = await prisma.placeItem.findMany({
        where: { trip_id: trip.id, trip_day_id: null },
        orderBy: { order_index: 'asc' },
      });
      assert.deepEqual(
        pool.map((item) => item.place_name),
        ['Pool first', 'Day 2', 'Day 3'],
      );

      await patch({ end_date: '2026-03-02' });
      assert.deepEqual(await days(), ['2026-02-28', '2026-03-01', '2026-03-02']);
      assert.equal(
        (await prisma.placeItem.findFirst({ where: { trip_id: trip.id, place_name: 'Day 1' } })).trip_day_id,
        trip.days[0].id,
      );
    });

    it('rolls back Trip, TripDay, PlaceItem and clone_count if the final source update fails', async () => {
      const rollback = await prisma.trip.create({
        data: {
          ...tripData('Rollback source'),
          days: { create: { day_number: 1, date: new Date('2026-01-01') } },
        },
        include: { days: true },
      });
      await prisma.placeItem.create({
        data: {
          trip_id: rollback.id,
          trip_day_id: rollback.days[0].id,
          place_name: 'Rollback place',
          latitude: 1,
          longitude: 2,
          order_index: 1,
        },
      });
      const counts = async () => [
        await prisma.trip.count(),
        await prisma.tripDay.count(),
        await prisma.placeItem.count(),
      ];
      const beforeCounts = await counts();
      await prisma.$executeRaw`ALTER TABLE trips ADD CONSTRAINT explore_test_clone_failure CHECK (title <> 'Rollback source' OR clone_count = 0)`;
      try {
        await assert.rejects(
          new ExploreService(prisma).cloneTrip(rollback.id, visitor.id),
        );
        assert.deepEqual(await counts(), beforeCounts);
        assert.equal(
          (await prisma.trip.findUnique({ where: { id: rollback.id } }))
            .clone_count,
          0,
        );
      } finally {
        await prisma.$executeRaw`ALTER TABLE trips DROP CONSTRAINT explore_test_clone_failure`;
      }
    });
  },
);
