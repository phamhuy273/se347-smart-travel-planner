import apiClient, { type PublicTripReadOptions } from './api.client';
import type { CreateTripPayload, Trip, UnsplashPhoto } from '@/types/trip';

export interface CreatedTrip {
  id?: string | number;
  title: string;
  destination: string;
  startDate: string;
  endDate: string;
  dayCount: number;
  coverURL?: string;
}

export const createTrip = (payload: CreateTripPayload | FormData) => {
  if (payload instanceof FormData) {
    return apiClient.post('/trips', payload, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
  }
  return apiClient.post('/trips', payload);
};

export const uploadImage = async (file: File): Promise<string> => {
  const formData = new FormData();
  formData.append('file', file);
  const response: any = await apiClient.post('/upload', formData, {
    headers: {
      'Content-Type': 'multipart/form-data',
    },
  });
  return response?.data?.url || response?.url || '';
};

export const getTrips = (
  params?: { tab?: 'mine' | 'all' | 'saved' | 'shared'; search?: string },
  options?: PublicTripReadOptions,
) => apiClient.get<unknown, { data: Trip[] }>('/trips', { ...options, params });

export const getTripById = (id: string, options?: PublicTripReadOptions) =>
  apiClient.get<unknown, { data: Trip }>(`/trips/${encodeURIComponent(id)}`, options);

export interface AddedTripDayResponse {
  id: string;
  trip_id: string;
  day_number: number;
  date: string;
  place_items?: unknown[];
}

export const addTripDay = async (tripId: string): Promise<AddedTripDayResponse> => {
  const res = await apiClient.post<unknown, { data: AddedTripDayResponse }>(`/trips/${tripId}/days`);
  return res.data;
};

export const updateTrip = (id: string, data: Partial<CreateTripPayload>) =>
  apiClient.patch<unknown, { data: Trip }>(`/trips/${id}`, data);

export const deleteTrip = (id: string) => apiClient.delete(`/trips/${id}`);

export const getUpcomingTrip = () => apiClient.get('/trips/upcoming');

export const getTripStatistics = () => apiClient.get('/trips/statistics');

export const searchCoverPhotos = (query: string) =>
  apiClient.get('/unsplash', { params: { query } }) as unknown as Promise<{ photos: UnsplashPhoto[] }>;
