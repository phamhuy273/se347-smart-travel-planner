import { defineStore } from 'pinia';
import { ref, computed } from 'vue';
import type { TripDay, PlaceItem } from '@/types/planner.type';
import { placeService } from '@/services/place.service';
import { addTripDay } from '@/services/trip.service';
import { apiErrorMessage } from '@/services/api-error';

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

export const usePlannerStore = defineStore('planner', () => {
  const tripId = ref<string>('');
  const tripTitle = ref<string>('');
  const tripDestination = ref<string>('');
  const destinationCoordinates = ref<{ lat: number; lng: number } | null>(null);
  const activePlaceId = ref<string | null>(null);
  const selectedDayNumber = ref<number | null>(1); // Default to Day 1

  // Real initial days & places default to empty array (clean state)
  const days = ref<TripDay[]>([]);
  const unassignedPlaces = ref<PlaceItem[]>([]);

  const mapPlace = (p: any, dayId: string | null): PlaceItem => ({
    id: p.id,
    tripId: p.trip_id || tripId.value,
    tripDayId: dayId,
    placeName: p.place_name || p.placeName,
    formattedAddress: p.formatted_address || p.formattedAddress || '',
    latitude: Number(p.latitude) || 16.06,
    longitude: Number(p.longitude) || 108.22,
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
  });

  const mapDay = (d: any): TripDay => ({
    id: d.id,
    tripId: d.trip_id || tripId.value,
    dayNumber: d.day_number ?? d.dayNumber,
    date: typeof d.date === 'string' ? d.date.slice(0, 10) : new Date(d.date).toISOString().slice(0, 10),
    places: (d.place_items || d.places || []).map((p: any) => mapPlace(p, d.id)),
  });

  const setItinerary = (data: any) => {
    days.value = (data?.days || []).map(mapDay);
    unassignedPlaces.value = (data?.unassigned_places || []).map((p: any) => mapPlace(p, null));
  };

  // Function to initialize trip from API data
  const initTrip = (tripData: any, itineraryData?: any) => {
    tripId.value = tripData.id || '';
    tripTitle.value = tripData.title || '';
    tripDestination.value = tripData.destination || '';
    activePlaceId.value = null;
    selectedDayNumber.value = 1;
    saveError.value = '';
    setItinerary({
      days: itineraryData?.days || tripData.days,
      unassigned_places: itineraryData?.unassigned_places || tripData.unassigned_places,
    });
  };

  // ─── Lưu thay đổi lên server ────────────────────────────────────────────────
  // Gửi lần lượt để thao tác sau luôn dùng id thật và thứ tự mới nhất của thao tác trước.
  const saveError = ref('');
  let saveQueue: Promise<void> = Promise.resolve();
  let pendingSaves = 0;
  let needsReload = false;

  const isDemo = () => !tripId.value || tripId.value === 'demo-trip-1';

  const reloadItinerary = async (id: string) => {
    try {
      const data = await placeService.getTripItinerary(id);
      // Có thao tác mới trong lúc tải: để lần lưu cuối cùng tải lại
      if (pendingSaves > 0 || tripId.value !== id) return;
      needsReload = false;
      setItinerary(data);
    } catch {
      // Mất mạng: giữ màn hình hiện tại, saveError đã báo và lần lưu sau sẽ tải lại
    }
  };

  /** task trả về true khi dữ liệu trên màn hình không còn khớp server. */
  const save = (task: () => Promise<boolean | void>): Promise<void> => {
    if (isDemo()) return Promise.resolve();
    const id = tripId.value;
    pendingSaves++;
    saveQueue = saveQueue.then(async () => {
      try {
        if ((await task()) && tripId.value === id) needsReload = true;
      } catch (error) {
        if (tripId.value === id) {
          saveError.value = apiErrorMessage(error, 'Không thể lưu thay đổi. Vui lòng kiểm tra kết nối và thử lại.');
          needsReload = true;
        }
      } finally {
        pendingSaves--;
      }
      if (pendingSaves === 0 && needsReload && tripId.value === id) await reloadItinerary(id);
    });
    return saveQueue;
  };

  const findPlace = (id: string) =>
    [...days.value.flatMap((day) => day.places), ...unassignedPlaces.value].find((p) => p.id === id);

  // Load demo mock data when explicitly requested (e.g. /trips/demo-trip-1)
  const loadDemoData = () => {
    tripId.value = 'demo-trip-1';
    saveError.value = '';
    tripTitle.value = 'Khám Phá Đà Nẵng - Hội An 4 Ngày 3 Đêm';
    tripDestination.value = 'Đà Nẵng';
    days.value = JSON.parse(JSON.stringify(DEMO_DAYS));
    unassignedPlaces.value = JSON.parse(JSON.stringify(DEMO_UNASSIGNED));
    selectedDayNumber.value = 1;
    activePlaceId.value = null;
  };

  // Computed: Map markers list (Chỉ hiển thị địa điểm của Ngày được chọn)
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
      // Phải khớp calculateFractionalIndex ở backend
      return nextIndex > 1000 ? nextIndex - 1000 : nextIndex / 2;
    }
    return 1000;
  };

  // Actions
  const setActivePlace = (id: string | null) => {
    activePlaceId.value = id;
  };

  const addDay = async (): Promise<TripDay | null> => {
    if (isDemo()) {
      const dayNumber = days.value.length + 1;
      const day: TripDay = {
        id: `day-${dayNumber}-${Date.now()}`,
        tripId: tripId.value,
        dayNumber,
        date: new Date().toISOString().slice(0, 10),
        places: [],
      };
      days.value.push(day);
      return day;
    }

    const id = tripId.value;
    let added: TripDay | null = null;
    await save(async () => {
      const day = mapDay(await addTripDay(id));
      if (tripId.value !== id) return;
      days.value.push(day);
      added = day;
    });
    return added;
  };

  const addPlaceToDay = async (placeData: Omit<PlaceItem, 'id' | 'tripId' | 'orderIndex'>, dayId: string | null) => {
    const list = dayId === null ? unassignedPlaces.value : days.value.find((d) => d.id === dayId)?.places;
    if (!list) return;

    const id = tripId.value;
    const tempId = `place-${Date.now()}`;
    list.push({
      ...placeData,
      id: tempId,
      tripId: id,
      tripDayId: dayId,
      orderIndex: calculateFractionalIndex(list[list.length - 1]?.orderIndex),
    });
    const item = list[list.length - 1];

    await save(async () => {
      const created: any = await placeService.addPlace(id, { ...placeData, tripDayId: dayId });
      item.id = created.id;
      if (activePlaceId.value === tempId) activePlaceId.value = created.id;
      // Người khác vừa thêm vào cùng danh sách
      return dayId === item.tripDayId && created.order_index !== item.orderIndex;
    });
  };

  const removePlace = async (id: string) => {
    const item = findPlace(id);
    if (!item) return;
    days.value.forEach((day) => {
      day.places = day.places.filter((p) => p.id !== id);
    });
    unassignedPlaces.value = unassignedPlaces.value.filter((p) => p.id !== id);
    if (activePlaceId.value === id) {
      activePlaceId.value = null;
    }
    await save(async () => {
      // Vẫn còn id tạm nghĩa là thêm thất bại, server không có gì để xóa
      if (!item.id.startsWith('place-')) await placeService.deletePlace(item.id);
    });
  };

  const updatePlace = async (placeId: string, updates: Partial<PlaceItem>) => {
    const item = findPlace(placeId);
    if (!item) return;
    Object.assign(item, updates);
    await save(async () => {
      if (!item.id.startsWith('place-')) await placeService.updatePlace(item.id, updates);
    });
  };

  // Reorder single item with O(1) Fractional Indexing
  const reorderPlaceItem = async (
    item: PlaceItem,
    targetDayId: string | null,
    prevOrder: number | null,
    nextOrder: number | null
  ) => {
    const newOrderIndex = calculateFractionalIndex(prevOrder ?? undefined, nextOrder ?? undefined);
    item.orderIndex = newOrderIndex;
    item.tripDayId = targetDayId;

    await save(async () => {
      if (item.id.startsWith('place-')) return;
      const saved = await placeService.reorderPlace(item.id, {
        target_day_id: targetDayId,
        prev_order_index: prevOrder,
        next_order_index: nextOrder,
      });
      // Khác dự tính nghĩa là backend đã tái cân bằng cả ngày
      return saved.order_index !== newOrderIndex;
    });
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

  return {
    tripId,
    tripTitle,
    tripDestination,
    destinationCoordinates,
    days,
    unassignedPlaces,
    activePlaceId,
    saveError,
    selectedDayNumber,
    allMapPlaces,
    selectedDetailPlace,
    isDetailDrawerOpen,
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
    calculateFractionalIndex,
  };
});
