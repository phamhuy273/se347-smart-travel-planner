import apiClient, { type PublicTripReadOptions } from './api.client';
import axios from 'axios';
import type { PlaceItem, SearchPlaceResult, ReorderPlacePayload } from '@/types/planner.type';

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

  // 2. Search places via Mapbox / Backend with AbortSignal support
  async searchPlaces(query: string, signal?: AbortSignal): Promise<SearchPlaceResult[]> {
    if (!query.trim()) return [];
    try {
      const response: any = await apiClient.get('/places/search', {
        params: { q: query },
        signal,
      });
      return response?.data || response;
    } catch (err: any) {
      if (axios.isCancel(err) || err.name === 'CanceledError' || err.name === 'AbortError') {
        throw err;
      }
      return [];
    }
  },

  // 3. Add place to trip day or unassigned pool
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

  // 4. Update Place Details
  async updatePlace(placeId: string, updates: Partial<PlaceItem>): Promise<PlaceItem> {
    const payload: Record<string, any> = {};
    if (updates.placeName !== undefined && updates.placeName.trim()) {
      payload.place_name = updates.placeName.trim();
    }
    if (updates.thumbnailUrl !== undefined) {
      const trimmedUrl = updates.thumbnailUrl.trim();
      if (/^https?:\/\/.+/i.test(trimmedUrl)) {
        payload.thumbnail_url = trimmedUrl;
      }
    }
    if (updates.startTime !== undefined) payload.start_time = updates.startTime;
    if (updates.durationMinutes !== undefined) payload.duration_minutes = updates.durationMinutes;
    if (updates.notes !== undefined) payload.notes = updates.notes;
    if (updates.category !== undefined) payload.category = updates.category;

    const response: any = await apiClient.patch(`/places/${placeId}`, payload);
    return response?.data || response;
  },

  // 5. Reorder place (PATCH Fractional Indexing O(1))
  async reorderPlace(placeId: string, payload: ReorderPlacePayload): Promise<any> {
    const response: any = await apiClient.patch(`/places/${placeId}/reorder`, payload);
    return response?.data || response;
  },

  // 6. Delete place
  async deletePlace(placeId: string): Promise<void> {
    await apiClient.delete(`/places/${placeId}`);
  },
};
