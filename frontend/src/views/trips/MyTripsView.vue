<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { Bookmark, Briefcase, Plus, Search, UsersRound } from 'lucide-vue-next';
import TripCard from '@/components/trips/TripCard.vue';
import CreateTripModal from '@/components/trips/CreateTripModal.vue';
import EditTripModal from '@/components/trips/EditTripModal.vue';
import type { Trip } from '@/types/trip';
import { getTrips, getTripById, deleteTrip } from '@/services/trip.service';
import { apiErrorMessage } from '@/services/api-error';
import { useAuthStore } from '@/stores/auth.store';
import { useActivityStore } from '@/stores/activity.store';

const auth = useAuthStore();
const activity = useActivityStore();
const route = useRoute();
const router = useRouter();
const tabs = [
  { id: 'mine', label: 'Của tôi', icon: Briefcase, empty: 'Bạn chưa tạo chuyến đi nào.' },
  { id: 'invited', label: 'Được mời', icon: UsersRound, empty: 'Bạn chưa tham gia chuyến đi nào.' },
  { id: 'saved', label: 'Đã lưu', icon: Bookmark, empty: 'Bạn chưa lưu lịch trình nào từ cộng đồng.' },
] as const;

type Tab = (typeof tabs)[number]['id'];
const currentTab = computed(() => tabs.find((tab) => tab.id === route.query.tab) ?? tabs[0]);
const activeTab = computed(() => currentTab.value.id);
const query = ref('');
const searchTerm = computed(() => query.value.trim().toLocaleLowerCase('vi'));
const createModalOpen = ref(false);
const editingTrip = ref<Trip>();
const tripList = ref<Trip[]>([]);
const loading = ref(true);
const error = ref('');
const notice = ref('');
let requestId = 0;

function ownsTrip(trip: Trip) {
  return Boolean(auth.user?.id && (trip.owner_id || trip.owner?.id) === auth.user.id);
}

function selectTab(tab: Tab) {
  notice.value = '';
  return router.push({ name: 'MyTrips', query: { ...route.query, tab: tab === 'mine' ? undefined : tab } });
}

async function fetchTrips() {
  const id = ++requestId;
  const tab = currentTab.value;
  const userId = auth.user?.id;
  loading.value = true;
  error.value = '';
  try {
    let { data: trips } = await getTrips({ tab: tab.id === 'invited' ? 'all' : tab.id });
    if (tab.id === 'invited') {
      const candidates = trips.filter((trip) => trip.id && !ownsTrip(trip));
      const invited: Trip[] = [];
      // The list includes public trips, so check actual membership in bounded batches.
      for (let index = 0; index < candidates.length && id === requestId; index += 8) {
        const batch = await Promise.all(candidates.slice(index, index + 8).map(async (trip) => {
          try {
            const { data: details } = await getTripById(trip.id!);
            return details.my_role === 'VIEWER' || details.my_role === 'EDITOR'
              ? { ...trip, my_role: details.my_role, members_count: details.members_count ?? trip.members_count }
              : null;
          } catch (cause) {
            const status = (cause as { statusCode?: number })?.statusCode;
            if (status === 403 || status === 404) return null;
            throw cause;
          }
        }));
        invited.push(...batch.filter((trip) => trip !== null));
      }
      trips = invited;
    } else if (tab.id === 'saved') {
      trips = trips.filter((trip) => trip.visibility === 'PUBLIC');
    }
    if (id !== requestId || userId !== auth.user?.id) return;
    tripList.value = trips.map((trip) => ({
      ...trip,
      image: trip.image || 'DaLat.png',
      secondary: tab.label,
    }));
  } catch (cause) {
    if (id === requestId) error.value = apiErrorMessage(cause, 'Không thể tải danh sách chuyến đi.');
  } finally {
    if (id === requestId) loading.value = false;
  }
}

watch([activeTab, () => auth.user?.id], fetchTrips, { immediate: true });

function matchesSearch(trip: Trip) {
  return trip.title.toLocaleLowerCase('vi').includes(searchTerm.value);
}

const visibleTrips = computed(() => tripList.value.filter(matchesSearch));

function onTripCreated() {
  createModalOpen.value = false;
  if (activeTab.value === 'mine') void fetchTrips();
  else void selectTab('mine');
}

function onTripUpdated(updated: Trip) {
  tripList.value = tripList.value.map((trip) => trip.id === updated.id ? { ...trip, ...updated } : trip);
  editingTrip.value = undefined;
  notice.value = 'Đã cập nhật chuyến đi.';
}

async function onDeleteTrip(trip: Trip) {
  if (!trip.id || !ownsTrip(trip)) return;
  if (!window.confirm(`Bạn có chắc chắn muốn xóa chuyến đi "${trip.title}"?`)) return;
  try {
    await deleteTrip(trip.id);
    tripList.value = tripList.value.filter((item) => item.id !== trip.id);
    activity.addActivity({ type: 'DELETE_TRIP', text: `Bạn đã xóa chuyến đi "${trip.title}"` });
  } catch (cause) {
    window.alert(apiErrorMessage(cause, 'Không thể xóa chuyến đi.'));
  }
}
</script>

<template>
  <section class="trips-panel mx-auto w-full max-w-6xl rounded-2xl border border-white/70 bg-white/90 p-4 shadow-lg sm:p-6">
    <header class="flex flex-wrap items-center justify-between gap-4">
      <h1 class="text-2xl font-extrabold text-slate-900">Chuyến đi của tôi</h1>
      <label class="flex w-full items-center gap-2 rounded-full border border-slate-200 bg-white px-3.5 py-2.5 text-sm text-slate-500 focus-within:border-teal-600 sm:w-72">
        <Search :size="17" class="shrink-0" />
        <input v-model="query" class="min-w-0 flex-1 bg-transparent text-slate-800 outline-none" placeholder="Tìm tên chuyến đi" aria-label="Tìm tên chuyến đi" />
      </label>
    </header>
    <div class="mt-5 flex flex-wrap gap-2 border-b border-slate-200 pb-3" role="group" aria-label="Loại chuyến đi">
      <button v-for="tab in tabs" :key="tab.id" type="button" :aria-pressed="activeTab === tab.id"
        class="inline-flex items-center gap-1.5 rounded-full px-3 py-2 text-sm font-semibold transition-colors sm:px-4"
        :class="activeTab === tab.id ? 'bg-teal-700 text-white shadow-sm' : 'bg-white text-slate-600 hover:bg-teal-50 hover:text-teal-800'"
        @click="selectTab(tab.id)">
        <component :is="tab.icon" :size="15" />
        {{ tab.label }}
      </button>
    </div>

    <p v-if="notice" role="status" class="mt-3 rounded-xl bg-teal-50 px-3 py-2 text-sm font-semibold text-teal-800">{{ notice }}</p>
    <p v-if="loading" role="status" class="empty-state">Đang tải chuyến đi…</p>
    <div v-else-if="error" class="empty-state" role="alert">
      {{ error }} <button type="button" class="font-bold text-teal-700 underline" @click="fetchTrips">Thử lại</button>
    </div>
    <p v-else-if="visibleTrips.length === 0" class="empty-state">{{ searchTerm ? 'Không tìm thấy chuyến đi phù hợp.' : currentTab.empty }}</p>
    <div v-else :key="activeTab" class="trip-grid grid items-start gap-4 pt-4 md:grid-cols-2">
      <TripCard v-for="trip in visibleTrips" :key="trip.id || trip.title" :trip="trip" :can-manage="ownsTrip(trip)"
        @edit="editingTrip = $event; notice = ''" @delete="onDeleteTrip" />
    </div>

    <button type="button" aria-label="Tạo chuyến đi mới" class="fixed bottom-6 right-6 z-30 grid h-14 w-14 place-items-center rounded-full border-2 border-white bg-teal-700 text-white shadow-xl transition hover:bg-teal-800 motion-safe:hover:-translate-y-1"
      @click="createModalOpen = true">
      <Plus :size="28" />
    </button>
    <CreateTripModal v-if="createModalOpen" @close="createModalOpen = false" @created="onTripCreated" />
    <EditTripModal v-if="editingTrip" :trip="editingTrip" @close="editingTrip = undefined" @updated="onTripUpdated" />
  </section>
</template>

<style scoped>
.empty-state { @apply my-8 rounded-xl border border-dashed border-slate-200 bg-white/70 p-6 text-center text-sm text-slate-600; }
@media (prefers-reduced-motion: no-preference) {
  .trip-grid { animation: enter 200ms ease-out; }
  @keyframes enter { from { opacity: 0; transform: translateY(5px); } }
}
</style>
