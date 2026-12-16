import {
  BadRequestException,
  CanActivate,
  ExecutionContext,
  ForbiddenException,
  Injectable,
  NotFoundException,
  UnauthorizedException,
} from '@nestjs/common';
import { Reflector } from '@nestjs/core';
import { UserRole } from '@prisma/client';
import { isUUID } from 'class-validator';
import { PrismaService } from '../../../prisma/prisma.service';
import { TRIP_ROLES_KEY } from '../decorators/trip-roles.decorator';

@Injectable()
export class TripRoleGuard implements CanActivate {
  constructor(
    private readonly reflector: Reflector,
    private readonly prisma: PrismaService,
  ) {}

  async canActivate(context: ExecutionContext): Promise<boolean> {
    const request = context.switchToHttp().getRequest<{
      user?: { id?: string };
      params?: { tripId?: string; id?: string };
    }>();
    const userId = request.user?.id;
    if (!userId) {
      throw new UnauthorizedException();
    }

    const targets = [context.getHandler(), context.getClass()];
    const roles = this.reflector.getAllAndOverride<UserRole[]>(
      TRIP_ROLES_KEY,
      targets,
    );
    if (!roles?.length) {
      throw new ForbiddenException();
    }

    // Trip routes use :tripId. The existing place routes use :id.
    const tripParam = request.params?.tripId;
    const id = (tripParam ?? request.params?.id)?.trim();
    if (!id || !isUUID(id, 'all')) {
      throw new BadRequestException('Mã chuyến đi hoặc địa điểm không hợp lệ');
    }

    let tripId = id;
    if (tripParam === undefined) {
      const place = await this.prisma.placeItem.findUnique({
        where: { id },
        select: { trip_id: true },
      });
      if (!place) {
        throw new NotFoundException('Không tìm thấy địa điểm');
      }
      tripId = place.trip_id;
    }

    const trip = await this.prisma.trip.findFirst({
      where: { id: tripId, is_deleted: false },
      select: {
        owner_id: true,
        members: { where: { user_id: userId }, select: { role: true } },
      },
    });
    if (!trip) {
      throw new NotFoundException('Không tìm thấy chuyến đi');
    }

    const role = resolveTripRole(trip.owner_id, userId, trip.members[0]?.role);
    if (!role || !roles.includes(role)) {
      throw new ForbiddenException('Bạn không có quyền thực hiện thao tác này');
    }
    return true;
  }
}

export function resolveTripRole(
  ownerId: string,
  userId: string,
  memberRole?: UserRole,
): UserRole | null {
  if (ownerId === userId) return UserRole.OWNER;
  if (memberRole === UserRole.EDITOR || memberRole === UserRole.VIEWER) {
    return memberRole;
  }
  return null;
}
