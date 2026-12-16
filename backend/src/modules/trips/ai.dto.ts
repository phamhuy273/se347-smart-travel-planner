import {
  IsUUID,
  IsInt,
  Min,
  Max,
  Length,
  IsIn,
  IsArray,
  ArrayUnique,
  ArrayMaxSize,
  IsOptional,
  Matches,
  IsDateString,
} from 'class-validator';

export class ApplyInput {
  @IsUUID() draftId: string;
}
export class PlaceSearchInput {
  @Length(2, 120) @Matches(/\S/) q: string;
}
export class PlanInput {
  @IsOptional() @Length(2, 120) @Matches(/\S/) originProvince?: string;
  @IsOptional() @Length(2, 120) @Matches(/\S/) destinationProvince?: string;
  @Length(2, 120) @Matches(/\S/) origin: string;
  @Length(2, 120) @Matches(/\S/) destination: string;
  @Matches(/^\d{4}-\d\d-\d\d$/)
  @IsDateString({ strict: true })
  startDate: string;
  @IsInt() @Min(1) @Max(5) days: number;
  @IsInt() @Min(1) @Max(10) travelers: number;
  @IsInt() @Min(1) @Max(1e12) budget: number;
  @IsArray()
  @ArrayUnique()
  @ArrayMaxSize(5)
  @IsIn(['nature', 'culture', 'food', 'family', 'relaxation', 'adventure'], {
    each: true,
  })
  interests: string[];
  @IsIn(['relaxed', 'balanced', 'intensive']) pace: string;
  @IsIn(['car', 'motorbike', 'coach', 'train', 'suggest', 'flight'])
  intercity: string;
  @IsIn(['car', 'motorbike', 'walk', 'suggest']) local: string;
  @IsOptional() @Length(0, 300) note?: string;
  @IsOptional() @IsUUID() sourceTripId?: string;
}
