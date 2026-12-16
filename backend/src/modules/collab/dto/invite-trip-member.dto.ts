import { Transform } from 'class-transformer';
import { IsEmail, MaxLength } from 'class-validator';
import { UpdateTripMemberDto } from './update-trip-member.dto';

export class InviteTripMemberDto extends UpdateTripMemberDto {
  @Transform(({ value }) =>
    typeof value === 'string' ? value.trim().toLowerCase() : value,
  )
  @IsEmail()
  @MaxLength(255)
  email: string;
}
