import { beforeEach, describe, expect, it, vi } from 'vitest';
import { TripVisibility } from '@prisma/client';
import { ExploreService } from './explore.service';

describe('ExploreService', () => {
  let service: ExploreService;
  let prisma: any;

  beforeEach(() => {
    prisma = {
      trip: {
        findMany: vi.fn(),
        findFirst: vi.fn(),
        create: vi.fn(),
        update: vi.fn(),
      },
      tripDay: {
        create: vi.fn(),
      },
      placeItem: {
        findMany: vi.fn(),
        createMany: vi.fn(),
      },
      tripLike: {
        findUnique: vi.fn(),
        create: vi.fn(),
        delete: vi.fn(),
        count: vi.fn(),
      },
      $transaction: vi.fn(async (cb) => cb(prisma)),
    };
    service = new ExploreService(prisma);
  });

  it('filters explore feed by duration and sorts by most_cloned', async () => {
    prisma.trip.findMany.mockResolvedValue([
      {
        id: 't1',
        title: 'Short Trip',
        destination: 'Da Lat',
        start_date: new Date('2026-11-01'),
        end_date: new Date('2026-11-02'),
        visibility: TripVisibility.PUBLIC,
        clone_count: 2,
        created_at: new Date('2026-11-01'),
        owner: { id: 'u1', full_name: 'A', avatar_url: null },
        _count: { days: 2, place_items: 4, likes: 1, bookmarks: 0, comments: 0, members: 0 },
      },
      {
        id: 't2',
        title: 'Long Trip',
        destination: 'Ha Noi',
        start_date: new Date('2026-11-01'),
        end_date: new Date('2026-11-10'),
        visibility: TripVisibility.PUBLIC,
        clone_count: 10,
        created_at: new Date('2026-11-02'),
        owner: { id: 'u1', full_name: 'A', avatar_url: null },
        _count: { days: 10, place_items: 15, likes: 5, bookmarks: 2, comments: 1, members: 0 },
      },
    ]);

    const res = await service.getExploreTrips(null, { duration: 'short', sort: 'most_cloned' });
    expect(res.total).toBe(1);
    expect(res.items[0].id).toBe('t1');
  });

  it('toggles like status cleanly', async () => {
    prisma.trip.findFirst.mockResolvedValue({
      id: 't1',
      owner_id: 'u1',
      visibility: TripVisibility.PUBLIC,
      members: [],
    });
    prisma.tripLike.findUnique.mockResolvedValue(null);
    prisma.tripLike.create.mockResolvedValue({});
    prisma.tripLike.count.mockResolvedValue(1);

    const res = await service.toggleLike('t1', 'u2');
    expect(res).toEqual({ liked: true, likes_count: 1 });
  });

  it('excludes private notes and unassigned places from the public itinerary', async () => {
    prisma.trip.findFirst.mockResolvedValue({
      owner_id: 'u1', visibility: TripVisibility.PUBLIC, members: [], days: [], _count: {},
    });
    prisma.placeItem.findMany.mockResolvedValue([{ notes: 'private' }]);
    const trip = await service.getPublicTrip('src-trip', null);
    expect(trip.unassigned_places).toEqual([]);
    expect(prisma.trip.findFirst.mock.calls[1][0].include.days.include.place_items.omit)
      .toEqual({ notes: true });
  });

  it('deep clones trip, days, places and increments clone_count in transaction', async () => {
    const sourceTrip = {
      id: 'src-trip',
      owner_id: 'u1',
      title: 'Da Lat Trip',
      description: 'Fun',
      destination: 'Da Lat',
      start_date: new Date('2026-12-01'),
      end_date: new Date('2026-12-02'),
      cover_image_url: 'https://img.test/1.jpg',
      visibility: TripVisibility.PUBLIC,
      members: [],
      days: [
        { id: 'src-day-1', day_number: 1, date: new Date('2026-12-01') },
      ],
      place_items: [
        {
          id: 'src-place-1',
          trip_day_id: 'src-day-1',
          place_name: 'Ho Xuan Huong',
          formatted_address: 'Da Lat',
          latitude: 11.94,
          longitude: 108.44,
          thumbnail_url: null,
          category: 'ATTRACTION',
          start_time: '09:00',
          duration_minutes: 60,
          notes: 'Nice',
          order_index: 1000,
        },
      ],
    };

    const pool = { ...sourceTrip.place_items[0], trip_day_id: null };
    prisma.trip.findFirst.mockResolvedValue({ ...sourceTrip, place_items: [...sourceTrip.place_items, pool] });
    prisma.trip.create.mockResolvedValue({ id: 'new-trip', title: 'Da Lat Trip (Bản sao)' });
    prisma.tripDay.create.mockResolvedValue({ id: 'new-day-1' });
    prisma.placeItem.createMany.mockResolvedValue({ count: 1 });
    prisma.trip.update.mockResolvedValue({});

    const cloned = await service.cloneTrip('src-trip', 'u2');
    expect(cloned.id).toBe('new-trip');
    expect(prisma.placeItem.createMany).toHaveBeenCalledWith({
      data: [
        expect.objectContaining({
          notes: null,
          trip_id: 'new-trip',
          trip_day_id: 'new-day-1',
          place_name: 'Ho Xuan Huong',
        }),
      ],
    });
    await service.cloneTrip('src-trip', 'u1');
    expect(prisma.placeItem.createMany.mock.calls[1][0].data).toMatchObject([
      { notes: 'Nice' }, { trip_day_id: null, notes: 'Nice' },
    ]);
    expect(prisma.trip.update).toHaveBeenCalledWith({
      where: { id: 'src-trip' },
      data: { clone_count: { increment: 1 } },
    });
  });
});
