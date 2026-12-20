<script setup lang="ts">
import { tripCover, coverError } from '@/services/tripCover';
import { ref, computed, onMounted } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import {
  MapPin,
  CalendarDays,
  Users,
  Heart,
  Bookmark,
  Copy,
  FileText,
  MessageSquare,
  Send,
  Trash2,
  Map as MapIcon,
  List,
  ArrowLeft,
  Clock,
  Loader2,
} from 'lucide-vue-next';
import { exploreService, type TripCommentItem } from '@/services/explore.service';
import { useAuthStore } from '@/stores/auth.store';
import { usePlannerStore } from '@/stores/plannerStore';
import { useToastStore } from '@/stores/toast.store';
import PlannerMap from '@/components/map/AsyncPlannerMap';
import { exportTripToPdf } from '@/utils/exportTripPdf';

const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();
const plannerStore = usePlannerStore();
const toastStore = useToastStore();

const tripId = String(route.params.id || '');
const loading = ref(true);
const errorMsg = ref('');
const trip = ref<any>(null);
const comments = ref<TripCommentItem[]>([]);
const newComment = ref('');
const postingComment = ref(false);
const cloning = ref(false);
const viewMode = ref<'list' | 'map'>('list');
const selectedDayFilter = ref<number | null>(null);

const formatDate = (d?: string) => (d ? new Date(d).toLocaleDateString('vi-VN') : '');

const visibleDays = computed(() => {
  if (!trip.value?.days) return [];
  if (selectedDayFilter.value === null) return trip.value.days;
  return trip.value.days.filter((d: any) => d.day_number === selectedDayFilter.value);
});

const loadSharedTrip = async () => {
  loading.value = true;
  errorMsg.value = '';
  try {
    const [tripData, commentsData] = await Promise.all([
      exploreService.getPublicTrip(tripId),
      exploreService.getComments(tripId),
    ]);
    trip.value = tripData;
    comments.value = commentsData || [];

    // Hydrate read-only plannerStore so PlannerMap displays all markers/routes
    plannerStore.initTrip({ ...tripData, my_role: 'VIEWER' }, { days: tripData.days, unassigned_places: tripData.unassigned_places });
    plannerStore.selectDay(null);
  } catch (err: any) {
    errorMsg.value = err?.message || 'Không thể tải lịch trình chia sẻ này (chuyến đi có thể đang ở chế độ riêng tư).';
  } finally {
    loading.value = false;
  }
};

onMounted(loadSharedTrip);

const requireLoginOrRun = (fn: () => Promise<void>) => {
  if (!authStore.isLoggedIn) {
    router.push({ path: '/login', query: { redirect: route.fullPath } });
    return;
  }
  fn();
};

const handleToggleLike = () =>
  requireLoginOrRun(async () => {
    try {
      const res = await exploreService.toggleLike(tripId);
      trip.value.is_liked = res.liked;
      trip.value.likes_count = res.likes_count;
      toastStore.success(res.liked ? 'Đã thích lịch trình này.' : 'Đã bỏ thích lịch trình.');
    } catch (err: any) {
      toastStore.error(err?.message || 'Không thể thực hiện thao tác.');
    }
  });

const handleToggleBookmark = () =>
  requireLoginOrRun(async () => {
    try {
      const res = await exploreService.toggleBookmark(tripId);
      trip.value.is_bookmarked = res.bookmarked;
      trip.value.bookmarks_count = res.bookmarks_count;
      toastStore.success(
        res.bookmarked ? 'Đã lưu vào Chuyến đi của tôi → Đã lưu.' : 'Đã bỏ lưu lịch trình.',
      );
    } catch (err: any) {
      toastStore.error(err?.message || 'Không thể lưu lịch trình.');
    }
  });

const handleClone = () =>
  requireLoginOrRun(async () => {
    if (cloning.value) return;
    cloning.value = true;
    try {
      const cloned = await exploreService.cloneTrip(tripId);
      toastStore.success('Đã nhân bản lịch trình về Chuyến đi của tôi!');
      if (cloned?.id) {
        router.push(`/planner/${cloned.id}`);
      }
    } catch (err: any) {
      toastStore.error(err?.message || 'Không thể nhân bản lịch trình này.');
    } finally {
      cloning.value = false;
    }
  });

const handlePostComment = () =>
  requireLoginOrRun(async () => {
    const content = newComment.value.trim();
    if (!content || postingComment.value) return;
    postingComment.value = true;
    try {
      const created = await exploreService.addComment(tripId, content);
      comments.value.unshift(created);
      newComment.value = '';
      toastStore.success('Đã đăng bình luận.');
    } catch (err: any) {
      toastStore.error(err?.message || 'Không thể gửi bình luận.');
    } finally {
      postingComment.value = false;
    }
  });

const handleDeleteComment = async (commentId: string) => {
  try {
    await exploreService.deleteComment(tripId, commentId);
    comments.value = comments.value.filter((c) => c.id !== commentId);
    toastStore.info('Đã xóa bình luận.');
  } catch (err: any) {
    toastStore.error(err?.message || 'Không thể xóa bình luận.');
  }
};

const handleExportPdf = () => {
  if (!trip.value) return;
  exportTripToPdf({
    title: trip.value.title,
    destination: trip.value.destination,
    description: trip.value.description,
    startDate: trip.value.start_date,
    endDate: trip.value.end_date,
    coverImage: trip.value.cover_image_url,
    members: trip.value.owner?.full_name ? [trip.value.owner.full_name] : [],
    days: plannerStore.days,
  });
};
</script>

<template>
  <div class="min-h-screen bg-slate-50 text-slate-900">
    <!-- Minimalist Top Bar for Mobile & Desktop -->
    <header class="sticky top-0 z-30 bg-white/95 backdrop-blur-md border-b border-slate-200 px-2 sm:px-8 min-h-14 gap-1 flex-wrap py-2 flex items-center justify-between">
      <button
        type="button"
        class="flex items-center gap-1.5 text-xs font-bold text-slate-700 hover:text-teal-700 cursor-pointer"
        @click="authStore.isLoggedIn ? router.push('/explore') : router.push('/')"
      >
        <ArrowLeft class="w-4 h-4" />
        <span>{{ authStore.isLoggedIn ? 'Khám phá' : 'Trang chủ' }}</span>
      </button>

      <div v-if="trip" class="flex items-center gap-2">
        <button
          type="button"
          class="px-3 py-1.5 rounded-full border border-slate-200 bg-white text-xs font-bold text-slate-700 hover:bg-slate-50 flex items-center gap-1 cursor-pointer"
          @click="handleExportPdf"
        >
          <FileText class="w-3.5 h-3.5" />
          <span class="hidden sm:inline">Xuất PDF</span>
        </button>

        <button
          type="button"
          :disabled="cloning"
          class="px-3.5 py-1.5 rounded-full bg-teal-600 hover:bg-teal-700 text-white text-xs font-bold flex items-center gap-1.5 shadow-sm cursor-pointer disabled:opacity-60"
          @click="handleClone"
        >
          <Loader2 v-if="cloning" class="w-3.5 h-3.5 animate-spin" />
          <Copy v-else class="w-3.5 h-3.5" />
          <span>Dùng lịch trình</span>
        </button>
      </div>
    </header>

    <main class="max-w-4xl mx-auto px-4 py-6 space-y-5">
      <div v-if="loading" class="py-20 text-center text-xs text-slate-500 flex flex-col items-center gap-2">
        <Loader2 class="w-7 h-7 animate-spin text-teal-600" />
        <span>Đang tải cẩm nang chuyến đi...</span>
      </div>

      <div v-else-if="errorMsg" class="bg-white rounded-3xl p-8 border border-slate-200 text-center space-y-3">
        <p class="text-sm font-bold text-rose-600">{{ errorMsg }}</p>
        <button
          type="button"
          class="px-5 py-2 rounded-full bg-slate-900 text-white text-xs font-bold cursor-pointer"
          @click="router.push('/')"
        >
          Về trang chủ
        </button>
      </div>

      <template v-else-if="trip">
        <!-- Cover Card -->
        <div class="bg-white rounded-3xl border border-slate-200/80 shadow-sm overflow-hidden">
          <div class="relative h-52 sm:h-64 bg-gradient-to-br from-teal-600 via-cyan-800 to-slate-900">
            <img
              v-if="trip"
              :src="tripCover(trip.destination, trip.cover_image_url)" @error="coverError"
              :alt="trip.title"
              class="w-full h-full object-cover"
            />
            <div class="absolute inset-0 bg-gradient-to-t from-slate-950/90 via-slate-950/35 to-transparent"></div>
            <div class="absolute bottom-4 left-5 right-5 text-white">
              <span class="px-2.5 py-0.5 rounded-full bg-teal-500/90 text-xs font-extrabold uppercase tracking-wider">
                Chỉ xem
              </span>
              <h1 class="text-xl sm:text-2xl font-extrabold tracking-tight mt-2 leading-tight">{{ trip.title }}</h1>
              <div class="flex flex-wrap items-center gap-3 text-xs text-white/90 mt-2">
                <span class="flex items-center gap-1"><MapPin class="w-3.5 h-3.5 text-orange-400" />{{ trip.destination }}</span>
                <span class="flex items-center gap-1"><CalendarDays class="w-3.5 h-3.5 text-sky-300" />{{ formatDate(trip.start_date) }} – {{ formatDate(trip.end_date) }}</span>
                <span v-if="trip.members_count != null" class="flex items-center gap-1"><Users class="w-3.5 h-3.5 text-emerald-300" />{{ trip.members_count }} thành viên</span>
              </div>
            </div>
          </div>

          <div class="p-4 sm:px-6 flex flex-wrap items-center justify-between gap-3 border-t border-slate-100">
            <div class="flex items-center gap-2.5">
              <img v-if="trip.owner?.avatar_url" :src="trip.owner.avatar_url" alt="" class="w-8 h-8 rounded-full object-cover" />
              <div v-else class="w-8 h-8 rounded-full bg-teal-600 text-white text-xs font-bold flex items-center justify-center">
                {{ trip.owner?.full_name?.charAt(0)?.toUpperCase() || 'U' }}
              </div>
              <div>
                <p class="text-xs font-bold text-slate-900">{{ trip.owner?.full_name || 'Người chia sẻ' }}</p>
                <p class="text-xs text-slate-400">{{ trip.clone_count ?? 0 }} lượt nhân bản</p>
              </div>
            </div>

            <div class="flex items-center gap-2">
              <button
                type="button"
                :class="[
                  'px-3 py-1.5 rounded-full text-xs font-bold flex items-center gap-1.5 border transition cursor-pointer',
                  trip.is_liked ? 'bg-rose-50 border-rose-200 text-rose-600' : 'bg-slate-50 border-slate-200 text-slate-700',
                ]"
                @click="handleToggleLike"
              >
                <Heart class="w-3.5 h-3.5" :class="trip.is_liked ? 'fill-rose-500 text-rose-500' : ''" />
                <span>{{ trip.likes_count }}</span>
              </button>

              <button
                type="button"
                :class="[
                  'px-3 py-1.5 rounded-full text-xs font-bold flex items-center gap-1.5 border transition cursor-pointer',
                  trip.is_bookmarked ? 'bg-amber-50 border-amber-200 text-amber-700' : 'bg-slate-50 border-slate-200 text-slate-700',
                ]"
                @click="handleToggleBookmark"
              >
                <Bookmark class="w-3.5 h-3.5" :class="trip.is_bookmarked ? 'fill-amber-500 text-amber-500' : ''" />
                <span>Lưu ({{ trip.bookmarks_count }})</span>
              </button>
            </div>
          </div>
        </div>

        <!-- Mode Switcher (List / Map) & Day Filter -->
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div class="flex items-center gap-1.5 flex-wrap pb-1">
            <button
              type="button"
              :class="[
                'px-3 py-1.5 rounded-full text-xs font-bold transition cursor-pointer whitespace-nowrap',
                selectedDayFilter === null ? 'bg-slate-900 text-white' : 'bg-white border border-slate-200 text-slate-600',
              ]"
              @click="selectedDayFilter = null; plannerStore.selectDay(null)"
            >
              Tất cả ngày
            </button>
            <button
              v-for="d in trip.days"
              :key="d.id"
              type="button"
              :class="[
                'px-3 py-1.5 rounded-full text-xs font-bold transition cursor-pointer whitespace-nowrap',
                selectedDayFilter === d.day_number ? 'bg-teal-600 text-white' : 'bg-white border border-slate-200 text-slate-600',
              ]"
              @click="selectedDayFilter = d.day_number; plannerStore.selectDay(d.day_number)"
            >
              Ngày {{ d.day_number }}
            </button>
          </div>

          <div class="flex items-center gap-1 bg-white p-1 rounded-full border border-slate-200">
            <button
              type="button"
              :class="[
                'px-3 py-1 rounded-full text-xs font-bold flex items-center gap-1 cursor-pointer',
                viewMode === 'list' ? 'bg-slate-900 text-white' : 'text-slate-600',
              ]"
              @click="viewMode = 'list'"
            >
              <List class="w-3.5 h-3.5" />
              <span>Lịch trình</span>
            </button>
            <button
              type="button"
              :class="[
                'px-3 py-1 rounded-full text-xs font-bold flex items-center gap-1 cursor-pointer',
                viewMode === 'map' ? 'bg-slate-900 text-white' : 'text-slate-600',
              ]"
              @click="viewMode = 'map'"
            >
              <MapIcon class="w-3.5 h-3.5" />
              <span>Bản đồ</span>
            </button>
          </div>
        </div>

        <!-- Read-only List View -->
        <div v-if="viewMode === 'list'" class="space-y-4">
          <div
            v-for="day in visibleDays"
            :key="day.id"
            class="bg-white rounded-3xl border border-slate-200/80 shadow-xs p-5 space-y-3"
          >
            <div class="flex items-center justify-between pb-2.5 border-b border-slate-100">
              <h2 class="text-base font-bold text-slate-900">
                Ngày {{ day.day_number }} <span class="text-xs font-medium text-slate-400">({{ formatDate(day.date) }})</span>
              </h2>
              <span class="text-xs font-bold text-teal-700 bg-teal-50 px-2.5 py-0.5 rounded-full">
                {{ day.place_items?.length || 0 }} điểm dừng
              </span>
            </div>

            <div v-if="!day.place_items || day.place_items.length === 0" class="py-4 text-center text-xs text-slate-400 italic">
              Chưa có địa điểm trong ngày này.
            </div>

            <div v-else class="space-y-2.5">
              <div
                v-for="(place, idx) in day.place_items"
                :key="place.id"
                class="flex items-start gap-3 p-3 rounded-2xl bg-slate-50/70 border border-slate-100"
              >
                <div class="w-6 h-6 rounded-full bg-teal-600 text-white text-xs font-extrabold flex items-center justify-center flex-shrink-0 mt-0.5">
                  {{ idx + 1 }}
                </div>
                <img
                  v-if="place.thumbnail_url"
                  :src="place.thumbnail_url"
                  :alt="place.place_name"
                  class="w-12 h-12 rounded-xl object-cover flex-shrink-0 border border-slate-200"
                />
                <div class="flex-1 min-w-0">
                  <div class="flex flex-wrap items-center gap-2">
                    <h3 class="text-xs font-extrabold text-slate-900">{{ place.place_name }}</h3>
                    <span v-if="place.start_time" class="text-xs font-bold text-brand-blue bg-blue-50 px-2 py-0.5 rounded-md flex items-center gap-1">
                      <Clock class="w-3 h-3" />
                      {{ place.start_time }}
                    </span>
                  </div>
                  <p v-if="place.formatted_address" class="text-xs text-slate-500 mt-0.5">{{ place.formatted_address }}</p>
                  <p v-if="place.notes" class="text-xs text-amber-900 bg-amber-50 p-2 rounded-xl mt-1.5 italic border border-amber-200/60">
                    "{{ place.notes }}"
                  </p>
                </div>
              </div>
            </div>
          </div>
        </div>

        <!-- Read-only Interactive Map View -->
        <div v-else class="h-[62vh] min-h-[400px] rounded-3xl overflow-hidden border border-slate-200 shadow-sm bg-white">
          <PlannerMap />
        </div>

        <!-- Community Comments -->
        <div class="bg-white rounded-3xl border border-slate-200/80 shadow-sm p-5 sm:p-6 space-y-4">
          <h2 class="text-base font-bold text-slate-900 flex items-center gap-2">
            <MessageSquare class="w-4 h-4 text-teal-600" />
            <span>Bình luận cộng đồng ({{ comments.length }})</span>
          </h2>

          <form class="flex gap-2" @submit.prevent="handlePostComment">
            <input
              v-model="newComment"
              type="text"
              placeholder="Viết bình luận…"
              class="toolbar-field min-w-0 flex-1 px-4 bg-slate-50"
            />
            <button
              type="submit"
              :disabled="postingComment || !newComment.trim()"
              class="px-4 py-2.5 rounded-full bg-slate-900 hover:bg-slate-800 text-white text-xs font-bold flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
            >
              <Send class="w-3.5 h-3.5" />
              <span>Gửi</span>
            </button>
          </form>

          <div v-if="comments.length === 0" class="py-4 text-center text-xs text-slate-400 italic">
            Chưa có bình luận nào. Hãy là người đầu tiên góp ý!
          </div>

          <div v-else class="space-y-3">
            <div
              v-for="c in comments"
              :key="c.id"
              class="flex items-start justify-between gap-3 p-3 rounded-2xl bg-slate-50/80 border border-slate-100"
            >
              <div class="flex items-start gap-2.5 min-w-0">
                <img v-if="c.user?.avatar_url" :src="c.user.avatar_url" alt="" class="w-7 h-7 rounded-full object-cover mt-0.5" />
                <div v-else class="w-7 h-7 rounded-full bg-teal-600 text-white text-xs font-bold flex items-center justify-center mt-0.5">
                  {{ c.user?.full_name?.charAt(0)?.toUpperCase() || 'U' }}
                </div>
                <div class="min-w-0">
                  <div class="flex items-center gap-2">
                    <span class="text-xs font-bold text-slate-900">{{ c.user?.full_name }}</span>
                    <span class="text-xs text-slate-400">{{ formatDate(c.created_at) }}</span>
                  </div>
                  <p class="text-xs text-slate-700 mt-0.5 leading-relaxed">{{ c.content }}</p>
                </div>
              </div>

              <button
                v-if="authStore.user?.id && (c.user_id === authStore.user.id || trip.owner_id === authStore.user.id)"
                type="button"
                class="p-1 text-slate-300 hover:text-rose-500 cursor-pointer"
                title="Xóa bình luận"
                @click="handleDeleteComment(c.id)"
              >
                <Trash2 class="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        </div>
      </template>
    </main>
  </div>
</template>
