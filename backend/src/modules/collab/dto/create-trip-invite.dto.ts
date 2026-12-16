import { UserRole } from '@prisma/client';
import { IsIn, ValidateIf } from 'class-validator';
import { UpdateTripMemberDto } from './update-trip-member.dto';

export class CreateTripInviteDto {
  @ValidateIf((_, role) => role !== undefined)
  @IsIn([UserRole.EDITOR, UserRole.VIEWER])
  role?: UpdateTripMemberDto['role'];
}
