import {
  Controller,
  Post,
  UseInterceptors,
  UploadedFile,
  BadRequestException,
  PayloadTooLargeException,
  UseGuards,
  HttpStatus,
  HttpCode,
} from '@nestjs/common';
import { FileInterceptor } from '@nestjs/platform-express';
import { CloudinaryService } from './cloudinary.service';
import { JwtAuthGuard } from '../../modules/auth/guards/jwt-auth.guard';

interface UploadedMulterFile {
  buffer: Buffer;
  originalname?: string;
  mimetype?: string;
  size?: number;
}

const MAX_IMAGE_BYTES = 5 * 1024 * 1024;

/** Nhận diện theo nội dung vì mimetype do client gửi lên có thể giả mạo. */
function isSupportedImage(buffer: Buffer) {
  const hex = buffer.toString('hex', 0, 12);
  return (
    hex.startsWith('ffd8ff') || // JPEG
    hex.startsWith('89504e470d0a1a0a') || // PNG
    /^52494646.{8}57454250$/.test(hex) // RIFF....WEBP
  );
}

@Controller('upload')
@UseGuards(JwtAuthGuard)
export class UploadController {
  constructor(private readonly cloudinaryService: CloudinaryService) {}

  @Post()
  @HttpCode(HttpStatus.OK)
  @UseInterceptors(FileInterceptor('file', { limits: { fileSize: MAX_IMAGE_BYTES + 1, files: 1 } }))
  async uploadFile(@UploadedFile() file?: UploadedMulterFile) {
    if (!file) {
      throw new BadRequestException('Vui lòng chọn file hợp lệ để tải lên');
    }
    if (file.buffer.length > MAX_IMAGE_BYTES) {
      throw new PayloadTooLargeException('Ảnh không được vượt quá 5 MB');
    }
    if (!isSupportedImage(file.buffer)) {
      throw new BadRequestException('Chỉ hỗ trợ ảnh JPG, PNG hoặc WebP');
    }
    const url = await this.cloudinaryService.uploadFile({
      buffer: file.buffer,
      originalname: file.originalname,
      mimetype: file.mimetype,
    });
    return { url, message: 'Tải ảnh lên thành công' };
  }
}
