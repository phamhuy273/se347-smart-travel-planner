import { RealtimeService } from '../realtime/realtime.service';
import {
  BadRequestException,
  ConflictException,
  ForbiddenException,
  Inject,
  Injectable,
  NotFoundException,
  Optional,
} from '@nestjs/common';
import { Prisma, TripVisibility, UserRole } from '@prisma/client';
import { PrismaService } from '../../prisma/prisma.service';
import { resolveTripRole } from '../places/guards/trip-role.guard';
import { CreateTripDto } from './dto/create-trip.dto';
import { UpdateTripDto } from './dto/update-trip.dto';
import { GetTripsQueryDto, TripTab } from './dto/get-trips-query.dto';
import { UnsplashService } from './unsplash.service';

const MS_PER_DAY = 24 * 60 * 60 * 1000;
const MAX_TRIP_DAYS = 365;
const MAX_ADD_DAY_ATTEMPTS = 5;

const tripOwnerSelect = {
  id: true,
  full_name: true,
  avatar_url: true,
} satisfies Prisma.UserSelect;

const tripListInclude = {
  owner: { select: tripOwnerSelect },
  _count: { select: { days: true, place_items: true, likes: true, bookmarks: true } },
} satisfies Prisma.TripInclude;

@Injectable()
export class TripsService {
  constructor(
    @Inject(PrismaService) private readonly prisma: PrismaService,
    @Optional() @Inject(UnsplashService) private readonly unsplashService?: UnsplashService,
    @Optional() @Inject(RealtimeService) private readonly realtime?: RealtimeService,
  ) {}

  async create(userId: string, dto: CreateTripDto) {
    const startDate = this.parseDate(dto.start_date, 'Ngày bắt đầu');
    const endDate = this.parseDate(dto.end_date, 'Ngày kết thúc');

    const totalDays = this.countTripDays(startDate, endDate);

    const trimmedCover = dto.cover_image_url?.trim();
    let coverImageUrl: string | null = trimmedCover ? trimmedCover : null;
    if (!coverImageUrl && this.unsplashService) {
      coverImageUrl = await this.unsplashService.findCover(dto.destination);
    }

    const tripDays = Array.from({ length: totalDays }, (_, index) => ({
      day_number: index + 1,
      date: new Date(startDate.getTime() + index * MS_PER_DAY),
    }));

    return this.prisma.$transaction(async (tx) => {
      const trip = await tx.trip.create({
        data: {
          owner_id: userId,
          title: dto.title.trim(),
          destination: dto.destination.trim(),
          description: dto.description?.trim(),
          cover_image_url: coverImageUrl,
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

    const membership = {
      some: { user_id: userId, role: { in: [UserRole.EDITOR, UserRole.VIEWER] } },
    } satisfies Prisma.TripMemberListRelationFilter;
    let where: Prisma.TripWhereInput;

    switch (tab) {
      case TripTab.MINE:
        where = { ...conditions, owner_id: userId };
        break;
      case TripTab.SAVED:
        where = {
          ...conditions,
          bookmarks: { some: { user_id: userId } },
          OR: [
            { visibility: { not: TripVisibility.PRIVATE } },
            { owner_id: userId },
            { members: membership },
          ],
        };
        break;
      case TripTab.SHARED:
        where = { ...conditions, owner_id: { not: userId }, members: membership };
        break;
      default:
        where = {
          ...conditions,
          OR: [
            { visibility: TripVisibility.PUBLIC },
            { owner_id: userId },
            { members: membership },
          ],
        };
    }

    const trips = await this.prisma.trip.findMany({
      where,
      include: {
        ...tripListInclude,
        members: { where: { user_id: userId }, select: { role: true } },
        bookmarks: { where: { user_id: userId }, select: { user_id: true } },
        _count: { select: { ...tripListInclude._count.select, members: { where: { role: { not: UserRole.OWNER } } } } },
      },
      orderBy: { created_at: 'desc' },
    });
    return trips.map(({ members, bookmarks, ...trip }) => ({
      ...trip,
      my_role: resolveTripRole(trip.owner_id, userId, members[0]?.role),
      is_bookmarked: bookmarks.length > 0,
      members_count: 1 + trip._count.members,
    }));
  }

  async findOne(userId: string, tripId: string) {
    const trip = await this.prisma.trip.findFirst({
      where: { id: tripId, is_deleted: false },
      include: {
        owner: { select: tripOwnerSelect },
        days: { orderBy: { day_number: 'asc' } },
        members: {
          where: { user_id: userId },
          select: { role: true },
        },
      },
    });

    if (!trip) {
      throw new NotFoundException('Không tìm thấy chuyến đi');
    }

    const role = resolveTripRole(trip.owner_id, userId, trip.members[0]?.role);

    if (trip.visibility === TripVisibility.PRIVATE && !role) {
      throw new ForbiddenException('Bạn không có quyền xem chuyến đi này');
    }

    const { members: _members, ...result } = trip;

    return {
      ...result,
      my_role: role,
      currentUserRole: role,
    };
  }

  async addDay(userId: string, tripId: string) {
    for (let attempt = 0; attempt < MAX_ADD_DAY_ATTEMPTS; attempt++) {
      try {
        const day = await this.prisma.$transaction(
          (tx) => this.appendDay(tx, userId, tripId),
          { isolationLevel: Prisma.TransactionIsolationLevel.Serializable },
        );
        this.realtime?.emitTripUpdate(tripId, { action: 'day_added', actorId: userId });
        return day;
      } catch (error) {
        if (
          !(error instanceof Prisma.PrismaClientKnownRequestError) ||
          (error.code !== 'P2034' && error.code !== 'P2002')
        ) {
          throw error;
        }
      }
    }
    throw new ConflictException('Lịch trình vừa thay đổi. Vui lòng thử lại');
  }

  private async appendDay(
    tx: Prisma.TransactionClient,
    userId: string,
    tripId: string,
  ) {
    const trip = await tx.trip.findFirst({
      where: { id: tripId, is_deleted: false },
      select: {
        owner_id: true,
        start_date: true,
        end_date: true,
        members: { where: { user_id: userId }, select: { role: true } },
      },
    });
    if (!trip) {
      throw new NotFoundException('Không tìm thấy chuyến đi');
    }

    const role = resolveTripRole(trip.owner_id, userId, trip.members[0]?.role);
    if (role !== UserRole.OWNER && role !== UserRole.EDITOR) {
      throw new ForbiddenException('Bạn không có quyền thêm ngày vào chuyến đi');
    }

    const { _max } = await tx.tripDay.aggregate({
      where: { trip_id: tripId },
      _max: { date: true, day_number: true },
    });
    const dayNumber = (_max.day_number ?? 0) + 1;
    const start = trip.start_date.getTime();
    const tail = Math.max(trip.end_date.getTime(), _max.date?.getTime() ?? start, start);
    const date = new Date(tail + MS_PER_DAY);

    if (dayNumber > MAX_TRIP_DAYS || date.getTime() - start >= MAX_TRIP_DAYS * MS_PER_DAY) {
      throw new BadRequestException(`Chuyến đi không được dài quá ${MAX_TRIP_DAYS} ngày`);
    }

    const day = await tx.tripDay.create({
      data: { trip_id: tripId, day_number: dayNumber, date },
    });
    await tx.trip.update({
      where: { id: tripId },
      data: { end_date: date },
    });
    return { ...day, place_items: [] };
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
    const newStart = dto.start_date !== undefined ? this.parseDate(dto.start_date, 'Ngày bắt đầu') : undefined;
    const newEnd = dto.end_date !== undefined ? this.parseDate(dto.end_date, 'Ngày kết thúc') : undefined;

    const updated = newStart || newEnd
      ? await this.updateDates(tripId, data, newStart, newEnd)
      : await this.prisma.trip.update({ where: { id: tripId }, data, include: tripListInclude });
    this.realtime?.emitTripUpdate(tripId, { action: 'trip_updated' });
    return updated;
  }

  private updateDates(tripId: string, data: Prisma.TripUpdateInput, newStart?: Date, newEnd?: Date) {
    return this.prisma.$transaction(async (tx) => {
      // Khóa chuyến đi để không chạy chen với addDay
      await tx.$queryRaw`SELECT id FROM trips WHERE id = ${tripId}::uuid FOR UPDATE`;
      const current = await tx.trip.findUniqueOrThrow({
        where: { id: tripId },
        select: { start_date: true, end_date: true },
      });
      const startDate = newStart ?? current.start_date;
      const endDate = newEnd ?? current.end_date;
      const totalDays = this.countTripDays(startDate, endDate);

      if (
        startDate.getTime() !== current.start_date.getTime() ||
        endDate.getTime() !== current.end_date.getTime()
      ) {
        await this.syncTripDays(tx, tripId, startDate, totalDays);
      }

      return tx.trip.update({
        where: { id: tripId },
        data: { ...data, start_date: startDate, end_date: endDate },
        include: tripListInclude,
      });
    });
  }

  /** Giữ nguyên số thứ tự ngày, dời date theo ngày đi mới; địa điểm của ngày bị cắt về kho lưu tạm. */
  private async syncTripDays(
    tx: Prisma.TransactionClient,
    tripId: string,
    startDate: Date,
    totalDays: number,
  ) {
    const orphaned = await tx.placeItem.findMany({
      where: { trip_id: tripId, trip_day: { day_number: { gt: totalDays } } },
      orderBy: [{ trip_day: { day_number: 'asc' } }, { order_index: 'asc' }],
      select: { id: true },
    });
    if (orphaned.length) {
      const { _max } = await tx.placeItem.aggregate({
        where: { trip_id: tripId, trip_day_id: null },
        _max: { order_index: true },
      });
      const lastIndex = _max.order_index ?? 0;
      for (const [index, { id }] of orphaned.entries()) {
        await tx.placeItem.update({
          where: { id },
          data: { trip_day_id: null, order_index: lastIndex + (index + 1) * 1000 },
        });
      }
    }

    await tx.tripDay.deleteMany({ where: { trip_id: tripId, day_number: { gt: totalDays } } });
    await tx.$executeRaw`
      UPDATE trip_days SET date = CAST(${startDate.toISOString().slice(0, 10)}::text AS date) + (day_number - 1)
      WHERE trip_id = ${tripId}::uuid`;
    await tx.tripDay.createMany({
      data: Array.from({ length: totalDays }, (_, index) => ({
        trip_id: tripId,
        day_number: index + 1,
        date: new Date(startDate.getTime() + index * MS_PER_DAY),
      })),
      skipDuplicates: true,
    });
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

  private countTripDays(startDate: Date, endDate: Date): number {
    if (endDate < startDate) {
      throw new BadRequestException('Ngày kết thúc phải bằng hoặc sau ngày bắt đầu');
    }
    const totalDays = Math.floor((endDate.getTime() - startDate.getTime()) / MS_PER_DAY) + 1;
    if (totalDays > MAX_TRIP_DAYS) {
      throw new BadRequestException(`Chuyến đi không được dài quá ${MAX_TRIP_DAYS} ngày`);
    }
    return totalDays;
  }

  private parseDate(value: string, label: string): Date {
    const rawDate = value && value.includes('T') ? value.split('T')[0] : value;
    const date = new Date(`${rawDate}T00:00:00.000Z`);

    if (Number.isNaN(date.getTime())) {
      throw new BadRequestException(`${label} không hợp lệ`);
    }

    return date;
  }
}
