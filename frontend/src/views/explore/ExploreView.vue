<script setup lang="ts">
import { Search, X } from 'lucide-vue-next';
import { computed, onScopeDispose, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import BaseButton from '@/components/common/BaseButton.vue';
import PublicTripCard from '@/components/trips/PublicTripCard.vue';
import TripPreviewPanel from '@/components/trips/TripPreviewPanel.vue';
import { usePublicTrips } from '@/composables/usePublicTrips';
import { getDisplayedTripDayCount } from '@/utils/trip-date';

const route = useRoute();
const router = useRouter();
const { trips, loading, error, reload } = usePublicTrips();
const previewTripId = computed(() => typeof route.query.trip === 'string' ? route.query.trip : '');
const query = computed(() => typeof route.query.q === 'string' ? route.query.q.trim() : '');
const keyword = ref(query.value);
const duration = ref('');
const sort = ref<'default' | 'likes' | 'bookmarks'>('default');
let searchTimer: ReturnType<typeof setTimeout> | undefined;

const canSortByLikes = computed(() => trips.value.length > 0 && trips.value.every((trip) => trip._count?.likes != null));
const canSortByBookmarks = computed(() => trips.value.length > 0 && trips.value.every((trip) => trip._count?.bookmarks != null));

function normalizeDestination(value: string) {
  return value.toLocaleLowerCase('vi').normalize('NFD').replace(/\p{Diacritic}/gu, '').replace(/đ/g, 'd');
}

const matchingTrips = computed(() => {
  const term = normalizeDestination(query.value);
  const results = trips.value.filter((trip) => {
    if (term && !normalizeDestination(trip.destination || trip.location || '').includes(term)) return false;
    if (!duration.value) return true;
    const days = getDisplayedTripDayCount(trip);
    if (days === undefined) return false;
    if (duration.value === 'short') return days >= 1 && days <= 3;
    if (duration.value === 'week') return days >= 4 && days <= 7;
    return days > 7;
  });
  if ((sort.value === 'likes' && canSortByLikes.value) ||
    (sort.value === 'bookmarks' && canSortByBookmarks.value)) {
    const metric = sort.value;
    results.sort((a, b) => (b._count?.[metric] ?? 0) - (a._count?.[metric] ?? 0));
  }
  return results;
});

const emptyMessage = computed(() => {
  if (query.value || duration.value) return 'Không tìm thấy lịch trình phù hợp.';
  return 'Chưa có lịch trình công khai.';
});

function openTripPreview(id: string) {
  void router.push({ name: 'Explore', query: { ...route.query, trip: id }, hash: route.hash });
}

function closeTripPreview() {
  const target = { name: 'Explore', query: { ...route.query, trip: undefined }, hash: route.hash };
  if (router.options.history.state.back === router.resolve(target).fullPath) router.back();
  else void router.replace(target);
}

function syncQuery() {
  clearTimeout(searchTimer);
  const q = keyword.value.trim();
  if (q === query.value && (q || !('q' in route.query))) return;
  void router.replace({ name: 'Explore', query: { ...route.query, q: q || undefined } });
}

function scheduleSearch() {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(syncQuery, 300);
}

function clearSearch() {
  keyword.value = '';
  syncQuery();
}

function resetFilters() {
  clearSearch();
  duration.value = '';
  sort.value = 'default';
}

watch(() => route.fullPath, () => {
  if (route.name !== 'Explore') return;
  clearTimeout(searchTimer);
  keyword.value = query.value;
});
onScopeDispose(() => clearTimeout(searchTimer));
</script>

<template>
  <section class="mx-auto w-full max-w-7xl space-y-4 pb-5">
    <header class="rounded-2xl bg-gradient-to-r from-teal-700 to-teal-600 px-4 py-6 text-white shadow-sm sm:px-7">
      <h1 class="text-2xl font-extrabold sm:text-3xl">Khám phá</h1>
      <p class="mt-1 text-sm text-teal-50">Tìm cảm hứng cho chuyến đi tiếp theo từ lịch trình của cộng đồng.</p>
    </header>
    <div class="rounded-2xl border border-slate-100 bg-white p-4 shadow-sm">
      <div class="grid items-end gap-3 lg:grid-cols-[minmax(0,1fr)_auto_auto_auto]">
        <form class="min-w-0" role="search" aria-label="Tìm trong bảng tin" @submit.prevent="syncQuery">
          <label for="explore-search" class="mb-1 block text-sm font-semibold text-slate-700">Điểm đến</label>
          <div class="flex h-11 items-center gap-2 rounded-full border border-slate-200 bg-slate-50 px-3 focus-within:border-teal-600">
            <Search :size="17" class="shrink-0 text-slate-500" aria-hidden="true" />
            <input id="explore-search" v-model="keyword" class="min-w-0 flex-1 bg-transparent text-sm outline-none"
              placeholder="Thành phố hoặc quốc gia" @input="scheduleSearch" />
            <button v-if="keyword" type="button" class="grid h-8 w-8 shrink-0 place-items-center rounded-full hover:bg-slate-200"
              aria-label="Xóa từ khóa" @click="clearSearch"><X :size="16" aria-hidden="true" /></button>
          </div>
        </form>
        <label class="min-w-0 text-sm font-semibold text-slate-700">
          Thời lượng
          <select v-model="duration" class="mt-1 block h-11 w-full rounded-xl border border-slate-200 bg-white px-3 text-sm focus-visible:ring-2 focus-visible:ring-teal-600">
            <option value="">Tất cả</option>
            <option value="short">1–3 ngày</option>
            <option value="week">4–7 ngày</option>
            <option value="long">Trên 7 ngày</option>
          </select>
        </label>
        <label class="min-w-0 text-sm font-semibold text-slate-700">
          Sắp xếp
          <select v-model="sort" class="mt-1 block h-11 w-full rounded-xl border border-slate-200 bg-white px-3 text-sm focus-visible:ring-2 focus-visible:ring-teal-600">
            <option value="default">Mặc định</option>
            <option value="likes" :disabled="!canSortByLikes">Nhiều lượt thích nhất</option>
            <option value="bookmarks" :disabled="!canSortByBookmarks">Nhiều lượt lưu nhất</option>
            <option disabled>Mới nhất · Chưa có dữ liệu</option>
            <option disabled>Nhiều lượt nhân bản nhất · Chưa có dữ liệu</option>
          </select>
        </label>
        <BaseButton variant="ghost" class="h-11 justify-self-start" @click="resetFilters">Đặt lại</BaseButton>
      </div>
    </div>

    <div v-if="loading" role="status" class="rounded-2xl bg-white p-6 text-center text-sm text-slate-600">Đang tải lịch trình…</div>
    <div v-else-if="error" role="alert" class="rounded-2xl bg-white p-6 text-center text-sm text-slate-700">
      <p>{{ error }}</p>
      <BaseButton variant="ghost" class="mt-2" @click="reload">Thử lại</BaseButton>
    </div>
    <div v-else-if="!matchingTrips.length" class="rounded-2xl bg-white p-6 text-center text-sm text-slate-600">
      <p role="status">{{ emptyMessage }}</p>
    </div>
    <div v-else class="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
      <PublicTripCard v-for="trip in matchingTrips" :key="trip.id" :trip="trip" preview @preview="openTripPreview" />
    </div>
    <p v-if="matchingTrips.length && !loading && !error" class="rounded-xl bg-white px-4 py-3 text-sm text-slate-600">
      Thích, lưu và nhân bản lịch trình hiện chưa khả dụng.
    </p>
    <TripPreviewPanel v-if="previewTripId" :trip-id="previewTripId" @close="closeTripPreview" />
  </section>
</template>
