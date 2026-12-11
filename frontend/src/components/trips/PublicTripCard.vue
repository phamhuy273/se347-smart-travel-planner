<script setup lang="ts">
import { Bookmark, CalendarDays, Heart, MapPin, UserRound } from 'lucide-vue-next';
import { computed, ref, watch } from 'vue';
import fallbackCover from '@/assets/trips/phu-quoc-cover.png';
import CloneTripButton from './CloneTripButton.vue';
import type { PublicTrip } from '@/types/trip';
import { getDisplayedTripDayCount } from '@/utils/trip-date';

const props = defineProps<{ trip: PublicTrip; compact?: boolean; preview?: boolean }>();
const emit = defineEmits<{ preview: [tripId: string] }>();
const days = computed(() => getDisplayedTripDayCount(props.trip));
const cover = computed(() => props.trip.cover_image_url || props.trip.image);
const coverFailed = ref(false);
const avatarFailed = ref(false);
watch(cover, () => { coverFailed.value = false; });
watch(() => props.trip.owner?.avatar_url, () => { avatarFailed.value = false; });
</script>

<template>
  <article class="relative flex min-w-0 flex-col overflow-hidden rounded-2xl border border-slate-100 bg-white shadow-sm transition-shadow hover:shadow-md">
    <div class="relative overflow-hidden bg-teal-50" :class="compact ? 'h-28' : 'h-40'">
      <img v-if="!coverFailed && cover" :src="cover" alt="" loading="lazy" class="h-full w-full object-cover" @error="coverFailed = true" />
      <img v-else :src="fallbackCover" alt="" loading="lazy" class="h-full w-full object-cover" />
      <span v-if="days !== undefined" class="absolute right-2 top-2 inline-flex items-center gap-1 rounded-full bg-white/95 px-2 py-1 text-xs font-semibold text-teal-800">
        <CalendarDays :size="13" aria-hidden="true" /> {{ days }} ngày
      </span>
    </div>
    <div class="flex flex-1 flex-col gap-2 p-3.5">
      <h3 class="line-clamp-2 break-words font-bold text-slate-900" :class="compact ? 'text-sm' : 'text-base'">
        <button v-if="preview" type="button" aria-haspopup="dialog"
          class="text-left after:absolute after:inset-0 focus-visible:after:ring-2 focus-visible:after:ring-inset focus-visible:after:ring-teal-600"
          @click="emit('preview', trip.id)">
          {{ trip.title }}
        </button>
        <RouterLink v-else :to="{ name: 'SharedTrip', params: { id: trip.id } }"
          class="after:absolute after:inset-0 focus-visible:after:ring-2 focus-visible:after:ring-inset focus-visible:after:ring-teal-600">
          {{ trip.title }}
        </RouterLink>
      </h3>
      <p v-if="trip.destination || trip.location" class="flex min-w-0 items-start gap-1.5 text-xs text-slate-600">
        <MapPin :size="14" class="shrink-0 text-teal-700" aria-hidden="true" />
        <span class="line-clamp-2 break-words">{{ trip.destination || trip.location }}</span>
      </p>
      <p v-if="trip.description && !compact" class="line-clamp-2 break-words text-sm text-slate-600">{{ trip.description }}</p>
      <div class="mt-auto flex flex-wrap items-center justify-between gap-2 pt-2 text-xs text-slate-600">
        <div v-if="trip.owner?.full_name || trip.author" class="flex min-w-0 items-center gap-1.5">
          <img v-if="trip.owner?.avatar_url && !avatarFailed" :src="trip.owner.avatar_url" alt="" loading="lazy"
            class="h-6 w-6 shrink-0 rounded-full object-cover" @error="avatarFailed = true" />
          <UserRound v-else :size="16" class="shrink-0 text-slate-400" aria-hidden="true" />
          <span class="truncate">{{ trip.owner?.full_name || trip.author }}</span>
        </div>
        <div class="flex flex-wrap gap-x-2.5 gap-y-1">
          <span v-if="trip._count?.likes != null" class="inline-flex items-center gap-1">
            <Heart :size="14" aria-hidden="true" /> {{ trip._count.likes }} <span class="sr-only">lượt thích</span>
          </span>
          <span v-if="trip._count?.bookmarks != null" class="inline-flex items-center gap-1">
            <Bookmark :size="14" aria-hidden="true" /> {{ trip._count.bookmarks }} <span class="sr-only">lượt lưu</span>
          </span>
        </div>
      </div>
      <CloneTripButton v-if="preview" :trip="trip" class="relative z-[1] mt-1 self-start" />
    </div>
  </article>
</template>
