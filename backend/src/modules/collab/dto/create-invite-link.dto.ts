import { IsIn, IsInt, IsOptional, Max, Min } from 'class-validator';
import { UserRole } from '@prisma/client';

export class CreateInviteLinkDto {
  @IsOptional()
  @IsIn([UserRole.EDITOR, UserRole.VIEWER], {
    message: 'Vai trò chỉ có thể là EDITOR hoặc VIEWER',
  })
  role?: UserRole;

  @IsOptional()
  @IsInt({ message: 'Số ngày hết hạn phải là số nguyên' })
  @Min(1, { message: 'Thời hạn tối thiểu 1 ngày' })
  @Max(30, { message: 'Thời hạn tối đa 30 ngày' })
  expires_in_days?: number;
}
