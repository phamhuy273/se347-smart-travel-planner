import { UserRole } from '@prisma/client';
import { IsIn } from 'class-validator';

export class UpdateTripMemberDto {
  @IsIn([UserRole.EDITOR, UserRole.VIEWER])
  role: typeof UserRole.EDITOR | typeof UserRole.VIEWER;
}
