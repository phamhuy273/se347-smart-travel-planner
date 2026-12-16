import { beforeEach, describe, expect, it, vi } from 'vitest';
import { NotificationType } from '@prisma/client';
import { NotificationsService } from './notifications.service';

describe('NotificationsService', () => {
  let service: NotificationsService;
  let prisma: any;
  let realtimeService: any;

  beforeEach(() => {
    prisma = {
      notification: {
        findMany: vi.fn(),
        count: vi.fn(),
        updateMany: vi.fn(),
        create: vi.fn(),
      },
    };
    realtimeService = {
      emitUserNotification: vi.fn(),
    };
    service = new NotificationsService(prisma, realtimeService);
  });

  it('returns notifications and unread count for user', async () => {
    prisma.notification.findMany.mockResolvedValue([{ id: 'n1', title: 'Test' }]);
    prisma.notification.count.mockResolvedValue(2);

    const res = await service.findForUser('u1', 10);

    expect(res).toEqual({
      items: [{ id: 'n1', title: 'Test' }],
      unread_count: 2,
    });
  });

  it('skips creating self-notifications', async () => {
    const res = await service.createNotification({
      userId: 'u1',
      actorId: 'u1',
      type: NotificationType.LIKE,
      title: 'Self like',
      message: 'Should skip',
    });

    expect(res).toBeNull();
    expect(prisma.notification.create).not.toHaveBeenCalled();
  });

  it('persists notification and emits realtime event', async () => {
    const created = { id: 'n-new', user_id: 'owner-1', title: 'Có lượt thích mới' };
    prisma.notification.create.mockResolvedValue(created);

    const res = await service.createNotification({
      userId: 'owner-1',
      actorId: 'actor-2',
      type: NotificationType.LIKE,
      title: 'Có lượt thích mới',
      message: 'Ai đó đã thích chuyến đi của bạn',
      link: '/share/t1',
    });

    expect(res).toEqual(created);
    expect(realtimeService.emitUserNotification).toHaveBeenCalledWith('owner-1', created);
  });

  it('marks all unread notifications as read', async () => {
    prisma.notification.updateMany.mockResolvedValue({ count: 3 });

    const res = await service.markAllAsRead('u1');
    expect(res).toEqual({ updated_count: 3, unread_count: 0 });
  });
});
