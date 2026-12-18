import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
  ConflictException,
  ForbiddenException,
  NotFoundException,
} from '@nestjs/common';
import { PrismaService } from '../../prisma/prisma.service';
import { ExploreService } from './explore.service';
import {
  ExploreDuration,
  ExploreQueryDto,
  ExploreSort,
  PaginationQueryDto,
} from './dto/explore-query.dto';

function setup() {
  const tx = {
    $queryRaw: vi.fn().mockResolvedValue([{ id: 'source' }]),
    trip: {
      findFirst: vi.fn(),
      findMany: vi.fn(),
      findUnique: vi.fn(),
      create: vi.fn(),
      update: vi.fn(),
    },
    tripDay: { create: vi.fn() },
    placeItem: { createMany: vi.fn() },
    tripLike: {
      findUnique: vi.fn(),
      create: vi.fn(),
      delete: vi.fn(),
      count: vi.fn(),
    },
    tripBookmark: { findUnique: vi.fn(), create: vi.fn(), delete: vi.fn() },
    tripComment: {
      findFirst: vi.fn(),
      findMany: vi.fn(),
      count: vi.fn(),
      create: vi.fn(),
      delete: vi.fn(),
    },
  };
  const prisma = { ...tx, $transaction: vi.fn((callback) => callback(tx)) };
  return {
    tx,
    prisma,
    service: new ExploreService(prisma as unknown as PrismaService),
  };
}

describe('ExploreService', () => {
  let context: ReturnType<typeof setup>;
  beforeEach(() => {
    context = setup();
  });

  it.each([ExploreSort.NEWEST, ExploreSort.LIKES, ExploreSort.CLONES])(
    'keeps database ranking and paginates %s',
    async (sort) => {
      const { service, tx } = context;
      tx.$queryRaw
        .mockResolvedValueOnce([{ total: 42n }])
        .mockResolvedValueOnce([{ id: 'b' }, { id: 'a' }]);
      tx.trip.findMany.mockResolvedValue([{ id: 'a' }, { id: 'b' }]);
      const result = await service.findAll({
        ...new ExploreQueryDto(),
        page: 2,
        limit: 2,
        sort,
      });
      expect(result).toEqual({
        items: [{ id: 'b' }, { id: 'a' }],
        total: 42,
        page: 2,
        limit: 2,
      });
      const [parts, ...params] = tx.$queryRaw.mock.calls[1];
      const sql = parts.join('?');
      expect(sql).toContain('t.created_at DESC, t.id ASC');
      expect(params.slice(-2)).toEqual([2, 2]);
      expect(tx.trip.findMany.mock.calls[0][0].where).toMatchObject({
        visibility: 'PUBLIC',
        is_deleted: false,
      });
    },
  );

  it.each([
    [ExploreDuration.SHORT, 'BETWEEN 1 AND 3'],
    [ExploreDuration.WEEK, 'BETWEEN 4 AND 7'],
    [ExploreDuration.LONG, '> 7'],
  ])(
    'uses inclusive calendar dates for %s, binding destination safely',
    async (duration, clause) => {
      const { service, tx } = context;
      tx.$queryRaw
        .mockResolvedValueOnce([{ total: 0n }])
        .mockResolvedValueOnce([]);
      tx.trip.findMany.mockResolvedValue([]);
      await service.findAll({
        ...new ExploreQueryDto(),
        duration,
        destination: "%' OR true --",
      });
      const where = tx.$queryRaw.mock.calls[0][1];
      expect(where.sql).toContain('t.end_date - t.start_date + 1');
      expect(where.sql).toContain(clause);
      expect(where.sql).toContain("t.visibility = 'PUBLIC'");
      expect(where.sql).not.toContain("%' OR true --");
      expect(where.values).toContain("%' OR true --");
    },
  );

  it('hides missing, deleted and private trips on public reads', async () => {
    const { service, tx } = context;
    tx.trip.findFirst.mockResolvedValue(null);
    await expect(service.findPublic('source')).rejects.toThrow(
      NotFoundException,
    );
    expect(tx.trip.findFirst.mock.calls[0][0].where).toEqual({
      id: 'source',
      is_deleted: false,
      visibility: { in: ['PUBLIC', 'UNLISTED'] },
    });
    await expect(
      service.comments('source', new PaginationQueryDto()),
    ).rejects.toThrow(NotFoundException);
    expect(tx.tripComment.findMany).not.toHaveBeenCalled();
  });

  it.each(['toggleLike', 'toggleBookmark', 'clone', 'createComment'] as const)(
    'rejects inaccessible trips before %s writes',
    async (method) => {
      const { service, tx } = context;
      tx.$queryRaw.mockResolvedValue([]);
      await expect(
        service[method]('source', 'visitor', { content: 'Hi' }),
      ).rejects.toThrow(NotFoundException);
      expect(tx.trip.create).not.toHaveBeenCalled();
      expect(tx.tripComment.create).not.toHaveBeenCalled();
      expect(tx.tripLike.create).not.toHaveBeenCalled();
      expect(tx.tripBookmark.create).not.toHaveBeenCalled();
    },
  );

  it.each([false, true])(
    'toggles likes and bookmarks (existing=%s)',
    async (exists) => {
      const { service, tx } = context;
      tx.tripLike.findUnique.mockResolvedValue(exists ? {} : null);
      tx.tripLike.count.mockResolvedValue(exists ? 0 : 1);
      tx.tripBookmark.findUnique.mockResolvedValue(exists ? {} : null);
      expect(await service.toggleLike('source', 'visitor')).toEqual({
        liked: !exists,
        like_count: exists ? 0 : 1,
      });
      expect(await service.toggleBookmark('source', 'visitor')).toEqual({
        bookmarked: !exists,
      });
      expect(
        exists ? tx.tripLike.delete : tx.tripLike.create,
      ).toHaveBeenCalledOnce();
      expect(
        exists ? tx.tripBookmark.delete : tx.tripBookmark.create,
      ).toHaveBeenCalledOnce();
    },
  );

  it('only lets the author or trip owner delete a comment belonging to that trip', async () => {
    const { service, tx } = context;
    tx.trip.findFirst.mockResolvedValue({ owner_id: 'owner' });
    tx.tripComment.findFirst.mockResolvedValue({ user_id: 'author' });
    await expect(
      service.deleteComment('source', 'stranger', 'comment'),
    ).rejects.toThrow(ForbiddenException);
    expect(tx.tripComment.delete).not.toHaveBeenCalled();
    await service.deleteComment('source', 'author', 'comment');
    await service.deleteComment('source', 'owner', 'comment');
    expect(tx.tripComment.findFirst).toHaveBeenCalledWith({
      where: { id: 'comment', trip_id: 'source' },
    });
    tx.tripComment.findFirst.mockResolvedValue(null);
    await expect(
      service.deleteComment('another-trip', 'author', 'comment'),
    ).rejects.toThrow(NotFoundException);
  });

  function sourceTrip() {
    const day = { id: 'old-day', day_number: 2, date: new Date('2026-12-03') };
    const place = {
      id: 'old-place',
      trip_id: 'source',
      trip_day_id: day.id,
      place_name: 'Museum',
      formatted_address: 'Address',
      latitude: 10.5,
      longitude: 106.3,
      thumbnail_url: 'https://example.com/photo.jpg',
      category: 'ATTRACTION',
      start_time: '09:30',
      duration_minutes: 75,
      notes: 'Bring tickets',
      order_index: 1.5,
    };
    return {
      id: 'source',
      owner_id: 'owner',
      title: 'Trip',
      destination: 'Saigon',
      description: 'Description',
      start_date: new Date('2026-12-02'),
      end_date: new Date('2026-12-03'),
      cover_image_url: null,
      visibility: 'PUBLIC',
      clone_count: 12,
      days: [day],
      place_items: [
        place,
        { ...place, id: 'pool-place', trip_day_id: null, order_index: 9 },
      ],
    };
  }

  it.each([
    ['owner', true],
    ['visitor', false],
  ])('deep copies day IDs and place details for %s (private data: %s)', async (userId, isOwner) => {
    const { service, tx, prisma } = context;
    const source = sourceTrip();
    tx.trip.findFirst.mockResolvedValue(source);
    tx.trip.create.mockResolvedValue({ id: 'clone' });
    tx.tripDay.create.mockResolvedValue({ id: 'new-day' });
    tx.trip.findUnique.mockResolvedValue({ id: 'clone', days: [] });
    expect(await service.clone('source', userId)).toMatchObject({
      id: 'clone',
    });
    expect(prisma.$transaction).toHaveBeenCalledOnce();
    expect(tx.trip.create.mock.calls[0][0].data).toEqual({
      owner_id: userId,
      title: source.title,
      description: source.description,
      destination: source.destination,
      start_date: source.start_date,
      end_date: source.end_date,
      cover_image_url: null,
      visibility: 'PRIVATE',
      source_trip_id: 'source',
    });
    const { id: _id, trip_id: _tripId, ...details } = source.place_items[0];
    const dayCopy = { ...details, trip_id: 'clone', trip_day_id: 'new-day' };
    expect(tx.placeItem.createMany.mock.calls[0][0].data).toEqual(
      isOwner
        ? [dayCopy, { ...dayCopy, trip_day_id: null, order_index: 9 }]
        : [{ ...dayCopy, notes: null }],
    );
    expect(tx.trip.update).toHaveBeenCalledWith({
      where: { id: 'source' },
      data: { clone_count: { increment: 1 } },
    });
  });

  it('propagates copy failure out of the transaction before incrementing clone_count', async () => {
    const { service, tx } = context;
    tx.trip.findFirst.mockResolvedValue(sourceTrip());
    tx.trip.create.mockResolvedValue({ id: 'clone' });
    tx.tripDay.create.mockResolvedValue({ id: 'new-day' });
    tx.placeItem.createMany.mockRejectedValue(new Error('write failed'));
    await expect(service.clone('source', 'visitor')).rejects.toThrow(
      'write failed',
    );
    expect(tx.trip.update).not.toHaveBeenCalled();
  });

  it('rejects a source place linked to a day outside the source trip', async () => {
    const { service, tx } = context;
    const source = sourceTrip();
    source.place_items[0].trip_day_id = 'foreign-day';
    tx.trip.findFirst.mockResolvedValue(source);
    tx.trip.create.mockResolvedValue({ id: 'clone' });
    tx.tripDay.create.mockResolvedValue({ id: 'new-day' });
    await expect(service.clone('source', 'visitor')).rejects.toThrow(
      ConflictException,
    );
    expect(tx.placeItem.createMany).not.toHaveBeenCalled();
    expect(tx.trip.update).not.toHaveBeenCalled();
  });
});
