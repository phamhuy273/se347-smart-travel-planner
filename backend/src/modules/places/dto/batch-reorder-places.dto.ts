import { ArrayMinSize, IsArray, IsUUID } from 'class-validator';
import { ApiProperty } from '@nestjs/swagger';

export class BatchReorderPlacesDto {
  @ApiProperty({
    description: 'Danh sách UUID của các địa điểm theo thứ tự mới sau khi tối ưu lộ trình',
    type: [String],
  })
  @IsArray({ message: 'place_ids phải là một mảng UUID' })
  @ArrayMinSize(1, { message: 'Danh sách địa điểm tối thiểu phải có 1 phần tử' })
  @IsUUID('4', { each: true, message: 'Mỗi phần tử trong place_ids phải là UUID hợp lệ' })
  place_ids: string[];
}
