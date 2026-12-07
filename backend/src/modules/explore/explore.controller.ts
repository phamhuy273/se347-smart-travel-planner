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
  UseGuards,
} from '@nestjs/common';
import { CurrentUser } from '../auth/decorators/current-user.decorator';
import { JwtAuthGuard } from '../auth/guards/jwt-auth.guard';
import { OptionalJwtAuthGuard } from '../auth/guards/optional-jwt-auth.guard';
import { ExploreQueryDto, PaginationQueryDto } from './dto/explore-query.dto';
import { CreateCommentDto, DeleteCommentQueryDto } from './dto/comment.dto';
import { ExploreService } from './explore.service';

@Controller('explore')
export class ExploreController {
  constructor(private readonly exploreService: ExploreService) {}

  @Get()
  findAll(@Query() query: ExploreQueryDto) {
    return this.exploreService.findAll(query);
  }
}

@Controller('trips')
export class TripSocialController {
  constructor(private readonly exploreService: ExploreService) {}

  @Get(':id/public')
  @UseGuards(OptionalJwtAuthGuard)
  findPublic(
    @Param('id', ParseUUIDPipe) tripId: string,
    @CurrentUser('id') userId?: string,
  ) {
    return this.exploreService.findPublic(tripId, userId);
  }

  @Get(':id/comments')
  comments(
    @Param('id', ParseUUIDPipe) tripId: string,
    @Query() query: PaginationQueryDto,
  ) {
    return this.exploreService.comments(tripId, query);
  }

  @Post(':id/like')
  @HttpCode(HttpStatus.OK)
  @UseGuards(JwtAuthGuard)
  like(
    @Param('id', ParseUUIDPipe) tripId: string,
    @CurrentUser('id') userId: string,
  ) {
    return this.exploreService.toggleLike(tripId, userId);
  }

  @Post(':id/bookmark')
  @HttpCode(HttpStatus.OK)
  @UseGuards(JwtAuthGuard)
  bookmark(
    @Param('id', ParseUUIDPipe) tripId: string,
    @CurrentUser('id') userId: string,
  ) {
    return this.exploreService.toggleBookmark(tripId, userId);
  }

  @Post(':id/comments')
  @UseGuards(JwtAuthGuard)
  createComment(
    @Param('id', ParseUUIDPipe) tripId: string,
    @CurrentUser('id') userId: string,
    @Body() dto: CreateCommentDto,
  ) {
    return this.exploreService.createComment(tripId, userId, dto);
  }

  @Delete(':id/comments')
  @UseGuards(JwtAuthGuard)
  deleteComment(
    @Param('id', ParseUUIDPipe) tripId: string,
    @CurrentUser('id') userId: string,
    @Query() query: DeleteCommentQueryDto,
  ) {
    return this.exploreService.deleteComment(tripId, userId, query.comment_id);
  }

  @Delete(':id/comments/:commentId')
  @UseGuards(JwtAuthGuard)
  deleteCommentById(
    @Param('id', ParseUUIDPipe) tripId: string,
    @Param('commentId', ParseUUIDPipe) commentId: string,
    @CurrentUser('id') userId: string,
  ) {
    return this.exploreService.deleteComment(tripId, userId, commentId);
  }

  @Post(':id/clone')
  @UseGuards(JwtAuthGuard)
  clone(
    @Param('id', ParseUUIDPipe) tripId: string,
    @CurrentUser('id') userId: string,
  ) {
    return this.exploreService.clone(tripId, userId);
  }
}
