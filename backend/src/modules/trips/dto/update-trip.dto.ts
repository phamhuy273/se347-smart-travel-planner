import {
  IsDateString,
  IsEnum,
  IsOptional,
  IsString,
  Matches,
  MaxLength,
  ValidateIf,
} from 'class-validator';
import { TripVisibility } from '@prisma/client';

export class UpdateTripDto {
  @ValidateIf((_, value) => value !== undefined)
  @IsString({ message: 'Tiêu đề phải là chuỗi' })
  @Matches(/\S/, { message: 'Tiêu đề không được để trống' })
  @MaxLength(255, { message: 'Tiêu đề tối đa 255 ký tự' })
  title?: string;

  @ValidateIf((_, value) => value !== undefined)
  @IsString({ message: 'Điểm đến phải là chuỗi' })
  @Matches(/\S/, { message: 'Điểm đến không được để trống' })
  @MaxLength(255, { message: 'Điểm đến tối đa 255 ký tự' })
  destination?: string;

  @ValidateIf((_, value) => value !== undefined)
  @IsDateString({}, { message: 'Ngày bắt đầu phải có định dạng YYYY-MM-DD' })
  start_date?: string;

  @ValidateIf((_, value) => value !== undefined)
  @IsDateString({}, { message: 'Ngày kết thúc phải có định dạng YYYY-MM-DD' })
  end_date?: string;

  @IsOptional()
  @IsString({ message: 'Mô tả phải là chuỗi' })
  description?: string;

  @IsOptional()
  @IsString({ message: 'Ảnh bìa phải là chuỗi' })
  cover_image_url?: string;

  @ValidateIf((_, visibility) => visibility !== undefined)
  @IsEnum(TripVisibility, { message: 'Chế độ hiển thị không hợp lệ' })
  visibility?: TripVisibility;
}
