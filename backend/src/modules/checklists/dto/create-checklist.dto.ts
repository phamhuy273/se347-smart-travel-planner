import { IsNotEmpty, IsOptional, IsString, MaxLength } from 'class-validator';

export class CreateChecklistDto {
  @IsString({ message: 'Tên món đồ phải là chuỗi' })
  @IsNotEmpty({ message: 'Tên món đồ không được để trống' })
  @MaxLength(255, { message: 'Tên món đồ tối đa 255 ký tự' })
  item_name: string;

  @IsOptional()
  @IsString({ message: 'Danh mục phải là chuỗi' })
  @MaxLength(50, { message: 'Danh mục tối đa 50 ký tự' })
  category?: string;
}
