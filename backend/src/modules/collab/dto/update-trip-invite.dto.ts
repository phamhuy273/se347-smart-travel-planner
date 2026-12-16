import { IsBoolean } from 'class-validator';

export class UpdateTripInviteDto {
  @IsBoolean()
  // Keep the raw JSON value for IsBoolean when implicit conversion is enabled.
  isActive: unknown;
}
