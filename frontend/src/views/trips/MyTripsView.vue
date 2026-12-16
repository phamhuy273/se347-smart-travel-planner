<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import {
  Search,
  X,
  Plus,
  Layers,
  Compass,
  Users,
  Bookmark,
  Map as MapIcon,
  ArrowRight,
  AlertCircle,
} from 'lucide-vue-next';
import TripCard from '@/components/trips/TripCard.vue';
import CreateTripModal from '@/components/trips/CreateTripModal.vue';
import EditTripModal from '@/components/trips/EditTripModal.vue';
import type { Trip } from '@/types/trip';
import { getTrips, deleteTrip } from '@/services/trip.service';
import { useAuthStore } from '@/stores/auth.store';
import { useActivityStore } from '@/stores/activity.store';
import { useToastStore } from '@/stores/toast.store';

const router = useRouter();
const authStore = useAuthStore();
const activityStore = useActivityStore();
const toastStore = useToastStore();

const tabs = [
  { id: 'Tất cả', label: 'Tất cả', icon: Layers },
  { id: 'Của tôi', label: 'Của tôi', icon: Compass },
  { id: 'Được mời', label: 'Được mời', icon: Users },
  { id: 'Đã lưu', label: 'Đã lưu', icon: Bookmark },
] as const;

const activeTab = ref<(typeof tabs)[number]['id']>('Của tôi');
const query = ref('');
const route = useRoute();
const startWithAi = ref(route.query.create === 'ai');
const createModalOpen = ref(startWithAi.value);
function closeCreate() {
  createModalOpen.value = false;
  startWithAi.value = false;
}
const editingTrip = ref<Trip | null>(null);
const tripList = ref<Trip[]>([]);
const loading = ref(false);
const error = ref('');

const mapTripFromApi = (t: any): Trip => {
  const ownerName = t.owner?.full_name || authStore.displayName;
  const start = t.start_date ? new Date(t.start_date) : null;
  const end = t.end_date ? new Date(t.end_date) : null;
  const formatDate = (d: Date) => d.toLocaleDateString('vi-VN');
  const dates = start && end ? `${formatDate(start)} - ${formatDate(end)}` : t.dates || '';
  const daysCount = t._count?.days || t.days?.length || 0;
  const isOwner = Boolean(t.my_role === 'OWNER' || (authStore.user?.id && t.owner_id === authStore.user.id));
  const isShared = Boolean(!isOwner && (t.my_role === 'EDITOR' || t.my_role === 'VIEWER'));
  const isSaved = Boolean(t.bookmarked || t.is_bookmarked);

  return {
    id: t.id,
    title: t.title,
    dates,
    duration: daysCount > 0 ? `${daysCount} ngày` : t.duration,
    members: t.members_count || 1,
    members_count: t.members_count || 1,
    location: t.destination || t.location,
    destination: t.destination,
    author: ownerName,
    owner: t.owner,
    image: t.cover_image_url || t.image || '',
    cover_image_url: t.cover_image_url,
    status:
      t.visibility === 'PUBLIC'
        ? 'Công khai'
        : t.visibility === 'UNLISTED'
        ? 'Chia sẻ qua link'
        : 'Đang lên kế hoạch',
    secondary: isOwner ? 'Của tôi' : isShared ? 'Được mời' : isSaved ? 'Đã lưu' : undefined,
    my_role: t.my_role ?? (isOwner ? 'OWNER' : null),
    is_bookmarked: isSaved,
    visibility: t.visibility,
    description: t.description,
    start_date: t.start_date,
    end_date: t.end_date,
    days: t.days,
    _count: t._count,
  };
};

const fetchTrips = async () => {
  loading.value = true;
  error.value = '';
  try {
    const tabMap: Record<string, string> = {
      'Tất cả': 'all',
      'Của tôi': 'mine',
      'Được mời': 'shared',
      'Đã lưu': 'saved',
    };
    const response: any = await getTrips({ tab: tabMap[activeTab.value] });
    const data = response?.data || response;
    const list = Array.isArray(data) ? data : data?.trips || [];
    tripList.value = list.map((t: any) => mapTripFromApi(t));
  } catch (err: any) {
    error.value = err?.message || 'Không thể tải danh sách chuyến đi.';
  } finally {
    loading.value = false;
  }
};

onMounted(() => {
  if (startWithAi.value) {
    const query = { ...route.query };
    delete query.create;
    router.replace({ query });
  }
  fetchTrips();
});

const visibleTrips = computed(() => {
  const q = query.value.trim().toLocaleLowerCase('vi');
  if (!q) return tripList.value;
  return tripList.value.filter(
    (t) =>
      t.title.toLocaleLowerCase('vi').includes(q) ||
      (t.destination || t.location || '').toLocaleLowerCase('vi').includes(q),
  );
});

const onTripCreated = (trip: Trip) => {
  tripList.value.unshift(trip);
  fetchTrips().catch(() => {});
};

const onEditTrip = (trip: Trip) => {
  editingTrip.value = trip;
};

const onTripUpdated = () => {
  editingTrip.value = null;
  fetchTrips().catch(() => {});
};

const onDeleteTrip = async (trip: Trip) => {
  if (!trip.id) return;
  const isConfirmed = window.confirm(
    `Bạn có chắc chắn muốn xóa chuyến đi "${trip.title}" không? Hành động này không thể hoàn tác.`,
  );
  if (!isConfirmed) return;

  try {
    await deleteTrip(String(trip.id));
    tripList.value = tripList.value.filter((t) => t.id !== trip.id);
    activityStore.addActivity({
      type: 'DELETE_TRIP',
      text: `Bạn đã xóa chuyến đi "${trip.title}"`,
    });
    toastStore.success(`Đã xóa chuyến đi "${trip.title}".`);
  } catch (err: any) {
    toastStore.error(err?.message || 'Không thể xóa chuyến đi.');
  }
};
</script>

<template>
  <section class="mx-auto w-full max-w-7xl sm:px-2 sm:py-2 lg:px-4 space-y-5">
    <div class="bg-white/90 backdrop-blur-md rounded-3xl border border-slate-100 shadow-sm p-4 sm:p-6 space-y-5">
      <!-- Top Header -->
      <div class="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div>
          <h1 class="page-heading mt-0.5 flex items-center gap-2.5">
            <span>Chuyến đi của tôi</span>
            <span class="px-2.5 py-0.5 rounded-full bg-teal-50 text-teal-700 text-xs font-bold border border-teal-100">
              {{ visibleTrips.length }}
            </span>
          </h1>
        </div>

        <div class="flex flex-wrap items-center gap-2.5">
          <!-- Search input -->
          <div class="relative min-w-0 flex-auto max-sm:basis-full sm:w-64">
            <Search class="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              v-model="query"
              type="text"
              placeholder="Tìm tên hoặc điểm đến..."
              aria-label="Tìm tên chuyến đi"
              class="w-full pl-9 pr-8 toolbar-field bg-slate-50 transition"
            />
            <button
              v-if="query"
              type="button"
              aria-label="Xóa từ khóa"
              class="absolute right-2.5 top-1/2 -translate-y-1/2 p-0.5 rounded-full text-slate-400 hover:text-slate-700 hover:bg-slate-200 cursor-pointer"
              @click="query = ''"
            >
              <X class="w-3.5 h-3.5" />
            </button>
          </div>

          <button
            type="button"
            class="action-button max-sm:w-full rounded-full bg-teal-700 hover:bg-teal-800"
            @click="createModalOpen = true"
          >
            <Plus class="w-4 h-4" />
            <span>Tạo chuyến đi</span>
          </button>
        </div>
      </div>

      <!-- Segmented Pill Tabs -->
      <div class="flex flex-wrap items-center gap-1.5 pb-3 border-b border-slate-200 max-sm:grid max-sm:grid-cols-2" role="tablist">
        <button
          v-for="tab in tabs"
          :key="tab.id"
          type="button"
          role="tab"
          :aria-selected="activeTab === tab.id"
          :class="[
            'px-3 py-2.5 rounded-xl text-xs sm:text-sm font-semibold flex items-center justify-center gap-1.5 transition cursor-pointer whitespace-nowrap max-sm:px-1',
            activeTab === tab.id
              ? 'bg-teal-700 text-white shadow-sm'
              : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900',
          ]"
          @click="activeTab = tab.id; fetchTrips()"
        >
          <component :is="tab.icon" class="w-3.5 h-3.5 max-[370px]:hidden" />
          <span>{{ tab.label }}</span>
        </button>
      </div>

      <!-- Error Banner -->
      <div
        v-if="error"
        class="p-3.5 rounded-2xl bg-rose-50 border border-rose-200 text-xs text-rose-700 flex items-center gap-2 font-medium"
      >
        <AlertCircle class="w-4 h-4 flex-shrink-0" />
        <span>{{ error }}</span>
      </div>

      <!-- Skeleton Loading Grid -->
      <div v-if="loading" class="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-1 lg:grid-cols-2 xl:grid-cols-3 gap-5">
        <div
          v-for="n in 3"
          :key="n"
          class="rounded-2xl border border-slate-200/70 bg-white overflow-hidden animate-pulse"
        >
          <div class="h-44 bg-slate-200/80"></div>
          <div class="p-4 space-y-3">
            <div class="h-3 bg-slate-200 rounded-full w-2/3"></div>
            <div class="h-3 bg-slate-100 rounded-full w-1/2"></div>
            <div class="pt-3 border-t border-slate-100 flex items-center justify-between">
              <div class="h-6 w-24 bg-slate-200 rounded-full"></div>
              <div class="h-7 w-24 bg-slate-200 rounded-full"></div>
            </div>
          </div>
        </div>
      </div>

      <!-- Rich Empty States -->
      <div
        v-else-if="visibleTrips.length === 0"
        class="py-14 px-4 rounded-3xl border-2 border-dashed border-slate-200 bg-slate-50/50 text-center space-y-3"
      >
        <div class="w-12 h-12 rounded-2xl bg-teal-50 text-teal-600 flex items-center justify-center mx-auto">
          <MapIcon class="w-6 h-6" />
        </div>
        <div class="space-y-1">
          <h2 class="text-base font-bold text-slate-900">
            {{
              query
                ? 'Không tìm thấy chuyến đi phù hợp'
                : activeTab === 'Đã lưu'
                ? 'Chưa có lịch trình nào được lưu'
                : activeTab === 'Được mời'
                ? 'Chưa có lời mời cộng tác nào'
                : 'Bạn chưa có chuyến đi nào'
            }}
          </h2>
          <p class="text-xs text-slate-500 max-w-md mx-auto">
            {{
              query
                ? 'Thử đổi từ khóa tìm kiếm hoặc chuyển sang tab Tất cả.'
                : activeTab === 'Đã lưu'
                ? 'Mở Khám phá để lưu lịch trình từ cộng đồng TripPlanner.'
                : activeTab === 'Được mời'
                ? 'Khi bạn bè gửi link mời hoặc thêm email của bạn vào chuyến đi, hành trình sẽ hiện tại đây.'
                : 'Bắt đầu tạo hành trình mới với bản đồ tương tác, kéo-thả địa điểm và checklist hành lý.'
            }}
          </p>
        </div>
        <div class="pt-1 flex justify-center">
          <button
            v-if="activeTab === 'Đã lưu'"
            type="button"
            class="px-4 py-2 rounded-full bg-slate-900 hover:bg-slate-800 text-white text-xs font-bold inline-flex items-center gap-1.5 cursor-pointer transition"
            @click="router.push('/explore')"
          >
            <Compass class="w-3.5 h-3.5" />
            <span>Đi tới Khám phá</span>
            <ArrowRight class="w-3.5 h-3.5" />
          </button>
          <button
            v-else-if="activeTab !== 'Được mời' && !query"
            type="button"
            class="px-4 py-2 rounded-full bg-teal-600 hover:bg-teal-700 text-white text-xs font-bold inline-flex items-center gap-1.5 cursor-pointer transition"
            @click="createModalOpen = true"
          >
            <Plus class="w-4 h-4" />
            <span>Tạo chuyến đi đầu tiên</span>
          </button>
        </div>
      </div>

      <!-- Trip Cards Grid -->
      <div v-else class="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-1 lg:grid-cols-2 xl:grid-cols-3 gap-5">
        <TripCard
          v-for="trip in visibleTrips"
          :key="trip.id || trip.title"
          :trip="trip"
          @edit="onEditTrip"
          @delete="onDeleteTrip"
        />
      </div>
    </div>

    <CreateTripModal v-if="createModalOpen"  :start-with-ai="startWithAi" @close="closeCreate" @created="onTripCreated" />
    <EditTripModal v-if="editingTrip" :trip="editingTrip" @close="editingTrip = null" @updated="onTripUpdated" />
  </section>
</template>
