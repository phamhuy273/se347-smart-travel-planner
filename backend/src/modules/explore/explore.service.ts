import {
  ConflictException,
  ForbiddenException,
  Injectable,
  NotFoundException,
} from '@nestjs/common';
import { Prisma, TripVisibility } from '@prisma/client';
import { PrismaService } from '../../prisma/prisma.service';
import { CreateCommentDto } from './dto/comment.dto';
import {
  ExploreDuration,
  ExploreQueryDto,
  ExploreSort,
  PaginationQueryDto,
} from './dto/explore-query.dto';

const authorSelect = {
  id: true,
  full_name: true,
  avatar_url: true,
} satisfies Prisma.UserSelect;
const sharedWhere = {
  is_deleted: false,
  visibility: { in: [TripVisibility.PUBLIC, TripVisibility.UNLISTED] },
} satisfies Prisma.TripWhereInput;
const listInclude = {
  owner: { select: authorSelect },
  _count: {
    select: {
      days: true,
      place_items: true,
      likes: true,
      bookmarks: true,
      comments: true,
    },
  },
} satisfies Prisma.TripInclude;
// Ghi chú và kho lưu tạm chỉ dành cho thành viên chuyến đi.
const publicInclude = {
  ...listInclude,
  days: {
    orderBy: { day_number: 'asc' },
    include: {
      place_items: {
        orderBy: [{ order_index: 'asc' }, { id: 'asc' }],
        omit: { notes: true },
      },
    },
  },
} satisfies Prisma.TripInclude;
const itineraryInclude = {
  ...listInclude,
  days: {
    orderBy: { day_number: 'asc' },
    include: {
      place_items: { orderBy: [{ order_index: 'asc' }, { id: 'asc' }] },
    },
  },
  place_items: {
    where: { trip_day_id: null },
    orderBy: [{ order_index: 'asc' }, { id: 'asc' }],
  },
} satisfies Prisma.TripInclude;

@Injectable()
export class ExploreService {
  constructor(private readonly prisma: PrismaService) {}

  async findAll(query: ExploreQueryDto) {
    // PostgreSQL date subtraction counts calendar days, including both endpoints.
    const duration = Prisma.sql`(t.end_date - t.start_date + 1)`;
    const durationFilter =
      query.duration === ExploreDuration.SHORT
        ? Prisma.sql`AND ${duration} BETWEEN 1 AND 3`
        : query.duration === ExploreDuration.WEEK
          ? Prisma.sql`AND ${duration} BETWEEN 4 AND 7`
          : query.duration === ExploreDuration.LONG
            ? Prisma.sql`AND ${duration} > 7`
            : Prisma.empty;
    const destination = query.destination
      ? Prisma.sql`AND strpos(lower(t.destination), lower(${query.destination})) > 0`
      : Prisma.empty;
    const where = Prisma.sql`t.visibility = 'PUBLIC' AND t.is_deleted = false ${destination} ${durationFilter}`;
    const order =
      query.sort === ExploreSort.LIKES
        ? Prisma.sql`(SELECT count(*) FROM trip_likes l WHERE l.trip_id = t.id) DESC,`
        : query.sort === ExploreSort.BOOKMARKS
          ? Prisma.sql`(SELECT count(*) FROM trip_bookmarks b WHERE b.trip_id = t.id) DESC,`
          : query.sort === ExploreSort.CLONES
            ? Prisma.sql`t.clone_count DESC,`
            : Prisma.empty;
    const page = query.page ?? 1;
    const limit = query.limit ?? 20;

    return this.prisma.$transaction(
      async (tx) => {
        const [{ total }] = await tx.$queryRaw<{ total: bigint }[]>`
        SELECT count(*) AS total FROM trips t WHERE ${where}`;
        const rows = await tx.$queryRaw<{ id: string }[]>`
        SELECT t.id FROM trips t WHERE ${where}
        ORDER BY ${order} t.created_at DESC, t.id ASC
        LIMIT ${limit} OFFSET ${(page - 1) * limit}`;
        const trips = await tx.trip.findMany({
          where: {
            id: { in: rows.map(({ id }) => id) },
            visibility: TripVisibility.PUBLIC,
            is_deleted: false,
          },
          include: listInclude,
        });
        const byId = new Map(trips.map((trip) => [trip.id, trip]));
        return {
          items: rows.map(({ id }) => byId.get(id)),
          total: Number(total),
          page,
          limit,
        };
      },
      { isolationLevel: Prisma.TransactionIsolationLevel.RepeatableRead },
    );
  }

  async findPublic(tripId: string, userId?: string) {
    const trip = await this.prisma.trip.findFirst({
      where: { id: tripId, ...sharedWhere },
      include: publicInclude,
    });
    if (!trip) throw new NotFoundException('Không tìm thấy chuyến đi');
    if (!userId) {
      return { ...trip, liked: false, bookmarked: false };
    }
    const [like, bookmark] = await Promise.all([
      this.prisma.tripLike.findUnique({
        where: { user_id_trip_id: { user_id: userId, trip_id: tripId } },
        select: { user_id: true },
      }),
      this.prisma.tripBookmark.findUnique({
        where: { user_id_trip_id: { user_id: userId, trip_id: tripId } },
        select: { user_id: true },
      }),
    ]);
    return { ...trip, liked: Boolean(like), bookmarked: Boolean(bookmark) };
  }

  async comments(tripId: string, query: PaginationQueryDto) {
    return this.prisma.$transaction(
      async (tx) => {
        await this.requireSharedTrip(tx, tripId);
        const where = { trip_id: tripId };
        const page = query.page ?? 1;
        const limit = query.limit ?? 20;
        const total = await tx.tripComment.count({ where });
        const items = await tx.tripComment.findMany({
          where,
          include: { user: { select: authorSelect } },
          orderBy: [{ created_at: 'desc' }, { id: 'asc' }],
          skip: (page - 1) * limit,
          take: limit,
        });
        return { items, total, page, limit };
      },
      { isolationLevel: Prisma.TransactionIsolationLevel.RepeatableRead },
    );
  }

  async toggleLike(tripId: string, userId: string) {
    return this.prisma.$transaction(async (tx) => {
      await this.lockSharedTrip(tx, tripId);
      const key = { user_id_trip_id: { user_id: userId, trip_id: tripId } };
      const existing = await tx.tripLike.findUnique({ where: key });
      if (existing) await tx.tripLike.delete({ where: key });
      else
        await tx.tripLike.create({
          data: { user_id: userId, trip_id: tripId },
        });
      return {
        liked: !existing,
        like_count: await tx.tripLike.count({ where: { trip_id: tripId } }),
      };
    });
  }

  async toggleBookmark(tripId: string, userId: string) {
    return this.prisma.$transaction(async (tx) => {
      await this.lockSharedTrip(tx, tripId);
      const key = { user_id_trip_id: { user_id: userId, trip_id: tripId } };
      const existing = await tx.tripBookmark.findUnique({ where: key });
      if (existing) await tx.tripBookmark.delete({ where: key });
      else
        await tx.tripBookmark.create({
          data: { user_id: userId, trip_id: tripId },
        });
      return { bookmarked: !existing };
    });
  }

  async createComment(tripId: string, userId: string, dto: CreateCommentDto) {
    return this.prisma.$transaction(async (tx) => {
      await this.lockSharedTrip(tx, tripId);
      return tx.tripComment.create({
        data: { trip_id: tripId, user_id: userId, content: dto.content },
        include: { user: { select: authorSelect } },
      });
    });
  }

  async deleteComment(tripId: string, userId: string, commentId: string) {
    return this.prisma.$transaction(async (tx) => {
      // Authors and trip owners may moderate even after the trip becomes private.
      const trip = await tx.trip.findFirst({
        where: { id: tripId, is_deleted: false },
        select: { owner_id: true },
      });
      const comment = await tx.tripComment.findFirst({
        where: { id: commentId, trip_id: tripId },
      });
      if (!trip || !comment)
        throw new NotFoundException('Không tìm thấy bình luận');
      if (comment.user_id !== userId && trip.owner_id !== userId) {
        throw new ForbiddenException('Bạn không có quyền xóa bình luận này');
      }
      await tx.tripComment.delete({ where: { id: commentId } });
      return { id: commentId, deleted: true };
    });
  }

  async clone(tripId: string, userId: string) {
    return this.prisma.$transaction(async (tx) => {
      await this.lockSharedTrip(tx, tripId);
      const source = await tx.trip.findFirst({
        where: { id: tripId, ...sharedWhere },
        include: {
          days: { orderBy: { day_number: 'asc' } },
          place_items: true,
        },
      });
      if (!source) throw new NotFoundException('Không tìm thấy chuyến đi');
      const isOwner = source.owner_id === userId;
      const places = isOwner
        ? source.place_items
        : source.place_items.filter((place) => place.trip_day_id !== null);
      const cloned = await tx.trip.create({
        data: {
          owner_id: userId,
          title: source.title,
          description: source.description,
          destination: source.destination,
          start_date: source.start_date,
          end_date: source.end_date,
          cover_image_url: source.cover_image_url,
          visibility: TripVisibility.PRIVATE,
          source_trip_id: source.id,
        },
      });
      const dayIds = new Map<string, string>();
      for (const day of source.days) {
        const copy = await tx.tripDay.create({
          data: {
            trip_id: cloned.id,
            day_number: day.day_number,
            date: day.date,
          },
        });
        dayIds.set(day.id, copy.id);
      }
      if (places.length) {
        await tx.placeItem.createMany({
          data: places.map((place) => {
            const dayId =
              place.trip_day_id === null ? null : dayIds.get(place.trip_day_id);
            if (dayId === undefined) {
              throw new ConflictException(
                'Lịch trình nguồn có địa điểm thuộc ngày không hợp lệ',
              );
            }
            return {
              trip_id: cloned.id,
              trip_day_id: dayId,
              place_name: place.place_name,
              formatted_address: place.formatted_address,
              latitude: place.latitude,
              longitude: place.longitude,
              thumbnail_url: place.thumbnail_url,
              category: place.category,
              start_time: place.start_time,
              duration_minutes: place.duration_minutes,
              notes: isOwner ? place.notes : null,
              order_index: place.order_index,
            };
          }),
        });
      }
      await tx.trip.update({
        where: { id: source.id },
        data: { clone_count: { increment: 1 } },
      });
      return tx.trip.findUnique({
        where: { id: cloned.id },
        include: itineraryInclude,
      });
    });
  }

  private async requireSharedTrip(
    tx: Prisma.TransactionClient,
    tripId: string,
  ) {
    const trip = await tx.trip.findFirst({
      where: { id: tripId, ...sharedWhere },
      select: { id: true },
    });
    if (!trip) throw new NotFoundException('Không tìm thấy chuyến đi');
  }

  private async lockSharedTrip(tx: Prisma.TransactionClient, tripId: string) {
    // Serialize toggles/clones and visibility changes on the same source trip.
    const rows = await tx.$queryRaw<{ id: string }[]>`
      SELECT id FROM trips WHERE id = ${tripId}::uuid
        AND is_deleted = false AND visibility IN ('PUBLIC', 'UNLISTED') FOR UPDATE`;
    if (!rows.length) throw new NotFoundException('Không tìm thấy chuyến đi');
  }
}
