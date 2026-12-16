import {
  BadRequestException,
  ConflictException,
  ForbiddenException,
  Injectable,
  NotFoundException,
  Optional,
} from '@nestjs/common';
import * as crypto from 'crypto';
import { NotificationType, UserRole } from '@prisma/client';
import { PrismaService } from '../../prisma/prisma.service';
import { NotificationsService } from '../notifications/notifications.service';
import { RealtimeService } from '../realtime/realtime.service';
import { InviteMemberDto } from './dto/invite-member.dto';
import { UpdateMemberRoleDto } from './dto/update-member-role.dto';
import { CreateInviteLinkDto } from './dto/create-invite-link.dto';

const MS_PER_DAY = 24 * 60 * 60 * 1000;

@Injectable()
export class CollabService {
  constructor(
    private readonly prisma: PrismaService,
    @Optional() private readonly notificationsService?: NotificationsService,
    @Optional() private readonly realtimeService?: RealtimeService,
  ) {}

  async getMembers(tripId: string) {
    const trip = await this.prisma.trip.findFirst({
      where: { id: tripId, is_deleted: false },
      select: {
        id: true,
        owner: {
          select: {
            id: true,
            email: true,
            full_name: true,
            avatar_url: true,
          },
        },
        members: {
          include: {
            user: {
              select: {
                id: true,
                email: true,
                full_name: true,
                avatar_url: true,
              },
            },
          },
          orderBy: { joined_at: 'asc' },
        },
      },
    });

    if (!trip) {
      throw new NotFoundException('Không tìm thấy chuyến đi');
    }

    const members = trip.members.filter((m) => m.user_id !== trip.owner.id);

    return {
      owner: {
        ...trip.owner,
        role: UserRole.OWNER,
      },
      members: members.map((m) => ({
        id: m.id,
        user_id: m.user_id,
        role: m.role,
        joined_at: m.joined_at,
        user: m.user,
      })),
      total_count: 1 + members.length,
    };
  }

  async inviteMemberByEmail(tripId: string, actorId: string, dto: InviteMemberDto) {
    const trip = await this.prisma.trip.findFirst({
      where: { id: tripId, is_deleted: false },
      select: {
        id: true,
        title: true,
        owner_id: true,
        owner: { select: { email: true } },
      },
    });

    if (!trip) {
      throw new NotFoundException('Không tìm thấy chuyến đi');
    }

    if (trip.owner_id !== actorId) {
      throw new ForbiddenException('Chỉ chủ sở hữu mới có quyền mời thành viên');
    }

    const email = dto.email.toLowerCase().trim();
    if (email === trip.owner.email.toLowerCase()) {
      throw new BadRequestException('Bạn đã là chủ sở hữu của chuyến đi này');
    }

    const targetUser = await this.prisma.user.findUnique({
      where: { email },
      select: {
        id: true,
        email: true,
        full_name: true,
        avatar_url: true,
      },
    });

    if (targetUser) {
      const existingMember = await this.prisma.tripMember.findUnique({
        where: {
          trip_id_user_id: {
            trip_id: tripId,
            user_id: targetUser.id,
          },
        },
      });

      if (existingMember) {
        throw new ConflictException('Người dùng này đã là thành viên trong chuyến đi');
      }

      const member = await this.prisma.tripMember.create({
        data: {
          trip_id: tripId,
          user_id: targetUser.id,
          role: dto.role,
        },
        include: {
          user: {
            select: {
              id: true,
              email: true,
              full_name: true,
              avatar_url: true,
            },
          },
        },
      });

      await this.notificationsService?.createNotification({
        userId: targetUser.id,
        actorId,
        type: NotificationType.INVITE,
        title: 'Lời mời tham gia chuyến đi',
        message: `Bạn được mời tham gia "${trip.title}" với quyền ${dto.role}.`,
        link: `/planner/${tripId}`,
      });

      this.realtimeService?.emitTripUpdate(tripId, { action: 'member_added', actorId });

      return {
        status: 'added',
        message: `Đã thêm ${targetUser.full_name} vào chuyến đi`,
        member,
      };
    }

    const invite = await this.prisma.tripInvite.create({
      data: {
        trip_id: tripId,
        invite_token: crypto.randomBytes(24).toString('hex'),
        email,
        role: dto.role,
        is_active: true,
        expires_at: new Date(Date.now() + 7 * MS_PER_DAY),
      },
    });

    return {
      status: 'invited',
      message: `Email ${email} chưa có tài khoản. Đã tạo lời mời chờ tham gia!`,
      invite,
    };
  }

  async updateMemberRole(tripId: string, memberId: string, dto: UpdateMemberRoleDto) {
    const member = await this.prisma.tripMember.findFirst({
      where: { id: memberId, trip_id: tripId },
      include: {
        user: {
          select: { id: true, email: true, full_name: true, avatar_url: true },
        },
      },
    });

    if (!member) {
      throw new NotFoundException('Không tìm thấy thành viên trong chuyến đi');
    }

    const updated = await this.prisma.tripMember.update({
      where: { id: memberId },
      data: { role: dto.role },
      include: {
        user: {
          select: { id: true, email: true, full_name: true, avatar_url: true },
        },
      },
    });

    await this.notificationsService?.createNotification({
      userId: member.user_id,
      type: NotificationType.ROLE_CHANGED,
      title: 'Cập nhật quyền truy cập',
      message: `Quyền của bạn trong chuyến đi đã được đổi thành ${dto.role}.`,
      link: `/planner/${tripId}`,
    });

    return updated;
  }

  async removeMember(tripId: string, memberId: string, actorId: string) {
    const trip = await this.prisma.trip.findFirst({
      where: { id: tripId, is_deleted: false },
      select: { id: true, owner_id: true },
    });

    if (!trip) {
      throw new NotFoundException('Không tìm thấy chuyến đi');
    }

    const member = await this.prisma.tripMember.findFirst({
      where: { id: memberId, trip_id: tripId },
    });

    if (!member) {
      throw new NotFoundException('Không tìm thấy thành viên trong chuyến đi');
    }

    if (trip.owner_id !== actorId && member.user_id !== actorId) {
      throw new ForbiddenException('Bạn không có quyền xóa thành viên này');
    }

    await this.prisma.tripMember.delete({
      where: { id: memberId },
    });

    return {
      id: memberId,
      removed: true,
      message: 'Đã xóa thành viên khỏi chuyến đi',
    };
  }

  async getInviteLinks(tripId: string) {
    const links = await this.prisma.tripInvite.findMany({
      where: { trip_id: tripId },
      orderBy: { created_at: 'desc' },
    });
    return links.filter(link => link.invite_token.length === 48);
  }

  async createInviteLink(tripId: string, dto: CreateInviteLinkDto) {
    const trip = await this.prisma.trip.findFirst({
      where: { id: tripId, is_deleted: false },
      select: { id: true },
    });

    if (!trip) {
      throw new NotFoundException('Không tìm thấy chuyến đi');
    }

    const days = dto.expires_in_days ?? 7;

    return this.prisma.tripInvite.create({
      data: {
        trip_id: tripId,
        invite_token: crypto.randomBytes(24).toString('hex'),
        role: dto.role ?? UserRole.EDITOR,
        is_active: true,
        expires_at: new Date(Date.now() + days * MS_PER_DAY),
      },
    });
  }

  async toggleInviteLink(tripId: string, inviteId: string) {
    const invite = await this.prisma.tripInvite.findFirst({
      where: { id: inviteId, trip_id: tripId },
    });

    if (!invite) {
      throw new NotFoundException('Không tìm thấy liên kết mời');
    }

    return this.prisma.tripInvite.update({
      where: { id: inviteId },
      data: { is_active: !invite.is_active },
    });
  }

  async getInviteInfo(token: string) {
    if (token.length === 64) throw new NotFoundException();
    const invite = await this.prisma.tripInvite.findUnique({
      where: { invite_token: token },
      include: {
        trip: {
          select: {
            id: true,
            title: true,
            destination: true,
            cover_image_url: true,
            start_date: true,
            end_date: true,
            is_deleted: true,
            owner: {
              select: { id: true, full_name: true, avatar_url: true },
            },
          },
        },
      },
    });

    if (!invite || invite.trip.is_deleted) {
      throw new NotFoundException('Lời mời không tồn tại hoặc chuyến đi đã bị xóa');
    }

    const isExpired = new Date() > invite.expires_at;

    return {
      id: invite.id,
      role: invite.role,
      email: invite.email,
      is_active: invite.is_active,
      is_expired: isExpired,
      expires_at: invite.expires_at,
      trip: invite.trip,
    };
  }

  async acceptInvite(token: string, userId: string) {
    if (token.length === 64) throw new NotFoundException();
    const invite = await this.prisma.tripInvite.findUnique({
      where: { invite_token: token },
      include: {
        trip: {
          select: { id: true, owner_id: true, is_deleted: true, title: true },
        },
      },
    });

    if (!invite || invite.trip.is_deleted) {
      throw new NotFoundException('Lời mời không tồn tại hoặc chuyến đi đã bị xóa');
    }

    if (!invite.is_active) {
      throw new BadRequestException('Liên kết mời này đã bị vô hiệu hóa bởi chủ chuyến đi');
    }

    if (new Date() > invite.expires_at) {
      throw new BadRequestException('Liên kết mời này đã hết hạn sử dụng');
    }

    if (invite.email) {
      const user = await this.prisma.user.findUnique({
        where: { id: userId },
        select: { email: true },
      });
      if (!user || user.email.toLowerCase() !== invite.email.toLowerCase()) {
        throw new ForbiddenException('Lời mời này chỉ dành riêng cho email đã được mời');
      }
    }

    if (invite.trip.owner_id === userId) {
      return {
        trip_id: invite.trip.id,
        role: UserRole.OWNER,
        message: 'Bạn là chủ sở hữu của chuyến đi này',
      };
    }

    await this.prisma.tripMember.upsert({
      where: {
        trip_id_user_id: {
          trip_id: invite.trip.id,
          user_id: userId,
        },
      },
      create: {
        trip_id: invite.trip.id,
        user_id: userId,
        role: invite.role,
      },
      update: {},
    });

    await this.notificationsService?.createNotification({
      userId: invite.trip.owner_id,
      actorId: userId,
      type: NotificationType.INVITE,
      title: 'Thành viên mới tham gia',
      message: `Một thành viên vừa tham gia chuyến đi "${invite.trip.title}" (${invite.role}).`,
      link: `/planner/${invite.trip.id}`,
    });

    this.realtimeService?.emitTripUpdate(invite.trip.id, { action: 'member_joined', actorId: userId });

    return {
      trip_id: invite.trip.id,
      role: invite.role,
      message: `Tham gia chuyến đi "${invite.trip.title}" thành công!`,
    };
  }
}
