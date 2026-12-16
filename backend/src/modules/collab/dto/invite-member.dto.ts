import { IsEmail, IsIn, IsNotEmpty } from 'class-validator';
import { UserRole } from '@prisma/client';

export class InviteMemberDto {
  @IsNotEmpty({ message: 'Email không được để trống' })
  @IsEmail({}, { message: 'Email không đúng định dạng' })
  email: string;

  @IsIn([UserRole.EDITOR, UserRole.VIEWER], {
    message: 'Vai trò chỉ có thể là EDITOR hoặc VIEWER',
  })
  role: UserRole;
}
