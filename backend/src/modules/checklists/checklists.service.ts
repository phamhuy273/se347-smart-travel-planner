import { BadRequestException, Injectable, NotFoundException, Optional } from '@nestjs/common';
import { PrismaService } from '../../prisma/prisma.service';
import { RealtimeService } from '../realtime/realtime.service';
import { CreateChecklistDto } from './dto/create-checklist.dto';
import { UpdateChecklistDto } from './dto/update-checklist.dto';

@Injectable()
export class ChecklistsService {
  constructor(
    private readonly prisma: PrismaService,
    @Optional() private readonly realtimeService?: RealtimeService,
  ) {}

  async getChecklists(tripId: string) {
    return this.prisma.tripChecklist.findMany({
      where: { trip_id: tripId },
      orderBy: [{ order_index: 'asc' }, { created_at: 'asc' }],
    });
  }

  async createChecklistItem(tripId: string, dto: CreateChecklistDto) {
    const itemName = dto.item_name.trim();
    if (!itemName) {
      throw new BadRequestException('Tên món đồ không được để trống');
    }

    const lastItem = await this.prisma.tripChecklist.findFirst({
      where: { trip_id: tripId },
      orderBy: { order_index: 'desc' },
      select: { order_index: true },
    });

    const nextOrderIndex = lastItem ? lastItem.order_index + 1 : 1;

    const created = await this.prisma.tripChecklist.create({
      data: {
        trip_id: tripId,
        item_name: itemName,
        category: dto.category?.trim() || 'Đồ dùng cá nhân',
        is_checked: false,
        order_index: nextOrderIndex,
      },
    });
    this.realtimeService?.emitTripUpdate(tripId, { action: 'checklist_updated' });
    return created;
  }

  async updateChecklistItem(tripId: string, itemId: string, dto: UpdateChecklistDto) {
    const existing = await this.prisma.tripChecklist.findFirst({
      where: { id: itemId, trip_id: tripId },
    });

    if (!existing) {
      throw new NotFoundException('Không tìm thấy mục hành lý trong chuyến đi');
    }

    const data: Record<string, any> = {};
    if (dto.item_name !== undefined) {
      const trimmed = dto.item_name.trim();
      if (!trimmed) throw new BadRequestException('Tên món đồ không được để trống');
      data.item_name = trimmed;
    }
    if (dto.category !== undefined) {
      data.category = dto.category.trim() || 'Đồ dùng cá nhân';
    }
    if (dto.is_checked !== undefined) {
      data.is_checked = dto.is_checked;
    }

    const updated = await this.prisma.tripChecklist.update({
      where: { id: itemId },
      data,
    });
    this.realtimeService?.emitTripUpdate(tripId, { action: 'checklist_updated' });
    return updated;
  }

  async deleteChecklistItem(tripId: string, itemId: string) {
    const existing = await this.prisma.tripChecklist.findFirst({
      where: { id: itemId, trip_id: tripId },
    });

    if (!existing) {
      throw new NotFoundException('Không tìm thấy mục hành lý trong chuyến đi');
    }

    await this.prisma.tripChecklist.delete({ where: { id: itemId } });
    this.realtimeService?.emitTripUpdate(tripId, { action: 'checklist_updated' });
    return { id: itemId, deleted: true };
  }
}
