import { beforeEach, describe, expect, it, vi } from 'vitest';
import { BadRequestException, ForbiddenException } from '@nestjs/common';
import { UserRole } from '@prisma/client';
import { CollabService } from './collab.service';

describe('CollabService', () => {
  let service: CollabService;
  let prisma: any;

  beforeEach(() => {
    prisma = {
      trip: { findFirst: vi.fn() },
      user: { findUnique: vi.fn() },
      tripMember: {
        findUnique: vi.fn(),
        findFirst: vi.fn(),
        create: vi.fn(),
        update: vi.fn(),
        delete: vi.fn(),
        upsert: vi.fn(),
      },
      tripInvite: {
        findMany: vi.fn(),
        findUnique: vi.fn(),
        findFirst: vi.fn(),
        create: vi.fn(),
        update: vi.fn(),
      },
    };
    service = new CollabService(prisma);
  });

  it('rejects inviting owner own email', async () => {
    prisma.trip.findFirst.mockResolvedValue({
      id: 'trip-1',
      owner_id: 'u1',
      owner: { email: 'owner@test.com' },
    });

    await expect(
      service.inviteMemberByEmail('trip-1', 'u1', { email: 'owner@test.com', role: UserRole.EDITOR }),
    ).rejects.toThrow(BadRequestException);
  });

  it('adds existing user directly as TripMember', async () => {
    prisma.trip.findFirst.mockResolvedValue({
      id: 'trip-1',
      owner_id: 'u1',
      owner: { email: 'owner@test.com' },
    });
    prisma.user.findUnique.mockResolvedValue({
      id: 'u2',
      email: 'friend@test.com',
      full_name: 'Friend',
      avatar_url: null,
    });
    prisma.tripMember.findUnique.mockResolvedValue(null);
    prisma.tripMember.create.mockResolvedValue({
      id: 'mem-1',
      user_id: 'u2',
      role: UserRole.EDITOR,
    });

    const res = await service.inviteMemberByEmail('trip-1', 'u1', {
      email: 'friend@test.com',
      role: UserRole.EDITOR,
    });

    expect(res.status).toBe('added');
    expect(prisma.tripMember.create).toHaveBeenCalled();
  });

  it('accepts valid invite link and upserts TripMember', async () => {
    prisma.tripInvite.findUnique.mockResolvedValue({
      id: 'inv-1',
      role: UserRole.EDITOR,
      email: null,
      is_active: true,
      expires_at: new Date(Date.now() + 86400000),
      trip: { id: 'trip-1', owner_id: 'u1', is_deleted: false, title: 'Da Lat' },
    });
    prisma.tripMember.upsert.mockResolvedValue({ id: 'mem-1' });

    const res = await service.acceptInvite('token-abc', 'u2');

    expect(res.trip_id).toBe('trip-1');
    expect(res.role).toBe(UserRole.EDITOR);
    expect(prisma.tripMember.upsert).toHaveBeenCalled();
  });

  it('forbids non-owner from removing another member', async () => {
    prisma.trip.findFirst.mockResolvedValue({ id: 'trip-1', owner_id: 'u1' });
    prisma.tripMember.findFirst.mockResolvedValue({ id: 'mem-2', trip_id: 'trip-1', user_id: 'u2' });

    await expect(service.removeMember('trip-1', 'mem-2', 'u3')).rejects.toThrow(ForbiddenException);
  });
});
