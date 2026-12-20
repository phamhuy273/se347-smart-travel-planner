import {
  Injectable,
  Logger,
  NotFoundException,
  BadRequestException,
  Optional, ForbiddenException,
} from '@nestjs/common';
import { PlaceCategory, Prisma, TripVisibility } from '@prisma/client';
import { PrismaService } from '../../prisma/prisma.service';
import { RealtimeService } from '../realtime/realtime.service';
import { CreatePlaceDto, UpdatePlaceDto, ReorderPlaceDto } from './dto';

import { resolveTripRole } from './guards/trip-role.guard';

const sharedStopSelect = {
  id: true,
  trip_id: true,
  trip_day_id: true,
  place_name: true,
  formatted_address: true,
  latitude: true,
  longitude: true,
  thumbnail_url: true,
  category: true,
  order_index: true,
  created_at: true,
  updated_at: true,
} satisfies Prisma.PlaceItemSelect;

@Injectable()
export class PlacesService {
  private readonly logger = new Logger(PlacesService.name);

  constructor(
    private readonly prisma: PrismaService,
    @Optional() private readonly realtimeService?: RealtimeService,
  ) {}

  /**
   * Thêm một địa điểm mới vào chuyến đi (vào ngày cụ thể hoặc kho lưu tạm).
   * Tự động tính toán order_index nằm ở cuối danh sách.
   */
  async createPlace(tripId: string, dto: CreatePlaceDto) {
    // 1. Kiểm tra sự tồn tại của chuyến đi
    const trip = await this.prisma.trip.findUnique({
      where: { id: tripId, is_deleted: false },
      select: { id: true },
    });

    if (!trip) {
      throw new NotFoundException(`Chuyến đi với id: ${tripId} không tồn tại`);
    }

    // 2. Nếu có chọn ngày (trip_day_id), kiểm tra ngày đó có thuộc chuyến đi này không
    if (dto.trip_day_id) {
      const tripDay = await this.prisma.tripDay.findFirst({
        where: { id: dto.trip_day_id, trip_id: tripId },
        select: { id: true },
      });

      if (!tripDay) {
        throw new NotFoundException(
          `Ngày lịch trình (trip_day_id: ${dto.trip_day_id}) không thuộc về chuyến đi này`,
        );
      }
    }

    // 3. Tìm order_index lớn nhất hiện tại của ngày đó (hoặc của kho lưu tạm)
    const lastItem = await this.prisma.placeItem.findFirst({
      where: {
        trip_id: tripId,
        trip_day_id: dto.trip_day_id ?? null,
      },
      orderBy: { order_index: 'desc' },
      select: { order_index: true },
    });

    const newOrderIndex = lastItem ? lastItem.order_index + 1000.0 : 1000.0;

    // 4. Lưu bản ghi mới vào CSDL
    const createdPlace = await this.prisma.placeItem.create({
      data: {
        trip_id: tripId,
        trip_day_id: dto.trip_day_id ?? null,
        place_name: dto.place_name,
        formatted_address: dto.formatted_address,
        latitude: dto.latitude,
        longitude: dto.longitude,
        thumbnail_url: dto.thumbnail_url,
        category: dto.category ?? PlaceCategory.ATTRACTION,
        start_time: dto.start_time,
        duration_minutes: dto.duration_minutes,
        notes: dto.notes,
        order_index: newOrderIndex,
      },
    });

    this.logger.log(
      `Đã thêm địa điểm "${createdPlace.place_name}" vào CSDL (order_index: ${newOrderIndex})`,
    );

    this.realtimeService?.emitTripUpdate(tripId, { action: 'place_created' });
    return createdPlace;
  }

  /**
   * Lấy chi tiết thông tin một điểm dừng theo ID.
   */
  async getPlaceById(id: string) {
    const place = await this.prisma.placeItem.findUnique({
      where: { id },
      include: {
        trip_day: {
          select: {
            id: true,
            day_number: true,
            date: true,
          },
        },
      },
    });

    if (!place) {
      throw new NotFoundException(`Địa điểm với id: ${id} không tồn tại`);
    }

    return place;
  }

  /**
   * Cập nhật thông tin chi tiết của một điểm dừng (giờ, thời lượng, ghi chú, danh mục...).
   */
  async updatePlace(id: string, dto: UpdatePlaceDto) {
    const existingPlace = await this.prisma.placeItem.findUnique({
      where: { id },
      select: { id: true, trip_id: true },
    });

    if (!existingPlace) {
      throw new NotFoundException(`Địa điểm với id: ${id} không tồn tại`);
    }

    const updatedPlace = await this.prisma.placeItem.update({
      where: { id },
      data: dto,
    });

    this.logger.log(`Đã cập nhật thông tin địa điểm: ${id}`);
    this.realtimeService?.emitTripUpdate(updatedPlace.trip_id, { action: 'place_updated' });
    return updatedPlace;
  }

  /**
   * Xóa vĩnh viễn một địa điểm khỏi chuyến đi.
   */
  async deletePlace(id: string) {
    const existingPlace = await this.prisma.placeItem.findUnique({
      where: { id },
      select: { id: true, place_name: true, trip_id: true },
    });

    if (!existingPlace) {
      throw new NotFoundException(`Địa điểm với id: ${id} không tồn tại`);
    }

    await this.prisma.placeItem.delete({
      where: { id },
    });

    this.realtimeService?.emitTripUpdate(existingPlace.trip_id, { action: 'place_deleted' });
    return {
      id,
      deleted: true,
      message: `Đã xóa địa điểm "${existingPlace.place_name}" thành công`,
    };
  }

  /**
   * Lấy cấu trúc cây toàn bộ lịch trình chuyến đi (các ngày, địa điểm đã sắp xếp, kho lưu tạm).
   * Phục vụ cho giao diện Canvas đa cột và bản đồ Mapbox GL JS của Frontend.
   */
  async getTripItinerary(tripId: string, userId: string) {
    return this.prisma.$transaction(
      async (tx) => {
        const result = await tx.trip.findUnique({
          where: { id: tripId, is_deleted: false },
          select: {
            id: true,
            title: true,
            description: true,
            destination: true,
            start_date: true,
            end_date: true,
            cover_image_url: true,
            visibility: true,
            owner_id: true,
            members: { where: { user_id: userId }, select: { role: true } },
          },
        });
        if (!result) {
          throw new NotFoundException('Không tìm thấy chuyến đi');
        }
        const { members, ...trip } = result;
        const role = resolveTripRole(trip.owner_id, userId, members[0]?.role);
        if (
          !role &&
          trip.visibility !== TripVisibility.UNLISTED &&
          trip.visibility !== TripVisibility.PUBLIC
        ) {
          throw new ForbiddenException('Bạn không có quyền xem chuyến đi này');
        }

        const dayQuery = {
          where: { trip_id: tripId },
          orderBy: { day_number: 'asc' },
        } satisfies Prisma.TripDayFindManyArgs;
        const stopsQuery = {
          where: { trip_id: tripId },
          orderBy: { order_index: 'asc' },
        } satisfies Prisma.PlaceItemFindManyArgs;

        const days = role
          ? await tx.tripDay.findMany({
              ...dayQuery,
              include: { place_items: stopsQuery },
            })
          : (
              await tx.tripDay.findMany({
                ...dayQuery,
                include: {
                  place_items: { ...stopsQuery, select: sharedStopSelect },
                },
              })
            ).map((day) => ({
              ...day,
              place_items: day.place_items.map((stop) => ({
                ...stop,
                notes: null,
                start_time: null,
                duration_minutes: null,
              })),
            }));

        const unassignedPlaces = role
          ? await tx.placeItem.findMany({
              where: { trip_id: tripId, trip_day_id: null },
              orderBy: { order_index: 'asc' },
            })
          : [];

        const totalPlacesInDays = days.reduce(
          (sum, day) => sum + day.place_items.length,
          0,
        );
        return {
          trip,
          days,
          unassigned_places: unassignedPlaces,
          total_places: totalPlacesInDays + unassignedPlaces.length,
        };
      },
      { isolationLevel: Prisma.TransactionIsolationLevel.RepeatableRead },
    );
  }

  /**
   * Thuật toán Fractional Indexing: Tính toán order_index mới khi kéo thả chèn vị trí.
   */
  calculateFractionalIndex(
    prevOrderIndex?: number | null,
    nextOrderIndex?: number | null,
  ): { index: number; needsRebalance: boolean } {
    const REBALANCE_THRESHOLD = 1e-5;

    // Trường hợp 1: Chèn vào giữa 2 phần tử A và B
    if (
      prevOrderIndex !== null &&
      prevOrderIndex !== undefined &&
      nextOrderIndex !== null &&
      nextOrderIndex !== undefined
    ) {
      if (prevOrderIndex >= nextOrderIndex) {
        throw new BadRequestException(
          `Vị trí không hợp lệ: prev_order_index (${prevOrderIndex}) phải nhỏ hơn next_order_index (${nextOrderIndex})`,
        );
      }

      const index = (prevOrderIndex + nextOrderIndex) / 2;
      const diff = nextOrderIndex - prevOrderIndex;
      const needsRebalance = diff < REBALANCE_THRESHOLD;

      return { index, needsRebalance };
    }

    // Trường hợp 2: Chèn lên đầu danh sách (chỉ có nextOrderIndex)
    if (nextOrderIndex !== null && nextOrderIndex !== undefined) {
      const index = nextOrderIndex > 1000 ? nextOrderIndex - 1000 : nextOrderIndex / 2;
      const needsRebalance = index < REBALANCE_THRESHOLD;

      return { index, needsRebalance };
    }

    // Trường hợp 3: Chèn xuống cuối danh sách (chỉ có prevOrderIndex)
    if (prevOrderIndex !== null && prevOrderIndex !== undefined) {
      return {
        index: prevOrderIndex + 1000.0,
        needsRebalance: false,
      };
    }

    // Trường hợp 4: Danh sách đang rỗng
    return {
      index: 1000.0,
      needsRebalance: false,
    };
  }

  /**
   * Kéo thả địa điểm: đổi thứ tự trong cùng ngày, chuyển ngày hoặc đưa về kho lưu tạm.
   * Áp dụng thuật toán Fractional Indexing + Interactive Transaction + Auto Re-balancing.
   */
  async reorderPlace(id: string, dto: ReorderPlaceDto) {
    const { index: calculatedOrderIndex, needsRebalance } = this.calculateFractionalIndex(
      dto.prev_order_index,
      dto.next_order_index,
    );

    const place = await this.prisma.placeItem.findUnique({
      where: { id },
      select: {
        id: true,
        trip_id: true,
        trip_day_id: true,
        place_name: true,
      },
    });

    if (!place) {
      throw new NotFoundException(`Địa điểm với id: ${id} không tồn tại`);
    }

    let finalTargetDayId: string | null = place.trip_day_id;

    if (dto.target_day_id !== undefined) {
      if (dto.target_day_id === null) {
        finalTargetDayId = null;
      } else {
        const targetDay = await this.prisma.tripDay.findFirst({
          where: { id: dto.target_day_id, trip_id: place.trip_id },
          select: { id: true },
        });

        if (!targetDay) {
          throw new NotFoundException(
            `Ngày đích (id: ${dto.target_day_id}) không thuộc về chuyến đi này`,
          );
        }

        finalTargetDayId = dto.target_day_id;
      }
    }

    const updatedPlace = await this.prisma.$transaction(async (tx) => {
      const result = await tx.placeItem.update({
        where: { id },
        data: {
          trip_day_id: finalTargetDayId,
          order_index: calculatedOrderIndex,
        },
      });

      if (needsRebalance) {
        this.logger.warn(`Tự động tái cân bằng (re-balance) cho ngày: ${finalTargetDayId ?? 'Kho lưu tạm'}...`);
        const allItemsInDay = await tx.placeItem.findMany({
          where: {
            trip_id: place.trip_id,
            trip_day_id: finalTargetDayId,
          },
          orderBy: { order_index: 'asc' },
          select: { id: true },
        });

        for (let i = 0; i < allItemsInDay.length; i++) {
          await tx.placeItem.update({
            where: { id: allItemsInDay[i].id },
            data: { order_index: (i + 1) * 1000.0 },
          });
        }
        return tx.placeItem.findUniqueOrThrow({ where: { id } });
      }

      return result;
    });

    this.realtimeService?.emitTripUpdate(place.trip_id, { action: 'place_reordered' });
    return updatedPlace;
  }

  /**
   * Cập nhật lại toàn bộ thứ tự địa điểm trong một ngày (ví dụ sau khi tối ưu lộ trình).
   */
  async batchReorderDayPlaces(tripId: string, dayId: string, placeIds: string[]) {
    const tripDay = await this.prisma.tripDay.findFirst({
      where: { id: dayId, trip_id: tripId },
      select: { id: true },
    });

    if (!tripDay) {
      throw new NotFoundException(`Ngày lịch trình (id: ${dayId}) không thuộc về chuyến đi này`);
    }

    await this.prisma.$transaction(async (tx) => {
      for (let i = 0; i < placeIds.length; i++) {
        await tx.placeItem.updateMany({
          where: {
            id: placeIds[i],
            trip_id: tripId,
            trip_day_id: dayId,
          },
          data: {
            order_index: (i + 1) * 1000.0,
          },
        });
      }
    });

    this.realtimeService?.emitTripUpdate(tripId, { action: 'day_optimized' });
    return { day_id: dayId, updated_count: placeIds.length };
  }
}
