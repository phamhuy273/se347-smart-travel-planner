import apiClient from './api.client';
import type { PaginatedResponse, PublicTrip, Trip, TripComment } from '@/types/trip';

export type ExploreDurationFilter = '1-3' | '4-7' | '8+';
export type ExploreSortOption = 'newest' | 'likes' | 'bookmarks' | 'clones';

export interface ExploreQueryParams {
  destination?: string;
  duration?: ExploreDurationFilter;
  sort?: ExploreSortOption;
  page?: number;
  limit?: number;
}

export interface PublicTripDetail extends Trip {
  id: string;
  visibility: 'PUBLIC' | 'UNLISTED';
  days?: Array<{
    id: string;
    trip_id: string;
    day_number: number;
    dayNumber?: number;
    date: string;
    place_items?: Array<Record<string, any>>;
    places?: Array<Record<string, any>>;
  }>;
  place_items?: Array<Record<string, any>>;
}

export async function getExploreTrips(
  params?: ExploreQueryParams,
  options?: { signal?: AbortSignal },
): Promise<PaginatedResponse<PublicTrip>> {
  const res = await apiClient.get<unknown, { data: PaginatedResponse<PublicTrip> }>('/explore', {
    publicTripRead: true,
    signal: options?.signal,
    params,
  } as any);
  return res.data;
}

export async function getPublicTrip(
  id: string,
  options?: { signal?: AbortSignal },
): Promise<PublicTripDetail> {
  const res = await apiClient.get<unknown, { data: PublicTripDetail }>(
    `/trips/${encodeURIComponent(id)}/public`,
    {
      publicTripRead: true,
      signal: options?.signal,
    } as any,
  );
  return res.data;
}

export async function getTripComments(
  id: string,
  params?: { page?: number; limit?: number },
  options?: { signal?: AbortSignal },
): Promise<PaginatedResponse<TripComment>> {
  const res = await apiClient.get<unknown, { data: PaginatedResponse<TripComment> }>(
    `/trips/${encodeURIComponent(id)}/comments`,
    {
      publicTripRead: true,
      signal: options?.signal,
      params,
    } as any,
  );
  return res.data;
}

export async function toggleTripLike(
  id: string,
): Promise<{ liked: boolean; like_count: number }> {
  const res = await apiClient.post<unknown, { data: { liked: boolean; like_count: number } }>(
    `/trips/${encodeURIComponent(id)}/like`,
  );
  return res.data;
}

export async function toggleTripBookmark(
  id: string,
): Promise<{ bookmarked: boolean }> {
  const res = await apiClient.post<unknown, { data: { bookmarked: boolean } }>(
    `/trips/${encodeURIComponent(id)}/bookmark`,
  );
  return res.data;
}

export async function createTripComment(
  id: string,
  content: string,
): Promise<TripComment> {
  const res = await apiClient.post<unknown, { data: TripComment }>(
    `/trips/${encodeURIComponent(id)}/comments`,
    { content },
  );
  return res.data;
}

export async function deleteTripComment(
  tripId: string,
  commentId: string,
): Promise<{ id: string; deleted: boolean }> {
  const res = await apiClient.delete<unknown, { data: { id: string; deleted: boolean } }>(
    `/trips/${encodeURIComponent(tripId)}/comments/${encodeURIComponent(commentId)}`,
  );
  return res.data;
}

export async function cloneTrip(id: string): Promise<Trip> {
  const res = await apiClient.post<unknown, { data: Trip }>(
    `/trips/${encodeURIComponent(id)}/clone`,
  );
  return res.data;
}
