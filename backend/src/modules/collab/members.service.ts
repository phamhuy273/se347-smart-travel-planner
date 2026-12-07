import {
  ConflictException,
  ForbiddenException,
  Injectable,
  NotFoundException,
} from '@nestjs/common';
import { Prisma, UserRole } from '@prisma/client';
import { PrismaService } from '../../prisma/prisma.service';
import { InviteTripMemberDto } from './dto/invite-trip-member.dto';
import { UpdateTripMemberDto } from './dto/update-trip-member.dto';

const userSelect = {
  id: true,
  full_name: true,
  avatar_url: true,
} satisfies Prisma.UserSelect;

const memberSelect = {
  user: { select: userSelect },
  role: true,
  joined_at: true,
} satisfies Prisma.TripMemberSelect;

const memberRoles = [UserRole.EDITOR, UserRole.VIEWER];

@Injectable()
export class MembersService {
  constructor(private readonly prisma: PrismaService) {}

  async list(tripId: string) {
    const trip = await this.prisma.trip.findFirst({
      where: { id: tripId, is_deleted: false },
      select: {
        owner: { select: userSelect },
        members: {
          where: { role: { in: memberRoles } },
          select: memberSelect,
          orderBy: [{ joined_at: 'asc' }, { user_id: 'asc' }],
        },
      },
    });
    if (!trip) {
      throw new NotFoundException('Không tìm thấy chuyến đi');
    }

    return {
      members: [
        this.toMember(trip.owner, UserRole.OWNER, null),
        ...trip.members
          .filter(({ user }) => user.id !== trip.owner.id)
          .map(({ user, role, joined_at }) =>
            this.toMember(user, role, joined_at),
          ),
      ],
    };
  }

  async invite(tripId: string, ownerId: string, dto: InviteTripMemberDto) {
    const user = await this.prisma.user.findUnique({
      where: { email: dto.email },
      select: { id: true },
    });
    if (!user) {
      throw new NotFoundException('Không tìm thấy tài khoản theo email');
    }
    if (user.id === ownerId) {
      throw new ForbiddenException('Không thể mời chủ chuyến đi');
    }

    try {
      const member = await this.prisma.tripMember.create({
        data: {
          trip: {
            connect: { id: tripId, owner_id: ownerId, is_deleted: false },
          },
          user: { connect: { id: user.id } },
          role: dto.role,
        },
        select: memberSelect,
      });
      return {
        member: this.toMember(member.user, member.role, member.joined_at),
      };
    } catch (error) {
      if (error instanceof Prisma.PrismaClientKnownRequestError) {
        if (error.code === 'P2002') {
          throw new ConflictException(
            'Tài khoản đã là thành viên của chuyến đi',
          );
        }
        if (error.code === 'P2025' || error.code === 'P2003') {
          throw new NotFoundException(
            'Không tìm thấy chuyến đi hoặc tài khoản',
          );
        }
      }
      throw error;
    }
  }

  async updateRole(
    tripId: string,
    userId: string,
    ownerId: string,
    role: UpdateTripMemberDto['role'],
  ) {
    const member = await this.prisma.tripMember
      .update({
        where: this.memberToManage(tripId, userId, ownerId),
        data: { role },
        select: memberSelect,
      })
      .catch(this.handleMissingMember);

    return {
      member: this.toMember(member.user, member.role, member.joined_at),
    };
  }

  async remove(tripId: string, userId: string, ownerId: string) {
    await this.prisma.tripMember
      .delete({
        where: this.memberToManage(tripId, userId, ownerId),
        select: { id: true },
      })
      .catch(this.handleMissingMember);
    return { userId, deleted: true };
  }

  private memberToManage(
    tripId: string,
    userId: string,
    ownerId: string,
  ): Prisma.TripMemberWhereUniqueInput {
    if (userId === ownerId) {
      throw new ForbiddenException(
        'Không thể thay đổi quyền hoặc xóa chủ chuyến đi',
      );
    }
    return {
      trip_id_user_id: { trip_id: tripId, user_id: userId },
      trip: { owner_id: ownerId, is_deleted: false },
      role: { in: memberRoles },
    };
  }

  private handleMissingMember(error: unknown): never {
    if (
      error instanceof Prisma.PrismaClientKnownRequestError &&
      error.code === 'P2025'
    ) {
      throw new NotFoundException('Không tìm thấy thành viên trong chuyến đi');
    }
    throw error;
  }

  private toMember(
    user: Prisma.UserGetPayload<{ select: typeof userSelect }>,
    role: UserRole,
    joinedAt: Date | null,
  ) {
    return {
      userId: user.id,
      fullName: user.full_name,
      avatarUrl: user.avatar_url,
      role,
      joinedAt,
    };
  }
}
