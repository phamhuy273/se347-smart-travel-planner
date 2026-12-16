import apiClient from './api.client';
import axios from 'axios';
import type { PlaceCategory, PlaceItem, SearchPlaceResult, ReorderPlacePayload } from '@/types/planner.type';

const normalizeCategory = (category?: PlaceCategory): 'ATTRACTION' | 'RESTAURANT' | 'HOTEL' | 'TRANSPORT' | 'OTHER' | undefined => {
  if (!category) return undefined;
  if (category === 'FOOD') return 'RESTAURANT';
  if (category === 'SIGHTSEEING') return 'ATTRACTION';
  return category;
};

const isValidHttpUrl = (value?: string): boolean => Boolean(value && /^https?:\/\/.+/i.test(value.trim()));
const isValidTime = (value?: string): boolean => Boolean(value && /^([01]\d|2[0-3]):([0-5]\d)$/.test(value.trim()));

export const placeService = {
  // 1. Fetch Full Itinerary (các ngày, địa điểm đã sắp xếp, kho lưu tạm)
  async getTripItinerary(tripId: string) {
    const response: any = await apiClient.get(`/trips/${tripId}/itinerary`);
    return response?.data || response;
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
    const payload: Record<string, any> = {
      trip_day_id: placeData.tripDayId || null,
      place_name: placeData.placeName?.trim(),
      latitude: Number(placeData.latitude),
      longitude: Number(placeData.longitude),
    };

    if (placeData.formattedAddress?.trim()) {
      payload.formatted_address = placeData.formattedAddress.trim();
    }
    if (isValidHttpUrl(placeData.thumbnailUrl)) {
      payload.thumbnail_url = placeData.thumbnailUrl!.trim();
    }
    const normalizedCat = normalizeCategory(placeData.category);
    if (normalizedCat) {
      payload.category = normalizedCat;
    }
    if (isValidTime(placeData.startTime)) {
      payload.start_time = placeData.startTime!.trim();
    }
    if (
      placeData.durationMinutes !== undefined &&
      placeData.durationMinutes !== null &&
      Number.isInteger(Number(placeData.durationMinutes)) &&
      Number(placeData.durationMinutes) >= 1
    ) {
      payload.duration_minutes = Number(placeData.durationMinutes);
    }
    if (placeData.notes?.trim()) {
      payload.notes = placeData.notes.trim();
    }

    const response: any = await apiClient.post(`/trips/${tripId}/places`, payload);
    return response?.data || response;
  },

  // 4. Update Place Details
  async updatePlace(placeId: string, updates: Partial<PlaceItem>): Promise<PlaceItem> {
    const payload: Record<string, any> = {};
    if (isValidTime(updates.startTime)) {
      payload.start_time = updates.startTime!.trim();
    }
    if (
      updates.durationMinutes !== undefined &&
      updates.durationMinutes !== null &&
      Number.isInteger(Number(updates.durationMinutes)) &&
      Number(updates.durationMinutes) >= 1
    ) {
      payload.duration_minutes = Number(updates.durationMinutes);
    }
    if (updates.notes !== undefined) {
      payload.notes = updates.notes;
    }
    const normalizedCat = normalizeCategory(updates.category);
    if (normalizedCat) {
      payload.category = normalizedCat;
    }

    const response: any = await apiClient.patch(`/places/${placeId}`, payload);
    return response?.data || response;
  },

  // 5. Reorder place (PATCH Fractional Indexing O(1))
  async reorderPlace(placeId: string, payload: ReorderPlacePayload): Promise<any> {
    const response: any = await apiClient.patch(`/places/${placeId}/reorder`, payload);
    return response?.data || response;
  },

  // 5b. Batch reorder places within a day (after route optimization)
  async batchReorderDayPlaces(tripId: string, dayId: string, placeIds: string[]): Promise<any> {
    const response: any = await apiClient.patch(`/trips/${tripId}/days/${dayId}/reorder-places`, {
      place_ids: placeIds,
    });
    return response?.data || response;
  },

  // 6. Delete place
  async deletePlace(placeId: string): Promise<void> {
    await apiClient.delete(`/places/${placeId}`);
  },
};
