export type TripRole = 'OWNER' | 'EDITOR' | 'VIEWER';
export type AssignableTripRole = 'EDITOR' | 'VIEWER';
export type TripVisibility = 'PUBLIC' | 'PRIVATE' | 'UNLISTED';

export interface TripMember {
  userId: string;
  fullName: string | null;
  avatarUrl: string | null;
  role: TripRole;
  joinedAt: string | null;
}

export interface TripInvite {
  id: string;
  role: AssignableTripRole;
  expiresAt: string;
  isActive: boolean;
  token?: string;
}

export interface Trip {
  id?: string;
  title: string;
  dates?: string;
  duration?: string;
  members?: number;
  location?: string;
  destination?: string;
  author?: string;
  owner_id?: string;
  my_role?: TripRole | null;
  currentUserRole?: TripRole | null;
  members_count?: number;
  owner?: {
    id: string;
    full_name?: string;
    avatar_url?: string;
  };
  image?: string;
  cover_image_url?: string;
  status?: string;
  secondary?: 'Của tôi' | 'Được mời' | 'Đã lưu';
  start_date?: string;
  end_date?: string;
  description?: string;
  visibility?: TripVisibility;
  clone_count?: number;
  liked?: boolean;
  bookmarked?: boolean;
  _count?: {
    days?: number;
    place_items?: number;
    likes?: number;
    bookmarks?: number;
    comments?: number;
  };
  days?: Array<{ id: string; trip_id: string; day_number: number; date: string }>;
}

export interface TripComment {
  id: string;
  trip_id: string;
  user_id: string;
  content: string;
  created_at: string;
  user: {
    id: string;
    full_name?: string;
    avatar_url?: string;
  };
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  limit: number;
}

export type PublicTrip = Trip & { id: string; visibility: 'PUBLIC' };

export interface CreateTripPayload {
  title: string;
  destination: string;
  start_date: string;
  end_date: string;
  description?: string;
  cover_image_url?: string;
  visibility?: TripVisibility;
}

export interface SharedTripPlace {
  id: string;
  name: string;
  address?: string;
  thumbnail?: string;
  category?: string;
  startTime?: string;
  durationMinutes?: number;
  coordinates?: [number, number];
  orderIndex?: number;
}

export interface SharedTripDay {
  id: string;
  number: number;
  date: string;
  places: SharedTripPlace[];
}

export interface UnsplashPhoto {
  id: string;
  alt: string;
  author: string;
  authorUrl: string;
  downloadLocation: string;
  regular: string;
  thumb: string;
}
