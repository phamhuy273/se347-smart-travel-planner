import {
  Body,
  Controller,
  Delete,
  Get,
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
import { InviteTripMemberDto } from './dto/invite-trip-member.dto';
import { UpdateTripMemberDto } from './dto/update-trip-member.dto';
import { MembersService } from './members.service';

@UseGuards(JwtAuthGuard, TripRoleGuard)
@Controller('trips/:tripId/members')
export class MembersController {
  constructor(private readonly membersService: MembersService) {}

  @Get()
  @TripRoles(UserRole.OWNER, UserRole.EDITOR, UserRole.VIEWER)
  list(@Param('tripId', TrimmedUUIDPipe) tripId: string) {
    return this.membersService.list(tripId);
  }

  @Post()
  @TripRoles(UserRole.OWNER)
  invite(
    @Param('tripId', TrimmedUUIDPipe) tripId: string,
    @CurrentUser('id') ownerId: string,
    @Body() dto: InviteTripMemberDto,
  ) {
    return this.membersService.invite(tripId, ownerId, dto);
  }

  @Patch(':userId')
  @TripRoles(UserRole.OWNER)
  updateRole(
    @Param('tripId', TrimmedUUIDPipe) tripId: string,
    @Param('userId', TrimmedUUIDPipe) userId: string,
    @CurrentUser('id') ownerId: string,
    @Body() dto: UpdateTripMemberDto,
  ) {
    return this.membersService.updateRole(tripId, userId, ownerId, dto.role);
  }

  @Delete(':userId')
  @TripRoles(UserRole.OWNER)
  remove(
    @Param('tripId', TrimmedUUIDPipe) tripId: string,
    @Param('userId', TrimmedUUIDPipe) userId: string,
    @CurrentUser('id') ownerId: string,
  ) {
    return this.membersService.remove(tripId, userId, ownerId);
  }
}
