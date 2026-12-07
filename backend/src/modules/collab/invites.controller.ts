import {
  Body,
  Controller,
  HttpCode,
  HttpStatus,
  Param,
  Patch,
  Post,
  UseGuards,
} from '@nestjs/common';
import { UserRole } from '@prisma/client';
import { TrimmedUUIDPipe } from '../../common/pipes/trimmed-uuid.pipe';
import { CurrentUser } from '../auth/decorators/current-user.decorator';
import { JwtAuthGuard } from '../auth/guards/jwt-auth.guard';
import { TripRoles } from '../places/decorators/trip-roles.decorator';
import { TripRoleGuard } from '../places/guards/trip-role.guard';
import { CreateTripInviteDto } from './dto/create-trip-invite.dto';
import { UpdateTripInviteDto } from './dto/update-trip-invite.dto';
import { InvitesService } from './invites.service';

@UseGuards(JwtAuthGuard)
@Controller()
export class InvitesController {
  constructor(private readonly invitesService: InvitesService) {}

  @Post('trips/:tripId/invites')
  @UseGuards(TripRoleGuard)
  @TripRoles(UserRole.OWNER)
  create(
    @Param('tripId', TrimmedUUIDPipe) tripId: string,
    @CurrentUser('id') ownerId: string,
    @Body() dto: CreateTripInviteDto,
  ) {
    return this.invitesService.create(tripId, ownerId, dto.role);
  }

  @Patch('trips/:tripId/invites/:inviteId')
  @UseGuards(TripRoleGuard)
  @TripRoles(UserRole.OWNER)
  update(
    @Param('tripId', TrimmedUUIDPipe) tripId: string,
    @Param('inviteId', TrimmedUUIDPipe) inviteId: string,
    @CurrentUser('id') ownerId: string,
    @Body() dto: UpdateTripInviteDto,
  ) {
    return this.invitesService.update(
      tripId,
      inviteId,
      ownerId,
      dto.isActive === true,
    );
  }

  @Post('invites/:token/accept')
  @HttpCode(HttpStatus.OK)
  accept(@Param('token') token: string, @CurrentUser('id') userId: string) {
    return this.invitesService.accept(token, userId);
  }
}
