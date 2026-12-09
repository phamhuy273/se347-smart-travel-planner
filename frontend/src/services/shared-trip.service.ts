import { getPublicTrip, type PublicTripDetail } from './explore.service';
import type { SharedTripDay, SharedTripPlace } from '@/types/trip';

function toNumber(value: unknown) {
  if (typeof value !== 'number' && (typeof value !== 'string' || !value.trim())) return undefined;
  const number = Number(value);
  return Number.isFinite(number) ? number : undefined;
}

function getCoordinates(latitude: unknown, longitude: unknown): SharedTripPlace['coordinates'] {
  const lat = toNumber(latitude);
  const lng = toNumber(longitude);
  if (lat === undefined || lng === undefined || Math.abs(lat) > 90 || Math.abs(lng) > 180) return undefined;
  return [lng, lat];
}

export function mapPublicTripDays(itinerary: Pick<PublicTripDetail, 'days'>): SharedTripDay[] {
  if (!Array.isArray(itinerary?.days)) throw new Error('Lịch trình có định dạng không hợp lệ.');

  return itinerary.days.map((day, index) => {
    const places: SharedTripPlace[] = (day.place_items ?? day.places ?? [])
      .filter((place) => {
        const dayId = place.trip_day_id !== undefined ? place.trip_day_id : place.tripDayId;
        return dayId === undefined || dayId === day.id;
      })
      .map((place) => ({
        id: place.id,
        name: place.place_name || place.placeName || 'Địa điểm',
        address: place.formatted_address || place.formattedAddress,
        thumbnail: place.thumbnail_url || place.thumbnailUrl,
        category: place.category,
        startTime: place.start_time ?? place.startTime,
        durationMinutes: place.duration_minutes ?? place.durationMinutes,
        coordinates: getCoordinates(place.latitude, place.longitude),
        orderIndex: toNumber(place.order_index ?? place.orderIndex),
      }));
    if (places.every((place) => place.orderIndex !== undefined)) {
      places.sort((a, b) => (a.orderIndex ?? 0) - (b.orderIndex ?? 0));
    }
    return { id: day.id, number: day.day_number ?? day.dayNumber ?? index + 1, date: day.date, places };
  }).sort((a, b) => a.number - b.number);
}

export async function getSharedTripDays(id: string, signal: AbortSignal): Promise<SharedTripDay[]> {
  const trip = await getPublicTrip(id, { signal });
  return mapPublicTripDays(trip);
}
