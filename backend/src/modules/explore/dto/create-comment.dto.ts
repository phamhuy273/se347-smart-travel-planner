import { IsNotEmpty, IsString, MaxLength } from 'class-validator';

export class CreateCommentDto {
  @IsString({ message: 'Nội dung bình luận phải là chuỗi' })
  @IsNotEmpty({ message: 'Nội dung bình luận không được để trống' })
  @MaxLength(1000, { message: 'Bình luận tối đa 1000 ký tự' })
  content: string;
}
