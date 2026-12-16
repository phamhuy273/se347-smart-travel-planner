import { describe, expect, it, vi, beforeEach } from 'vitest';
import { ForbiddenException, NotFoundException, UnauthorizedException } from '@nestjs/common';
import { UserRole } from '@prisma/client';
import { WorkspaceRoleGuard } from './workspace-role.guard';

describe('WorkspaceRoleGuard', () => {
  let guard: WorkspaceRoleGuard;
  let reflectorMock: any;
  let prismaMock: any;
  let jwtServiceMock: any;
  let configServiceMock: any;

  const createContext = (req: any) =>
    ({
      getHandler: () => () => {},
      getClass: () => class {},
      switchToHttp: () => ({
        getRequest: () => req,
      }),
    }) as any;

  beforeEach(() => {
    reflectorMock = { getAllAndOverride: vi.fn() };
    prismaMock = {
      trip: { findFirst: vi.fn() },
      tripMember: { findUnique: vi.fn() },
      placeItem: { findUnique: vi.fn() },
    };
    jwtServiceMock = { verifyAsync: vi.fn() };
    configServiceMock = {
      getOrThrow: vi.fn((key: string) => (key === 'NODE_ENV' ? 'development' : 'test-secret')),
    };

    guard = new WorkspaceRoleGuard(reflectorMock, prismaMock, jwtServiceMock, configServiceMock);
  });

  it('rejects requests without Bearer token even when NODE_ENV=development', async () => {
    const req: any = { headers: {}, params: { tripId: 'trip-1' } };
    await expect(guard.canActivate(createContext(req))).rejects.toThrow(UnauthorizedException);
  });

  it('rejects Bearer dev and Bearer test bypass tokens', async () => {
    jwtServiceMock.verifyAsync.mockRejectedValue(new Error('invalid token'));
    const reqDev: any = { headers: { authorization: 'Bearer dev' }, params: { tripId: 'trip-1' } };
    const reqTest: any = { headers: { authorization: 'Bearer test' }, params: { tripId: 'trip-1' } };

    await expect(guard.canActivate(createContext(reqDev))).rejects.toThrow(UnauthorizedException);
    await expect(guard.canActivate(createContext(reqTest))).rejects.toThrow(UnauthorizedException);
  });

  it('allows trip OWNER and sets request.user.id and request.tripRole', async () => {
    jwtServiceMock.verifyAsync.mockResolvedValue({ sub: 'user-owner', email: 'owner@test.com' });
    reflectorMock.getAllAndOverride.mockReturnValue([UserRole.OWNER, UserRole.EDITOR]);
    prismaMock.trip.findFirst.mockResolvedValue({
      id: 'trip-1',
      owner_id: 'user-owner',
      visibility: 'PRIVATE',
    });

    const req: any = { headers: { authorization: 'Bearer valid-jwt' }, params: { tripId: 'trip-1' } };
    const allowed = await guard.canActivate(createContext(req));

    expect(allowed).toBe(true);
    expect(req.user.id).toBe('user-owner');
    expect(req.tripRole).toBe(UserRole.OWNER);
  });

  it('rejects VIEWER when endpoint requires OWNER or EDITOR, and allows when VIEWER is permitted', async () => {
    jwtServiceMock.verifyAsync.mockResolvedValue({ sub: 'user-viewer', email: 'v@test.com' });
    prismaMock.trip.findFirst.mockResolvedValue({
      id: 'trip-1',
      owner_id: 'user-owner',
      visibility: 'PRIVATE',
    });
    prismaMock.tripMember.findUnique.mockResolvedValue({ role: UserRole.VIEWER });

    reflectorMock.getAllAndOverride.mockReturnValue([UserRole.OWNER, UserRole.EDITOR]);
    const reqWrite: any = { headers: { authorization: 'Bearer valid-jwt' }, params: { tripId: 'trip-1' } };
    await expect(guard.canActivate(createContext(reqWrite))).rejects.toThrow(ForbiddenException);

    reflectorMock.getAllAndOverride.mockReturnValue([UserRole.OWNER, UserRole.EDITOR, UserRole.VIEWER]);
    const reqRead: any = { headers: { authorization: 'Bearer valid-jwt' }, params: { tripId: 'trip-1' } };
    await expect(guard.canActivate(createContext(reqRead))).resolves.toBe(true);
    expect(reqRead.tripRole).toBe(UserRole.VIEWER);
  });

  it('throws NotFoundException when trip is soft-deleted (findFirst returns null)', async () => {
    jwtServiceMock.verifyAsync.mockResolvedValue({ sub: 'user-owner', email: 'owner@test.com' });
    reflectorMock.getAllAndOverride.mockReturnValue([UserRole.OWNER]);
    prismaMock.trip.findFirst.mockResolvedValue(null);

    const req: any = { headers: { authorization: 'Bearer valid-jwt' }, params: { tripId: 'deleted-trip' } };
    await expect(guard.canActivate(createContext(req))).rejects.toThrow(NotFoundException);
    expect(prismaMock.trip.findFirst).toHaveBeenCalledWith(
      expect.objectContaining({
        where: { id: 'deleted-trip', is_deleted: false },
      }),
    );
  });
});
