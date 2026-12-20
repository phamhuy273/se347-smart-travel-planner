import { Test } from '@nestjs/testing';
import { INestApplication } from '@nestjs/common';
import request from 'supertest';
import { AllExceptionsFilter } from '../filters/http-exception.filter';
import { JwtAuthGuard } from '../../modules/auth/guards/jwt-auth.guard';
import { CloudinaryService } from './cloudinary.service';
import { UploadController } from './upload.controller';

describe('UploadController', () => {
  const uploadFile = vi.fn();
  const png = Buffer.from('89504e470d0a1a0a0000000d', 'hex');
  let app: INestApplication;

  beforeAll(async () => {
    const module = await Test.createTestingModule({
      controllers: [UploadController],
      providers: [{ provide: CloudinaryService, useValue: { uploadFile } }],
    })
      .overrideGuard(JwtAuthGuard)
      .useValue({ canActivate: () => true })
      .compile();
    // Vitest không sinh decorator metadata nên gán thẳng dependency
    Object.assign(module.get(UploadController), { cloudinaryService: { uploadFile } });
    app = module.createNestApplication({ logger: false });
    app.useGlobalFilters(new AllExceptionsFilter());
    await app.init();
  });
  beforeEach(() => {
    uploadFile.mockReset().mockResolvedValue('https://example.com/a.png');
  });
  afterAll(() => app?.close());

  const send = (content: Buffer) =>
    request(app.getHttpServer())
      .post('/upload')
      .attach('file', content, { filename: 'a.png', contentType: 'image/png' });

  it('accepts a real image', async () => {
    await send(png).expect(200);
    expect(uploadFile).toHaveBeenCalledOnce();
  });

  it('accepts the advertised 5 MiB limit', async () => {
    await send(Buffer.concat([png, Buffer.alloc(5 * 1024 * 1024 - png.length)])).expect(200);
  });

  it('rejects disguised and oversized files before uploading', async () => {
    await send(Buffer.from('<script>alert(1)</script>')).expect(400);
    await send(Buffer.concat([png, Buffer.alloc(5 * 1024 * 1024 - png.length + 1)])).expect(413);
    expect(uploadFile).not.toHaveBeenCalled();
  });

  it('hides internal error details from the client', async () => {
    uploadFile.mockRejectedValue(new Error('C:\\secret\\path.js'));
    const { body } = await send(png).expect(500);
    expect(body.message).toBe('Internal server error');
  });
});
