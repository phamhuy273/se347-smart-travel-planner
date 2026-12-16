import {
  Body,
  Controller,
  Delete,
  Get,
  HttpCode,
  HttpStatus,
  Param,
  ParseUUIDPipe,
  Patch,
  Post,
  UseGuards,
} from '@nestjs/common';
import { UserRole } from '@prisma/client';
import { CollabService } from './collab.service';
import { InviteMemberDto } from './dto/invite-member.dto';
import { UpdateMemberRoleDto } from './dto/update-member-role.dto';
import { CreateInviteLinkDto } from './dto/create-invite-link.dto';
import { JwtAuthGuard } from '../auth/guards/jwt-auth.guard';
import { CurrentUser } from '../auth/decorators/current-user.decorator';
import { TripRoleGuard } from '../places/guards/trip-role.guard';
import { TripRoles } from '../places/decorators/trip-roles.decorator';

@Controller()
export class CollabController {
  constructor(private readonly collabService: CollabService) {}

  @Get('trips/:tripId/members')
  @UseGuards(TripRoleGuard)
  @TripRoles(UserRole.OWNER, UserRole.EDITOR, UserRole.VIEWER)
  async getMembers(@Param('tripId', ParseUUIDPipe) tripId: string) {
    return this.collabService.getMembers(tripId);
  }

  @Post('trips/:tripId/members')
  @UseGuards(TripRoleGuard)
  @TripRoles(UserRole.OWNER)
  async inviteMember(
    @Param('tripId', ParseUUIDPipe) tripId: string,
    @CurrentUser('id') userId: string,
    @Body() dto: InviteMemberDto,
  ) {
    return this.collabService.inviteMemberByEmail(tripId, userId, dto);
  }

  @Patch('trips/:tripId/members/:memberId')
  @UseGuards(TripRoleGuard)
  @TripRoles(UserRole.OWNER)
  async updateMemberRole(
    @Param('tripId', ParseUUIDPipe) tripId: string,
    @Param('memberId', ParseUUIDPipe) memberId: string,
    @Body() dto: UpdateMemberRoleDto,
  ) {
    return this.collabService.updateMemberRole(tripId, memberId, dto);
  }

  @Delete('trips/:tripId/members/:memberId')
  @UseGuards(JwtAuthGuard)
  @HttpCode(HttpStatus.OK)
  async removeMember(
    @Param('tripId', ParseUUIDPipe) tripId: string,
    @Param('memberId', ParseUUIDPipe) memberId: string,
    @CurrentUser('id') userId: string,
  ) {
    return this.collabService.removeMember(tripId, memberId, userId);
  }

  @Get('trips/:tripId/invites')
  @UseGuards(TripRoleGuard)
  @TripRoles(UserRole.OWNER)
  async getInviteLinks(@Param('tripId', ParseUUIDPipe) tripId: string) {
    return this.collabService.getInviteLinks(tripId);
  }

  @Post('trips/:tripId/invites')
  @UseGuards(TripRoleGuard)
  @TripRoles(UserRole.OWNER)
  async createInviteLink(
    @Param('tripId', ParseUUIDPipe) tripId: string,
    @Body() dto: CreateInviteLinkDto,
  ) {
    return this.collabService.createInviteLink(tripId, dto);
  }

  @Patch('trips/:tripId/invites/:inviteId/toggle')
  @UseGuards(TripRoleGuard)
  @TripRoles(UserRole.OWNER)
  async toggleInviteLink(
    @Param('tripId', ParseUUIDPipe) tripId: string,
    @Param('inviteId', ParseUUIDPipe) inviteId: string,
  ) {
    return this.collabService.toggleInviteLink(tripId, inviteId);
  }

  @Get('invites/:token')
  async getInviteInfo(@Param('token') token: string) {
    return this.collabService.getInviteInfo(token);
  }

  @Post('invites/:token/accept')
  @UseGuards(JwtAuthGuard)
  @HttpCode(HttpStatus.OK)
  async acceptInvite(
    @Param('token') token: string,
    @CurrentUser('id') userId: string,
  ) {
    return this.collabService.acceptInvite(token, userId);
  }
}
