import { IsIn } from 'class-validator';
import { UserRole } from '@prisma/client';

export class UpdateMemberRoleDto {
  @IsIn([UserRole.EDITOR, UserRole.VIEWER], {
    message: 'Vai trò chỉ có thể là EDITOR hoặc VIEWER',
  })
  role: UserRole;
}
