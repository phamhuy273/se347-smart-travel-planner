import { BadRequestException } from '@nestjs/common';
import { describe, expect, it, vi } from 'vitest';
import { PrismaService } from '../../prisma/prisma.service';
import { TripsService } from './trips.service';

describe('TripsService date validation', () => {
  const trip = {
    id: 'trip-1',
    owner_id: 'user-1',
    start_date: new Date('2027-01-15'),
    end_date: new Date('2027-01-17'),
  };

  const setup = () => {
    const prisma = {
      $transaction: vi.fn(),
      trip: { findFirst: vi.fn().mockResolvedValue(trip), update: vi.fn() },
    };
    return { prisma, service: new TripsService(prisma as unknown as PrismaService) };
  };

  it('rejects a date that would roll over into the next month', async () => {
    const { prisma, service } = setup();
    await expect(service.create(trip.owner_id, {
      title: 'Trip',
      destination: 'Da Lat',
      start_date: '2027-02-30',
      end_date: '2027-03-04',
    })).rejects.toBeInstanceOf(BadRequestException);
    expect(prisma.$transaction).not.toHaveBeenCalled();
  });

  it.each([
    { end_date: '2027-01-14' },
    { start_date: '2027-01-18' },
    { end_date: '2028-01-15' },
    { end_date: '2027-02-29' },
  ])('rejects invalid dates in a partial update: %j', async (dates) => {
    const { prisma, service } = setup();
    await expect(service.update(trip.owner_id, trip.id, dates)).rejects.toBeInstanceOf(BadRequestException);
    expect(prisma.trip.update).not.toHaveBeenCalled();
  });
});
