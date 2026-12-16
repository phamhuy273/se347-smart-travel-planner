import {
  Body,
  Controller,
  Delete,
  Get,
  HttpCode,
  HttpStatus,
  Param,
  ParseUUIDPipe,
  Post,
  Query,
  Req,
  UseGuards,
} from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { JwtService } from '@nestjs/jwt';
import type { Request } from 'express';
import { ExploreService } from './explore.service';
import { GetExploreQueryDto } from './dto/get-explore-query.dto';
import { CreateCommentDto } from './dto/create-comment.dto';
import { JwtAuthGuard } from '../auth/guards/jwt-auth.guard';
import { CurrentUser } from '../auth/decorators/current-user.decorator';

@Controller()
export class ExploreController {
  constructor(
    private readonly exploreService: ExploreService,
    private readonly jwtService: JwtService,
    private readonly configService: ConfigService,
  ) {}

  private async extractOptionalUserId(req: Request): Promise<string | null> {
    const authHeader = req.headers.authorization;
    if (!authHeader || !authHeader.startsWith('Bearer ')) return null;
    const token = authHeader.split(' ')[1];
    try {
      const secret =
        this.configService.get<string>('JWT_SECRET') ||
        'super_secret_wanderflow_jwt_key_2026_se347_development';
      const payload: any = await this.jwtService.verifyAsync(token, { secret });
      return payload?.sub || payload?.userId || payload?.id || null;
    } catch {
      return null;
    }
  }

  @Get('explore')
  async getExploreTrips(@Req() req: Request, @Query() query: GetExploreQueryDto) {
    const userId = await this.extractOptionalUserId(req);
    return this.exploreService.getExploreTrips(userId, query);
  }

  @Get('trips/:tripId/public')
  async getPublicTrip(
    @Param('tripId', ParseUUIDPipe) tripId: string,
    @Req() req: Request,
  ) {
    const userId = await this.extractOptionalUserId(req);
    return this.exploreService.getPublicTrip(tripId, userId);
  }

  @Post('trips/:tripId/like')
  @UseGuards(JwtAuthGuard)
  @HttpCode(HttpStatus.OK)
  async toggleLike(
    @Param('tripId', ParseUUIDPipe) tripId: string,
    @CurrentUser('id') userId: string,
  ) {
    return this.exploreService.toggleLike(tripId, userId);
  }

  @Post('trips/:tripId/bookmark')
  @UseGuards(JwtAuthGuard)
  @HttpCode(HttpStatus.OK)
  async toggleBookmark(
    @Param('tripId', ParseUUIDPipe) tripId: string,
    @CurrentUser('id') userId: string,
  ) {
    return this.exploreService.toggleBookmark(tripId, userId);
  }

  @Get('trips/:tripId/comments')
  async getComments(
    @Param('tripId', ParseUUIDPipe) tripId: string,
    @Req() req: Request,
  ) {
    const userId = await this.extractOptionalUserId(req);
    return this.exploreService.getComments(tripId, userId);
  }

  @Post('trips/:tripId/comments')
  @UseGuards(JwtAuthGuard)
  async addComment(
    @Param('tripId', ParseUUIDPipe) tripId: string,
    @CurrentUser('id') userId: string,
    @Body() dto: CreateCommentDto,
  ) {
    return this.exploreService.addComment(tripId, userId, dto);
  }

  @Delete('trips/:tripId/comments/:commentId')
  @UseGuards(JwtAuthGuard)
  @HttpCode(HttpStatus.OK)
  async deleteComment(
    @Param('tripId', ParseUUIDPipe) tripId: string,
    @Param('commentId', ParseUUIDPipe) commentId: string,
    @CurrentUser('id') userId: string,
  ) {
    return this.exploreService.deleteComment(tripId, commentId, userId);
  }

  @Post('trips/:tripId/clone')
  @UseGuards(JwtAuthGuard)
  async cloneTrip(
    @Param('tripId', ParseUUIDPipe) tripId: string,
    @CurrentUser('id') userId: string,
  ) {
    return this.exploreService.cloneTrip(tripId, userId);
  }
}
