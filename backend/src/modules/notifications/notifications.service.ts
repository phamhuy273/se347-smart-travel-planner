import { Injectable, Logger, Optional } from '@nestjs/common';
import { NotificationType } from '@prisma/client';
import { PrismaService } from '../../prisma/prisma.service';
import { RealtimeService } from '../realtime/realtime.service';

export interface CreateNotificationParams {
  userId: string;
  actorId?: string | null;
  type?: NotificationType;
  title: string;
  message: string;
  link?: string;
}

@Injectable()
export class NotificationsService {
  private readonly logger = new Logger(NotificationsService.name);

  constructor(
    private readonly prisma: PrismaService,
    @Optional() private readonly realtimeService?: RealtimeService,
  ) {}

  async findForUser(userId: string, limit = 30) {
    const [items, unread_count] = await Promise.all([
      this.prisma.notification.findMany({
        where: { user_id: userId },
        include: {
          actor: {
            select: { id: true, full_name: true, avatar_url: true },
          },
        },
        orderBy: { created_at: 'desc' },
        take: Math.min(Math.max(limit, 1), 100),
      }),
      this.prisma.notification.count({
        where: { user_id: userId, is_read: false },
      }),
    ]);

    return { items, unread_count };
  }

  async markAsRead(userId: string, notificationId: string) {
    await this.prisma.notification.updateMany({
      where: { id: notificationId, user_id: userId },
      data: { is_read: true },
    });

    const unread_count = await this.prisma.notification.count({
      where: { user_id: userId, is_read: false },
    });

    return { id: notificationId, is_read: true, unread_count };
  }

  async markAllAsRead(userId: string) {
    const res = await this.prisma.notification.updateMany({
      where: { user_id: userId, is_read: false },
      data: { is_read: true },
    });

    return { updated_count: res.count, unread_count: 0 };
  }

  async createNotification(params: CreateNotificationParams) {
    if (!params.userId) return null;
    if (params.actorId && params.actorId === params.userId) return null;

    try {
      const created = await this.prisma.notification.create({
        data: {
          user_id: params.userId,
          actor_id: params.actorId ?? null,
          type: params.type ?? NotificationType.SYSTEM,
          title: params.title,
          message: params.message,
          link: params.link ?? null,
        },
        include: {
          actor: {
            select: { id: true, full_name: true, avatar_url: true },
          },
        },
      });

      this.realtimeService?.emitUserNotification(params.userId, created);
      return created;
    } catch (error) {
      this.logger.warn(`Failed to create notification for user ${params.userId}: ${error}`);
      return null;
    }
  }
}
