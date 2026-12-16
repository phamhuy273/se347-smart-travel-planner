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
import { ChecklistsService } from './checklists.service';
import { CreateChecklistDto } from './dto/create-checklist.dto';
import { UpdateChecklistDto } from './dto/update-checklist.dto';
import { WorkspaceRoleGuard } from '../places/guards/workspace-role.guard';
import { TripRoles } from '../places/decorators/trip-roles.decorator';

@Controller('trips/:tripId/checklists')
export class ChecklistsController {
  constructor(private readonly checklistsService: ChecklistsService) {}

  @Get()
  @UseGuards(WorkspaceRoleGuard)
  @TripRoles(UserRole.OWNER, UserRole.EDITOR, UserRole.VIEWER)
  async getChecklists(@Param('tripId', ParseUUIDPipe) tripId: string) {
    return this.checklistsService.getChecklists(tripId);
  }

  @Post()
  @UseGuards(WorkspaceRoleGuard)
  @TripRoles(UserRole.OWNER, UserRole.EDITOR)
  async createChecklistItem(
    @Param('tripId', ParseUUIDPipe) tripId: string,
    @Body() dto: CreateChecklistDto,
  ) {
    return this.checklistsService.createChecklistItem(tripId, dto);
  }

  @Patch(':itemId')
  @UseGuards(WorkspaceRoleGuard)
  @TripRoles(UserRole.OWNER, UserRole.EDITOR)
  async updateChecklistItem(
    @Param('tripId', ParseUUIDPipe) tripId: string,
    @Param('itemId', ParseUUIDPipe) itemId: string,
    @Body() dto: UpdateChecklistDto,
  ) {
    return this.checklistsService.updateChecklistItem(tripId, itemId, dto);
  }

  @Delete(':itemId')
  @UseGuards(WorkspaceRoleGuard)
  @TripRoles(UserRole.OWNER, UserRole.EDITOR)
  @HttpCode(HttpStatus.OK)
  async deleteChecklistItem(
    @Param('tripId', ParseUUIDPipe) tripId: string,
    @Param('itemId', ParseUUIDPipe) itemId: string,
  ) {
    return this.checklistsService.deleteChecklistItem(tripId, itemId);
  }
}
