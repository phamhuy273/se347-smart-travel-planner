import { describe, it, expect, vi } from 'vitest';
import { plainToInstance } from 'class-transformer';
import { validate } from 'class-validator';
import { BadRequestException } from '@nestjs/common';
import { TripsService } from './trips.service';
import { UpdateTripDto } from './dto/update-trip.dto';
import { PrismaService } from '../../prisma/prisma.service';

describe('Trip edits', () => {
  it('rejects blank titles and null required fields', async () => {
    const dto = plainToInstance(UpdateTripDto, { title: ' ', destination: null, start_date: null });
    expect((await validate(dto)).map(e => e.property).sort()).toEqual(['destination', 'start_date', 'title']);
  });

  const setup = () => {
    const trip = { owner_id: 'u', start_date: new Date('2026-12-01'), end_date: new Date('2026-12-04') };
    const tx = {
      $queryRaw: vi.fn(), $executeRaw: vi.fn(),
      trip: { findFirst: vi.fn().mockResolvedValue(trip), findUniqueOrThrow: vi.fn().mockResolvedValue(trip), update: vi.fn() },
      tripDay: { deleteMany: vi.fn(), createMany: vi.fn() },
      placeItem: { findMany: vi.fn().mockResolvedValue([{ id: 'p' }]),
        aggregate: vi.fn().mockResolvedValue({ _max: { order_index: 1000 } }), update: vi.fn() },
    };
    const db = { ...tx, $transaction: (fn: (client: typeof tx) => unknown) => fn(tx) };
    return { service: new TripsService(db as unknown as PrismaService), tx };
  };

  it('checks partial date edits against the other date', async () => {
    const { service } = setup();
    await expect(service.update('u', 't', { end_date: '2026-11-30' })).rejects.toThrow(BadRequestException);
  });

  it('keeps removed stops in the pool and aligns day dates after a change', async () => {
    const { service, tx } = setup();
    await service.update('u', 't', { start_date: '2026-12-03' });
    expect(tx.placeItem.update).toHaveBeenCalledWith({ where: { id: 'p' }, data: { trip_day_id: null, order_index: 2000 } });
    expect(tx.tripDay.deleteMany).toHaveBeenCalledWith({ where: { trip_id: 't', day_number: { gt: 2 } } });
    expect(tx.tripDay.createMany.mock.calls[0][0].data.map((d: {date: Date}) => d.date))
      .toEqual([new Date('2026-12-03'), new Date('2026-12-04')]);
  });
});
