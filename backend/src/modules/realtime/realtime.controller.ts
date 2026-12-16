import {
  Controller,
  ForbiddenException,
  MessageEvent,
  NotFoundException,
  Param,
  ParseUUIDPipe,
  Query,
  Req,
  Sse,
  UnauthorizedException,
} from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { JwtService } from '@nestjs/jwt';
import { TripVisibility } from '@prisma/client';
import type { Request } from 'express';
import { Observable } from 'rxjs';
import { PrismaService } from '../../prisma/prisma.service';
import { RealtimeService } from './realtime.service';

@Controller()
export class RealtimeController {
  constructor(
    private readonly realtimeService: RealtimeService,
    private readonly prisma: PrismaService,
    private readonly jwtService: JwtService,
    private readonly configService: ConfigService,
  ) {}

  private async authenticateSse(req: Request, queryToken?: string): Promise<string> {
    const authHeader = req.headers.authorization;
    const bearerToken =
      authHeader && authHeader.startsWith('Bearer ') ? authHeader.slice(7).trim() : '';
    const token = bearerToken || (queryToken || '').trim();

    if (!token) {
      throw new UnauthorizedException('Thiếu token xác thực SSE');
    }

    try {
      const secret =
        this.configService.get<string>('JWT_SECRET') ||
        'super_secret_wanderflow_jwt_key_2026_se347_development';
      const payload: any = await this.jwtService.verifyAsync(token, { secret });
      const userId = payload?.sub || payload?.userId || payload?.id;
      if (!userId) {
        throw new UnauthorizedException('Token không hợp lệ');
      }
      return String(userId);
    } catch {
      throw new UnauthorizedException('Token SSE không hợp lệ hoặc đã hết hạn');
    }
  }

  @Sse('trips/:tripId/stream')
  async streamTripUpdates(
    @Param('tripId', ParseUUIDPipe) tripId: string,
    @Req() req: Request,
    @Query('token') queryToken?: string,
  ): Promise<Observable<MessageEvent>> {
    const userId = await this.authenticateSse(req, queryToken);

    const trip = await this.prisma.trip.findFirst({
      where: { id: tripId, is_deleted: false },
      select: {
        id: true,
        owner_id: true,
        visibility: true,
        members: {
          where: { user_id: userId },
          select: { role: true },
        },
      },
    });

    if (!trip) {
      throw new NotFoundException('Không tìm thấy chuyến đi');
    }

    const isOwner = trip.owner_id === userId;
    const isMember = trip.members.length > 0;
    if (trip.visibility === TripVisibility.PRIVATE && !isOwner && !isMember) {
      throw new ForbiddenException('Bạn không có quyền theo dõi chuyến đi này');
    }

    return this.realtimeService.getTripStream(tripId);
  }

  @Sse('notifications/stream')
  async streamNotifications(
    @Req() req: Request,
    @Query('token') queryToken?: string,
  ): Promise<Observable<MessageEvent>> {
    const userId = await this.authenticateSse(req, queryToken);
    return this.realtimeService.getUserStream(userId);
  }
}
