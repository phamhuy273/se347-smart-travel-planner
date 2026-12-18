import apiClient, { type PublicTripReadOptions } from './api.client';
import type { PlaceItem, ReorderPlacePayload } from '@/types/planner.type';

interface ItineraryPlace extends Partial<PlaceItem> {
  id: string;
  trip_day_id?: string | null;
  place_name?: string;
  formatted_address?: string;
  thumbnail_url?: string;
  start_time?: string;
  duration_minutes?: number;
  order_index?: number | string;
}

interface TripItinerary {
  days?: Array<{
    id: string;
    day_number?: number;
    dayNumber?: number;
    date: string;
    place_items?: ItineraryPlace[];
    places?: ItineraryPlace[];
  }>;
}

export const placeService = {
  // 1. Fetch Full Itinerary (các ngày, địa điểm đã sắp xếp, kho lưu tạm)
  async getTripItinerary(tripId: string, options?: PublicTripReadOptions): Promise<TripItinerary> {
    const response = await apiClient.get<unknown, TripItinerary | { data: TripItinerary }>(
      `/trips/${encodeURIComponent(tripId)}/itinerary`, options,
    );
    return response && typeof response === 'object' && 'data' in response ? response.data : response;
  },

  // 2. Add place to trip day or unassigned pool
  async addPlace(tripId: string, placeData: Partial<PlaceItem>): Promise<PlaceItem> {
    const payload = {
      trip_day_id: placeData.tripDayId || null,
      place_name: placeData.placeName,
      formatted_address: placeData.formattedAddress,
      latitude: placeData.latitude,
      longitude: placeData.longitude,
      thumbnail_url: placeData.thumbnailUrl,
      category: placeData.category,
      start_time: placeData.startTime,
      duration_minutes: placeData.durationMinutes,
      notes: placeData.notes,
    };
    const response: any = await apiClient.post(`/trips/${tripId}/places`, payload);
    return response?.data || response;
  },

  // 3. Update Place Details
  async updatePlace(placeId: string, updates: Partial<PlaceItem>): Promise<PlaceItem> {
    const payload: Record<string, any> = {};
    if (updates.startTime !== undefined) payload.start_time = updates.startTime;
    if (updates.durationMinutes !== undefined) payload.duration_minutes = updates.durationMinutes;
    if (updates.notes !== undefined) payload.notes = updates.notes;
    if (updates.category !== undefined) payload.category = updates.category;

    const response: any = await apiClient.patch(`/places/${placeId}`, payload);
    return response?.data || response;
  },

  // 4. Reorder place (PATCH Fractional Indexing O(1))
  async reorderPlace(placeId: string, payload: ReorderPlacePayload): Promise<any> {
    const response: any = await apiClient.patch(`/places/${placeId}/reorder`, payload);
    return response?.data || response;
  },

  // 5. Delete place
  async deletePlace(placeId: string): Promise<void> {
    await apiClient.delete(`/places/${placeId}`);
  },
};
