import {
  BadGatewayException,
  BadRequestException,
  Injectable,
  NotFoundException,
  ServiceUnavailableException,
} from '@nestjs/common';
import { randomUUID } from 'node:crypto';
import { PlaceCategory } from '@prisma/client';
import { PrismaService } from '../../prisma/prisma.service';
import { PlanInput } from './ai.dto';

const fold = (s: string) =>
  s
    .normalize('NFD')
    .replace(/\p{M}/gu, '')
    .toLowerCase()
    .replace(/đ/g, 'd')
    .trim();
function suggestions(rows: unknown, search: string) {
  const seen = new Set<string>();
  if (!Array.isArray(rows)) return [];
  const choices: { query: string; province: string; label: string }[] = [];
  for (const row of rows) {
    const query = row?.query ?? row?.name,
      province = row?.province;
    if (
      typeof query !== 'string' ||
      typeof province !== 'string' ||
      query.length > 120 ||
      province.length > 120 ||
      query.trim().length < 2 ||
      province.trim().length < 2
    )
      continue;
    const key = fold(query) + '|' + fold(province);
    if (seen.has(key)) continue;
    seen.add(key);
    choices.push({
      query,
      province,
      label: fold(query) === fold(province) ? query : query + ', ' + province,
    });
  }
  const score = (c: (typeof choices)[number]) =>
    Number(fold(c.query) === fold(search)) * 2 +
    Number(fold(c.province) === fold(search));
  return choices.sort((a, b) => score(b) - score(a)).slice(0, 10);
}

function normalize(plan: any, input: PlanInput) {
  const invalid = new BadGatewayException(
    'Lịch trả về không hợp lệ. Hãy thử lại.',
  );
  if (plan?.status === 'no_data')
    throw new BadRequestException('Chưa có dữ liệu cho tuyến này.');
  if (
    !['live', 'fixture'].includes(plan?.data_mode) ||
    !['partial', 'complete'].includes(plan.status) ||
    !['feasible', 'unverified', 'infeasible'].includes(plan.feasibility) ||
    !Array.isArray(plan.days) ||
    plan.days.length !== input.days
  )
    throw invalid;
  if (plan.data_mode === 'fixture' && process.env.NODE_ENV === 'production')
    throw new ServiceUnavailableException('Chưa bật dữ liệu thực.');
  let skipped = 0;
  const visits: {
    name: string;
    day: number;
    notes: string;
    url: string | null;
    source: string | null;
  }[] = [];
  const scooter = plan.days.some((day) =>
    day?.legs?.some((leg) => leg.source_ids?.includes('S-VALHALLA-SCOOTER')),
  );

  const days = Array.from({ length: input.days }, (_, i) => {
    const day = plan.days[i];
    const date = new Date(Date.parse(input.startDate) + i * 86400000)
      .toISOString()
      .slice(0, 10);
    if (
      day?.day_number !== i + 1 ||
      day.date !== date ||
      !Array.isArray(day.stops)
    )
      throw invalid;
    const places = day.stops
      .filter((s) => s?.kind === 'poi')
      .flatMap((s) => {
        const [longitude, latitude] = Array.isArray(s.coordinates)
          ? s.coordinates
          : [];
        if (
          !Number.isFinite(latitude) ||
          Math.abs(latitude) > 90 ||
          !Number.isFinite(longitude) ||
          Math.abs(longitude) > 180 ||
          typeof s.name !== 'string' ||
          !s.name.trim()
        ) {
          skipped++;
          return [];
        }
        const info = s.visitor_info;
        const hours = info?.hours
          ? 'Giờ công bố ' + info.hours
          : s.opening_hours
            ? 'Giờ tham khảo ' + s.opening_hours
            : 'Chưa rõ giờ mở cửa';
        const ticket =
          Number.isSafeInteger(info?.price) && info.price >= 0
            ? 'Vé phổ thông ' + info.price.toLocaleString('vi-VN') + ' ₫/người'
            : ['meal', 'cafe'].includes(s.purpose)
              ? ''
              : 'Chưa xác minh giá vé';
        const notes = [hours, ticket].filter(Boolean).join(' · ');
        const url =
          typeof info?.url === 'string' && info.url.startsWith('https://')
            ? info.url
            : null;
        const source = url ? info.label + ' · đối chiếu ' + info.checked : null;
        visits.push({ name: s.name, day: i + 1, notes, url, source });
        return [
          {
            notes: [notes, source, url].filter(Boolean).join('\n'),
            longitude,
            latitude,
            place_name: s.name.trim().slice(0, 255) as string,
            start_time: /^([01]\d|2[0-3]):[0-5]\d$/.test(s.arrival_time)
              ? String(s.arrival_time)
              : null,
            duration_minutes:
              Number.isInteger(s.visit_minutes) &&
              s.visit_minutes > 0 &&
              s.visit_minutes <= 1440
                ? Number(s.visit_minutes)
                : null,
            category: ['meal', 'cafe'].includes(s.purpose)
              ? PlaceCategory.RESTAURANT
              : PlaceCategory.ATTRACTION,
          },
        ];
      });
    return { date, places };
  });
  if (!days.some((d) => d.places.length))
    throw new BadRequestException('Không có địa điểm đủ thông tin để lưu.');
  const budget = plan.budget;
  const summary = {
    visits,
    scooter,
    preferences: (plan.explanations ?? [])
      .filter((e) => /^E-(PREFERENCES|WISH-)/.test(e.explanation_id))
      .map((e) => String(e.text)),
    mode: plan.data_mode,
    status: plan.status,
    feasibility: plan.feasibility,
    skipped,
    modelCalls: plan.resource_usage?.model_calls ?? 0,
    warnings: Array.from(
      new Set<string>(
        [
          ...(plan.warnings ?? []),
          ...(plan.validation?.violations ?? []).filter(
            (v) => v.code !== 'BUDGET_EXCEEDED' || !budget?.total_range_vnd,
          ),
        ].map((w) => String(w.message)),
      ),
    ),
    total: budget?.total_range_vnd ?? null,
    known: budget?.known_subtotal_range_vnd ?? null,
    missing: budget?.missing_cost_ids?.length ?? 0,
    within: budget?.within_budget ?? null,
  };
  return { days, summary };
}
type Draft = ReturnType<typeof normalize> & {
  user: string;
  expires: number;
  input: PlanInput;
  series: string;
  saving?: Promise<{ id: string }>;
};

@Injectable()
export class AiService {
  private readonly drafts = new Map<string, Draft>();
  constructor(private readonly db: PrismaService) {}
  private async owned(user: string, id: string) {
    const trip = await this.db.trip.findFirst({
      where: { id, owner_id: user, is_deleted: false },
      select: { ai_plan: true },
    });
    if (!trip) throw new NotFoundException('Không tìm thấy chuyến đi.');
    return trip.ai_plan;
  }
  async history(user: string, id: string) {
    const current = await this.owned(user, id);
    const versions = await this.db.tripAiPlan.findMany({
      where: {
        series_id: current?.series_id ?? id,
        trip: { owner_id: user, is_deleted: false },
      },
      orderBy: { created_at: 'desc' },
      select: {
        created_at: true,
        trip_id: true,
        trip: { select: { title: true } },
      },
    });
    return { request: current?.request, summary: current?.summary, versions };
  }
  async places(q: string) {
    const url = process.env.AI_SERVICE_URL || 'http://127.0.0.1:8000';
    try {
      const response = await fetch(
        url +
          '/api/v2/places/search?' +
          new URLSearchParams({ q: q.trim(), limit: '10' }),
        { signal: AbortSignal.timeout(9000) },
      );
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (process.env.NODE_ENV === 'production' && data.data_mode !== 'live')
        throw new Error();
      return suggestions(data.places, q);
    } catch {
      throw new ServiceUnavailableException(
        'Chưa tải được gợi ý. Bạn có thể nhập địa danh và thử xem trước.',
      );
    }
  }

  async capabilities() {
    try {
      const url = process.env.AI_SERVICE_URL || 'http://127.0.0.1:8000';
      const response = await fetch(url + '/api/v2/capabilities', {
        signal: AbortSignal.timeout(5000),
      });
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (process.env.NODE_ENV === 'production' && data.data_mode !== 'live')
        throw new Error();
      return {
        mode: data.data_mode,
        pace: data.supports_pace,
        gemini: data.supports_gemini_preferences,
        motorbike: data.intercity_modes.some(
          (item) =>
            item.mode === 'motorbike' && item.capability === 'supported',
        ),
        intercity: data.intercity_modes
          .filter((item) => item.capability !== 'unavailable')
          .map((item) => item.mode),
      };
    } catch {
      throw new ServiceUnavailableException('Chưa kết nối được VietRoute.');
    }
  }
  async preview(user: string, input: PlanInput) {
    const source = input.sourceTripId;
    const series = source
      ? ((await this.owned(user, source))?.series_id ?? source)
      : randomUUID();
    const url = process.env.AI_SERVICE_URL || 'http://127.0.0.1:8000';
    const signal = AbortSignal.timeout(95000);
    let plan;
    try {
      const response = await fetch(url + '/api/v2/plans', {
        method: 'POST',
        signal,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          origin: {
            query: input.origin.trim(),
            province: input.originProvince?.trim() || undefined,
          },
          destination: {
            query: input.destination.trim(),
            province: input.destinationProvince?.trim() || undefined,
          },
          start_date: input.startDate,
          days: input.days,
          travelers: input.travelers,
          budget_vnd: input.budget,
          interests: input.interests,
          pace: input.pace,
          transport: {
            intercity: { preference: input.intercity },
            local: { preference: input.local },
          },
          constraints: {
            day_start: '08:00',
            day_end: '18:00',
            max_daily_travel_minutes: 360,
            transfer_buffer_minutes: 15,
            min_break_minutes_per_day: 60,
          },
          preference_note: input.note?.trim() || null,
          interpret_with_gemini: !!input.note?.trim(),
        }),
      });
      if (response.status === 422 || response.status === 400) {
        const issue = (await response.json().catch(() => null))?.error;
        const field = issue?.details?.field;
        if (
          issue?.code === 'LOCATION_AMBIGUOUS' &&
          (field === 'origin' || field === 'destination')
        ) {
          const choices = suggestions(
            issue.details.suggestions,
            field === 'origin' ? input.origin : input.destination,
          );
          const name = field === 'origin' ? 'Nơi khởi hành' : 'Điểm đến';
          throw new BadRequestException({
            code: 'LOCATION_AMBIGUOUS',
            field,
            suggestions: choices,
            message: choices.length
              ? name + ' chưa rõ. Hãy chọn địa danh đúng trong danh sách.'
              : 'Không tìm thấy ' +
                name.toLowerCase() +
                '. Hãy nhập lại tên thành phố hoặc tỉnh.',
          });
        }
        throw new BadRequestException(
          issue?.code === 'OUTSIDE_VIETNAM'
            ? 'Chỉ hỗ trợ các địa điểm tại Việt Nam.'
            : 'Kiểm tra địa danh và yêu cầu. Chỉ dùng địa điểm công cộng, không ghi thông tin cá nhân.',
        );
      }
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        if (body?.error?.code === 'RESOURCE_BUDGET_EXHAUSTED')
          throw new ServiceUnavailableException(
            'Đã chạm giới hạn tra cứu cho một lần lập lịch. Hãy thử ít ngày hơn hoặc chia hành trình thành hai phần.',
          );
        if (response.status === 504)
          throw new ServiceUnavailableException(
            'Tra cứu tuyến đường quá thời gian chờ. Vui lòng thử lại.',
          );
        if (body?.error?.code === 'PROVIDER_QUOTA_EXHAUSTED')
          throw new ServiceUnavailableException(
            body.error.retryable === false
              ? 'Dịch vụ lập lịch đã hết hạn mức hôm nay.'
              : 'Dịch vụ lập lịch đã chạm hạn mức. Vui lòng thử lại sau.',
          );
        throw new Error();
      }
      plan = await response.json();
    } catch (e) {
      if (
        e instanceof BadRequestException ||
        e instanceof ServiceUnavailableException
      )
        throw e;
      throw new ServiceUnavailableException(
        signal.aborted
          ? 'Quá thời gian chờ lập lịch.'
          : 'VietRoute đang bận hoặc chưa sẵn sàng. Hãy thử lại sau.',
      );
    }
    const result = normalize(plan, input);
    const draftId = randomUUID();
    for (const [key, d] of this.drafts)
      if (d.expires <= Date.now()) this.drafts.delete(key);
    if (this.drafts.size >= 500)
      this.drafts.delete(this.drafts.keys().next().value);
    this.drafts.set(draftId, {
      ...result,
      user,
      series,
      input,
      expires: Date.now() + 900000,
    });
    return { draftId, ...result };
  }
  async apply(user: string, draftId: string) {
    const draft = this.drafts.get(draftId);
    if (!draft || draft.user !== user || draft.expires <= Date.now()) {
      const saved = await this.db.tripAiPlan.findFirst({
        where: {
          draft_id: draftId,
          trip: { owner_id: user, is_deleted: false },
        },
        select: { trip_id: true },
      });
      if (saved) return { id: saved.trip_id };
      throw new NotFoundException(
        'Bản nháp không tồn tại hoặc đã hết hạn. Hãy xem trước lại.',
      );
    }
    const { input, summary, days, series } = draft;
    if (summary.feasibility === 'infeasible')
      throw new BadRequestException('Cần điều chỉnh lịch trước khi lưu.');
    if (!draft.saving)
      draft.saving = this.db
        .$transaction(async (tx) => {
          const trip = await tx.trip.create({
            data: {
              owner_id: user,
              title:
                (summary.mode === 'fixture' ? '[Mẫu] ' : '') +
                input.destination +
                ' · ' +
                input.days +
                ' ngày',
              destination: input.destination,
              visibility: 'PRIVATE',
              start_date: new Date(days[0].date),
              end_date: new Date(days[days.length - 1].date),
              ai_plan: {
                create: {
                  draft_id: draftId,
                  series_id: series,
                  request: { ...input },
                  summary,
                },
              },
            },
            select: { id: true },
          });
          for (const [i, d] of days.entries()) {
            const day = await tx.tripDay.create({
              data: {
                trip_id: trip.id,
                date: new Date(d.date),
                day_number: i + 1,
              },
            });
            if (d.places.length)
              await tx.placeItem.createMany({
                data: d.places.map((p, j) => ({
                  ...p,
                  trip_id: trip.id,
                  trip_day_id: day.id,
                  order_index: j + 1,
                })),
              });
          }
          return trip;
        })
        .catch((e) => {
          draft.saving = undefined;
          throw e;
        });
    return draft.saving;
  }
}
