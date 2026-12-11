import { defineStore } from 'pinia';
import { ref, computed } from 'vue';
import type { TripDay, PlaceItem } from '@/types/planner.type';
import type { TripMember, TripRole, TripVisibility } from '@/types/trip';
import { placeService } from '@/services/place.service';
import { addTripDay, updateTrip } from '@/services/trip.service';
import { collabService } from '@/services/collab.service';
import { goongService } from '@/services/goong.service';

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
  const tripStartDate = ref<string>('');
  const tripEndDate = ref<string>('');
  const tripDescription = ref<string>('');
  const tripCoverUrl = ref<string>('');
  const tripVisibility = ref<TripVisibility>('PRIVATE');
  const currentUserRole = ref<TripRole | null>(null);
  const tripMembers = ref<TripMember[]>([]);
  const destinationCoordinates = ref<{ lat: number; lng: number } | null>(null);
  const activePlaceId = ref<string | null>(null);
  const isDragging = ref<boolean>(false);
  const selectedDayNumber = ref<number | null>(1); // Default to Day 1

  const isDemoTrip = computed(() => tripId.value === 'demo-trip-1');
  const isOwner = computed(() => isDemoTrip.value || currentUserRole.value === 'OWNER');
  const canEdit = computed(
    () => isDemoTrip.value || currentUserRole.value === 'OWNER' || currentUserRole.value === 'EDITOR',
  );
  const isReadOnly = computed(() => !canEdit.value);
  const isMember = computed(() => isDemoTrip.value || currentUserRole.value !== null);

  // Real initial days & places default to empty array (clean state)
  const days = ref<TripDay[]>([]);
  const unassignedPlaces = ref<PlaceItem[]>([]);

  // Function to initialize trip from API data
  const initTrip = (tripData: any, itineraryData?: any) => {
    tripId.value = tripData.id || '';
    tripTitle.value = tripData.title || '';
    tripDestination.value = tripData.destination || '';
    tripStartDate.value = tripData.start_date ? String(tripData.start_date).slice(0, 10) : '';
    tripEndDate.value = tripData.end_date ? String(tripData.end_date).slice(0, 10) : '';
    tripDescription.value = tripData.description || '';
    tripCoverUrl.value = tripData.cover_image_url || '';
    tripVisibility.value = tripData.visibility || 'PRIVATE';
    currentUserRole.value = tripData.currentUserRole ?? tripData.my_role ?? null;
    tripMembers.value = [];
    activePlaceId.value = null;
    selectedDayNumber.value = 1;
    destinationCoordinates.value = null;

    if (tripDestination.value) {
      void goongService
        .geocodeDestination(tripDestination.value)
        .then((coords) => {
          destinationCoordinates.value = coords;
        })
        .catch(() => {
          // ignore geocode failure
        });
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
      latitude: Number(p.latitude) || 16.06,
      longitude: Number(p.longitude) || 108.22,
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
    tripStartDate.value = '2026-10-10';
    tripEndDate.value = '2026-10-12';
    tripDescription.value = 'Lịch trình mẫu khám phá Đà Nẵng và Phố cổ Hội An.';
    tripCoverUrl.value = '';
    tripVisibility.value = 'PRIVATE';
    currentUserRole.value = 'OWNER';
    destinationCoordinates.value = { lat: 16.0544, lng: 108.2022 };
    tripMembers.value = [
      {
        userId: 'demo-owner',
        fullName: 'Bạn (Chủ chuyến đi)',
        avatarUrl: null,
        role: 'OWNER',
        joinedAt: null,
      },
    ];
    days.value = JSON.parse(JSON.stringify(DEMO_DAYS));
    unassignedPlaces.value = JSON.parse(JSON.stringify(DEMO_UNASSIGNED));
    selectedDayNumber.value = 1;
    activePlaceId.value = null;
  };

  const fetchTripMembers = async () => {
    if (!tripId.value || isDemoTrip.value || !isMember.value) {
      return tripMembers.value;
    }
    const members = await collabService.listMembers(tripId.value);
    tripMembers.value = members;
    return members;
  };

  const updateTripVisibility = async (visibility: TripVisibility) => {
    if (!tripId.value || isDemoTrip.value) {
      tripVisibility.value = visibility;
      return;
    }
    const res = await updateTrip(tripId.value, { visibility });
    const updated = (res as any)?.data ?? res;
    tripVisibility.value = updated?.visibility ?? visibility;
  };

  const addDay = async () => {
    if (isReadOnly.value) return null;

    if (!tripId.value || isDemoTrip.value) {
      const nextDayNum = days.value.length + 1;
      const lastDate = days.value[days.value.length - 1]?.date || tripEndDate.value || new Date().toISOString().slice(0, 10);
      const nextDate = new Date(`${lastDate}T00:00:00Z`);
      nextDate.setUTCDate(nextDate.getUTCDate() + 1);
      const dateStr = nextDate.toISOString().slice(0, 10);
      const demoDay: TripDay = {
        id: `day-${nextDayNum}-${Date.now()}`,
        tripId: tripId.value,
        dayNumber: nextDayNum,
        date: dateStr,
        places: [],
      };
      days.value.push(demoDay);
      tripEndDate.value = dateStr;
      return demoDay;
    }

    const created = await addTripDay(tripId.value);
    const dateStr = typeof created.date === 'string'
      ? created.date.slice(0, 10)
      : new Date(created.date).toISOString().slice(0, 10);
    const mappedDay: TripDay = {
      id: created.id,
      tripId: created.trip_id || tripId.value,
      dayNumber: created.day_number,
      date: dateStr,
      places: [],
    };
    days.value.push(mappedDay);
    tripEndDate.value = dateStr;
    return mappedDay;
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
      return nextIndex / 2;
    }
    return 1000;
  };

  // Actions
  const setActivePlace = (id: string | null) => {
    if (isDragging.value) return;
    activePlaceId.value = id;
  };

  const setDragging = (dragging: boolean) => {
    isDragging.value = dragging;
  };

  const addPlaceToDay = async (placeData: Omit<PlaceItem, 'id' | 'tripId' | 'orderIndex'>, dayId: string | null) => {
    if (isReadOnly.value) return;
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

    // Call API in background
    if (tripId.value && tripId.value !== 'demo-trip-1') {
      try {
        const created = await placeService.addPlace(tripId.value, {
          ...placeData,
          tripDayId: dayId,
        });
        if (created?.id) {
          // Update temp id with real backend id
          if (dayId === null) {
            const item = unassignedPlaces.value.find((p) => p.id === newId);
            if (item) item.id = created.id;
          } else {
            const targetDay = days.value.find((d) => d.id === dayId);
            const item = targetDay?.places.find((p) => p.id === newId);
            if (item) item.id = created.id;
          }
        }
      } catch {
        // Fallback optimistic
      }
    }
  };

  const removePlace = async (id: string) => {
    if (isReadOnly.value) return;
    days.value.forEach((day) => {
      day.places = day.places.filter((p) => p.id !== id);
    });
    unassignedPlaces.value = unassignedPlaces.value.filter((p) => p.id !== id);
    if (activePlaceId.value === id) {
      activePlaceId.value = null;
    }
    if (tripId.value && tripId.value !== 'demo-trip-1' && !id.startsWith('place-')) {
      try {
        await placeService.deletePlace(id);
      } catch {
        // Fallback
      }
    }
  };

  const updatePlace = async (placeId: string, updates: Partial<PlaceItem>) => {
    if (isReadOnly.value) return;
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
    if (selectedDetailPlace.value?.id === placeId) {
      selectedDetailPlace.value = { ...selectedDetailPlace.value, ...updates };
    }

    if (tripId.value && tripId.value !== 'demo-trip-1' && !placeId.startsWith('place-')) {
      try {
        await placeService.updatePlace(placeId, updates);
      } catch {
        // Fallback
      }
    }
  };

  // Reorder single item with O(1) Fractional Indexing
  const reorderPlaceItem = async (
    item: PlaceItem,
    targetDayId: string | null,
    prevOrder: number | null,
    nextOrder: number | null
  ) => {
    if (isReadOnly.value) return;
    // 1. Optimistic UI update
    const newOrderIndex = calculateFractionalIndex(
      prevOrder !== null ? prevOrder : undefined,
      nextOrder !== null ? nextOrder : undefined
    );
    item.orderIndex = newOrderIndex;
    item.tripDayId = targetDayId;

    // 2. Call backend in background
    if (tripId.value && tripId.value !== 'demo-trip-1' && !item.id.startsWith('place-')) {
      try {
        await placeService.reorderPlace(item.id, {
          target_day_id: targetDayId,
          prev_order_index: prevOrder,
          next_order_index: nextOrder,
        });
      } catch {
        // Fallback
      }
    }
  };

  // ─── Wanderlog Place Detail Flyout Drawer & Edit Modal State ───────────────
  const selectedDetailPlace = ref<PlaceItem | null>(null);
  const isDetailDrawerOpen = ref(false);
  const editingPlace = ref<PlaceItem | null>(null);

  const openPlaceEdit = (place: PlaceItem) => {
    if (isReadOnly.value) return;
    editingPlace.value = place;
  };

  const closePlaceEdit = () => {
    editingPlace.value = null;
  };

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
    tripStartDate,
    tripEndDate,
    tripDescription,
    tripCoverUrl,
    tripVisibility,
    currentUserRole,
    tripMembers,
    isDemoTrip,
    isOwner,
    canEdit,
    isReadOnly,
    isMember,
    destinationCoordinates,
    days,
    unassignedPlaces,
    activePlaceId,
    isDragging,
    selectedDayNumber,
    allMapPlaces,
    selectedDetailPlace,
    isDetailDrawerOpen,
    editingPlace,
    initTrip,
    loadDemoData,
    fetchTripMembers,
    updateTripVisibility,
    addDay,
    setActivePlace,
    setDragging,
    selectDay,
    openPlaceDetail,
    closePlaceDetail,
    openPlaceEdit,
    closePlaceEdit,
    addPlaceToDay,
    updatePlace,
    removePlace,
    reorderPlaceItem,
    calculateFractionalIndex,
  };
});
