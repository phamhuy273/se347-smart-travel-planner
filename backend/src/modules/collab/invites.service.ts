import {
  ForbiddenException,
  GoneException,
  Injectable,
  NotFoundException,
  ServiceUnavailableException,
} from '@nestjs/common';
import { Prisma, UserRole } from '@prisma/client';
import { createHash, randomBytes } from 'node:crypto';
import { PrismaService } from '../../prisma/prisma.service';
import { resolveTripRole } from '../places/guards/trip-role.guard';
import { CreateTripInviteDto } from './dto/create-trip-invite.dto';

const INVITE_LIFETIME_MS = 7 * 24 * 60 * 60 * 1000;
const MAX_ACCEPT_ATTEMPTS = 5;
const inviteMetadata = {
  id: true,
  role: true,
  expires_at: true,
  is_active: true,
} satisfies Prisma.TripInviteSelect;

@Injectable()
export class InvitesService {
  constructor(private readonly prisma: PrismaService) {}

  async create(
    tripId: string,
    ownerId: string,
    role: CreateTripInviteDto['role'] = UserRole.VIEWER,
  ) {
    const token = randomBytes(32).toString('base64url');
    const invite = await this.prisma.tripInvite
      .create({
        data: {
          trip: {
            connect: { id: tripId, owner_id: ownerId, is_deleted: false },
          },
          invite_token: this.hashToken(token),
          role,
          expires_at: new Date(Date.now() + INVITE_LIFETIME_MS),
        },
        select: inviteMetadata,
      })
      .catch(this.handleMissingInvite);
    return { ...this.toMetadata(invite), token };
  }

  async update(
    tripId: string,
    inviteId: string,
    ownerId: string,
    isActive: boolean,
  ) {
    const where = {
      id: inviteId,
      trip_id: tripId,
      email: null,
      trip: { owner_id: ownerId, is_deleted: false },
    };
    const invite = await this.prisma.tripInvite.findUnique({
      where,
      select: { expires_at: true },
    });
    if (!invite) {
      throw new NotFoundException('Không tìm thấy link mời');
    }
    if (isActive && invite.expires_at <= new Date()) {
      throw new GoneException('Link mời đã hết hạn');
    }

    const updated = await this.prisma.tripInvite
      .update({
        where,
        data: { is_active: isActive },
        select: inviteMetadata,
      })
      .catch(this.handleMissingInvite);
    return this.toMetadata(updated);
  }

  async accept(token: string, userId: string) {
    if (!/^[A-Za-z0-9_-]{43}$/.test(token)) {
      throw new NotFoundException('Không tìm thấy link mời');
    }
    const tokenHash = this.hashToken(token);
    for (let attempt = 0; attempt < MAX_ACCEPT_ATTEMPTS; attempt++) {
      try {
        return await this.prisma.$transaction(
          (tx) => this.acceptInTransaction(tx, tokenHash, userId),
          { isolationLevel: Prisma.TransactionIsolationLevel.Serializable },
        );
      } catch (error) {
        if (
          !(error instanceof Prisma.PrismaClientKnownRequestError) ||
          error.code !== 'P2034'
        ) {
          throw error;
        }
      }
    }
    throw new ServiceUnavailableException(
      'Không thể chấp nhận lời mời lúc này',
    );
  }

  private async acceptInTransaction(
    tx: Prisma.TransactionClient,
    tokenHash: string,
    userId: string,
  ) {
    const invite = await tx.tripInvite.findUnique({
      where: { invite_token: tokenHash, email: null },
      select: {
        trip_id: true,
        role: true,
        is_active: true,
        expires_at: true,
        trip: { select: { owner_id: true, is_deleted: true } },
      },
    });
    if (!invite || invite.trip.is_deleted) {
      throw new NotFoundException('Không tìm thấy link mời');
    }
    if (!invite.is_active || invite.expires_at <= new Date()) {
      throw new GoneException('Link mời đã hết hiệu lực');
    }
    if (invite.role !== UserRole.EDITOR && invite.role !== UserRole.VIEWER) {
      throw new ForbiddenException('Vai trò của link mời không hợp lệ');
    }

    const tripId = invite.trip_id;
    if (invite.trip.owner_id === userId) {
      return { tripId, currentUserRole: UserRole.OWNER };
    }

    const key = { trip_id: tripId, user_id: userId };
    // Keep an existing membership unchanged, including when two requests race.
    await tx.tripMember.createMany({
      data: { ...key, role: invite.role },
      skipDuplicates: true,
    });
    const member = await tx.tripMember.findUniqueOrThrow({
      where: { trip_id_user_id: key },
      select: { role: true },
    });
    const role = resolveTripRole(invite.trip.owner_id, userId, member.role);
    if (!role) {
      throw new ForbiddenException('Vai trò thành viên không hợp lệ');
    }
    return { tripId, currentUserRole: role };
  }

  private hashToken(token: string): string {
    return createHash('sha256').update(token).digest('hex');
  }

  private handleMissingInvite(error: unknown): never {
    if (
      error instanceof Prisma.PrismaClientKnownRequestError &&
      error.code === 'P2025'
    ) {
      throw new NotFoundException('Không tìm thấy link mời');
    }
    throw error;
  }

  private toMetadata(
    invite: Prisma.TripInviteGetPayload<{ select: typeof inviteMetadata }>,
  ) {
    return {
      id: invite.id,
      role: invite.role,
      expiresAt: invite.expires_at,
      isActive: invite.is_active,
    };
  }
}
