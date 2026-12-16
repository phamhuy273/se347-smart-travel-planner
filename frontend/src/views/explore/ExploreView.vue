<script setup lang="ts">
import { ref, onMounted, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import {
  Search,
  MapPin,
  Heart,
  Bookmark,
  Copy,
  CalendarDays,
  MessageSquare,
  Loader2,
  Compass,
  Eye,
  UploadCloud,
} from 'lucide-vue-next';
import DestinationGrid from '@/components/explore/DestinationGrid.vue';
import PublishTripModal from '@/components/explore/PublishTripModal.vue';
import { exploreService, type ExploreTripItem } from '@/services/explore.service';
import { useToastStore } from '@/stores/toast.store';
import { useDebounce } from '@/composables/useDebounce';
import phuQuocCover from '@/assets/trips/phu-quoc-cover.png';

const route = useRoute();
const router = useRouter();
const toastStore = useToastStore();
const showPublishModal = ref(false);

const searchQuery = ref(typeof route.query.q === 'string' ? route.query.q : '');
const debouncedSearch = useDebounce(searchQuery, 300);
const selectedDuration = ref<'' | 'short' | 'medium' | 'long'>('');
const selectedSort = ref<'popular' | 'newest' | 'most_cloned'>('popular');

const trips = ref<ExploreTripItem[]>([]);
const total = ref(0);
const loading = ref(false);
const errorMsg = ref('');
const cloningId = ref<string | null>(null);

const durationOptions = [
  { value: '', label: 'Tất cả thời lượng' },
  { value: 'short', label: '1 – 3 ngày' },
  { value: 'medium', label: '4 – 7 ngày' },
  { value: 'long', label: 'Trên 7 ngày' },
] as const;

const fetchExplore = async () => {
  loading.value = true;
  errorMsg.value = '';
  try {
    const res = await exploreService.getExploreTrips({
      search: searchQuery.value.trim() || undefined,
      duration: selectedDuration.value || undefined,
      sort: selectedSort.value,
      limit: 24,
    });
    trips.value = res?.items || [];
    total.value = res?.total || 0;
  } catch (err: any) {
    errorMsg.value = err?.message || 'Không thể tải bảng tin khám phá.';
  } finally {
    loading.value = false;
  }
};

watch(
  () => route.query.q,
  (q) => {
    const nextQ = typeof q === 'string' ? q : '';
    if (nextQ !== searchQuery.value) {
      searchQuery.value = nextQ;
    }
  },
);

watch([debouncedSearch, selectedDuration, selectedSort], () => {
  fetchExplore();
});

onMounted(fetchExplore);

const handleLike = async (item: ExploreTripItem) => {
  try {
    const res = await exploreService.toggleLike(item.id);
    item.is_liked = res.liked;
    item.likes_count = res.likes_count;
    toastStore.success(res.liked ? `Đã thích "${item.title}"` : `Đã bỏ thích "${item.title}"`);
  } catch (err: any) {
    if (err?.statusCode === 401) {
      router.push({ path: '/login', query: { redirect: route.fullPath } });
    } else {
      toastStore.error(err?.message || 'Không thể thực hiện thao tác.');
    }
  }
};

const handleBookmark = async (item: ExploreTripItem) => {
  try {
    const res = await exploreService.toggleBookmark(item.id);
    item.is_bookmarked = res.bookmarked;
    item.bookmarks_count = res.bookmarks_count;
    toastStore.success(
      res.bookmarked
        ? `Đã lưu "${item.title}" vào Chuyến đi của tôi → Đã lưu`
        : `Đã bỏ lưu "${item.title}"`,
    );
  } catch (err: any) {
    if (err?.statusCode === 401) {
      router.push({ path: '/login', query: { redirect: route.fullPath } });
    } else {
      toastStore.error(err?.message || 'Không thể lưu chuyến đi.');
    }
  }
};

const handleClone = async (item: ExploreTripItem) => {
  if (cloningId.value) return;
  cloningId.value = item.id;
  try {
    const cloned = await exploreService.cloneTrip(item.id);
    toastStore.success(`Đã nhân bản "${item.title}" về Chuyến đi của tôi!`);
    if (cloned?.id) {
      router.push(`/planner/${cloned.id}`);
    }
  } catch (err: any) {
    if (err?.statusCode === 401) {
      router.push({ path: '/login', query: { redirect: route.fullPath } });
    } else {
      toastStore.error(err?.message || 'Không thể nhân bản lịch trình này.');
    }
  } finally {
    cloningId.value = null;
  }
};
</script>

<template>
  <section class="mx-auto w-full max-w-7xl sm:px-2 sm:py-2 lg:px-4 space-y-5">
    <!-- 1. Highlighted Destinations -->
    <div class="bg-white/90 backdrop-blur-md rounded-3xl border border-slate-100 shadow-sm p-4 sm:p-6">
      <div class="flex items-center justify-between mb-4">
        <div>
          <span class="section-label">Bản đồ điểm đến</span>
          <h1 class="page-heading mt-0.5">Điểm đến nổi bật</h1>
        </div>
        <p class="text-xs text-slate-500 hidden lg:block">Chọn một điểm đến để mở bản đồ thế giới</p>
      </div>
      <DestinationGrid :destination-link="(name) => ({ name: 'WorldMap', query: { destination: name } })" />
    </div>

    <!-- 2. Community Explore Feed -->
    <div class="bg-white/90 backdrop-blur-md rounded-3xl border border-slate-100 shadow-sm p-4 sm:p-6 space-y-5">
      <div class="flex flex-col xl:flex-row xl:items-center justify-between gap-4">
        <div>
          <span class="section-label">Cộng đồng TripPlanner</span>
          <h2 class="text-xl font-extrabold text-slate-900 mt-0.5 flex items-center gap-2">
            <span>Lịch trình công khai</span>
            <span class="px-2.5 py-0.5 rounded-full bg-teal-50 text-teal-700 text-xs font-bold">{{ total }}</span>
          </h2>
        </div>

        <div class="flex flex-wrap items-center gap-2.5">
          <div class="relative min-w-0 flex-auto max-sm:basis-full sm:w-64">
            <Search class="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              v-model="searchQuery"
              type="text"
              placeholder="Tìm thành phố, tên lịch trình..."
              class="w-full pl-9 pr-3 toolbar-field bg-slate-50"
            />
          </div>

          <select
            v-model="selectedSort"
            class="toolbar-field px-3.5 font-semibold bg-white cursor-pointer max-sm:w-full"
          >
            <option value="popular">Phổ biến nhất</option>
            <option value="newest">Mới nhất</option>
            <option value="most_cloned">Nhiều lượt dùng</option>
          </select>

          <button
            type="button"
            class="action-button max-sm:w-full rounded-full bg-gradient-to-r from-teal-700 to-emerald-700 hover:from-teal-800 hover:to-emerald-800"
            @click="showPublishModal = true"
          >
            <UploadCloud class="w-3.5 h-3.5" />
            <span>Đăng lịch trình của tôi</span>
          </button>
        </div>
      </div>

      <PublishTripModal
        v-if="showPublishModal"
        @close="showPublishModal = false"
        @changed="fetchExplore"
      />

      <!-- Duration Filter Chips -->
      <div class="flex flex-wrap items-center gap-2">
        <button
          v-for="opt in durationOptions"
          :key="opt.value"
          type="button"
          :class="[
            'px-3.5 py-1.5 rounded-full text-xs font-bold transition cursor-pointer',
            selectedDuration === opt.value
              ? 'bg-slate-900 text-white shadow-xs'
              : 'bg-slate-100 text-slate-600 hover:bg-slate-200',
          ]"
          @click="selectedDuration = opt.value"
        >
          {{ opt.label }}
        </button>
      </div>

      <div v-if="errorMsg" class="p-3 rounded-2xl bg-rose-50 border border-rose-200 text-xs text-rose-700">
        {{ errorMsg }}
      </div>

      <div v-if="loading" class="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-1 lg:grid-cols-2 xl:grid-cols-3 gap-5">
        <div
          v-for="n in 3"
          :key="n"
          class="bg-white rounded-2xl border border-slate-200/80 overflow-hidden animate-pulse"
        >
          <div class="h-44 bg-slate-200/80"></div>
          <div class="p-4 space-y-3">
            <div class="flex items-center justify-between">
              <div class="h-4 w-28 bg-slate-200 rounded-full"></div>
              <div class="h-3 w-16 bg-slate-100 rounded-full"></div>
            </div>
            <div class="pt-3 border-t border-slate-100 flex items-center justify-between">
              <div class="h-6 w-28 bg-slate-100 rounded-full"></div>
              <div class="h-7 w-24 bg-slate-200 rounded-full"></div>
            </div>
          </div>
        </div>
      </div>

      <div v-else-if="trips.length === 0" class="py-14 text-center space-y-2">
        <Compass class="w-10 h-10 text-slate-300 mx-auto" />
        <p class="text-sm font-bold text-slate-700">Chưa có lịch trình công khai phù hợp</p>
        <p class="text-xs text-slate-400">Hãy thử từ khóa khác hoặc bật chế độ Công khai (Public) cho chuyến đi của bạn!</p>
      </div>

      <!-- Explore Grid -->
      <div v-else class="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-1 lg:grid-cols-2 xl:grid-cols-3 gap-5">
        <article
          v-for="item in trips"
          :key="item.id"
          class="bg-white rounded-2xl border border-slate-200/80 shadow-xs hover:shadow-md hover:-translate-y-1 transition-all duration-200 overflow-hidden flex flex-col group"
        >
          <div class="relative h-44 overflow-hidden cursor-pointer" @click="router.push(`/share/${item.id}`)">
            <img
              :src="item.cover_image_url || phuQuocCover"
              :alt="item.title"
              class="w-full h-full object-cover group-hover:scale-[1.025] transition-transform duration-500"
            />
            <div class="absolute inset-0 bg-gradient-to-t from-slate-950/75 via-transparent to-black/15"></div>

            <span class="absolute top-3 left-3 px-2.5 py-1 rounded-full bg-white/90 backdrop-blur-sm text-[10px] font-extrabold text-teal-800 flex items-center gap-1">
              <CalendarDays class="w-3 h-3" />
              {{ item.days_count }} ngày • {{ item.places_count }} điểm
            </span>

            <div class="absolute bottom-3 left-3 right-3 text-white">
              <p class="text-[11px] font-semibold text-white/90 flex items-center gap-1">
                <MapPin class="w-3 h-3 text-orange-400" />
                <span>{{ item.destination }}</span>
              </p>
              <h3 class="text-sm font-extrabold leading-snug line-clamp-1 mt-0.5">{{ item.title }}</h3>
            </div>
          </div>

          <div class="p-4 flex-1 flex flex-col justify-between space-y-3">
            <div class="flex items-center justify-between text-xs text-slate-500">
              <div class="flex items-center gap-2 min-w-0">
                <img
                  v-if="item.owner?.avatar_url"
                  :src="item.owner.avatar_url"
                  alt=""
                  class="w-6 h-6 rounded-full object-cover"
                />
                <div v-else class="w-6 h-6 rounded-full bg-teal-600 text-white text-[10px] font-bold flex items-center justify-center">
                  {{ item.owner?.full_name?.charAt(0)?.toUpperCase() || 'U' }}
                </div>
                <span class="font-semibold text-slate-700 truncate">{{ item.owner?.full_name }}</span>
              </div>
              <span class="text-xs text-slate-500 flex items-center gap-1">
                <Copy class="w-3 h-3" />
                {{ item.clone_count }} lượt dùng
              </span>
            </div>

            <!-- Engagement row -->
            <div class="flex items-center justify-between pt-2 border-t border-slate-100">
              <div class="flex items-center gap-2">
                <button
                  type="button"
                  :class="[
                    'px-2.5 py-1 rounded-full text-xs font-bold flex items-center gap-1 border transition cursor-pointer',
                    item.is_liked
                      ? 'bg-rose-50 border-rose-200 text-rose-600'
                      : 'bg-slate-50 border-slate-200 text-slate-600 hover:bg-rose-50/50',
                  ]"
                  @click="handleLike(item)"
                >
                  <Heart class="w-3.5 h-3.5" :class="item.is_liked ? 'fill-rose-500 text-rose-500' : ''" />
                  <span>{{ item.likes_count }}</span>
                </button>

                <button
                  type="button"
                  title="Lưu vào danh sách Đã lưu để xem tham khảo"
                  :class="[
                    'px-2.5 py-1 rounded-full text-xs font-bold flex items-center gap-1 border transition cursor-pointer',
                    item.is_bookmarked
                      ? 'bg-amber-50 border-amber-200 text-amber-700'
                      : 'bg-slate-50 border-slate-200 text-slate-600 hover:bg-amber-50/50',
                  ]"
                  @click="handleBookmark(item)"
                >
                  <Bookmark class="w-3.5 h-3.5" :class="item.is_bookmarked ? 'fill-amber-500 text-amber-500' : ''" />
                  <span>{{ item.bookmarks_count }}</span>
                </button>

                <span class="text-xs text-slate-400 flex items-center gap-1 ml-1">
                  <MessageSquare class="w-3.5 h-3.5" />
                  {{ item.comments_count }}
                </span>
              </div>

              <div class="flex items-center gap-1.5">
                <button
                  type="button"
                  class="p-1.5 rounded-full border border-slate-200 text-slate-600 hover:bg-slate-100 transition cursor-pointer"
                  title="Xem chi tiết"
                  @click="router.push(`/share/${item.id}`)"
                >
                  <Eye class="w-3.5 h-3.5" />
                </button>
                <button
                  type="button"
                  :disabled="cloningId === item.id"
                  title="Sao chép thành chuyến đi riêng để tự chỉnh sửa"
                  class="px-3 py-1.5 rounded-full bg-teal-600 hover:bg-teal-700 text-white text-[11px] font-bold flex items-center gap-1 shadow-xs transition cursor-pointer disabled:opacity-60"
                  @click="handleClone(item)"
                >
                  <Loader2 v-if="cloningId === item.id" class="w-3 h-3 animate-spin" />
                  <Copy v-else class="w-3 h-3" />
                  <span>Dùng mẫu này</span>
                </button>
              </div>
            </div>
          </div>
        </article>
      </div>
    </div>
  </section>
</template>
