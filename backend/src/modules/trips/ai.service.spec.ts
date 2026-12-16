import { afterEach, it, expect, vi } from 'vitest';
import { AiService } from './ai.service';
const input = {
  origin: 'Hà Nội',
  destination: 'Ninh Bình',
  startDate: '2027-01-01',
  days: 1,
  travelers: 2,
  budget: 5000000,
  interests: ['nature'],
  pace: 'balanced',
  intercity: 'car',
  local: 'motorbike',
};
const stop = {
  kind: 'poi',
  name: 'A',
  coordinates: [105, 21],
  arrival_time: '10:30',
  visit_minutes: 30,
};
const mock = (date = input.startDate, stops: unknown[] = [stop]) =>
  vi.stubGlobal(
    'fetch',
    vi.fn(async () =>
      Response.json({
        data_mode: 'fixture',
        status: 'complete',
        feasibility: 'feasible',
        warnings: [],
        validation: {
          violations: [
            { code: 'DAY_END_EXCEEDED', message: 'Quá giờ kết thúc.' },
          ],
        },
        days: [{ date, day_number: 1, stops }],
        budget: {
          missing_cost_ids: ['food'],
          known_subtotal_range_vnd: { lower: 100, upper: 200 },
        },
      }),
    ),
  );
afterEach(() => vi.unstubAllGlobals());
it('maps coordinates and excludes anchors and missing GPS', async () => {
  mock(undefined, [
    stop,
    { ...stop, kind: 'break' },
    { ...stop, coordinates: null },
  ]);
  const draft = await new AiService({} as any).preview('a', input);
  expect(draft.days[0].places).toMatchObject([
    { latitude: 21, longitude: 105 },
  ]);
  expect(draft.summary.visits).toHaveLength(1);
  expect(draft.summary.mode).toBe('fixture');
  expect(draft.summary.warnings).toContain('Quá giờ kết thúc.');
  expect(draft.summary.missing).toBe(1);
});
it('rejects incorrect dates and empty plans', async () => {
  const service = new AiService({} as any);
  mock('2027-01-02');
  await expect(service.preview('a', input)).rejects.toThrow();
  mock(undefined, []);
  await expect(service.preview('a', input)).rejects.toThrow();
});
it.each([429, 504])('handles %s', async (status) => {
  vi.stubGlobal('fetch', async () => new Response(null, { status }));
  await expect(new AiService({} as any).preview('a', input)).rejects.toThrow();
});
it('isolates drafts, shares concurrent saves and allows retry after rollback', async () => {
  mock();
  const tx = vi
    .fn()
    .mockRejectedValueOnce(new Error('rollback'))
    .mockResolvedValue({ id: 'saved' });
  const service = new AiService({
    $transaction: tx,
    tripAiPlan: { findFirst: async () => null },
  } as any);
  const { draftId } = await service.preview('a', input);
  await expect(service.apply('b', draftId)).rejects.toThrow();
  expect(tx).not.toHaveBeenCalled();
  await expect(service.apply('a', draftId)).rejects.toThrow('rollback');
  const results = await Promise.all([
    service.apply('a', draftId),
    service.apply('a', draftId),
  ]);
  expect(results[0]).toEqual(results[1]);
  expect(tx).toHaveBeenCalledTimes(2);
});
it('shows only available transport and flags fixture data before preview', async () => {
  vi.stubGlobal('fetch', async () =>
    Response.json({
      data_mode: 'fixture',
      supports_pace: false,
      supports_gemini_preferences: false,
      intercity_modes: [
        { mode: 'coach', capability: 'unavailable' },
        { mode: 'car', capability: 'supported' },
      ],
    }),
  );
  expect(await new AiService({} as any).capabilities()).toEqual({
    mode: 'fixture',
    pace: false,
    gemini: false,
    motorbike: false,
    intercity: ['car'],
  });
});
it('rejects infeasible drafts', async () => {
  mock();
  const fake = vi.mocked(fetch);
  const p = await (await fake('')).json();
  fake.mockResolvedValue(Response.json({ ...p, feasibility: 'infeasible' }));
  const service = new AiService({} as any);
  const draft = await service.preview('a', input);
  await expect(service.apply('a', draft.draftId)).rejects.toThrow('điều chỉnh');
});
it('requires ownership before loading a source request', async () => {
  const service = new AiService({
    trip: { findFirst: async () => null },
  } as any);
  await expect(service.history('a', 'b')).rejects.toThrow('Không tìm thấy');
  await expect(
    service.preview('a', { ...input, sourceTripId: 'b' }),
  ).rejects.toThrow('Không tìm thấy');
});

it('keeps separate provinces and ranks an exact province before homonyms', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () =>
      Response.json({
        data_mode: 'live',
        places: [
          { name: 'Binh Phuoc', province: 'Ca Mau' },
          { name: 'Binh Phuoc', province: 'Binh Phuoc' },
          { name: 'Binh Phuoc', province: 'Ca Mau' },
        ],
      }),
    ),
  );
  const rows = await new AiService({} as any).places('Bình Phước');
  expect(rows.map((r) => r.province)).toEqual(['Binh Phuoc', 'Ca Mau']);
});
it('preserves actionable ambiguity and sends a selected province', async () => {
  const suggestions = [
    {
      query: 'Binh Phuoc',
      province: 'Binh Phuoc',
      label: 'Binh Phuoc, Binh Phuoc',
    },
  ];
  const call = vi.fn(async () =>
    Response.json(
      {
        error: {
          code: 'LOCATION_AMBIGUOUS',
          details: { field: 'origin', suggestions },
        },
      },
      { status: 422 },
    ),
  );
  vi.stubGlobal('fetch', call);
  await expect(
    new AiService({} as any).preview('a', {
      ...input,
      origin: 'Bình Phước',
      destination: 'Sài Gòn',
      destinationProvince: 'Ho Chi Minh',
    }),
  ).rejects.toMatchObject({
    response: {
      code: 'LOCATION_AMBIGUOUS',
      field: 'origin',
      suggestions: [{ province: 'Binh Phuoc' }],
    },
  });
  expect(JSON.parse((call.mock.calls[0] as any)[1].body).destination).toEqual({
    query: 'Sài Gòn',
    province: 'Ho Chi Minh',
  });
});

it('explains resource caps separately from a provider outage', async () => {
  vi.stubGlobal('fetch', async () =>
    Response.json(
      { error: { code: 'RESOURCE_BUDGET_EXHAUSTED' } },
      { status: 503 },
    ),
  );
  await expect(new AiService({} as any).preview('a', input)).rejects.toThrow(
    'giới hạn',
  );
});
