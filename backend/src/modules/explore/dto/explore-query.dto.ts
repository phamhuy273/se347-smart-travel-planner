import { Transform, Type } from 'class-transformer';
import {
  IsEnum,
  IsInt,
  IsOptional,
  IsString,
  Max,
  MaxLength,
  Min,
} from 'class-validator';

export enum ExploreDuration {
  SHORT = '1-3',
  WEEK = '4-7',
  LONG = '8+',
}

export enum ExploreSort {
  NEWEST = 'newest',
  LIKES = 'likes',
  BOOKMARKS = 'bookmarks',
  CLONES = 'clones',
}

export class PaginationQueryDto {
  @Type(() => Number)
  @IsOptional()
  @IsInt()
  @Min(1)
  page: number = 1;

  @Type(() => Number)
  @IsOptional()
  @IsInt()
  @Min(1)
  @Max(100)
  limit: number = 20;
}

export class ExploreQueryDto extends PaginationQueryDto {
  @IsOptional()
  @IsString()
  @MaxLength(255)
  @Transform(({ value }) => (typeof value === 'string' ? value.trim() : value))
  destination?: string;

  @IsOptional()
  @IsEnum(ExploreDuration)
  duration?: ExploreDuration;

  @IsOptional()
  @IsEnum(ExploreSort)
  sort: ExploreSort = ExploreSort.NEWEST;
}
