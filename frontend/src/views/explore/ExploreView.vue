<script setup lang="ts">
import { ChevronLeft, ChevronRight, Search, X } from 'lucide-vue-next';
import { computed, onScopeDispose, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import BaseButton from '@/components/common/BaseButton.vue';
import PublicTripCard from '@/components/trips/PublicTripCard.vue';
import TripPreviewPanel from '@/components/trips/TripPreviewPanel.vue';
import { usePublicTrips } from '@/composables/usePublicTrips';
import type {
  ExploreDurationFilter,
  ExploreQueryParams,
  ExploreSortOption,
} from '@/services/explore.service';

const PAGE_LIMIT = 12;

const route = useRoute();
const router = useRouter();
const previewTripId = computed(() => (typeof route.query.trip === 'string' ? route.query.trip : ''));
const query = computed(() => (typeof route.query.q === 'string' ? route.query.q.trim() : ''));
const keyword = ref(query.value);
const duration = ref<'' | ExploreDurationFilter>('');
const sort = ref<ExploreSortOption>('newest');
const page = ref(1);
let searchTimer: ReturnType<typeof setTimeout> | undefined;

const exploreParams = computed<ExploreQueryParams>(() => ({
  destination: query.value || undefined,
  duration: duration.value || undefined,
  sort: sort.value,
  page: page.value,
  limit: PAGE_LIMIT,
}));

const { trips, total, loading, error, reload } = usePublicTrips(exploreParams);
const totalPages = computed(() => Math.max(1, Math.ceil(total.value / PAGE_LIMIT)));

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
  page.value = 1;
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
  sort.value = 'newest';
  page.value = 1;
}

watch([query, duration, sort], () => {
  page.value = 1;
});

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
            <option value="1-3">1–3 ngày</option>
            <option value="4-7">4–7 ngày</option>
            <option value="8+">Trên 7 ngày</option>
          </select>
        </label>
        <label class="min-w-0 text-sm font-semibold text-slate-700">
          Sắp xếp
          <select v-model="sort" class="mt-1 block h-11 w-full rounded-xl border border-slate-200 bg-white px-3 text-sm focus-visible:ring-2 focus-visible:ring-teal-600">
            <option value="newest">Mới nhất</option>
            <option value="likes">Nhiều lượt thích nhất</option>
            <option value="bookmarks">Nhiều lượt lưu nhất</option>
            <option value="clones">Nhiều lượt nhân bản nhất</option>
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
    <div v-else-if="!trips.length" class="rounded-2xl bg-white p-6 text-center text-sm text-slate-600">
      <p role="status">{{ emptyMessage }}</p>
    </div>
    <template v-else>
      <div class="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
        <PublicTripCard v-for="trip in trips" :key="trip.id" :trip="trip" preview @preview="openTripPreview" />
      </div>
      <nav v-if="totalPages > 1" aria-label="Phân trang" class="flex items-center justify-center gap-3 pt-2">
        <BaseButton variant="ghost" size="sm" :disabled="page <= 1" @click="page--">
          <ChevronLeft :size="16" aria-hidden="true" /> Trước
        </BaseButton>
        <span class="text-sm font-medium text-slate-600">Trang {{ page }} / {{ totalPages }}</span>
        <BaseButton variant="ghost" size="sm" :disabled="page >= totalPages" @click="page++">
          Sau <ChevronRight :size="16" aria-hidden="true" />
        </BaseButton>
      </nav>
    </template>
    <TripPreviewPanel v-if="previewTripId" :trip-id="previewTripId" @close="closeTripPreview" />
  </section>
</template>
