import { beforeEach, describe, expect, it, vi } from 'vitest';
import { NotFoundException } from '@nestjs/common';
import { ChecklistsService } from './checklists.service';

describe('ChecklistsService', () => {
  let service: ChecklistsService;
  let prisma: any;

  beforeEach(() => {
    prisma = {
      tripChecklist: {
        findMany: vi.fn(),
        findFirst: vi.fn(),
        create: vi.fn(),
        update: vi.fn(),
        delete: vi.fn(),
      },
    };
    service = new ChecklistsService(prisma);
  });

  it('creates checklist item with auto-incremented order_index', async () => {
    prisma.tripChecklist.findFirst.mockResolvedValue({ order_index: 3 });
    prisma.tripChecklist.create.mockImplementation(({ data }: any) =>
      Promise.resolve({ id: 'chk-4', ...data }),
    );

    const created = await service.createChecklistItem('trip-1', {
      item_name: 'Áo khoác',
      category: 'Quần áo',
    });

    expect(created.order_index).toBe(4);
    expect(created.category).toBe('Quần áo');
  });

  it('throws NotFoundException when updating item not belonging to trip', async () => {
    prisma.tripChecklist.findFirst.mockResolvedValue(null);

    await expect(
      service.updateChecklistItem('trip-1', 'bad-id', { is_checked: true }),
    ).rejects.toThrow(NotFoundException);
  });

  it('deletes existing checklist item', async () => {
    prisma.tripChecklist.findFirst.mockResolvedValue({ id: 'chk-1', trip_id: 'trip-1' });
    prisma.tripChecklist.delete.mockResolvedValue({});

    const res = await service.deleteChecklistItem('trip-1', 'chk-1');
    expect(res.deleted).toBe(true);
  });
});
