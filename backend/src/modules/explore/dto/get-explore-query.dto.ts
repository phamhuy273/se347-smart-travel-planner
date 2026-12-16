import { Type } from 'class-transformer';
import { IsIn, IsInt, IsOptional, IsString, Max, Min } from 'class-validator';

export class GetExploreQueryDto {
  @IsOptional()
  @IsString()
  search?: string;

  @IsOptional()
  @IsString()
  destination?: string;

  @IsOptional()
  @IsIn(['short', 'medium', 'long'], {
    message: 'Thời lượng phải là short, medium hoặc long',
  })
  duration?: 'short' | 'medium' | 'long';

  @IsOptional()
  @IsIn(['popular', 'newest', 'most_cloned'], {
    message: 'Sắp xếp phải là popular, newest hoặc most_cloned',
  })
  sort?: 'popular' | 'newest' | 'most_cloned';

  @IsOptional()
  @Type(() => Number)
  @IsInt()
  @Min(1)
  page?: number = 1;

  @IsOptional()
  @Type(() => Number)
  @IsInt()
  @Min(1)
  @Max(50)
  limit?: number = 12;
}
