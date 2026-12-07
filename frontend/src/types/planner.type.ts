export type PlaceCategory =
  | 'ATTRACTION'
  | 'RESTAURANT'
  | 'HOTEL'
  | 'TRANSPORT'
  | 'OTHER'
  | 'FOOD'
  | 'SIGHTSEEING';

export interface PlaceItem {
  id: string;
  tripId: string;
  tripDayId: string | null; // null = Unassigned (Kho lưu tạm)
  placeName: string;
  formattedAddress?: string;
  latitude: number;
  longitude: number;
  thumbnailUrl?: string;
  category: PlaceCategory;
  startTime?: string;
  durationMinutes?: number;
  notes?: string;
  orderIndex: number;
  // Wanderlog & Foursquare/OSM Rich Details
  rating?: number;
  reviewCount?: number;
  openNow?: boolean;
  hoursDescription?: string;
  description?: string;
  photos?: string[];
  tips?: string[];
  phoneNumber?: string;
  website?: string;
  cuisine?: string;
  dataSource?: string;
  fsqId?: string;
}

export interface TripDay {
  id: string;
  tripId: string;
  dayNumber: number;
  date: string;
  places: PlaceItem[];
}

export interface SearchPlaceResult {
  id: string;
  placeName: string;
  formattedAddress: string;
  latitude: number;
  longitude: number;
  thumbnailUrl?: string;
  category: PlaceCategory;
  rating?: number;
  description?: string;
  fsqId?: string;
  photos?: string[];
  tips?: string[];
  sourceLabel?: string;
}

export interface ReorderPlacePayload {
  target_day_id: string | null;
  prev_order_index: number | null;
  next_order_index: number | null;
}
