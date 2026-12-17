<script setup lang="ts">
import { ref, computed, watch } from 'vue';
import {
  X,
  Star,
  MapPin,
  Clock,
  Phone,
  Globe,
  Navigation,
  Lightbulb,
  Plus,
  Trash2,
  Calendar,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  Check,
} from 'lucide-vue-next';
import type { PlaceItem, PlaceCategory } from '@/types/planner.type';
import { usePlannerStore } from '@/stores/plannerStore';
import { tourismCredit } from '@/services/verifiedPlacePhotos';
import { goongService, isPlacePhoto, knownPhotos } from '@/services/goong.service';

const props = defineProps<{
  place: PlaceItem | null;
  isOpen: boolean;
}>();

const emit = defineEmits<{
  (e: 'close'): void;
}>();

const plannerStore = usePlannerStore();
const activePhotoIndex = ref(0);
const richData = ref<Partial<PlaceItem>>({});
const isLoading = ref(false);
const isCopied = ref(false);

const labels: Record<PlaceCategory,string> = {
  ATTRACTION: 'Điểm tham quan', SIGHTSEEING: 'Điểm tham quan', RESTAURANT: 'Nhà hàng',
  FOOD: 'Ẩm thực', TRANSPORT: 'Giao thông', HOTEL: 'Lưu trú', OTHER: 'Địa điểm',
};
const failedPhotos = ref<string[]>([]);
watch(() => props.place, async (place, _, onCleanup) => {
  let stale = false;
  onCleanup(() => { stale = true; });
  activePhotoIndex.value = 0;
  failedPhotos.value = [];
  richData.value = {};
  isCopied.value = false;
  isLoading.value = !!place;
  if (!place) return;
  try {
    const info = await goongService.getPlaceDetails(place);
    if (!stale) richData.value = info;
  } finally {
    if (!stale) isLoading.value = false;
  }
}, { immediate:true });

const exactAddress = computed(() => props.place?.formattedAddress?.trim() || richData.value.formattedAddress?.trim());
const address = computed(() => exactAddress.value || richData.value.nearbyAddress);
const allPhotos = computed(() => [...new Set([...(props.place ? knownPhotos(props.place) : []), ...(richData.value.photos ?? props.place?.photos ?? []), props.place?.thumbnailUrl])]
  .filter(isPlacePhoto).filter(url => !failedPhotos.value.includes(url)));
const imageCredit = computed(() => {
  const url = allPhotos.value[activePhotoIndex.value];
  if (!url) return;
  if (!url.includes('/wikipedia/commons/')) return tourismCredit(url);
  const path = url.split('?')[0].split('/');
  const file = path[path.length - (url.includes('/thumb/') ? 2 : 1)];
  return file ? 'https://commons.wikimedia.org/wiki/File:' + file : undefined;
});
function hideBrokenPhoto(event: Event) {
  failedPhotos.value.push((event.target as HTMLImageElement).getAttribute('src') || '');
  activePhotoIndex.value = 0;
}

const nextPhoto = () => {
  if (allPhotos.value.length <= 1) return;
  activePhotoIndex.value = (activePhotoIndex.value + 1) % allPhotos.value.length;
};

const prevPhoto = () => {
  if (allPhotos.value.length <= 1) return;
  activePhotoIndex.value = (activePhotoIndex.value - 1 + allPhotos.value.length) % allPhotos.value.length;
};

const openGoogleMaps = () => {
  if (!props.place) return;
  const url = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(
    Number.isFinite(richData.value.latitude ?? props.place.latitude)
      ? [richData.value.latitude ?? props.place.latitude, richData.value.longitude ?? props.place.longitude].join(',')
      : [props.place.placeName, address.value].filter(Boolean).join(' ')
  )}`;
  window.open(url, '_blank');
};

const copyAddress = async () => {
  if (!address.value) return;
  await navigator.clipboard.writeText(address.value);
  isCopied.value = true;
  setTimeout(() => (isCopied.value = false), 2000);
};

const handleRemove = () => {
  if (!props.place) return;
  plannerStore.removePlace(props.place.id);
  emit('close');
};
</script>

<template>
  <!-- Wanderlog Place Detail Flyout Drawer -->
  <Transition
    enter-active-class="transition-all duration-300 ease-out"
    enter-from-class="translate-x-full opacity-0"
    enter-to-class="translate-x-0 opacity-100"
    leave-active-class="transition-all duration-250 ease-in"
    leave-from-class="translate-x-0 opacity-100"
    leave-to-class="translate-x-full opacity-0"
  >
    <div
      v-if="isOpen && place"
      class="fixed right-0 top-0 bottom-0 z-40 w-full sm:w-96 bg-white shadow-2xl border-l border-slate-200 flex flex-col overflow-hidden"
    >
      <!-- Top Image Carousel -->
      <div class="relative flex-shrink-0 group" :class="allPhotos.length ? 'h-56 bg-slate-900' : 'h-16 bg-slate-50'">
        <img
          v-if="allPhotos.length" @error="hideBrokenPhoto" :src="allPhotos[activePhotoIndex]"
          :alt="place.placeName"
          class="w-full h-full object-cover transition-opacity duration-300"
        />

        <div v-if="!allPhotos.length" class="flex h-full items-center gap-2 px-5 text-sm text-slate-600">
          <MapPin :size="18" /> {{ isLoading ? 'Đang tải thông tin…' : 'Chưa có ảnh địa điểm này' }}
        </div>
        <div v-if="allPhotos.length" class="absolute inset-0 bg-gradient-to-t from-slate-950/80 via-transparent to-black/30 pointer-events-none"></div>

        <a v-if="imageCredit" :href="imageCredit" target="_blank" rel="noopener noreferrer"
          class="absolute right-3 bottom-3 text-white text-xs hover:underline">{{ imageCredit.includes('dalat.geic.vn') ? 'Lâm Đồng Du lịch 360°' : 'Wikimedia Commons' }} ↗</a>
        <!-- Close Button (X) -->
        <button
          type="button"
          class="absolute top-4 right-4 z-10 w-8 h-8 rounded-full bg-black/40 hover:bg-black/70 backdrop-blur-md text-white flex items-center justify-center transition shadow-md"
          @click="emit('close')"
        >
          <X class="w-4 h-4" />
        </button>

        <!-- Carousel Navigation Arrows -->
        <button
          v-if="allPhotos.length > 1"
          type="button"
          class="absolute left-2.5 top-1/2 -translate-y-1/2 w-7 h-7 rounded-full bg-black/40 hover:bg-black/70 text-white flex items-center justify-center opacity-0 group-hover:opacity-100 transition shadow-sm"
          @click.stop="prevPhoto"
        >
          <ChevronLeft class="w-4 h-4" />
        </button>
        <button
          v-if="allPhotos.length > 1"
          type="button"
          class="absolute right-2.5 top-1/2 -translate-y-1/2 w-7 h-7 rounded-full bg-black/40 hover:bg-black/70 text-white flex items-center justify-center opacity-0 group-hover:opacity-100 transition shadow-sm"
          @click.stop="nextPhoto"
        >
          <ChevronRight class="w-4 h-4" />
        </button>

        <!-- Carousel Photo Dots -->
        <div v-if="allPhotos.length > 1" class="absolute bottom-3 left-1/2 -translate-x-1/2 flex items-center gap-1.5 z-10">
          <span
            v-for="(_, idx) in allPhotos"
            :key="idx"
            :class="[
              'h-1.5 rounded-full transition-all duration-200',
              idx === activePhotoIndex ? 'w-4 bg-white' : 'w-1.5 bg-white/50 hover:bg-white/80 cursor-pointer',
            ]"
            @click.stop="activePhotoIndex = idx"
          ></span>
        </div>

        <!-- Top Left: Rating Badge -->
        <div v-if="richData.rating" class="absolute bottom-3 left-4 flex items-center gap-2 z-10">
          <span class="px-2.5 py-1 rounded-xl bg-amber-400 text-slate-950 font-black text-xs flex items-center gap-1 shadow-md">
            <Star class="w-3.5 h-3.5 fill-slate-950 text-slate-950" />
            <span>{{ richData.rating }}</span>
          </span>
          <span v-if="richData.reviewCount" class="text-xs font-semibold text-white/90 drop-shadow-sm">
            ({{ richData.reviewCount.toLocaleString() }} đánh giá)
          </span>
        </div>
      </div>

      <!-- Scrollable Place Details Content -->
      <div class="flex-1 overflow-y-auto p-5 space-y-4">
        <!-- Title & Category -->
        <div>
          <h2 class="text-base font-black text-slate-900 leading-snug">
            {{ place.placeName }}
          </h2>
          <p class="text-xs text-brand-blue font-bold mt-1 flex items-center gap-1">
            <span class="inline-block w-2 h-2 rounded-full bg-brand-blue"></span>
            <span>{{ labels[place.category] || 'Địa điểm' }}</span>
          </p>
        </div>

        <!-- Open Hours Status -->
        <div v-if="richData.hoursDescription" class="flex items-center gap-2 p-2.5 rounded-2xl bg-slate-50 border border-slate-100 text-xs">
          <Clock class="w-4 h-4 text-emerald-600 flex-shrink-0" />
          <div class="min-w-0">
            <p class="font-bold text-slate-800">
              Giờ mở cửa · {{ richData.hoursDescription }}
            </p>
          </div>
        </div>

        <!-- Address -->
        <div class="flex items-start gap-2.5 text-xs text-slate-600">
          <MapPin class="w-4 h-4 text-slate-400 mt-0.5 flex-shrink-0" />
          <div class="flex-1 min-w-0">
            <p class="leading-relaxed"><span v-if="!exactAddress && address" class="block text-slate-500">Khu vực theo tọa độ</span>
              {{ address || (isLoading ? 'Đang tra cứu địa chỉ…' : 'Chưa có địa chỉ chi tiết') }}</p>
            <button v-if="address"
              type="button"
              class="text-xs text-brand-blue font-bold hover:underline mt-0.5 flex items-center gap-1"
              @click="copyAddress"
            >
              <Check v-if="isCopied" class="w-3 h-3 text-emerald-600" />
              <span>{{ isCopied ? 'Đã sao chép địa chỉ!' : 'Sao chép vị trí' }}</span>
            </button>
          </div>
        </div>

        <!-- Phone & Website if available -->
        <div v-if="richData.phoneNumber || richData.website" class="space-y-1.5 pt-2 border-t border-slate-100 text-xs">
          <div v-if="richData.phoneNumber" class="flex items-center gap-2 text-slate-600">
            <Phone class="w-3.5 h-3.5 text-slate-400" />
            <a :href="`tel:${richData.phoneNumber}`" class="text-brand-blue hover:underline">{{ richData.phoneNumber }}</a>
          </div>
          <div v-if="richData.website" class="flex items-center gap-2 text-slate-600 truncate">
            <Globe class="w-3.5 h-3.5 text-slate-400 flex-shrink-0" />
            <a :href="richData.website" target="_blank" class="text-brand-blue hover:underline truncate flex items-center gap-1">
              <span>{{ richData.website.includes('wikipedia') ? 'Xem bài viết Wikipedia' : 'Trang web chính thức' }}</span>
              <ExternalLink class="w-3 h-3" />
            </a>
          </div>
        </div>

        <!-- Highlights & Description -->
        <div v-if="richData.description" class="pt-2 border-t border-slate-100">
          <div class="flex items-center justify-between mb-2">
            <h3 class="text-xs font-bold text-slate-900 uppercase tracking-wider">
              Giới thiệu & Điểm nổi bật
            </h3>
            <span
              v-if="richData.website?.includes('wikipedia.org')"
              class="text-xs font-semibold text-sky-700 bg-sky-50 border border-sky-200/60 px-1.5 py-0.5 rounded flex items-center gap-1"
            >
              <span>Nguồn: Wikipedia</span>
            </span>
          </div>
          <p class="text-xs text-slate-600 leading-relaxed">
            {{ richData.description }}
          </p>
        </div>

        <!-- Wanderlog Style: Visitor Tips / Lời khuyên du lịch -->
        <div v-if="richData.tips && richData.tips.length > 0" class="pt-2 border-t border-slate-100">
          <h3 class="text-xs font-bold text-amber-900 uppercase tracking-wider mb-2 flex items-center gap-1.5">
            <Lightbulb class="w-3.5 h-3.5 text-amber-500 fill-amber-500" />
            Mẹo từ khách du lịch
          </h3>
          <div class="space-y-2">
            <div
              v-for="(tip, idx) in richData.tips"
              :key="idx"
              class="p-2.5 rounded-2xl bg-amber-50/70 border border-amber-200/60 text-xs text-amber-950 leading-relaxed italic"
            >
              "{{ tip }}"
            </div>
          </div>
        </div>

        <!-- Personal Notes on Card -->
        <div v-if="place.notes" class="pt-2 border-t border-slate-100">
          <h3 class="text-xs font-bold text-slate-900 uppercase tracking-wider mb-1.5">
            Ghi chú chuyến đi
          </h3>
          <p class="text-xs text-slate-700 bg-slate-50 p-2.5 rounded-xl border border-slate-200">
            {{ place.notes }}
          </p>
        </div>
      </div>

      <!-- Bottom Sticky Actions -->
      <div class="p-4 bg-slate-50 border-t border-slate-200/80 flex items-center gap-2 flex-shrink-0">
        <button
          type="button"
          class="flex-1 py-2.5 px-3 rounded-2xl bg-brand-blue hover:bg-blue-600 text-white text-xs font-bold flex items-center justify-center gap-1.5 shadow-sm transition"
          @click="openGoogleMaps"
        >
          <Navigation class="w-3.5 h-3.5" />
          <span>Chỉ đường Maps</span>
        </button>

        <button
          v-if="!plannerStore.isReadOnly"
          type="button"
          class="p-2.5 rounded-2xl bg-white hover:bg-red-50 text-slate-500 hover:text-red-600 border border-slate-200 transition shadow-2xs"
          title="Xóa địa điểm khỏi lịch trình"
          @click="handleRemove"
        >
          <Trash2 class="w-4 h-4" />
        </button>
      </div>
    </div>
  </Transition>
</template>
