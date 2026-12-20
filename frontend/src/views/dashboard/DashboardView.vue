<script setup lang="ts">
import { imageInputHint, imageInputTypes, isSupportedImage } from '@/utils/image-input';
import { useToastStore } from '@/stores/toast.store';
import { formatTravelDates } from '@/utils/trip-date';
import { ref, computed, onMounted, onUnmounted } from 'vue';
import { useRouter } from 'vue-router';
import { useAuthStore } from '@/stores/auth.store';
import CreateTripModal from '@/components/trips/CreateTripModal.vue';
import { useActivityStore } from '@/stores/activity.store';
import { getUpcomingTrip, getTripStatistics, uploadImage, updateTrip } from '@/services/trip.service';
import { checklistService, CHECKLIST_CATEGORIES } from '@/services/checklist.service';
import { exploreService } from '@/services/explore.service';
import {
  Compass,
  Luggage,
  Plane,
  History,
  MapPin,
  ArrowRight,
  Clock,
  CalendarDays,
  CheckCircle2,
  Circle,
  Plus,
  ChevronRight,
  ChevronLeft,
  Bookmark,
  Map,
  Star,
  Users,
  Heart,
  Edit3,
  Save,
  Eye,
  X,
  Camera,
  Loader2,
  Trash2,
} from 'lucide-vue-next';
import { tripCover, coverError } from '@/services/tripCover';
import mekongDeltaImage from '@/assets/trips/mekong-delta.jpg';
import baliImage from '@/assets/trips/bali.jpg';
import coastalEscapeImage from '@/assets/trips/coastal-escape.jpg';
import haGiangImage from '@/assets/trips/ha-giang.jpg';
import hoiAnImage from '@/assets/trips/hoi-an.jpg';

const router = useRouter();
const activityStore = useActivityStore();
const createTripModalOpen = ref(false);

const openCreateTripModal = () => {
  createTripModalOpen.value = true;
};

const onTripCreated = async () => {
  createTripModalOpen.value = false;
  await Promise.all([
    fetchUpcomingTrip(),
    fetchStatistics(),
    activityStore.loadActivities(),
  ]);
  router.push('/trips');
};

const bannerFileInput = ref<HTMLInputElement | null>(null);
const isUploadingBanner = ref(false);

const triggerBannerInput = (e?: Event) => {
  e?.stopPropagation();
  bannerFileInput.value?.click();
};

const toastStore = useToastStore();
const onBannerFileSelected = async (e: Event) => {
  const file = (e.target as HTMLInputElement).files?.[0];
  if (!file) return;
  if (!isSupportedImage(file)) {
    toastStore.error(imageInputHint);
    return;
  }

  try {
    isUploadingBanner.value = true;
    const url = await uploadImage(file);
    if (url && upcomingTrip.value) {
      upcomingTrip.value.coverImage = url;
      if (upcomingTrip.value.id) {
        await updateTrip(upcomingTrip.value.id, { cover_image_url: url });
      }
      activityStore.addActivity({
        type: 'UPDATE_COVER',
        text: `Bạn đã cập nhật ảnh bìa chuyến đi "${upcomingTrip.value.title}"`,
      });
    }
  } catch {
    toastStore.error('Không tải được ảnh bìa. Vui lòng thử lại.');
  } finally {
    isUploadingBanner.value = false;
    if (bannerFileInput.value) bannerFileInput.value.value = '';
  }
};

// ─── Clock & Date ────────────────────────────────────────────────
const now = ref(new Date());
let clockInterval: ReturnType<typeof setInterval>;
const authStore = useAuthStore();

onMounted(async () => {
  clockInterval = setInterval(() => {
    now.value = new Date();
  }, 1000);
  await Promise.all([
    fetchUpcomingTrip(),
    fetchStatistics(),
    activityStore.loadActivities(),
    fetchFeaturedExploreTrips(),
  ]);
});

const fetchUpcomingTrip = async () => {
  try {
    const response: any = await getUpcomingTrip();
    const data = response?.data || response;
    if (data && data.id) {
      upcomingTrip.value = mapUpcomingTrip(data);
    } else {
      upcomingTrip.value = null;
    }
  } catch (err) {
    upcomingTrip.value = null;
  } finally {
    loadChecklist();
  }
};

onUnmounted(() => {
  clearInterval(clockInterval);
});

const timeString = computed(() => {
  const h = now.value.getHours().toString().padStart(2, '0');
  const m = now.value.getMinutes().toString().padStart(2, '0');
  return `${h}:${m}`;
});

const dateString = computed(() => {
  return now.value.toLocaleDateString('vi-VN', {
    day: 'numeric',
    month: 'long',
    year: 'numeric',
  });
});

// Clock hands angles
const secondAngle = computed(() => now.value.getSeconds() * 6);
const minuteAngle = computed(() => now.value.getMinutes() * 6 + now.value.getSeconds() * 0.1);
const hourAngle = computed(() => (now.value.getHours() % 12) * 30 + now.value.getMinutes() * 0.5);

// ─── Calendar ────────────────────────────────────────────────────
const currentMonth = ref(now.value.getMonth());
const currentYear = ref(now.value.getFullYear());
const selectedDate = ref(
  new Date(now.value.getFullYear(), now.value.getMonth(), now.value.getDate()),
);

const monthName = computed(() => {
  const date = new Date(currentYear.value, currentMonth.value);
  return date.toLocaleDateString('vi-VN', { month: 'long', year: 'numeric' });
});

const capitalizedMonth = computed(() => {
  return monthName.value.charAt(0).toUpperCase() + monthName.value.slice(1);
});

const selectedDateLabel = computed(() => {
  const label = selectedDate.value.toLocaleDateString('vi-VN', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    year: 'numeric',
  });
  return label.charAt(0).toUpperCase() + label.slice(1);
});

const weekDays = ['T2', 'T3', 'T4', 'T5', 'T6', 'T7', 'CN'];

const calendarDays = computed(() => {
  const firstDay = new Date(currentYear.value, currentMonth.value, 1);
  const lastDay = new Date(currentYear.value, currentMonth.value + 1, 0);
  const startDay = firstDay.getDay() === 0 ? 6 : firstDay.getDay() - 1; // Monday = 0
  const totalDays = lastDay.getDate();
  const days: (number | null)[] = [];

  for (let i = 0; i < startDay; i++) days.push(null);
  for (let i = 1; i <= totalDays; i++) days.push(i);

  return days;
});

const isToday = (day: number | null) => {
  if (!day) return false;
  const today = now.value;
  return (
    day === today.getDate() &&
    currentMonth.value === today.getMonth() &&
    currentYear.value === today.getFullYear()
  );
};

const isSelectedDay = (day: number | null) =>
  Boolean(
    day &&
      day === selectedDate.value.getDate() &&
      currentMonth.value === selectedDate.value.getMonth() &&
      currentYear.value === selectedDate.value.getFullYear(),
  );

const selectCalendarDay = (day: number | null) => {
  if (!day) return;
  selectedDate.value = new Date(currentYear.value, currentMonth.value, day);
};

const changeMonth = (offset: number) => {
  const nextMonth = new Date(currentYear.value, currentMonth.value + offset, 1);
  const lastDayOfMonth = new Date(
    nextMonth.getFullYear(),
    nextMonth.getMonth() + 1,
    0,
  ).getDate();

  currentMonth.value = nextMonth.getMonth();
  currentYear.value = nextMonth.getFullYear();
  selectedDate.value = new Date(
    currentYear.value,
    currentMonth.value,
    Math.min(selectedDate.value.getDate(), lastDayOfMonth),
  );
};

// ─── Upcoming Trip (API) ────────────────────────────────────
const upcomingTrip = ref<any>(null);

// Trip dates are calendar dates, independent of the time zone in the API timestamp.
const dayStamp = (year: number, month: number, day: number) => Date.UTC(year, month, day);
const tripStamp = (date?: string) => date ? Date.parse(date.slice(0, 10)) : NaN;
const tripStatus = computed(() => {
  const today = dayStamp(now.value.getFullYear(), now.value.getMonth(), now.value.getDate());
  const trip = upcomingTrip.value;
  if (!trip || !Number.isFinite(trip.start)) return 'Chuyến đi của bạn';
  const days = (trip.start - today) / 86400000;
  if (days > 1) return `Còn ${days} ngày`;
  if (days === 1) return 'Khởi hành ngày mai';
  if (days === 0) return 'Khởi hành hôm nay';
  return today <= trip.end ? 'Đang diễn ra' : 'Đã kết thúc';
});
const inTrip = (day: number | null) => {
  const trip = upcomingTrip.value;
  if (!day || !trip) return false;
  const stamp = dayStamp(currentYear.value, currentMonth.value, day);
  return stamp >= trip.start && stamp <= trip.end;
};
const mapUpcomingTrip = (trip: any) => {
  const start = tripStamp(trip.start_date);
  const end = tripStamp(trip.end_date);
  const dateRange = Number.isFinite(start) && Number.isFinite(end)
    ? formatTravelDates(trip.start_date, trip.end_date) : trip.dateRange || '';
  const daysCount = trip.days?.length || trip._count?.days || (end - start) / 86400000 + 1;

  return {
    id: trip.id,
    title: trip.title,
    location: trip.destination || trip.location || '',
    duration: daysCount > 0 ? `${daysCount} ngày` : trip.duration || '',
    dateRange,
    start, end,
    members: trip.members_count || 1,
    coverImage: tripCover(trip.destination || trip.location, trip.cover_image_url || trip.coverImage),
  };
};

const openUpcomingTrip = () => {
  if (upcomingTrip.value.id) {
    router.push(`/planner/${upcomingTrip.value.id}`);
  }
};

// ─── Interactive & DB-Backed Checklist ───────────────────────────
interface ChecklistItem {
  id: string | number;
  text: string;
  category?: string;
  done: boolean;
}

const checklist = ref<ChecklistItem[]>([]);
const newItemText = ref('');
const newItemCategory = ref<string>(CHECKLIST_CATEGORIES[0]);

const loadChecklist = async () => {
  const tripId = upcomingTrip.value?.id;
  if (tripId) {
    try {
      const apiItems = await checklistService.getChecklists(tripId);
      checklist.value = (apiItems || []).map((i) => ({
        id: i.id,
        text: i.item_name,
        category: i.category || 'Đồ dùng cá nhân',
        done: i.is_checked,
      }));
      return;
    } catch {
      // Fallback gracefully if network fails
    }
  }

  const tripKey = tripId ? `wanderflow_checklist_${tripId}` : 'wanderflow_checklist_default';
  const saved = localStorage.getItem(tripKey);
  if (saved) {
    try {
      const parsed = JSON.parse(saved);
      if (Array.isArray(parsed)) {
        checklist.value = parsed;
        return;
      }
    } catch {
      // ignore
    }
  }
  checklist.value = [];
};

const saveChecklistLocal = () => {
  const tripKey = upcomingTrip.value?.id
    ? `wanderflow_checklist_${upcomingTrip.value.id}`
    : 'wanderflow_checklist_default';
  localStorage.setItem(tripKey, JSON.stringify(checklist.value));
};

const checklistDone = computed(() => checklist.value.filter((c) => c.done).length);

const toggleCheck = async (id: string | number) => {
  const item = checklist.value.find((c) => c.id === id);
  if (!item) return;

  const nextDone = !item.done;
  item.done = nextDone;

  if (upcomingTrip.value?.id && typeof id === 'string' && !id.startsWith('local-')) {
    try {
      await checklistService.updateItem(upcomingTrip.value.id, id, { is_checked: nextDone });
    } catch {
      item.done = !nextDone;
      return;
    }
  } else {
    saveChecklistLocal();
  }

  if (item.done) {
    activityStore.addActivity({
      type: 'CHECKLIST',
      text: `Bạn đã chuẩn bị xong: "${item.text}"`,
    });
  }
};

const addChecklistItem = async () => {
  const text = newItemText.value.trim();
  if (!text) return;

  const tripId = upcomingTrip.value?.id;
  if (tripId) {
    try {
      const created = await checklistService.addItem(tripId, {
        item_name: text,
        category: newItemCategory.value,
      });
      checklist.value.push({
        id: created.id,
        text: created.item_name,
        category: created.category || newItemCategory.value,
        done: created.is_checked,
      });
      newItemText.value = '';
      activityStore.addActivity({
        type: 'CHECKLIST',
        text: `Bạn đã thêm mục chuẩn bị: "${text}"`,
      });
      return;
    } catch {
      // Fallback below
    }
  }

  checklist.value.push({
    id: `local-${Date.now()}`,
    text,
    category: newItemCategory.value,
    done: false,
  });
  newItemText.value = '';
  saveChecklistLocal();
  activityStore.addActivity({
    type: 'CHECKLIST',
    text: `Bạn đã thêm mục chuẩn bị: "${text}"`,
  });
};

const removeChecklistItem = async (id: string | number) => {
  const prev = [...checklist.value];
  checklist.value = checklist.value.filter((c) => c.id !== id);

  if (upcomingTrip.value?.id && typeof id === 'string' && !id.startsWith('local-')) {
    try {
      await checklistService.deleteItem(upcomingTrip.value.id, id);
    } catch {
      checklist.value = prev;
    }
  } else {
    saveChecklistLocal();
  }
};

// ─── Real Activity Icon Resolver ────────────────────────────────
const handleClearActivities = () => {
  activityStore.clearActivities();
};

const getActivityIcon = (iconName?: string) => {
  switch (iconName) {
    case 'Plus':
      return Plus;
    case 'Trash2':
      return Trash2;
    case 'MapPin':
      return Map;
    case 'CheckCircle2':
      return CheckCircle2;
    case 'Camera':
      return Camera;
    default:
      return Edit3;
  }
};

// ─── Real Statistics (API) ───────────────────────────────────────
const stats = ref([
  { label: 'chuyến sắp tới', value: 0, icon: CalendarDays, color: 'text-brand-blue' },
  { label: 'địa điểm đã lưu', value: 0, icon: Bookmark, color: 'text-brand-orange' },
  { label: 'lịch trình đã tạo', value: 0, icon: Map, color: 'text-emerald-500' },
]);

const fetchStatistics = async () => {
  try {
    const response: any = await getTripStatistics();
    const data = response?.data || response;
    if (data) {
      stats.value = [
        {
          label: 'chuyến sắp tới',
          value: data.upcoming_count ?? 0,
          icon: CalendarDays,
          color: 'text-brand-blue',
        },
        {
          label: 'địa điểm đã lưu',
          value: data.saved_places_count ?? 0,
          icon: Bookmark,
          color: 'text-brand-orange',
        },
        {
          label: 'lịch trình đã tạo',
          value: data.total_trips_count ?? 0,
          icon: Map,
          color: 'text-emerald-500',
        },
      ];
    }
  } catch (err) {
    console.error('Lỗi tải thống kê:', err);
  }
};

// ─── Featured Itineraries (Real Explore API + Curated Fallback) ─
const featuredTrips = ref<Array<{
  id: string | number;
  title: string;
  duration: string;
  rating: string | number;
  saves: number;
  image: string;
  isReal?: boolean;
}>>([
  {
    id: 1,
    title: 'Hương vị miền Tây',
    duration: '3 ngày',
    rating: 4.8,
    saves: 105,
    image: mekongDeltaImage,
  },
  {
    id: 2,
    title: 'Bali, chậm một nhịp',
    duration: '5 ngày',
    rating: 4.7,
    saves: 298,
    image: baliImage,
  },
  {
    id: 3,
    title: 'Lang thang phố biển',
    duration: '4 ngày',
    rating: 4.6,
    saves: 185,
    image: coastalEscapeImage,
  },
  {
    id: 4,
    title: 'Cao nguyên đá Hà Giang',
    duration: '4 ngày',
    rating: 4.9,
    saves: 142,
    image: haGiangImage,
  },
  {
    id: 5,
    title: 'Phố cổ Hội An',
    duration: '3 ngày',
    rating: 4.8,
    saves: 302,
    image: hoiAnImage,
  },
]);

const fetchFeaturedExploreTrips = async () => {
  try {
    const res = await exploreService.getExploreTrips({ sort: 'popular', limit: 6 });
    if (res?.items && res.items.length > 0) {
      featuredTrips.value = res.items.map((item) => ({
        id: item.id,
        title: item.title,
        duration: `${item.days_count} ngày`,
        rating: item.likes_count,
        saves: item.bookmarks_count + item.clone_count,
        image: tripCover(item.destination, item.cover_image_url),
        isReal: true,
      }));
    }
  } catch {
    // keep curated fallback cards if no public explore trips yet
  }
};

// Featured trips scroll
const featuredScroller = ref<HTMLElement | null>(null);

const scrollFeatured = (direction: 'left' | 'right') => {
  if (featuredScroller.value) {
    const scrollAmount = 280;
    featuredScroller.value.scrollBy({
      left: direction === 'right' ? scrollAmount : -scrollAmount,
      behavior: 'smooth',
    });
  }
};
</script>

<template>
  <div class="flex flex-col gap-4 pb-4">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <h1 class="page-heading break-words min-w-0">Chào <span class="welcome-name">{{ authStore.displayName }}</span>!</h1>
      <button v-if="upcomingTrip?.id" class="action-button rounded-full bg-orange-600 hover:bg-orange-700" @click="openCreateTripModal">
        <Plus :size="17" /> Tạo chuyến đi mới
      </button>
    </div>

    <button type="button" class="discovery group" @click="router.push({ name: 'Explore' })">
      <Compass class="shrink-0" :size="26" :stroke-width="1.7" />
      <span class="text-left">
        <strong class="block font-bold">Khám phá điểm đến mới</strong>
        <span class="hidden sm:block text-sm mt-0.5 text-teal-50">Xem lịch trình từ cộng đồng TripPlanner</span>
      </span>
      <span class="flight" aria-hidden="true">
        <svg viewBox="0 0 280 58" fill="none" preserveAspectRatio="none">
          <path d="M2 45 C80 46 150 -12 129 34 C115 63 65 17 170 24 Q219 28 260 13"
            stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-dasharray="4 6" />
        </svg>
        <Plane :size="24" fill="currentColor" />
      </span>
      <span class="discovery-arrow"><ArrowRight :size="18" /></span>
    </button>

    <div class="grid grid-cols-1 lg:grid-cols-5 gap-4">
      <!-- ─── LEFT COLUMN (3/5) ─────────────────────────────── -->
      <div class="min-w-0 lg:col-span-3 flex flex-col gap-4">
        <!-- 2a. UNIFIED UPCOMING TRIP & CHECKLIST CARD -->
        <div class="dashboard-panel bg-white rounded-3xl border border-slate-100 shadow-sm overflow-hidden flex flex-col">
          <!-- Top: Upcoming Trip Banner (Khi có chuyến đi) -->
          <div
            v-if="upcomingTrip && upcomingTrip.id"
            class="relative overflow-hidden cursor-pointer group"
            @click="openUpcomingTrip"
          >
            <img
              :src="upcomingTrip.coverImage" @error="coverError"
              :alt="upcomingTrip.title"
              class="w-full h-60 sm:h-64 object-cover object-[center_74%] transition-transform duration-500 group-hover:scale-[1.025]"
            />
            <!-- Dark gradient overlay covering bottom half -->
            <div class="absolute inset-0 bg-gradient-to-t from-slate-950/95 via-slate-950/45 to-transparent"></div>

            <span class="absolute top-4 left-4 max-sm:left-2 max-sm:text-xs inline-flex items-center gap-1.5 rounded-full bg-white/95 text-teal-800 text-xs font-bold px-3 py-2 shadow-sm">
              <CalendarDays :size="14" /> {{ tripStatus }}
            </span>

            <!-- Change banner image button -->
            <button
              type="button"
              class="absolute top-4 right-4 max-sm:right-2 bg-black/60 hover:bg-black/80 text-white/90 hover:text-white px-3 py-2 rounded-full text-xs font-semibold flex items-center gap-1.5 backdrop-blur-md border border-white/20 transition-all z-10 shadow-sm cursor-pointer"
              :disabled="isUploadingBanner"
              title="Đổi ảnh bìa chuyến đi"
              @click.stop.prevent="triggerBannerInput"
            >
              <Loader2 v-if="isUploadingBanner" class="w-3 h-3 animate-spin" />
              <Camera v-else class="w-3 h-3" />
              <span class="hidden sm:inline">{{ isUploadingBanner ? 'Đang tải...' : 'Đổi ảnh' }}</span>
            </button>

            <div class="absolute bottom-4 inset-x-4 sm:inset-x-6 text-white">
              <h3 class="text-xl sm:text-2xl font-bold tracking-tight leading-tight line-clamp-2 break-words">{{ upcomingTrip.title }}</h3>
              <div class="flex flex-wrap items-center gap-x-4 gap-y-1 mt-2 text-[13px]">
                <span v-if="upcomingTrip.location && !upcomingTrip.title.includes(upcomingTrip.location)" class="inline-flex items-center gap-1.5">
                  <MapPin :size="15" /> {{ upcomingTrip.location }}
                </span>
                <span class="inline-flex items-center gap-1.5"><CalendarDays :size="15" /> {{ upcomingTrip.dateRange }}</span>
                <span v-if="upcomingTrip.duration && !upcomingTrip.title.includes(upcomingTrip.duration)">{{ upcomingTrip.duration }}</span>
              </div>
              <div class="flex flex-wrap items-center justify-between gap-2 mt-4">
                <span class="inline-flex items-center gap-1.5 text-xs"><Users :size="16" /> {{ upcomingTrip.members }} thành viên</span>
                <button
                  class="px-4 py-2.5 bg-white hover:bg-teal-50 text-[#0f766e] text-xs font-bold rounded-full transition-all duration-200 shadow-sm active:scale-95 flex items-center gap-1"
                  @click.stop="openUpcomingTrip"
                >
                  Mở lịch trình <ArrowRight :size="15" />
                </button>
              </div>
            </div>
          </div>

          <!-- Empty State khi người dùng chưa có chuyến đi nào -->
          <div
            v-else
            class="relative overflow-hidden p-8 bg-slate-900 text-white flex flex-col items-center justify-center text-center min-h-[220px]"
          >
            <div class="w-12 h-12 rounded-2xl bg-teal-500/20 border border-teal-500/30 flex items-center justify-center mb-3">
              <Compass class="w-6 h-6 text-teal-400" />
            </div>
            <h3 class="font-extrabold text-white text-base sm:text-lg">Chưa có chuyến đi sắp tới</h3>
            <p class="text-slate-100 text-sm mt-1 max-w-sm mb-4">Chọn điểm đến và ngày khởi hành để bắt đầu.</p>
            <button
              class="action-button rounded-full bg-orange-600 hover:bg-orange-700"
              @click.stop="openCreateTripModal"
            >
              <Plus class="w-4 h-4" />
              Tạo chuyến đi mới
            </button>
          </div>

          <!-- Bottom: Checklist & Action -->
          <div class="packing p-4 sm:p-5 flex flex-col">
            <!-- Header -->
            <div class="flex items-center justify-between mb-3">
              <h3 class="flex items-center gap-2 font-bold text-slate-800 text-base"><Luggage :size="19" class="text-teal-700" /> Chuẩn bị hành lý</h3>
              <span class="progress-count text-xs font-bold">{{ checklistDone }}/{{ checklist.length }}</span>
            </div>

            <!-- Progress bar -->
            <div class="w-full h-1.5 bg-[#e2f2ef] rounded-full mb-4 overflow-hidden">
              <div
                class="h-full bg-gradient-to-r from-teal-700 to-emerald-400 rounded-full transition-all duration-300"
                :style="{ width: `${checklist.length > 0 ? (checklistDone / checklist.length) * 100 : 0}%` }"
              ></div>
            </div>

            <!-- Checklist items -->
            <div v-if="checklist.length > 0" class="space-y-3">
              <div
                v-for="item in checklist"
                :key="item.id"
                class="flex items-center justify-between group cursor-pointer select-none py-0.5"
                @click="toggleCheck(item.id)"
              >
                <div class="flex items-center gap-3">
                  <!-- Custom Checkbox -->
                  <div
                    class="w-5 h-5 rounded-md flex items-center justify-center transition-all duration-200"
                    :class="item.done ? 'bg-[#0d9488] text-white shadow-xs' : 'border border-slate-300 hover:border-slate-400 bg-white'"
                  >
                    <svg
                      v-if="item.done"
                      class="w-3.5 h-3.5"
                      fill="none"
                      stroke="currentColor"
                      viewBox="0 0 24 24"
                      stroke-width="3"
                    >
                      <path stroke-linecap="round" stroke-linejoin="round" d="M5 13l4 4L19 7"></path>
                    </svg>
                  </div>

                  <!-- Text -->
                  <div class="flex items-center gap-2 min-w-0">
                    <span
                      :class="[
                        'text-xs font-medium transition-all duration-200',
                        item.done ? 'text-slate-400 line-through' : 'text-slate-700',
                      ]"
                    >
                      {{ item.text }}
                    </span>
                    <span
                      v-if="item.category"
                      class="px-1.5 py-0.2 rounded-md bg-slate-100 text-slate-500 text-xs font-medium whitespace-nowrap"
                    >
                      {{ item.category }}
                    </span>
                  </div>
                </div>

                <!-- Delete item on hover -->
                <button
                  class="opacity-0 group-hover:opacity-100 text-slate-300 hover:text-rose-500 transition-opacity p-1 text-xs"
                  title="Xóa mục này"
                  @click.stop="removeChecklistItem(item.id)"
                >
                  <X class="w-3.5 h-3.5" />
                </button>
              </div>
            </div>

            <!-- Empty state when no items -->
            <div
              v-else
              class="py-4 px-3 text-center text-sm text-slate-500 bg-slate-50/60 rounded-xl border border-dashed border-slate-200/80 my-1"
            >
              Thêm những món cần mang theo vào danh sách.
            </div>

            <!-- Add new item quick input -->
            <div class="mt-3.5 pt-2 flex flex-wrap items-center gap-2">
              <select
                v-model="newItemCategory"
                aria-label="Nhóm đồ dùng" class="max-sm:w-full min-h-10 text-sm font-medium bg-slate-50 border border-slate-200 rounded-xl px-2 py-1.5 text-slate-600 focus:outline-none"
              >
                <option v-for="cat in CHECKLIST_CATEGORIES" :key="cat" :value="cat">{{ cat }}</option>
              </select>
              <input
                v-model="newItemText"
                type="text"
                placeholder="Thêm đồ cần mang theo" aria-label="Đồ cần mang theo"
                class="flex-1 min-w-[140px] min-h-10 text-sm bg-slate-50 border border-slate-200 rounded-xl px-3 py-1.5 focus:outline-none focus:border-[#0d9488] focus:bg-white transition-all text-slate-700 placeholder:text-slate-400"
                @keyup.enter="addChecklistItem"
              />
              <button
                v-if="newItemText.trim()"
                class="px-3 min-h-10 bg-teal-700 hover:bg-[#0b7a6f] text-white text-xs font-bold rounded-xl transition-colors shadow-xs"
                @click="addChecklistItem"
              >
                Thêm
              </button>
            </div>

          </div>
        </div>

        <!-- 2c. STATISTICS — Kế hoạch chuyến đi -->
        <div class="dashboard-panel summary-panel bg-white rounded-2xl border border-slate-100 shadow-sm p-5">
          <div class="flex flex-wrap items-center justify-between gap-2 mb-4">
            <div class="flex items-center gap-2">
              <Map class="w-4 h-4 text-brand-blue" />
              <h3 class="font-bold text-slate-900 text-base">Kế hoạch chuyến đi</h3>
            </div>
            <button
              class="text-teal-700 whitespace-nowrap text-xs font-semibold hover:underline cursor-pointer"
              @click="router.push('/trips')"
            >
              Chi tiết →
            </button>
          </div>
          <div class="grid grid-cols-3 gap-3">
            <div
              v-for="stat in stats"
              :key="stat.label"
              class="stat-tile bg-slate-50 rounded-xl p-4 max-sm:px-1 flex flex-col items-center gap-2 hover:bg-slate-100 transition-colors duration-150"
            >
              <div
                class="w-9 h-9 rounded-full bg-white shadow-sm flex items-center justify-center"
              >
                <component :is="stat.icon" class="w-4 h-4" :class="stat.color" />
              </div>
              <span class="text-xl font-extrabold text-slate-900">{{ stat.value }}</span>
              <span class="text-xs text-slate-500 font-medium text-center leading-tight">{{ stat.label }}</span>
            </div>
          </div>
        </div>
      </div>

      <!-- ─── RIGHT COLUMN (2/5) ────────────────────────────── -->
      <div class="min-w-0 lg:col-span-2 flex flex-col gap-4">
        <!-- 2d. CLOCK & CALENDAR -->
        <div class="dashboard-panel calendar-panel bg-white rounded-2xl border border-slate-100 shadow-sm p-5">
          <!-- Clock -->
          <div class="clock-head flex items-center gap-4">
            <!-- Analog clock -->
            <div class="relative w-16 h-16 flex-shrink-0">
              <svg viewBox="0 0 100 100" class="w-full h-full">
                <!-- Clock face -->
                <circle cx="50" cy="50" r="48" fill="none" stroke="#E2E8F0" stroke-width="2" />
                <circle cx="50" cy="50" r="44" fill="#F8FAFC" />
                <!-- Hour markers -->
                <line
                  v-for="i in 12"
                  :key="'h' + i"
                  :x1="50 + 38 * Math.cos(((i * 30 - 90) * Math.PI) / 180)"
                  :y1="50 + 38 * Math.sin(((i * 30 - 90) * Math.PI) / 180)"
                  :x2="50 + 42 * Math.cos(((i * 30 - 90) * Math.PI) / 180)"
                  :y2="50 + 42 * Math.sin(((i * 30 - 90) * Math.PI) / 180)"
                  stroke="#94A3B8"
                  stroke-width="2"
                  stroke-linecap="round"
                />
                <!-- Hour hand -->
                <line
                  x1="50"
                  y1="50"
                  :x2="50 + 24 * Math.cos(((hourAngle - 90) * Math.PI) / 180)"
                  :y2="50 + 24 * Math.sin(((hourAngle - 90) * Math.PI) / 180)"
                  stroke="#0F172A"
                  stroke-width="3"
                  stroke-linecap="round"
                />
                <!-- Minute hand -->
                <line
                  x1="50"
                  y1="50"
                  :x2="50 + 32 * Math.cos(((minuteAngle - 90) * Math.PI) / 180)"
                  :y2="50 + 32 * Math.sin(((minuteAngle - 90) * Math.PI) / 180)"
                  stroke="#0284C7"
                  stroke-width="2"
                  stroke-linecap="round"
                />
                <!-- Second hand -->
                <line
                  x1="50"
                  y1="50"
                  :x2="50 + 34 * Math.cos(((secondAngle - 90) * Math.PI) / 180)"
                  :y2="50 + 34 * Math.sin(((secondAngle - 90) * Math.PI) / 180)"
                  stroke="#F97316"
                  stroke-width="1"
                  stroke-linecap="round"
                />
                <!-- Center dot -->
                <circle cx="50" cy="50" r="3" fill="#0F172A" />
              </svg>
            </div>
            <div>
              <p class="text-2xl font-extrabold text-slate-900 tracking-tight">{{ timeString }}</p>
              <p class="text-sm text-slate-600 mt-0.5">{{ dateString }}</p>
            </div>
          </div>

          <!-- Calendar -->
          <div>
            <div class="flex items-center justify-between mb-3">
              <h4 class="text-sm font-bold text-slate-700">{{ capitalizedMonth }}</h4>
              <div class="flex items-center gap-1">
                <button
                  type="button"
                  aria-label="Tháng trước"
                  class="w-7 h-7 flex items-center justify-center rounded-lg text-slate-500 hover:bg-slate-100 hover:text-slate-800 transition-colors"
                  @click="changeMonth(-1)"
                >
                  <ChevronLeft class="w-4 h-4" />
                </button>
                <button
                  type="button"
                  aria-label="Tháng sau"
                  class="w-7 h-7 flex items-center justify-center rounded-lg text-slate-500 hover:bg-slate-100 hover:text-slate-800 transition-colors"
                  @click="changeMonth(1)"
                >
                  <ChevronRight class="w-4 h-4" />
                </button>
              </div>
            </div>
            <!-- Weekday headers -->
            <div class="grid grid-cols-7 gap-1 mb-1">
              <div
                v-for="day in weekDays"
                :key="day"
                class="text-center text-xs font-semibold text-slate-500 py-1"
              >
                {{ day }}
              </div>
            </div>
            <!-- Days -->
            <div class="grid grid-cols-7 gap-1">
              <button
                v-for="(day, index) in calendarDays"
                :key="'d' + index"
                type="button"
                :disabled="!day"
                :aria-pressed="isSelectedDay(day)"
                :title="inTrip(day) ? upcomingTrip.title : undefined"
                :aria-label="day ? `${day} ${capitalizedMonth}` : undefined"
                class="text-center py-2 text-sm rounded-lg transition-colors duration-150 disabled:cursor-default"
                :class="[
                  day && !isSelectedDay(day) ? 'cursor-pointer hover:bg-slate-100' : '',
                  isSelectedDay(day)
                    ? 'bg-teal-700 text-white font-bold'
                    : inTrip(day) ? 'bg-teal-50 text-teal-800 font-bold border-b-2 border-teal-500'
                    : isToday(day)
                      ? 'text-brand-blue font-bold ring-1 ring-brand-blue/40'
                      : 'text-slate-600',
                ]"
                @click="selectCalendarDay(day)"
              >
                {{ day || '' }}
              </button>
            </div>
            <p class="mt-3 text-xs text-slate-500">
              <span class="font-semibold text-slate-600">{{ selectedDateLabel }}</span>
              <button v-if="inTrip(selectedDate.getDate()) && selectedDate.getMonth() === currentMonth && selectedDate.getFullYear() === currentYear"
                class="block mt-1 text-teal-700 font-semibold hover:underline" @click="openUpcomingTrip">{{ upcomingTrip.title }} →</button>
            </p>
          </div>
        </div>

        <!-- 2e. ACTIVITY FEED — Hoạt động gần đây -->
        <div class="dashboard-panel activity-panel bg-white rounded-2xl border border-slate-100 shadow-sm p-5 flex flex-col">
          <div class="flex items-center justify-between mb-4">
            <h3 class="flex items-center gap-2 font-bold text-slate-900 text-base"><History :size="19" class="text-teal-700" /> Hoạt động gần đây</h3>
            <button
              v-if="activityStore.activities.length > 0"
              type="button"
              class="text-slate-400 hover:text-rose-500 text-xs font-semibold hover:underline cursor-pointer transition-colors"
              @click="handleClearActivities"
            >
              Xóa lịch sử
            </button>
          </div>
          <div v-if="activityStore.activities.length > 0" class="space-y-3">
            <div
              v-for="activity in activityStore.activities"
              :key="activity.id"
              class="flex items-start gap-3 py-2 px-2 rounded-xl hover:bg-slate-50 transition-colors duration-150"
            >
              <div
                class="w-8 h-8 rounded-full flex items-center justify-center flex-shrink-0 mt-0.5"
                :style="{ backgroundColor: activity.color + '15' }"
              >
                <component
                  :is="getActivityIcon(activity.iconName)"
                  class="w-3.5 h-3.5"
                  :style="{ color: activity.color }"
                />
              </div>
              <div class="flex-1 min-w-0">
                <p class="text-xs text-slate-700 leading-relaxed font-medium">{{ activity.text }}</p>
                <p class="text-xs text-slate-500 mt-0.5">{{ activity.time }}</p>
              </div>
            </div>
          </div>
          <!-- Empty State khi chưa có hoạt động nào -->
          <div v-else class="py-4 flex flex-col items-center justify-center text-center">
            <div class="w-10 h-10 rounded-full bg-slate-50 flex items-center justify-center text-slate-300 mb-2">
              <Clock class="w-5 h-5 stroke-[1.5]" />
            </div>
            <p class="text-xs font-semibold text-slate-600">Chưa có hoạt động nào</p>
            <p class="text-sm text-slate-500 mt-1 max-w-[300px]">Khi bạn thêm điểm đến hoặc chuẩn bị hành lý, các cập nhật sẽ hiện ở đây.</p>
          </div>
        </div>
      </div>
    </div>

    <!-- ═══════════════════════════════════════════════════════════
         3. FEATURED ITINERARIES — Lịch trình nổi bật
         ═══════════════════════════════════════════════════════════ -->
    <div class="rounded-2xl border border-slate-100 bg-white/95 shadow-sm p-4 sm:p-5">
      <div class="flex items-center justify-between mb-3">
        <div>
          <span class="section-label">Gợi ý cho bạn</span>
          <h3 class="font-bold text-slate-900 text-base mt-0.5">Lịch trình nổi bật</h3>
        </div>
        <button
          class="text-teal-700 whitespace-nowrap text-xs font-semibold hover:underline cursor-pointer"
          @click="router.push('/explore')"
        >
          Khám phá
        </button>
      </div>
      <div class="relative">
        <!-- Scroll buttons -->
        <button
          class="absolute -left-2 top-1/2 -translate-y-1/2 z-10 w-8 h-8 bg-white shadow-lg border border-slate-100 rounded-full flex items-center justify-center text-slate-500 hover:text-slate-700 hover:shadow-xl transition-all duration-200 cursor-pointer"
          @click="scrollFeatured('left')"
        >
          <ChevronLeft class="w-4 h-4" />
        </button>
        <button
          class="absolute -right-2 top-1/2 -translate-y-1/2 z-10 w-8 h-8 bg-white shadow-lg border border-slate-100 rounded-full flex items-center justify-center text-slate-500 hover:text-slate-700 hover:shadow-xl transition-all duration-200 cursor-pointer"
          @click="scrollFeatured('right')"
        >
          <ChevronRight class="w-4 h-4" />
        </button>
        <!-- Cards scroller -->
        <div
          ref="featuredScroller"
          class="flex gap-4 overflow-x-auto scrollbar-hide pb-2 px-1"
          style="scroll-snap-type: x mandatory"
        >
          <div
            v-for="trip in featuredTrips"
            :key="trip.id"
            class="flex-shrink-0 w-52 bg-white rounded-2xl border border-slate-100 shadow-sm overflow-hidden hover:shadow-md transition-all duration-200 cursor-pointer group"
            style="scroll-snap-align: start"
            @click="trip.isReal ? router.push(`/share/${trip.id}`) : router.push('/explore')"
          >
            <div class="relative h-28 overflow-hidden">
              <img
                :src="trip.image" @error="coverError"
                :alt="trip.title"
                class="w-full h-full object-cover group-hover:scale-[1.025] transition-transform duration-300"
              />
              <span
                class="absolute top-2 right-2 px-2 py-0.5 bg-white/90 backdrop-blur-sm text-xs font-bold text-brand-orange rounded-full"
              >
                {{ trip.duration }}
              </span>
            </div>
            <div class="p-3">
              <h4 class="text-xs font-bold text-slate-900 truncate">{{ trip.title }}</h4>
              <div class="flex items-center justify-between mt-2">
                <div class="flex items-center gap-1">
                  <Star class="w-3 h-3 text-amber-400 fill-amber-400" />
                  <span class="text-xs font-semibold text-slate-700">{{ trip.rating }}</span>
                </div>
                <div class="flex items-center gap-1 text-slate-400">
                  <Eye class="w-3 h-3" />
                  <span class="text-xs">{{ trip.saves }} lượt lưu</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>

  <CreateTripModal v-if="createTripModalOpen" @close="createTripModalOpen = false" @created="onTripCreated" />

  <!-- Hidden input for banner upload (placed outside clickable card to avoid event bubbling) -->
  <input
    ref="bannerFileInput"
    type="file"
    :accept="imageInputTypes"
    class="hidden"
    @click.stop
    @change="onBannerFileSelected"
  />
</template>

<style scoped>
.welcome-name { color:#095f60; }
.discovery {
  position:relative; isolation:isolate; overflow:hidden;
  display:flex; align-items:center; gap:14px; padding:14px 20px;
  border-radius:18px; color:white; background:#064d52;
  box-shadow:0 5px 16px #0b49441c;
}
.discovery::before {
  content:''; position:absolute; inset:0; z-index:-1;
  background:linear-gradient(95deg,#064947 2%,#096863 38%,#06545d60 92%),
    url('@/assets/my_planner/NinhBinh.png') center 51% / cover;
}
.discovery-arrow {
  display:grid; place-items:center; border-radius:50%; flex:none;
  margin-left:auto; width:36px; height:36px; background:white; color:#075e5b;
}
.flight { position:absolute; right:12%; width:30%; color:#ffffffba; pointer-events:none; }
.flight svg:first-child { width:100%; height:58px; }
.flight svg:last-child { position:absolute; top:1px; right:1%; transform:rotate(24deg); color:#ffce8b; }
.dashboard-panel { box-shadow:0 6px 20px #10375010,0 1px 3px #1037500d; border-radius:20px; }
.clock-head {
  position:relative; isolation:isolate; overflow:hidden; padding:18px 20px;
  margin:-20px -20px 16px; border-radius:20px 20px 0 0;
  background:linear-gradient(110deg,#e0f6f3,#c7e9ee);
}
.clock-head::after {
  content:''; position:absolute; inset:0; z-index:-1;
  background:linear-gradient(95deg,#e0f6f3 35%,transparent),url('@/assets/landing-bg.png') right 70% / cover;
  opacity:.75;
}
.clock-head svg { filter:drop-shadow(0 3px 5px #1157641c); }
.packing { background:linear-gradient(180deg,#effaf7,white 80%); }
.progress-count { padding:3px 10px; color:#075e54; background:#d0f2e8; border-radius:20px; }
.activity-panel { background:linear-gradient(135deg,white 30%,#edf6fe); }
.stat-tile:first-child { background:#e9f4ff; }
.stat-tile:nth-child(2) { background:#fff1e2; }
.stat-tile:last-child { background:#e0f7ee; }
:global(html.dark .welcome-name) { color:#5eead4; }
:global(html.dark .packing), :global(html.dark .clock-head), :global(html.dark .stat-tile),
:global(html.dark .activity-panel) { background:#20344a; }
:global(html.dark .clock-head::after) { opacity:.13; }
@media (prefers-reduced-motion:no-preference) {
  .flight svg:last-child,.discovery-arrow { transition:translate .25s ease; }
  .discovery:hover .flight svg:last-child { translate:6px -3px; }
  .discovery:hover .discovery-arrow { translate:3px; }
}
@media(max-width:1023px) { .flight { display:none; } }
@media(max-width:640px) {
  .discovery { padding:12px; gap:9px; font-size:14px; }
  .discovery-arrow { height:30px; width:30px; }
  .clock-head { gap:10px; padding-inline:14px; }
  .clock-head::after { opacity:.35; }
}

/* Hide scrollbar for featured trips */
.scrollbar-hide {
  -ms-overflow-style: none;
  scrollbar-width: none;
}
.scrollbar-hide::-webkit-scrollbar {
  display: none;
}
</style>
