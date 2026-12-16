import { describe, it, expect, vi } from 'vitest';
import { AuthService } from './auth.service';
import { ConflictException, UnauthorizedException, NotFoundException, BadRequestException } from '@nestjs/common';
import * as bcrypt from 'bcrypt';

describe('AuthService', () => {
  const mockPrisma = {
    user: {
      findUnique: vi.fn(),
      findFirst: vi.fn(),
      create: vi.fn(),
      update: vi.fn(),
    },
    refreshToken: {
      create: vi.fn().mockResolvedValue({ id: 'rt-1' }),
      findFirst: vi.fn(),
      update: vi.fn().mockResolvedValue({ id: 'rt-1', is_revoked: true }),
      updateMany: vi.fn().mockResolvedValue({ count: 1 }),
    },
  };

  const mockJwt = {
    signAsync: vi.fn().mockResolvedValue('mock-token'),
  };

  const service = new AuthService(mockPrisma as any, mockJwt as any);

  it('should throw ConflictException if registering with existing verified email', async () => {
    mockPrisma.user.findUnique.mockResolvedValueOnce({
      id: '1',
      email: 'existing@test.com',
      is_verified: true,
    });

    await expect(
      service.register({
        email: 'existing@test.com',
        password: 'Password@123',
        full_name: 'Test',
      }),
    ).rejects.toThrow(ConflictException);
  });

  it('should update and resend verification email if registering with unverified email', async () => {
    mockPrisma.user.findUnique.mockResolvedValueOnce({
      id: '1',
      email: 'unverified@test.com',
      is_verified: false,
    });
    mockPrisma.user.update.mockResolvedValueOnce({
      id: '1',
      email: 'unverified@test.com',
    });

    const result = await service.register({
      email: 'unverified@test.com',
      password: 'password123',
      full_name: 'Test Updated',
    });

    expect(result.requiresVerification).toBe(true);
    expect(result.email).toBe('unverified@test.com');
  });

  it('should throw UnauthorizedException if login password does not match', async () => {
    const hashed = await bcrypt.hash('correct-password', 10);
    mockPrisma.user.findUnique.mockResolvedValueOnce({
      id: '1',
      email: 'user@test.com',
      password_hash: hashed,
      is_verified: true,
    });

    await expect(
      service.login({
        email: 'user@test.com',
        password: 'wrong-password',
      }),
    ).rejects.toThrow(UnauthorizedException);
  });

  it('should throw UnauthorizedException if user email is not verified', async () => {
    const hashed = await bcrypt.hash('secret123', 10);
    mockPrisma.user.findUnique.mockResolvedValueOnce({
      id: 'user-123',
      email: 'user@test.com',
      password_hash: hashed,
      full_name: 'Wanderer',
      is_verified: false,
    });

    await expect(
      service.login({
        email: 'user@test.com',
        password: 'secret123',
      }),
    ).rejects.toThrow(UnauthorizedException);
  });

  it('should successfully login and return access token and create refresh token', async () => {
    const hashed = await bcrypt.hash('secret123', 10);
    mockPrisma.user.findUnique.mockResolvedValueOnce({
      id: 'user-123',
      email: 'user@test.com',
      password_hash: hashed,
      full_name: 'Wanderer',
      is_verified: true,
    });

    const result = await service.login({
      email: 'user@test.com',
      password: 'secret123',
    });

    expect(result.accessToken).toBe('mock-token');
    expect(result.user.email).toBe('user@test.com');
    expect(mockPrisma.refreshToken.create).toHaveBeenCalled();
  });

  it('should authenticate via Google Login and return token', async () => {
    (mockPrisma.user as any).findFirst = vi.fn().mockResolvedValueOnce(null);
    (mockPrisma.user as any).create = vi.fn().mockResolvedValueOnce({
      id: 'google-user-1',
      email: 'dev@gmail.com',
      full_name: 'Google User',
      google_id: 'mock_gid_dev@gmail.com',
      is_verified: true,
    });

    const result = await service.googleLogin({
      credential: 'mock:dev',
      email: 'dev@gmail.com',
      full_name: 'Google User',
    });

    expect(result.accessToken).toBe('mock-token');
    expect(result.user.email).toBe('dev@gmail.com');
  });

  it('should refresh token successfully when valid refresh token is provided', async () => {
    mockPrisma.refreshToken.findFirst.mockResolvedValueOnce({
      id: 'rt-old',
      user_id: 'user-123',
      is_revoked: false,
      expires_at: new Date(Date.now() + 1000 * 60 * 60), // not expired
      user: {
        id: 'user-123',
        email: 'user@test.com',
        full_name: 'Wanderer',
      },
    });

    const result = await service.refreshToken('valid-token-string');
    expect(result.accessToken).toBe('mock-token');
    expect(mockPrisma.refreshToken.update).toHaveBeenCalledWith(
      expect.objectContaining({
        where: { id: 'rt-old' },
        data: { is_revoked: true },
      }),
    );
  });

  it('should throw UnauthorizedException when refreshing with missing or invalid token', async () => {
    await expect(service.refreshToken(undefined)).rejects.toThrow(UnauthorizedException);

    mockPrisma.refreshToken.findFirst.mockResolvedValueOnce(null);
    await expect(service.refreshToken('invalid-token')).rejects.toThrow(UnauthorizedException);
  });

  it('should logout and revoke token in database', async () => {
    const result = await service.logout('some-token-to-revoke');
    expect(result.message).toBe('Đăng xuất thành công');
    expect(mockPrisma.refreshToken.updateMany).toHaveBeenCalled();
  });

  it('should generate OTP on forgotPassword', async () => {
    mockPrisma.user.findUnique.mockResolvedValueOnce({
      id: 'user-1',
      email: 'forgot@test.com',
    });
    (mockPrisma.user as any).update = vi.fn().mockResolvedValueOnce({});

    const result = await service.forgotPassword({ email: 'forgot@test.com' });
    expect(result.message).toContain('Mã xác thực OTP');
    expect(result.isEmailSent).toBeDefined();
  });

  it('should throw NotFoundException on forgotPassword if email does not exist', async () => {
    mockPrisma.user.findUnique.mockResolvedValueOnce(null);

    await expect(
      service.forgotPassword({ email: 'nonexistent@test.com' }),
    ).rejects.toThrow(NotFoundException);
  });

  it('should reject mock: Google credential when mock auth env flags are disabled', async () => {
    const prevVitest = process.env.VITEST;
    const prevNodeEnv = process.env.NODE_ENV;
    const prevAllowMock = process.env.ALLOW_MOCK_GOOGLE_AUTH;
    delete process.env.VITEST;
    process.env.NODE_ENV = 'development';
    delete process.env.ALLOW_MOCK_GOOGLE_AUTH;

    try {
      await expect(
        service.googleLogin({
          credential: 'mock:attacker',
          email: 'victim@test.com',
        }),
      ).rejects.toThrow(UnauthorizedException);
    } finally {
      if (prevVitest !== undefined) process.env.VITEST = prevVitest;
      else delete process.env.VITEST;
      if (prevNodeEnv !== undefined) process.env.NODE_ENV = prevNodeEnv;
      else delete process.env.NODE_ENV;
      if (prevAllowMock !== undefined) process.env.ALLOW_MOCK_GOOGLE_AUTH = prevAllowMock;
    }
  });

  it('should update user profile cleanly', async () => {
    mockPrisma.user.update.mockResolvedValueOnce({
      id: 'user-1',
      email: 'user@test.com',
      full_name: 'Huy Updated',
      bio: 'Thich du lich',
      phone_number: '0901234567',
      avatar_url: null,
      is_verified: true,
    });

    const result = await service.updateProfile('user-1', {
      full_name: ' Huy Updated ',
      bio: ' Thich du lich ',
      phone_number: '0901234567',
    });

    expect(result.full_name).toBe('Huy Updated');
    expect(mockPrisma.user.update).toHaveBeenCalled();
  });

  it('should change password when current password matches and revoke refresh tokens', async () => {
    const hashed = await bcrypt.hash('OldPass@123', 10);
    mockPrisma.user.findUnique.mockResolvedValueOnce({
      id: 'user-1',
      password_hash: hashed,
    });
    (mockPrisma as any).$transaction = vi.fn().mockResolvedValueOnce([{}, { count: 1 }]);

    const res = await service.changePassword('user-1', {
      current_password: 'OldPass@123',
      new_password: 'NewPass@456',
    });

    expect(res.message).toContain('Đổi mật khẩu thành công');
    expect((mockPrisma as any).$transaction).toHaveBeenCalled();
  });

  it('should reject changePassword for Google-only users without password_hash', async () => {
    mockPrisma.user.findUnique.mockResolvedValueOnce({
      id: 'user-google',
      password_hash: null,
    });

    await expect(
      service.changePassword('user-google', {
        current_password: 'Any',
        new_password: 'NewPass@456',
      }),
    ).rejects.toThrow(BadRequestException);
  });

  it('should revoke refresh tokens on resetPassword', async () => {
    const otpHash = await bcrypt.hash('123456', 10);
    mockPrisma.user.findUnique.mockResolvedValueOnce({
      id: 'user-1',
      email: 'reset@test.com',
      verify_token: otpHash,
      verify_token_expires_at: new Date(Date.now() + 100000),
    });
    mockPrisma.user.update.mockResolvedValueOnce({});
    mockPrisma.refreshToken.updateMany.mockClear();

    const res = await service.resetPassword({
      email: 'reset@test.com',
      otp: '123456',
      new_password: 'NewPass@456',
    });

    expect(res.message).toContain('Đặt lại mật khẩu thành công');
    expect(mockPrisma.refreshToken.updateMany).toHaveBeenCalledWith({
      where: { user_id: 'user-1', is_revoked: false },
      data: { is_revoked: true },
    });
  });
});
