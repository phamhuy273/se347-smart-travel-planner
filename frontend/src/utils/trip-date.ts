import type { Trip } from '@/types/trip';

export function formatTripDate(value: string) {
  if (!value) return '';
  const [year, month, day] = value.split('-').map(Number);
  return new Intl.DateTimeFormat('vi-VN', { day: '2-digit', month: '2-digit', year: 'numeric' }).format(
    new Date(year, month - 1, day),
  );
}

export function getTripDays(startDate: string, endDate: string) {
  if (!startDate || !endDate || endDate < startDate) return [];
  const start = new Date(`${startDate}T00:00:00`);
  const end = new Date(`${endDate}T00:00:00`);
  const days: Date[] = [];
  for (
    let current = start;
    current <= end;
    current = new Date(current.getFullYear(), current.getMonth(), current.getDate() + 1)
  ) {
    days.push(current);
  }
  return days;
}
export function getTripDayCount(startDate: string, endDate: string) {
  const start = Date.parse(startDate.slice(0, 10));
  const end = Date.parse(endDate.slice(0, 10));
  return Number.isFinite(start) && Number.isFinite(end) && end >= start
    ? (end - start) / 86_400_000 + 1
    : 0;
}

export function getDisplayedTripDayCount(trip: Trip): number | undefined {
  return trip._count?.days ?? trip.days?.length ??
    (getTripDayCount(trip.start_date ?? '', trip.end_date ?? '') || undefined);
}
