import {
  BadRequestException,
  ConflictException,
  ForbiddenException,
  Injectable,
  NotFoundException,
  Optional,
} from '@nestjs/common';
import { Prisma, TripVisibility, UserRole } from '@prisma/client';
import { PrismaService } from '../../prisma/prisma.service';
import { RealtimeService } from '../realtime/realtime.service';
import { CreateTripDto } from './dto/create-trip.dto';
import { UpdateTripDto } from './dto/update-trip.dto';
import { GetTripsQueryDto, TripTab } from './dto/get-trips-query.dto';

const MS_PER_DAY = 24 * 60 * 60 * 1000;
const MAX_TRIP_DAYS = 365;

const tripOwnerSelect = {
  id: true,
  full_name: true,
  avatar_url: true,
} satisfies Prisma.UserSelect;

const tripListInclude = {
  owner: { select: tripOwnerSelect },
  members: { select: { user_id: true, role: true } },
  bookmarks: { select: { user_id: true } },
  _count: { select: { days: true, place_items: true, likes: true, bookmarks: true } },
} satisfies Prisma.TripInclude;

@Injectable()
export class TripsService {
  constructor(
    private readonly prisma: PrismaService,
    @Optional() private readonly realtimeService?: RealtimeService,
  ) {}

  async create(userId: string, dto: CreateTripDto) {
    const startDate = this.parseDate(dto.start_date, 'Ngày bắt đầu');
    const endDate = this.parseDate(dto.end_date, 'Ngày kết thúc');

    const tripDays = this.buildTripDays(startDate, endDate);

    return this.prisma.$transaction(async (tx) => {
      const trip = await tx.trip.create({
        data: {
          owner_id: userId,
          title: dto.title.trim(),
          destination: dto.destination.trim(),
          description: dto.description?.trim(),
          cover_image_url: dto.cover_image_url,
          visibility: dto.visibility,
          start_date: startDate,
          end_date: endDate,
        },
      });

      await tx.tripDay.createMany({
        data: tripDays.map((day) => ({
          trip_id: trip.id,
          day_number: day.day_number,
          date: day.date,
        })),
      });

      return tx.trip.findUnique({
        where: { id: trip.id },
        include: {
          days: { orderBy: { day_number: 'asc' } },
        },
      });
    });
  }

  async findAll(userId: string, query: GetTripsQueryDto) {
    const tab = query.tab ?? TripTab.ALL;
    const search = query.search?.trim();

    const conditions: Prisma.TripWhereInput = { is_deleted: false };

    if (search) {
      conditions.title = { contains: search, mode: 'insensitive' };
    }

    let where: Prisma.TripWhereInput;

    switch (tab) {
      case TripTab.MINE:
        where = { ...conditions, owner_id: userId };
        break;
      case TripTab.SHARED:
        where = {
          ...conditions,
          owner_id: { not: userId },
          members: { some: { user_id: userId } },
        };
        break;
      case TripTab.SAVED:
        where = {
          ...conditions,
          bookmarks: { some: { user_id: userId } },
          OR: [
            { visibility: { not: TripVisibility.PRIVATE } },
            { owner_id: userId },
            { members: { some: { user_id: userId } } },
          ],
        };
        break;
      default:
        where = {
          ...conditions,
          OR: [
            { visibility: TripVisibility.PUBLIC },
            { owner_id: userId },
            { members: { some: { user_id: userId } } },
          ],
        };
    }

    const trips = await this.prisma.trip.findMany({
      where,
      include: tripListInclude,
      orderBy: { created_at: 'desc' },
    });

    return trips.map((t) => {
      const { members = [], bookmarks = [], ...rest } = t;
      const isOwner = t.owner_id === userId;
      const memberRecord = members.find((m) => m.user_id === userId);
      const nonOwnerMembers = members.filter((m) => m.user_id !== t.owner_id).length;

      return {
        ...rest,
        members_count: 1 + nonOwnerMembers,
        is_bookmarked: bookmarks.some((b) => b.user_id === userId),
        my_role: isOwner ? UserRole.OWNER : memberRecord ? memberRecord.role : null,
      };
    });
  }

  async findOne(userId: string, tripId: string) {
    const trip = await this.prisma.trip.findFirst({
      where: { id: tripId, is_deleted: false },
      include: {
        owner: { select: tripOwnerSelect },
        days: {
          orderBy: { day_number: 'asc' },
          include: {
            place_items: { orderBy: { order_index: 'asc' } },
          },
        },
        members: {
          where: { user_id: userId },
          select: { role: true },
        },
      },
    });

    if (!trip) {
      throw new NotFoundException('Không tìm thấy chuyến đi');
    }

    const isOwner = trip.owner_id === userId;
    const isMember = trip.members.length > 0;

    if (trip.visibility === TripVisibility.PRIVATE && !isOwner && !isMember) {
      throw new ForbiddenException('Bạn không có quyền xem chuyến đi này');
    }

    const { members, ...result } = trip;

    return {
      ...result,
      my_role: isOwner ? 'OWNER' : isMember ? members[0].role : null,
    };
  }

  async findUpcoming(userId: string) {
    const today = new Date();
    today.setUTCHours(0, 0, 0, 0);

    // Ưu tiên chuyến đi sắp tới (start_date >= hôm nay)
    let trip = await this.prisma.trip.findFirst({
      where: {
        owner_id: userId,
        is_deleted: false,
        start_date: { gte: today },
      },
      include: {
        owner: { select: tripOwnerSelect },
        days: { orderBy: { day_number: 'asc' } },
      },
      orderBy: [{ start_date: 'asc' }, { created_at: 'asc' }],
    });

    // Nếu không có chuyến tương lai, lấy chuyến đi gần nhất của user
    if (!trip) {
      trip = await this.prisma.trip.findFirst({
        where: {
          owner_id: userId,
          is_deleted: false,
        },
        include: {
          owner: { select: tripOwnerSelect },
          days: { orderBy: { day_number: 'asc' } },
        },
        orderBy: { created_at: 'desc' },
      });
    }

    return trip;
  }

  async getStatistics(userId: string) {
    const today = new Date();
    today.setUTCHours(0, 0, 0, 0);

    const [upcomingCount, totalTrips, totalPlaces] = await Promise.all([
      this.prisma.trip.count({
        where: {
          owner_id: userId,
          is_deleted: false,
          start_date: { gte: today },
        },
      }),
      this.prisma.trip.count({
        where: {
          owner_id: userId,
          is_deleted: false,
        },
      }),
      this.prisma.placeItem.count({
        where: {
          trip: {
            owner_id: userId,
            is_deleted: false,
          },
        },
      }),
    ]);

    return {
      upcoming_count: upcomingCount,
      saved_places_count: totalPlaces,
      total_trips_count: totalTrips,
    };
  }

  async update(userId: string, tripId: string, dto: UpdateTripDto) {
    const trip = await this.prisma.trip.findFirst({
      where: { id: tripId, is_deleted: false },
    });

    if (!trip) {
      throw new NotFoundException('Không tìm thấy chuyến đi');
    }

    if (trip.owner_id !== userId) {
      throw new ForbiddenException('Chỉ chủ sở hữu mới có quyền chỉnh sửa chuyến đi này');
    }

    const data: Prisma.TripUpdateInput = {};

    if (dto.title !== undefined) data.title = dto.title;
    if (dto.destination !== undefined) data.destination = dto.destination;
    if (dto.description !== undefined) data.description = dto.description;
    if (dto.cover_image_url !== undefined) data.cover_image_url = dto.cover_image_url;
    if (dto.visibility !== undefined) data.visibility = dto.visibility;
    const changesDates = dto.start_date !== undefined || dto.end_date !== undefined;
    if (!changesDates) {
      const updated = await this.prisma.trip.update({ where: { id: tripId }, data });
      this.realtimeService?.emitTripUpdate(tripId, { action: 'trip_updated' });
      return updated;
    }

    const startDate = dto.start_date === undefined ? trip.start_date : this.parseDate(dto.start_date, 'Ngày bắt đầu');
    const endDate = dto.end_date === undefined ? trip.end_date : this.parseDate(dto.end_date, 'Ngày kết thúc');
    const tripDays = this.buildTripDays(startDate, endDate);

    try {
      const updated = await this.prisma.trip.update({
        where: {
          id: tripId,
          is_deleted: false,
          start_date: trip.start_date,
          end_date: trip.end_date,
        },
        data: {
          ...data,
          start_date: startDate,
          end_date: endDate,
          days: {
            upsert: tripDays.map((day) => ({
              where: { trip_id_day_number: { trip_id: tripId, day_number: day.day_number } },
              create: day,
              update: { date: day.date },
            })),
            deleteMany: { day_number: { gt: tripDays.length } },
          },
        },
      });
      this.realtimeService?.emitTripUpdate(tripId, { action: 'trip_updated' });
      return updated;
    } catch (error) {
      if (error instanceof Prisma.PrismaClientKnownRequestError && error.code === 'P2025') {
        throw new ConflictException('Chuyến đi vừa thay đổi. Vui lòng tải lại và thử lại');
      }
      throw error;
    }
  }

  async remove(userId: string, tripId: string) {
    const trip = await this.prisma.trip.findFirst({
      where: { id: tripId, is_deleted: false },
    });

    if (!trip) {
      throw new NotFoundException('Không tìm thấy chuyến đi');
    }

    if (trip.owner_id !== userId) {
      throw new ForbiddenException('Chỉ chủ sở hữu mới có quyền xóa chuyến đi này');
    }

    await this.prisma.trip.update({
      where: { id: tripId },
      data: { is_deleted: true },
    });

    return {
      id: tripId,
      deleted: true,
      message: 'Xóa chuyến đi thành công',
    };
  }

  async addDay(userId: string, tripId: string) {
    const trip = await this.prisma.trip.findFirst({
      where: { id: tripId, is_deleted: false },
      include: {
        members: {
          where: { user_id: userId },
          select: { role: true },
        },
      },
    });

    if (!trip) {
      throw new NotFoundException('Không tìm thấy chuyến đi');
    }

    const isOwner = trip.owner_id === userId;
    const isEditor = trip.members.some((m) => m.role === UserRole.OWNER || m.role === UserRole.EDITOR);

    if (!isOwner && !isEditor) {
      throw new ForbiddenException('Bạn không có quyền thêm ngày cho chuyến đi này');
    }

    const createdDay = await this.prisma.$transaction(async (tx) => {
      const lastDay = await tx.tripDay.findFirst({
        where: { trip_id: tripId },
        orderBy: { day_number: 'desc' },
        select: { day_number: true },
      });

      const nextDayNumber = (lastDay?.day_number ?? 0) + 1;
      if (nextDayNumber > MAX_TRIP_DAYS) {
        throw new BadRequestException(`Chuyến đi không được dài quá ${MAX_TRIP_DAYS} ngày`);
      }

      const nextDate = new Date(trip.start_date.getTime() + (nextDayNumber - 1) * MS_PER_DAY);

      const newDay = await tx.tripDay.create({
        data: {
          trip_id: tripId,
          day_number: nextDayNumber,
          date: nextDate,
        },
      });

      if (nextDate > trip.end_date) {
        await tx.trip.update({
          where: { id: tripId },
          data: { end_date: nextDate },
        });
      }

      return newDay;
    });

    this.realtimeService?.emitTripUpdate(tripId, { action: 'day_added', actorId: userId });
    return createdDay;
  }

  private parseDate(value: string, label: string): Date {
    const rawDate = value?.split('T')[0];
    const date = new Date(`${rawDate}T00:00:00.000Z`);

    if (Number.isNaN(date.getTime()) || date.toISOString().slice(0, 10) !== rawDate) {
      throw new BadRequestException(`${label} không hợp lệ`);
    }

    return date;
  }

  private buildTripDays(startDate: Date, endDate: Date) {
    if (endDate < startDate) {
      throw new BadRequestException('Ngày kết thúc phải bằng hoặc sau ngày bắt đầu');
    }

    const totalDays = Math.floor((endDate.getTime() - startDate.getTime()) / MS_PER_DAY) + 1;

    if (totalDays > MAX_TRIP_DAYS) {
      throw new BadRequestException(`Chuyến đi không được dài quá ${MAX_TRIP_DAYS} ngày`);
    }

    return Array.from({ length: totalDays }, (_, index) => ({
      day_number: index + 1,
      date: new Date(startDate.getTime() + index * MS_PER_DAY),
    }));
  }
}
