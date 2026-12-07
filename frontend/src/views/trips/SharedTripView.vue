<script setup lang="ts">
import { isAxiosError } from 'axios';
import { ArrowLeft, Bookmark, CalendarDays, Heart, MapPin, MessageCircle, UserRound } from 'lucide-vue-next';
import { computed, defineAsyncComponent, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import fallbackCover from '@/assets/trips/phu-quoc-cover.png';
import brandLogo from '@/assets/branding/tripplanner-logo.svg';
import BaseButton from '@/components/common/BaseButton.vue';
import CloneTripButton from '@/components/trips/CloneTripButton.vue';
import { getSharedTripDays } from '@/services/shared-trip.service';
import { getTripById } from '@/services/trip.service';
import { useAuthStore } from '@/stores/auth.store';
import type { SharedTripDay, Trip } from '@/types/trip';
import { formatTripDate, getDisplayedTripDayCount } from '@/utils/trip-date';

const props = defineProps<{ previewTripId?: string }>();
const emit = defineEmits<{ shareable: [available: boolean] }>();
const SharedTripMap = defineAsyncComponent(() => import('@/components/map/SharedTripMap.vue'));
const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const exploreTarget = computed(() => {
  const explore = { name: 'Explore' };
  return auth.isLoggedIn
    ? explore
    : { name: 'Login', query: { redirect: router.resolve(explore).fullPath } };
});
const trip = ref<Trip | null>(null);
const days = ref<SharedTripDay[]>([]);
const loading = ref(true);
const itineraryLoading = ref(false);
const tripError = ref('');
const itineraryError = ref('');
const canRetryTrip = ref(false);
const coverFailed = ref(false);
const avatarFailed = ref(false);
const failedThumbnails = ref(new Set<string>());
const commentsSection = ref<HTMLElement | null>(null);
const retry = ref(0);
const tripDayCount = computed(() => trip.value ? getDisplayedTripDayCount(trip.value) : undefined);
const hasMap = computed(() => days.value.some((day) => day.places.some((place) => place.coordinates)));
watch(() => Boolean(trip.value), (available) => emit('shareable', available), { immediate: true });
const categoryNames: Record<string, string> = {
  ATTRACTION: 'Tham quan', SIGHTSEEING: 'Tham quan',
  RESTAURANT: 'Ăn uống', FOOD: 'Ăn uống',
  HOTEL: 'Lưu trú', TRANSPORT: 'Di chuyển', OTHER: 'Khác',
};

function displayDate(value?: string) {
  const date = value?.slice(0, 10);
  return date && Number.isFinite(Date.parse(date)) ? formatTripDate(date) : '';
}

function getStatus(error: unknown) {
  return isAxiosError(error) ? error.response?.status : undefined;
}

function showComments() {
  commentsSection.value?.scrollIntoView({ block: 'start' });
  commentsSection.value?.focus({ preventScroll: true });
}

watch([() => props.previewTripId ?? route.params.id, () => auth.isLoggedIn, () => auth.user?.id, retry], async ([id], _, onCleanup) => {
  const controller = new AbortController();
  const { signal } = controller;
  onCleanup(() => controller.abort());
  trip.value = null;
  days.value = [];
  loading.value = true;
  itineraryLoading.value = false;
  canRetryTrip.value = false;
  coverFailed.value = false;
  avatarFailed.value = false;
  failedThumbnails.value.clear();
  tripError.value = '';
  itineraryError.value = '';

  if (typeof id !== 'string' || !id || id === '.' || id === '..') {
    tripError.value = 'Lịch trình không tồn tại hoặc không còn khả dụng.';
    loading.value = false;
    return;
  }

  try {
    const { data } = await getTripById(id, { publicTripRead: true, signal });
    if (signal.aborted) return;
    if (!data || (data.visibility !== 'PUBLIC' && data.visibility !== 'UNLISTED')) {
      tripError.value = 'Bạn không có quyền xem lịch trình qua liên kết chia sẻ.';
      return;
    }
    trip.value = data;
  } catch (error) {
    if (signal.aborted) return;
    const status = getStatus(error);
    if (status === 401 || status === 403) {
      tripError.value = 'Bạn không có quyền xem lịch trình qua liên kết chia sẻ.';
    } else if (status === 404) {
      tripError.value = 'Lịch trình không tồn tại hoặc không còn khả dụng.';
    } else {
      tripError.value = 'Không thể tải thông tin chuyến đi. Vui lòng thử lại.';
      canRetryTrip.value = true;
    }
    return;
  } finally {
    if (!signal.aborted) loading.value = false;
  }

  itineraryLoading.value = true;
  try {
    const result = await getSharedTripDays(id, signal);
    if (!signal.aborted) days.value = result;
  } catch (error) {
    if (signal.aborted) return;
    const status = getStatus(error);
    if (status === 401 || status === 403) {
      itineraryError.value = 'Bạn không có quyền xem các điểm dừng qua liên kết chia sẻ.';
    } else if (status === 404) {
      itineraryError.value = 'Chi tiết các điểm dừng không còn khả dụng.';
    } else {
      itineraryError.value = 'Không thể tải các điểm dừng. Vui lòng thử lại.';
    }
  } finally {
    if (!signal.aborted) itineraryLoading.value = false;
  }
}, { immediate: true });
</script>

<template>
  <div class="bg-slate-50" :class="{ 'min-h-screen': !previewTripId }">
    <header v-if="!previewTripId" class="border-b border-slate-200 bg-white">
      <div class="mx-auto flex max-w-5xl items-center justify-between gap-3 px-4 py-3 sm:px-6">
        <RouterLink to="/">
          <img :src="brandLogo" alt="TripPlanner" class="h-7 w-auto" />
        </RouterLink>
        <RouterLink :to="exploreTarget" class="inline-flex min-h-10 items-center gap-1.5 rounded-full px-3 text-sm font-semibold text-teal-700 hover:bg-teal-50">
          <ArrowLeft :size="16" aria-hidden="true" /> Khám phá
        </RouterLink>
      </div>
    </header>

    <component :is="previewTripId ? 'div' : 'main'" class="mx-auto max-w-5xl space-y-4 px-4 py-5 sm:px-6 sm:py-8">
      <p v-if="loading" role="status" class="rounded-2xl bg-white p-6 text-sm text-slate-600">Đang tải lịch trình…</p>
      <div v-else-if="tripError" role="alert" class="rounded-2xl bg-white p-6 text-sm text-slate-700">
        <p>{{ tripError }}</p>
        <BaseButton v-if="canRetryTrip" variant="ghost" class="mt-2" @click="retry++">Thử lại</BaseButton>
      </div>
      <template v-else-if="trip">
        <article class="overflow-hidden rounded-2xl border border-slate-100 bg-white shadow-sm">
          <img :src="!coverFailed && trip.cover_image_url ? trip.cover_image_url : fallbackCover" alt=""
            class="h-44 w-full object-cover sm:h-64" @error="coverFailed = true" />
          <div class="space-y-3 p-4 sm:p-6">
            <h1 class="break-words text-2xl font-extrabold text-slate-900 sm:text-3xl">{{ trip.title }}</h1>
            <div class="flex flex-wrap gap-x-5 gap-y-2 text-sm text-slate-600">
              <span v-if="trip.destination || trip.location" class="inline-flex min-w-0 items-start gap-1.5">
                <MapPin :size="17" class="shrink-0 text-teal-700" aria-hidden="true" />
                <span class="min-w-0 break-words">{{ trip.destination || trip.location }}</span>
              </span>
              <span v-if="displayDate(trip.start_date) && displayDate(trip.end_date)" class="inline-flex items-center gap-1.5">
                <CalendarDays :size="17" class="text-teal-700" aria-hidden="true" /> {{ displayDate(trip.start_date) }} – {{ displayDate(trip.end_date) }}
              </span>
              <span v-if="tripDayCount !== undefined">{{ tripDayCount }} ngày</span>
            </div>
            <p v-if="trip.description" class="whitespace-pre-line break-words text-sm leading-relaxed text-slate-700">{{ trip.description }}</p>
            <p v-if="trip.owner?.full_name || trip.author" class="flex items-center gap-2 break-words text-sm font-semibold text-slate-700">
              <img v-if="trip.owner?.avatar_url && !avatarFailed" :src="trip.owner.avatar_url" alt="" loading="lazy"
                class="h-8 w-8 shrink-0 rounded-full object-cover" @error="avatarFailed = true" />
              <UserRound v-else :size="18" class="shrink-0 text-slate-500" aria-hidden="true" />
              <span class="min-w-0">Bởi {{ trip.owner?.full_name || trip.author }}</span>
            </p>
            <div v-if="trip.visibility === 'PUBLIC'" class="flex flex-wrap gap-3 text-sm text-slate-600">
              <span v-if="trip._count?.likes != null" class="inline-flex items-center gap-1.5"><Heart :size="17" aria-hidden="true" /> {{ trip._count.likes }} lượt thích</span>
              <span v-if="trip._count?.bookmarks != null" class="inline-flex items-center gap-1.5"><Bookmark :size="17" aria-hidden="true" /> {{ trip._count.bookmarks }} lượt lưu</span>
            </div>
            <div v-if="trip.visibility === 'PUBLIC'" class="flex flex-wrap gap-2">
              <BaseButton variant="ghost" size="sm" class="min-h-10 gap-1.5 border border-slate-200"
                aria-controls="shared-trip-comments" @click="showComments">
                <MessageCircle :size="16" aria-hidden="true" /> Bình luận
              </BaseButton>
              <CloneTripButton :trip="trip" />
            </div>
          </div>
        </article>

        <section class="space-y-4 rounded-2xl border border-slate-100 bg-white p-4 shadow-sm sm:p-6" aria-labelledby="shared-itinerary">
          <h2 id="shared-itinerary" class="text-lg font-extrabold text-slate-900">Lịch trình theo ngày</h2>
          <p v-if="itineraryLoading" role="status" class="text-sm text-slate-600">Đang tải các điểm dừng…</p>
          <div v-else-if="itineraryError" role="alert" class="text-sm text-slate-600">
            <p>{{ itineraryError }}</p>
            <BaseButton variant="ghost" class="mt-2" @click="retry++">Thử lại</BaseButton>
          </div>
          <p v-else-if="!days.length" class="text-sm text-slate-600">Chưa có ngày nào trong lịch trình.</p>
          <template v-else>
            <SharedTripMap v-if="hasMap" :days="days" />
            <div role="region" aria-label="Các thẻ ngày trong lịch trình" tabindex="0"
              class="flex min-w-0 snap-x snap-proximity gap-3 overflow-x-auto rounded-xl pb-3 focus-visible:ring-2 focus-visible:ring-teal-600 sm:gap-4">
              <article v-for="day in days" :key="day.id"
                class="min-h-[19rem] w-[85%] max-w-sm flex-none snap-start rounded-2xl border border-slate-200 bg-slate-50 p-3 sm:w-80 sm:p-4">
                <div class="flex items-center gap-2.5 border-b border-slate-200 pb-3">
                  <span aria-hidden="true" class="grid h-10 min-w-10 shrink-0 place-items-center rounded-full bg-teal-700 px-1.5 text-xs font-extrabold text-white">N{{ day.number }}</span>
                  <div class="min-w-0 flex-1">
                    <h3 class="break-words font-bold text-slate-900">Ngày {{ day.number }}</h3>
                    <p v-if="displayDate(day.date)" class="flex items-center gap-1 text-xs font-medium text-slate-600">
                      <CalendarDays :size="14" class="shrink-0" aria-hidden="true" /> {{ displayDate(day.date) }}
                    </p>
                  </div>
                  <span class="shrink-0 rounded-full border border-teal-200 bg-teal-50 px-2 py-1 text-xs font-semibold text-teal-800">{{ day.places.length }} điểm</span>
                </div>
                <div v-if="!day.places.length" class="mt-3 flex flex-col items-center gap-2 rounded-xl border border-dashed border-slate-300 px-3 py-8 text-center text-sm text-slate-600">
                  <MapPin :size="20" aria-hidden="true" /> Chưa có điểm dừng.
                </div>
                <ol v-else class="mt-3 space-y-2">
                  <li v-for="(place, index) in day.places" :key="place.id"
                    class="flex min-w-0 items-start gap-2 rounded-xl border border-slate-200 bg-white p-2.5">
                    <span class="grid h-6 min-w-6 shrink-0 place-items-center rounded-full bg-teal-50 px-1 text-xs font-bold text-teal-800">{{ index + 1 }}</span>
                    <img v-if="place.thumbnail && !failedThumbnails.has(place.id)" :src="place.thumbnail" alt="" loading="lazy"
                      class="h-10 w-10 shrink-0 rounded-lg object-cover" @error="failedThumbnails.add(place.id)" />
                    <div class="min-w-0 space-y-1 break-words">
                      <p class="text-sm font-bold text-slate-900">{{ place.name }}</p>
                      <p v-if="place.address" class="text-xs text-slate-600">{{ place.address }}</p>
                      <div class="flex flex-wrap gap-x-2 gap-y-1 text-xs text-slate-600">
                        <span v-if="place.category && categoryNames[place.category]">{{ categoryNames[place.category] }}</span>
                        <span v-if="place.startTime">{{ place.startTime.slice(0, 5) }}</span>
                        <span v-if="place.durationMinutes != null">{{ place.durationMinutes }} phút</span>
                      </div>
                    </div>
                  </li>
                </ol>
              </article>
            </div>
          </template>
        </section>
        <section v-if="trip.visibility === 'PUBLIC'" id="shared-trip-comments" ref="commentsSection" tabindex="-1"
          aria-labelledby="shared-trip-comments-title"
          class="scroll-mt-4 rounded-2xl border border-slate-100 bg-white p-4 shadow-sm focus-visible:ring-2 focus-visible:ring-teal-600 sm:p-6">
          <h2 id="shared-trip-comments-title" class="text-lg font-extrabold text-slate-900">Bình luận</h2>
          <p class="mt-2 text-sm text-slate-600">Bình luận hiện chưa khả dụng.</p>
          <RouterLink v-if="!auth.isLoggedIn" :to="{ name: 'Login', query: { redirect: route.fullPath } }"
            class="mt-2 inline-block text-sm font-semibold text-teal-700 underline">
            Đăng nhập để tương tác
          </RouterLink>
        </section>
      </template>
    </component>
  </div>
</template>
