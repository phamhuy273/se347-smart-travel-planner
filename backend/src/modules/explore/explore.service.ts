import {
  BadRequestException,
  ForbiddenException,
  Injectable,
  NotFoundException,
  Optional,
} from '@nestjs/common';
import { NotificationType, Prisma, TripVisibility, UserRole } from '@prisma/client';
import { PrismaService } from '../../prisma/prisma.service';
import { NotificationsService } from '../notifications/notifications.service';
import { GetExploreQueryDto } from './dto/get-explore-query.dto';
import { CreateCommentDto } from './dto/create-comment.dto';

const MS_PER_DAY = 24 * 60 * 60 * 1000;

@Injectable()
export class ExploreService {
  constructor(
    private readonly prisma: PrismaService,
    @Optional() private readonly notificationsService?: NotificationsService,
  ) {}

  private async ensureTripAccess(tripId: string, userId: string | null) {
    const trip = await this.prisma.trip.findFirst({
      where: { id: tripId, is_deleted: false },
      include: {
        members: userId
          ? {
              where: { user_id: userId },
              select: { role: true },
            }
          : false,
      },
    });

    if (!trip) {
      throw new NotFoundException('Không tìm thấy chuyến đi');
    }

    const isOwner = Boolean(userId && trip.owner_id === userId);
    const memberList = Array.isArray((trip as any).members) ? (trip as any).members : [];
    const isMember = memberList.length > 0;

    if (trip.visibility === TripVisibility.PRIVATE && !isOwner && !isMember) {
      throw new ForbiddenException('Chuyến đi này đang ở chế độ riêng tư');
    }

    return {
      trip,
      my_role: isOwner ? UserRole.OWNER : isMember ? memberList[0].role : null,
    };
  }

  async getExploreTrips(userId: string | null, query: GetExploreQueryDto) {
    const search = query.search?.trim();
    const destination = query.destination?.trim();
    const sort = query.sort ?? 'popular';
    const page = query.page ?? 1;
    const limit = query.limit ?? 12;

    const where: Prisma.TripWhereInput = {
      is_deleted: false,
      visibility: TripVisibility.PUBLIC,
    };

    if (search) {
      where.OR = [
        { title: { contains: search, mode: 'insensitive' } },
        { destination: { contains: search, mode: 'insensitive' } },
      ];
    }

    if (destination) {
      where.destination = { contains: destination, mode: 'insensitive' };
    }

    const trips = await this.prisma.trip.findMany({
      where,
      include: {
        owner: {
          select: { id: true, full_name: true, avatar_url: true },
        },
        _count: {
          select: {
            days: true,
            place_items: true,
            likes: true,
            bookmarks: true,
            comments: true,
            members: true,
          },
        },
        ...(userId
          ? {
              likes: { where: { user_id: userId }, select: { user_id: true } },
              bookmarks: { where: { user_id: userId }, select: { user_id: true } },
            }
          : {}),
      },
      orderBy: { created_at: 'desc' },
    });

    let mapped = trips.map((t: any) => {
      const dateSpanDays =
        t.start_date && t.end_date
          ? Math.max(
              1,
              Math.floor((new Date(t.end_date).getTime() - new Date(t.start_date).getTime()) / MS_PER_DAY) + 1,
            )
          : 1;
      const daysCount = t._count?.days || dateSpanDays;
      const likesCount = t._count?.likes ?? 0;
      const bookmarksCount = t._count?.bookmarks ?? 0;
      const commentsCount = t._count?.comments ?? 0;

      return {
        id: t.id,
        title: t.title,
        description: t.description,
        destination: t.destination,
        start_date: t.start_date,
        end_date: t.end_date,
        cover_image_url: t.cover_image_url,
        visibility: t.visibility,
        clone_count: t.clone_count ?? 0,
        created_at: t.created_at,
        owner: t.owner,
        days_count: daysCount,
        places_count: t._count?.place_items ?? 0,
        likes_count: likesCount,
        bookmarks_count: bookmarksCount,
        comments_count: commentsCount,
        is_liked: Boolean(userId && Array.isArray(t.likes) && t.likes.length > 0),
        is_bookmarked: Boolean(userId && Array.isArray(t.bookmarks) && t.bookmarks.length > 0),
      };
    });

    if (query.duration === 'short') {
      mapped = mapped.filter((t) => t.days_count >= 1 && t.days_count <= 3);
    } else if (query.duration === 'medium') {
      mapped = mapped.filter((t) => t.days_count >= 4 && t.days_count <= 7);
    } else if (query.duration === 'long') {
      mapped = mapped.filter((t) => t.days_count > 7);
    }

    if (sort === 'most_cloned') {
      mapped.sort((a, b) => b.clone_count - a.clone_count || b.likes_count - a.likes_count);
    } else if (sort === 'newest') {
      mapped.sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime());
    } else {
      mapped.sort((a, b) => {
        const scoreB = b.likes_count + b.bookmarks_count + b.clone_count;
        const scoreA = a.likes_count + a.bookmarks_count + a.clone_count;
        return scoreB - scoreA || new Date(b.created_at).getTime() - new Date(a.created_at).getTime();
      });
    }

    const total = mapped.length;
    const startIndex = (page - 1) * limit;
    const items = mapped.slice(startIndex, startIndex + limit);

    return {
      items,
      total,
      page,
      limit,
    };
  }

  async getPublicTrip(tripId: string, userId: string | null) {
    const { my_role } = await this.ensureTripAccess(tripId, userId);

    const trip = await this.prisma.trip.findFirst({
      where: { id: tripId, is_deleted: false },
      include: {
        owner: {
          select: { id: true, full_name: true, avatar_url: true },
        },
        days: {
          orderBy: { day_number: 'asc' },
          include: {
            place_items: {
              omit: { notes: true },
              orderBy: { order_index: 'asc' },
            },
          },
        },
        members: {
          select: { user_id: true },
        },
        _count: {
          select: {
            likes: true,
            bookmarks: true,
            comments: true,
          },
        },
        ...(userId
          ? {
              likes: { where: { user_id: userId }, select: { user_id: true } },
              bookmarks: { where: { user_id: userId }, select: { user_id: true } },
            }
          : {}),
      },
    });

    if (!trip) {
      throw new NotFoundException('Không tìm thấy chuyến đi');
    }

    const nonOwnerMembers = trip.members.filter((m) => m.user_id !== trip.owner_id).length;

    return {
      id: trip.id,
      title: trip.title,
      description: trip.description,
      destination: trip.destination,
      start_date: trip.start_date,
      end_date: trip.end_date,
      cover_image_url: trip.cover_image_url,
      visibility: trip.visibility,
      clone_count: trip.clone_count,
      owner_id: trip.owner_id,
      owner: trip.owner,
      days: trip.days,
      unassigned_places: [],
      members_count: 1 + nonOwnerMembers,
      likes_count: trip._count.likes,
      bookmarks_count: trip._count.bookmarks,
      comments_count: trip._count.comments,
      is_liked: Boolean(userId && Array.isArray((trip as any).likes) && (trip as any).likes.length > 0),
      is_bookmarked: Boolean(
        userId && Array.isArray((trip as any).bookmarks) && (trip as any).bookmarks.length > 0,
      ),
      my_role,
    };
  }

  async toggleLike(tripId: string, userId: string) {
    const { trip } = await this.ensureTripAccess(tripId, userId);

    const existing = await this.prisma.tripLike.findUnique({
      where: { user_id_trip_id: { user_id: userId, trip_id: tripId } },
    });

    let liked: boolean;
    if (existing) {
      await this.prisma.tripLike.delete({
        where: { user_id_trip_id: { user_id: userId, trip_id: tripId } },
      });
      liked = false;
    } else {
      await this.prisma.tripLike.create({
        data: { user_id: userId, trip_id: tripId },
      });
      liked = true;
      await this.notificationsService?.createNotification({
        userId: trip.owner_id,
        actorId: userId,
        type: NotificationType.LIKE,
        title: 'Lượt thích mới',
        message: `Chuyến đi "${trip.title}" vừa nhận được một lượt thích mới.`,
        link: `/share/${tripId}`,
      });
    }

    const likes_count = await this.prisma.tripLike.count({ where: { trip_id: tripId } });
    return { liked, likes_count };
  }

  async toggleBookmark(tripId: string, userId: string) {
    await this.ensureTripAccess(tripId, userId);

    const existing = await this.prisma.tripBookmark.findUnique({
      where: { user_id_trip_id: { user_id: userId, trip_id: tripId } },
    });

    let bookmarked: boolean;
    if (existing) {
      await this.prisma.tripBookmark.delete({
        where: { user_id_trip_id: { user_id: userId, trip_id: tripId } },
      });
      bookmarked = false;
    } else {
      await this.prisma.tripBookmark.create({
        data: { user_id: userId, trip_id: tripId },
      });
      bookmarked = true;
    }

    const bookmarks_count = await this.prisma.tripBookmark.count({ where: { trip_id: tripId } });
    return { bookmarked, bookmarks_count };
  }

  async getComments(tripId: string, userId: string | null) {
    await this.ensureTripAccess(tripId, userId);

    return this.prisma.tripComment.findMany({
      where: { trip_id: tripId },
      include: {
        user: {
          select: { id: true, full_name: true, avatar_url: true },
        },
      },
      orderBy: { created_at: 'desc' },
    });
  }

  async addComment(tripId: string, userId: string, dto: CreateCommentDto) {
    const { trip } = await this.ensureTripAccess(tripId, userId);

    const content = dto.content.trim();
    if (!content) {
      throw new BadRequestException('Nội dung bình luận không được để trống');
    }

    const created = await this.prisma.tripComment.create({
      data: {
        trip_id: tripId,
        user_id: userId,
        content,
      },
      include: {
        user: {
          select: { id: true, full_name: true, avatar_url: true },
        },
      },
    });

    await this.notificationsService?.createNotification({
      userId: trip.owner_id,
      actorId: userId,
      type: NotificationType.COMMENT,
      title: 'Bình luận mới',
      message: `${created.user?.full_name || 'Ai đó'} đã bình luận trên "${trip.title}".`,
      link: `/share/${tripId}`,
    });

    return created;
  }

  async deleteComment(tripId: string, commentId: string, userId: string) {
    const comment = await this.prisma.tripComment.findFirst({
      where: { id: commentId, trip_id: tripId },
      include: {
        trip: { select: { owner_id: true } },
      },
    });

    if (!comment) {
      throw new NotFoundException('Không tìm thấy bình luận');
    }

    if (comment.user_id !== userId && comment.trip.owner_id !== userId) {
      throw new ForbiddenException('Bạn không có quyền xóa bình luận này');
    }

    await this.prisma.tripComment.delete({ where: { id: commentId } });
    return { id: commentId, deleted: true };
  }

  async cloneTrip(tripId: string, userId: string) {
    await this.ensureTripAccess(tripId, userId);

    const sourceTrip = await this.prisma.trip.findFirst({
      where: { id: tripId, is_deleted: false },
      include: {
        days: { orderBy: { day_number: 'asc' } },
        place_items: { orderBy: { order_index: 'asc' } },
      },
    });

    if (!sourceTrip) {
      throw new NotFoundException('Không tìm thấy chuyến đi nguồn');
    }

    const cloned = await this.prisma.$transaction(async (tx) => {
      const clonedTrip = await tx.trip.create({
        data: {
          owner_id: userId,
          title: `${sourceTrip.title} (Bản sao)`,
          description: sourceTrip.description,
          destination: sourceTrip.destination,
          start_date: sourceTrip.start_date,
          end_date: sourceTrip.end_date,
          cover_image_url: sourceTrip.cover_image_url,
          visibility: TripVisibility.PRIVATE,
          source_trip_id: sourceTrip.id,
        },
      });

      const dayIdMap = new Map<string, string>();
      for (const day of sourceTrip.days) {
        const createdDay = await tx.tripDay.create({
          data: {
            trip_id: clonedTrip.id,
            day_number: day.day_number,
            date: day.date,
          },
        });
        dayIdMap.set(day.id, createdDay.id);
      }

      const isOwner = sourceTrip.owner_id === userId;
      const places = isOwner
        ? sourceTrip.place_items
        : sourceTrip.place_items.filter(place => place.trip_day_id !== null);
      if (places.length > 0) {
        await tx.placeItem.createMany({
          data: places.map((place) => ({
            trip_id: clonedTrip.id,
            trip_day_id: place.trip_day_id ? (dayIdMap.get(place.trip_day_id) ?? null) : null,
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
          })),
        });
      }

      await tx.trip.update({
        where: { id: sourceTrip.id },
        data: { clone_count: { increment: 1 } },
      });

      return clonedTrip;
    });

    await this.notificationsService?.createNotification({
      userId: sourceTrip.owner_id,
      actorId: userId,
      type: NotificationType.CLONE,
      title: 'Lịch trình được sao chép',
      message: `Ai đó vừa dùng mẫu lịch trình "${sourceTrip.title}" của bạn.`,
      link: `/share/${sourceTrip.id}`,
    });

    return cloned;
  }
}
