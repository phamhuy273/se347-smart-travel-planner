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
  my_role?: 'OWNER' | 'EDITOR' | 'VIEWER' | null;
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
  visibility?: 'PUBLIC' | 'PRIVATE' | 'UNLISTED';
  _count?: {
    days?: number;
    place_items?: number;
    likes?: number;
    bookmarks?: number;
  };
  days?: Array<{ id: string; trip_id: string; day_number: number; date: string }>;
}

export type PublicTrip = Trip & { id: string; visibility: 'PUBLIC' };

export interface CreateTripPayload {
  title: string;
  destination: string;
  start_date: string;
  end_date: string;
  description?: string;
  cover_image_url?: string;
  visibility?: 'PUBLIC' | 'PRIVATE' | 'UNLISTED';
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
