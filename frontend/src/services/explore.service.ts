import apiClient from './api.client';

export interface ExploreQuery {
  search?: string;
  destination?: string;
  duration?: 'short' | 'medium' | 'long';
  sort?: 'popular' | 'newest' | 'most_cloned';
  page?: number;
  limit?: number;
}

export interface ExploreTripItem {
  id: string;
  title: string;
  description?: string | null;
  destination: string;
  start_date: string;
  end_date: string;
  cover_image_url?: string | null;
  visibility: 'PUBLIC' | 'PRIVATE' | 'UNLISTED';
  clone_count: number;
  created_at: string;
  owner: {
    id: string;
    full_name: string;
    avatar_url?: string | null;
  };
  days_count: number;
  places_count: number;
  likes_count: number;
  bookmarks_count: number;
  comments_count: number;
  is_liked: boolean;
  is_bookmarked: boolean;
}

export interface TripCommentItem {
  id: string;
  trip_id: string;
  user_id: string;
  content: string;
  created_at: string;
  user: {
    id: string;
    full_name: string;
    avatar_url?: string | null;
  };
}

const unwrap = (res: any) => res?.data ?? res;

export const exploreService = {
  async getExploreTrips(params: ExploreQuery = {}): Promise<{
    items: ExploreTripItem[];
    total: number;
    page: number;
    limit: number;
  }> {
    const res = await apiClient.get('/explore', { params });
    return unwrap(res);
  },

  async getPublicTrip(tripId: string) {
    const res = await apiClient.get(`/trips/${tripId}/public`);
    return unwrap(res);
  },

  async toggleLike(tripId: string): Promise<{ liked: boolean; likes_count: number }> {
    const res = await apiClient.post(`/trips/${tripId}/like`);
    return unwrap(res);
  },

  async toggleBookmark(tripId: string): Promise<{ bookmarked: boolean; bookmarks_count: number }> {
    const res = await apiClient.post(`/trips/${tripId}/bookmark`);
    return unwrap(res);
  },

  async getComments(tripId: string): Promise<TripCommentItem[]> {
    const res = await apiClient.get(`/trips/${tripId}/comments`);
    return unwrap(res);
  },

  async addComment(tripId: string, content: string): Promise<TripCommentItem> {
    const res = await apiClient.post(`/trips/${tripId}/comments`, { content });
    return unwrap(res);
  },

  async deleteComment(tripId: string, commentId: string) {
    const res = await apiClient.delete(`/trips/${tripId}/comments/${commentId}`);
    return unwrap(res);
  },

  async cloneTrip(tripId: string) {
    const res = await apiClient.post(`/trips/${tripId}/clone`);
    return unwrap(res);
  },
};
