import { defineStore } from 'pinia';
import { loadLeg } from '@/services/routing.service';
import { ref, computed, watch } from 'vue';
import type { TripDay, PlaceItem } from '@/types/planner.type';
import { placeService } from '@/services/place.service';
import { addTripDay } from '@/services/trip.service';
import { optimizePlaceOrder } from '@/utils/routeOptimizer';

export type PlannerRole = 'OWNER' | 'EDITOR' | 'VIEWER';
export type TripVisibility = 'PRIVATE' | 'UNLISTED' | 'PUBLIC';

// Mock initial data for demo-trip-1 only
const DEMO_DAYS: TripDay[] = [
  {
    id: 'day-1',
    tripId: 'demo-trip-1',
    dayNumber: 1,
    date: '2026-10-10',
    places: [
      {
        id: 'place-1',
        tripId: 'demo-trip-1',
        tripDayId: 'day-1',
        placeName: 'Sân Bay Quốc Tế Đà Nẵng',
        formattedAddress: 'Hòa Thuận Tây, Hải Châu, Đà Nẵng',
        latitude: 16.0439,
        longitude: 108.1994,
        thumbnailUrl: 'https://upload.wikimedia.org/wikipedia/commons/thumb/4/48/Da_Nang_International_Airport%2C_Vietnam.jpg/1280px-Da_Nang_International_Airport%2C_Vietnam.jpg',
        category: 'TRANSPORT',
        startTime: '08:00',
        durationMinutes: 60,
        notes: 'Mã vé VN123 - Đón taxi về khách sạn',
        orderIndex: 1000,
      },
      {
        id: 'place-2',
        tripId: 'demo-trip-1',
        tripDayId: 'day-1',
        placeName: 'Cầu Rồng Đà Nẵng',
        formattedAddress: 'An Hải Tây, Sơn Trà, Đà Nẵng',
        latitude: 16.061,
        longitude: 108.2274,
        thumbnailUrl: 'https://upload.wikimedia.org/wikipedia/commons/thumb/2/2a/Dragon_Bridge%2C_Da_Nang_during_day_-_20230819_%28cropped%29.jpg/1280px-Dragon_Bridge%2C_Da_Nang_during_day_-_20230819_%28cropped%29.jpg',
        category: 'ATTRACTION',
        startTime: '10:00',
        durationMinutes: 90,
        notes: 'Check-in cầu rồng và chụp ảnh kỷ niệm',
        orderIndex: 2000,
      },
      {
        id: 'place-3',
        tripId: 'demo-trip-1',
        tripDayId: 'day-1',
        placeName: 'Mì Quảng Bà Mua',
        formattedAddress: '19 Trần Bình Trọng, Hải Châu, Đà Nẵng',
        latitude: 16.0658,
        longitude: 108.2195,
        thumbnailUrl: 'https://images.unsplash.com/photo-1569718212165-3a8278d5f624?w=800',
        category: 'RESTAURANT',
        startTime: '12:00',
        durationMinutes: 60,
        notes: 'Thử mì quảng tôm thịt đặc sản',
        orderIndex: 3000,
      },
    ],
  },
  {
    id: 'day-2',
    tripId: 'demo-trip-1',
    dayNumber: 2,
    date: '2026-10-11',
    places: [
      {
        id: 'place-4',
        tripId: 'demo-trip-1',
        tripDayId: 'day-2',
        placeName: 'Bà Nà Hills - Cầu Vàng',
        formattedAddress: 'Hòa Ninh, Hòa Vang, Đà Nẵng',
        latitude: 15.9984,
        longitude: 107.988,
        thumbnailUrl: 'https://thumb.wikimedia.org/wikipedia/commons/thumb/a/a5/The_Golden_Bridge%2C_Ba_Na_Hills%2C_Vietnam.jpg/1280px-The_Golden_Bridge%2C_Ba_Na_Hills%2C_Vietnam.jpg',
        category: 'ATTRACTION',
        startTime: '08:30',
        durationMinutes: 240,
        notes: 'Đặt mua vé cáp treo trước qua Klook',
        orderIndex: 1000,
      },
      {
        id: 'place-5',
        tripId: 'demo-trip-1',
        tripDayId: 'day-2',
        placeName: 'Biển Mỹ Khê',
        formattedAddress: 'Võ Nguyên Giáp, Phước Mỹ, Sơn Trà, Đà Nẵng',
        latitude: 16.0597,
        longitude: 108.2468,
        thumbnailUrl: 'https://images.unsplash.com/photo-1507525428034-b723cf961d3e?w=800',
        category: 'ATTRACTION',
        startTime: '16:00',
        durationMinutes: 120,
        notes: 'Tắm biển & ngắm hoàng hôn',
        orderIndex: 2000,
      },
    ],
  },
  {
    id: 'day-3',
    tripId: 'demo-trip-1',
    dayNumber: 3,
    date: '2026-10-12',
    places: [
      {
        id: 'place-6',
        tripId: 'demo-trip-1',
        tripDayId: 'day-3',
        placeName: 'Phố Cổ Hội An',
        formattedAddress: 'Minh An, Hội An, Quảng Nam',
        latitude: 15.8801,
        longitude: 108.338,
        thumbnailUrl: 'https://images.unsplash.com/photo-1528127269322-539801943592?w=800',
        category: 'ATTRACTION',
        startTime: '15:00',
        durationMinutes: 180,
        notes: 'Thả hoa đăng trên sông Hoài và đi dạo phố đèn lồng',
        orderIndex: 1000,
      },
    ],
  },
];

const DEMO_UNASSIGNED: PlaceItem[] = [
  {
    id: 'place-un-1',
    tripId: 'demo-trip-1',
    tripDayId: null,
    placeName: 'Bán Đảo Sơn Trà & Chùa Linh Ứng',
    formattedAddress: 'Thọ Quang, Sơn Trà, Đà Nẵng',
    latitude: 16.1011,
    longitude: 108.2778,
    thumbnailUrl: 'https://upload.wikimedia.org/wikipedia/commons/thumb/f/fe/Son-Tra-Peninsula_Da-Nang_Vietnam_Linh-Ung-Pagoda-01.jpg/1280px-Son-Tra-Peninsula_Da-Nang_Vietnam_Linh-Ung-Pagoda-01.jpg',
    category: 'ATTRACTION',
    durationMinutes: 90,
    notes: 'Ghé ngắm tượng Phật Bà Chùa Linh Ứng',
    orderIndex: 1000,
  },
  {
    id: 'place-un-2',
    tripId: 'demo-trip-1',
    tripDayId: null,
    placeName: 'Chợ Đêm Sơn Trà',
    formattedAddress: 'Mai Hắc Đế, An Hải Trung, Sơn Trà, Đà Nẵng',
    latitude: 16.0622,
    longitude: 108.2295,
    thumbnailUrl: 'https://images.unsplash.com/photo-1555396273-367ea4eb4db5?w=800',
    category: 'RESTAURANT',
    durationMinutes: 90,
    notes: 'Thưởng thức hải sản nướng chợ đêm',
    orderIndex: 2000,
  },
];

const extractErrorMessage = (err: unknown, fallback: string): string => {
  const e = err as any;
  if (Array.isArray(e?.message) && e.message.length > 0) return String(e.message[0]);
  if (typeof e?.message === 'string' && e.message.trim()) return e.message;
  return fallback;
};

export const usePlannerStore = defineStore('planner', () => {
  const tripId = ref<string>('');
  const tripTitle = ref<string>('');
  const tripDestination = ref<string>('');
  const tripDescription = ref<string>('');
  const tripCoverImage = ref<string>('');
  const tripStartDate = ref<string>('');
  const tripEndDate = ref<string>('');
  const visibility = ref<TripVisibility>('PRIVATE');
  const myRole = ref<PlannerRole>('OWNER');
  const lastError = ref<string>('');
  const lastLocalMutationAt = ref<number>(0);
  const destinationCoordinates = ref<{ lat: number; lng: number } | null>(null);

  const markLocalMutation = () => {
    lastLocalMutationAt.value = Date.now();
  };
  const activePlaceId = ref<string | null>(null);
  const selectedDayNumber = ref<number | null>(1); // Default to Day 1

  const isReadOnly = computed(() => myRole.value === 'VIEWER');
  const isOwner = computed(() => myRole.value === 'OWNER');

  // Real initial days & places default to empty array (clean state)
  const days = ref<TripDay[]>([]);
  const unassignedPlaces = ref<PlaceItem[]>([]);

  const clearError = () => {
    lastError.value = '';
  };

  // Function to initialize trip from API data
  const initTrip = (tripData: any, itineraryData?: any) => {
    tripId.value = tripData.id || '';
    tripTitle.value = tripData.title || '';
    tripDestination.value = tripData.destination || '';
    tripDescription.value = tripData.description || '';
    tripCoverImage.value = tripData.cover_image_url || '';
    tripStartDate.value = tripData.start_date || '';
    tripEndDate.value = tripData.end_date || '';
    visibility.value = tripData.visibility || 'PRIVATE';
    if (tripData.my_role === 'OWNER' || tripData.my_role === 'EDITOR' || tripData.my_role === 'VIEWER') {
      myRole.value = tripData.my_role;
    } else if (tripData.my_role === null) {
      myRole.value = 'VIEWER';
    } else {
      myRole.value = 'OWNER';
    }
    lastError.value = '';
    activePlaceId.value = null;
    if (
      selectedDayNumber.value === null ||
      !((itineraryData?.days || tripData.days || []).some((d: any) => (d.day_number ?? d.dayNumber) === selectedDayNumber.value))
    ) {
      selectedDayNumber.value = 1;
    }

    // Use itineraryData if available, otherwise fallback to tripData.days
    const rawDays = itineraryData?.days || tripData.days || [];
    days.value = rawDays.map((d: any) => {
      const dayPlaces = (d.place_items || d.places || []).map((p: any) => ({
        id: p.id,
        tripId: p.trip_id || tripData.id,
        tripDayId: p.trip_day_id || d.id,
        placeName: p.place_name || p.placeName,
        formattedAddress: p.formatted_address || p.formattedAddress || '',
        latitude: Number(p.latitude ?? NaN),
        longitude: Number(p.longitude ?? NaN),
        thumbnailUrl: p.thumbnail_url || p.thumbnailUrl || '',
        category: p.category || 'ATTRACTION',
        startTime: p.start_time || p.startTime,
        durationMinutes: p.duration_minutes || p.durationMinutes || 60,
        notes: p.notes || '',
        orderIndex: Number(p.order_index ?? p.orderIndex ?? 1000),
        rating: p.rating,
        description: p.description,
        photos: p.photos,
        tips: p.tips,
        fsqId: p.fsq_id || p.fsqId,
      }));

      return {
        id: d.id,
        tripId: d.trip_id || tripData.id,
        dayNumber: d.day_number ?? d.dayNumber,
        date: typeof d.date === 'string' ? d.date.slice(0, 10) : new Date(d.date).toISOString().slice(0, 10),
        places: dayPlaces,
      };
    });

    const rawUnassigned = itineraryData?.unassigned_places || tripData.unassigned_places || [];
    unassignedPlaces.value = rawUnassigned.map((p: any) => ({
      id: p.id,
      tripId: p.trip_id || tripData.id,
      tripDayId: null,
      placeName: p.place_name || p.placeName,
      formattedAddress: p.formatted_address || p.formattedAddress || '',
      latitude: Number(p.latitude ?? NaN),
      longitude: Number(p.longitude ?? NaN),
      thumbnailUrl: p.thumbnail_url || p.thumbnailUrl || '',
      category: p.category || 'ATTRACTION',
      orderIndex: Number(p.order_index ?? p.orderIndex ?? 1000),
      rating: p.rating,
      description: p.description,
      photos: p.photos,
      tips: p.tips,
      fsqId: p.fsq_id || p.fsqId,
    }));
  };

  // Load demo mock data when explicitly requested (e.g. /trips/demo-trip-1)
  const loadDemoData = () => {
    tripId.value = 'demo-trip-1';
    tripTitle.value = 'Khám Phá Đà Nẵng - Hội An 4 Ngày 3 Đêm';
    tripDestination.value = 'Đà Nẵng';
    tripDescription.value = '';
    tripCoverImage.value = '';
    tripStartDate.value = '2026-10-10';
    tripEndDate.value = '2026-10-12';
    visibility.value = 'PUBLIC';
    myRole.value = 'OWNER';
    lastError.value = '';
    days.value = JSON.parse(JSON.stringify(DEMO_DAYS));
    unassignedPlaces.value = JSON.parse(JSON.stringify(DEMO_UNASSIGNED));
    selectedDayNumber.value = 1;
    activePlaceId.value = null;
  };

  // Computed: Map markers list (Chỉ hiển thị địa điểm của Ngày được chọn)
  watch(() => days.value.map(day => day.places.map(({latitude,longitude}) => ({latitude,longitude}))),
    groups => {
      for (const stops of groups) {
        for (let i=1; i<stops.length; i++) void loadLeg(stops[i-1],stops[i]);
      }
    }, { immediate:true });

  const allMapPlaces = computed(() => {
    const list: (PlaceItem & { dayNumber?: number; dayColor?: string })[] = [];
    const dayColors = ['#10B981', '#3B82F6', '#8B5CF6', '#F59E0B', '#EC4899'];

    const targetDays = selectedDayNumber.value !== null
      ? days.value.filter((d) => d.dayNumber === selectedDayNumber.value)
      : days.value;

    targetDays.forEach((day) => {
      const color = dayColors[(day.dayNumber - 1) % dayColors.length];
      day.places.forEach((place) => {
        list.push({
          ...place,
          dayNumber: day.dayNumber,
          dayColor: color,
        });
      });
    });

    return list;
  });

  // Calculate Fractional Index (A + B) / 2
  const calculateFractionalIndex = (prevIndex?: number, nextIndex?: number): number => {
    if (prevIndex !== undefined && nextIndex !== undefined) {
      return (prevIndex + nextIndex) / 2;
    }
    if (prevIndex !== undefined) {
      return prevIndex + 1000;
    }
    if (nextIndex !== undefined) {
      return nextIndex / 2;
    }
    return 1000;
  };

  // Actions
  const setActivePlace = (id: string | null) => {
    activePlaceId.value = id;
  };

  const addDay = async () => {
    if (isReadOnly.value) return;
    lastError.value = '';

    if (!tripId.value || tripId.value === 'demo-trip-1') {
      const nextDayNum = days.value.length + 1;
      days.value.push({
        id: `day-${nextDayNum}-${Date.now()}`,
        tripId: tripId.value || 'demo-trip-1',
        dayNumber: nextDayNum,
        date: new Date().toISOString().slice(0, 10),
        places: [],
      });
      return;
    }

    try {
      markLocalMutation();
      const res: any = await addTripDay(tripId.value);
      const created = res?.data || res;
      const dateStr =
        typeof created.date === 'string'
          ? created.date.slice(0, 10)
          : new Date(created.date).toISOString().slice(0, 10);

      days.value.push({
        id: created.id,
        tripId: created.trip_id || tripId.value,
        dayNumber: created.day_number,
        date: dateStr,
        places: [],
      });
      tripEndDate.value = dateStr;
    } catch (err) {
      lastError.value = extractErrorMessage(err, 'Không thể thêm ngày mới vào lịch trình.');
    }
  };

  const addPlaceToDay = async (placeData: Omit<PlaceItem, 'id' | 'tripId' | 'orderIndex'>, dayId: string | null) => {
    if (isReadOnly.value) return;
    lastError.value = '';

    const prevDaysSnapshot = JSON.stringify(days.value);
    const prevUnassignedSnapshot = JSON.stringify(unassignedPlaces.value);
    const newId = `place-${Date.now()}`;

    if (dayId === null) {
      const prevOrder = unassignedPlaces.value.length > 0
        ? unassignedPlaces.value[unassignedPlaces.value.length - 1].orderIndex
        : 0;

      const newPlace: PlaceItem = {
        ...placeData,
        id: newId,
        tripId: tripId.value,
        tripDayId: null,
        orderIndex: prevOrder + 1000,
      };

      unassignedPlaces.value.push(newPlace);
    } else {
      const targetDay = days.value.find((d) => d.id === dayId);
      if (targetDay) {
        const prevOrder = targetDay.places.length > 0
          ? targetDay.places[targetDay.places.length - 1].orderIndex
          : 0;

        const newPlace: PlaceItem = {
          ...placeData,
          id: newId,
          tripId: tripId.value,
          tripDayId: dayId,
          orderIndex: prevOrder + 1000,
        };

        targetDay.places.push(newPlace);
      }
    }

    // Call API in background with rollback on error
    if (tripId.value && tripId.value !== 'demo-trip-1') {
      try {
        markLocalMutation();
        const created = await placeService.addPlace(tripId.value, {
          ...placeData,
          tripDayId: dayId,
        });
        if (created?.id) {
          if (dayId === null) {
            const item = unassignedPlaces.value.find((p) => p.id === newId);
            if (item) {
              item.id = created.id;
              item.orderIndex = Number((created as any).order_index ?? item.orderIndex);
            }
          } else {
            const targetDay = days.value.find((d) => d.id === dayId);
            const item = targetDay?.places.find((p) => p.id === newId);
            if (item) {
              item.id = created.id;
              item.orderIndex = Number((created as any).order_index ?? item.orderIndex);
            }
          }
        }
      } catch (err) {
        days.value = JSON.parse(prevDaysSnapshot);
        unassignedPlaces.value = JSON.parse(prevUnassignedSnapshot);
        lastError.value = extractErrorMessage(err, 'Không thể lưu địa điểm mới xuống máy chủ. Đã hoàn tác.');
      }
    }
  };

  const removePlace = async (id: string) => {
    if (isReadOnly.value) return;
    lastError.value = '';

    const prevDaysSnapshot = JSON.stringify(days.value);
    const prevUnassignedSnapshot = JSON.stringify(unassignedPlaces.value);
    const prevActive = activePlaceId.value;

    days.value.forEach((day) => {
      day.places = day.places.filter((p) => p.id !== id);
    });
    unassignedPlaces.value = unassignedPlaces.value.filter((p) => p.id !== id);
    if (activePlaceId.value === id) {
      activePlaceId.value = null;
    }

    if (tripId.value && tripId.value !== 'demo-trip-1' && !id.startsWith('place-')) {
      try {
        markLocalMutation();
        await placeService.deletePlace(id);
      } catch (err) {
        days.value = JSON.parse(prevDaysSnapshot);
        unassignedPlaces.value = JSON.parse(prevUnassignedSnapshot);
        activePlaceId.value = prevActive;
        lastError.value = extractErrorMessage(err, 'Không thể xóa địa điểm. Đã hoàn tác thay đổi.');
      }
    }
  };

  const updatePlace = async (placeId: string, updates: Partial<PlaceItem>) => {
    if (isReadOnly.value) return;
    lastError.value = '';

    const prevDaysSnapshot = JSON.stringify(days.value);
    const prevUnassignedSnapshot = JSON.stringify(unassignedPlaces.value);

    for (const day of days.value) {
      const item = day.places.find((p) => p.id === placeId);
      if (item) {
        Object.assign(item, updates);
        break;
      }
    }
    const unassignedItem = unassignedPlaces.value.find((p) => p.id === placeId);
    if (unassignedItem) {
      Object.assign(unassignedItem, updates);
    }

    if (tripId.value && tripId.value !== 'demo-trip-1' && !placeId.startsWith('place-')) {
      try {
        markLocalMutation();
        await placeService.updatePlace(placeId, updates);
      } catch (err) {
        days.value = JSON.parse(prevDaysSnapshot);
        unassignedPlaces.value = JSON.parse(prevUnassignedSnapshot);
        lastError.value = extractErrorMessage(err, 'Không thể cập nhật địa điểm. Đã hoàn tác thay đổi.');
      }
    }
  };

  // Reorder single item with O(1) Fractional Indexing
  const reorderPlaceItem = async (
    item: PlaceItem,
    targetDayId: string | null,
    prevOrder: number | null,
    nextOrder: number | null,
  ) => {
    if (isReadOnly.value) return;
    lastError.value = '';

    // 1. Optimistic UI update
    const newOrderIndex = calculateFractionalIndex(
      prevOrder !== null ? prevOrder : undefined,
      nextOrder !== null ? nextOrder : undefined,
    );
    item.orderIndex = newOrderIndex;
    item.tripDayId = targetDayId;

    // 2. Call backend in background, rollback by resyncing itinerary on error
    if (tripId.value && tripId.value !== 'demo-trip-1' && !item.id.startsWith('place-')) {
      try {
        markLocalMutation();
        await placeService.reorderPlace(item.id, {
          target_day_id: targetDayId,
          prev_order_index: prevOrder,
          next_order_index: nextOrder,
        });
      } catch (err) {
        lastError.value = extractErrorMessage(err, 'Không thể lưu thứ tự mới. Đang đồng bộ lại dữ liệu...');
        try {
          const fresh = await placeService.getTripItinerary(tripId.value);
          if (fresh?.trip) {
            initTrip({ ...fresh.trip, my_role: myRole.value }, fresh);
          }
        } catch {
          // keep lastError visible
        }
      }
    }
  };

  // ─── Wanderlog Place Detail Flyout Drawer State ─────────────────────────────
  const selectedDetailPlace = ref<PlaceItem | null>(null);
  const isDetailDrawerOpen = ref(false);

  const openPlaceDetail = (place: PlaceItem) => {
    selectedDetailPlace.value = place;
    isDetailDrawerOpen.value = true;
    setActivePlace(place.id);

    // Tự động chuyển ngày trên bản đồ nếu địa điểm thuộc một ngày cụ thể
    if (place.tripDayId) {
      const targetDay = days.value.find((d) => d.id === place.tripDayId);
      if (targetDay) {
        selectedDayNumber.value = targetDay.dayNumber;
      }
    }
  };

  const closePlaceDetail = () => {
    isDetailDrawerOpen.value = false;
  };

  const selectDay = (dayNum: number | null) => {
    selectedDayNumber.value = dayNum;
  };

  const optimizeDayRoute = async (dayId: string) => {
    if (isReadOnly.value) return { beforeKm: 0, afterKm: 0, savedKm: 0, changed: false };
    const day = days.value.find((d) => d.id === dayId);
    if (!day || day.places.length < 3) {
      return { beforeKm: 0, afterKm: 0, savedKm: 0, changed: false };
    }

    const snapshot = [...day.places];
    const result = optimizePlaceOrder(snapshot);
    if (!result.changed) return result;

    // Geographic ordering only proposes a candidate. Compare both on the road network.
    const roadMeters = async (stops: PlaceItem[]) => {
      const legs = await Promise.all(stops.slice(1).map((stop,i) => loadLeg(stops[i],stop)));
      return legs.some(leg => !leg) ? null : legs.reduce((sum,leg) => sum + leg!.distanceMeters,0);
    };
    const [before, after] = await Promise.all([roadMeters(snapshot), roadMeters(result.orderedPlaces)]);
    if (before === null || after === null) throw new Error('Chưa có đủ tuyến ô tô để so sánh. Đã giữ nguyên thứ tự.');
    if (isReadOnly.value || !days.value.includes(day) || day.places.length !== snapshot.length ||
        snapshot.some((place,i) => place !== day.places[i])) {
      throw new Error('Lịch trình đã thay đổi. Vui lòng thử lại.');
    }
    if (after >= before) return { ...result, changed:false };
    result.beforeKm = Number((before / 1000).toFixed(2));
    result.afterKm = Number((after / 1000).toFixed(2));
    result.savedKm = Number(((before - after) / 1000).toFixed(2));

    const prevPlacesSnapshot = JSON.stringify(day.places);
    day.places = result.orderedPlaces.map((p, idx) => ({
      ...p,
      orderIndex: (idx + 1) * 1000,
    }));

    if (tripId.value && tripId.value !== 'demo-trip-1' && !dayId.startsWith('day-')) {
      try {
        markLocalMutation();
        await placeService.batchReorderDayPlaces(tripId.value, dayId, result.orderedIds);
      } catch (err) {
        day.places = JSON.parse(prevPlacesSnapshot);
        lastError.value = extractErrorMessage(err, 'Không thể lưu thứ tự tối ưu xuống máy chủ. Đã hoàn tác.');
        return { ...result, changed: false };
      }
    }

    return result;
  };

  const moveUnassignedPlaceToDay = async (placeId: string, targetDayId: string) => {
    if (isReadOnly.value) return false;
    const idx = unassignedPlaces.value.findIndex((p) => p.id === placeId);
    const targetDay = days.value.find((d) => d.id === targetDayId);
    if (idx === -1 || !targetDay) return false;

    const item = unassignedPlaces.value[idx];
    const prevOrder = targetDay.places.length > 0
      ? targetDay.places[targetDay.places.length - 1].orderIndex
      : null;

    unassignedPlaces.value.splice(idx, 1);
    targetDay.places.push(item);

    await reorderPlaceItem(item, targetDayId, prevOrder, null);
    selectedDayNumber.value = targetDay.dayNumber;
    return true;
  };

  return {
    tripId,
    tripTitle,
    tripDestination,
    tripDescription,
    tripCoverImage,
    tripStartDate,
    tripEndDate,
    visibility,
    myRole,
    isReadOnly,
    isOwner,
    lastError,
    lastLocalMutationAt,
    destinationCoordinates,
    days,
    unassignedPlaces,
    activePlaceId,
    selectedDayNumber,
    allMapPlaces,
    selectedDetailPlace,
    isDetailDrawerOpen,
    clearError,
    markLocalMutation,
    initTrip,
    loadDemoData,
    setActivePlace,
    selectDay,
    openPlaceDetail,
    closePlaceDetail,
    addDay,
    addPlaceToDay,
    updatePlace,
    removePlace,
    reorderPlaceItem,
    optimizeDayRoute,
    moveUnassignedPlaceToDay,
    calculateFractionalIndex,
  };
});
