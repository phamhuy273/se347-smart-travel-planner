<script setup lang="ts">
import { ref, watch, computed } from 'vue';
import {
  Search,
  Plus,
  MapPin,
  X,
  Loader2,
  Check,
  ExternalLink,
  PanelLeftClose,
} from 'lucide-vue-next';
import { usePlannerStore } from '@/stores/plannerStore';
import { useDebounce } from '@/composables/useDebounce';
import type { SearchPlaceResult } from '@/types/planner.type';
import { goongService, isShortGoogleMapsUrl } from '@/services/goong.service';

const emit = defineEmits<{
  (e: 'close'): void;
}>();

const plannerStore = usePlannerStore();

const searchInputRef = ref<HTMLInputElement | null>(null);
const searchQuery = ref('');
const debouncedSearch = useDebounce(searchQuery, 250);
const searchResults = ref<SearchPlaceResult[]>([]);
const isSearching = ref(false);
const recentlyAddedId = ref<string | null>(null);

// In-Memory Search Cache for instantaneous response
const searchCache = new Map<string, SearchPlaceResult[]>();
let currentAbortController: AbortController | null = null;

const isShortGmapsInput = computed(() => isShortGoogleMapsUrl(searchQuery.value));

const googleMapsSearchUrl = computed(() => {
  const q = [searchQuery.value.trim(), plannerStore.tripDestination].filter(Boolean).join(' ');
  return `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(q)}`;
});

const targetDay = computed(() => {
  const activeNum = plannerStore.selectedDayNumber;
  if (activeNum !== null) {
    const matched = plannerStore.days.find((d) => d.dayNumber === activeNum);
    if (matched) return matched;
  }
  return plannerStore.days[0] ?? null;
});

const targetDayLabel = computed(() =>
  targetDay.value ? `Ngày ${targetDay.value.dayNumber}` : 'lịch trình'
);

// Watch debounced query for autocomplete with race condition guard
watch(debouncedSearch, async (val) => {
  const query = val?.trim() || '';
  if (query.length < 2) {
    searchResults.value = [];
    return;
  }

  const cacheKey = `${plannerStore.tripDestination.toLowerCase()}::${query.toLowerCase()}`;
  if (searchCache.has(cacheKey)) {
    searchResults.value = searchCache.get(cacheKey)!;
    return;
  }

  if (currentAbortController) {
    currentAbortController.abort();
  }
  currentAbortController = new AbortController();

  isSearching.value = true;
  try {
    const results = await goongService.searchPlaces(query, currentAbortController.signal, {
      destination: plannerStore.tripDestination,
      coordinates: plannerStore.destinationCoordinates,
    });
    searchCache.set(cacheKey, results);
    searchResults.value = results;
  } catch (err: any) {
    if (err.name !== 'CanceledError' && err.name !== 'AbortError') {
      searchResults.value = [];
    }
  } finally {
    isSearching.value = false;
  }
});

const clearSearch = () => {
  searchQuery.value = '';
  searchResults.value = [];
  searchInputRef.value?.focus();
};

const handlePreviewPlace = (res: SearchPlaceResult) => {
  plannerStore.openPlaceDetail({
    id: res.id,
    tripId: plannerStore.tripId || '',
    tripDayId: null,
    placeName: res.placeName,
    formattedAddress: res.formattedAddress,
    latitude: res.latitude,
    longitude: res.longitude,
    thumbnailUrl: res.thumbnailUrl,
    category: res.category,
    orderIndex: 0,
    rating: res.rating,
    description: res.description,
    photos: res.photos,
    tips: res.tips,
    fsqId: res.fsqId,
  });
};

const handleAddSearchPlace = async (res: SearchPlaceResult) => {
  if (plannerStore.isReadOnly) return;
  const dayId = targetDay.value?.id ?? null;

  let lat = res.latitude;
  let lng = res.longitude;
  let formattedAddress = res.formattedAddress;
  let photos = res.photos;
  let tips = res.tips;

  // Fetch accurate coordinates for Goong places (skip Wikipedia for instant card add)
  if (res.fsqId && !res.id.startsWith('fsq-')) {
    try {
      const details = await goongService.getPlaceDetails(res, { skipWiki: true });
      if (details.latitude && details.longitude) {
        lat = details.latitude;
        lng = details.longitude;
      }
      if (details.formattedAddress) formattedAddress = details.formattedAddress;
      if (details.photos) photos = details.photos;
      if (details.tips) tips = details.tips;
    } catch {
      // keep search payload fallback
    }
  }

  await plannerStore.addPlaceToDay(
    {
      placeName: res.placeName,
      formattedAddress,
      latitude: lat,
      longitude: lng,
      thumbnailUrl: res.thumbnailUrl,
      category: res.category,
      tripDayId: dayId,
      photos,
      tips,
      rating: res.rating,
      fsqId: res.fsqId,
    },
    dayId
  );

  recentlyAddedId.value = res.id;
  setTimeout(() => {
    if (recentlyAddedId.value === res.id) {
      recentlyAddedId.value = null;
    }
  }, 1800);
};
</script>

<template>
  <aside
    class="w-full bg-white flex flex-col h-full overflow-hidden select-none"
    aria-label="Tìm kiếm địa điểm"
  >
    <!-- Compact Search Header + Input -->
    <div class="p-3.5 border-b border-slate-100 flex-shrink-0 space-y-2.5 bg-white">
      <div class="flex items-center justify-between gap-2">
        <div class="flex items-center gap-2 min-w-0">
          <Search class="w-4 h-4 text-brand-blue flex-shrink-0" aria-hidden="true" />
          <h2 class="text-xs font-extrabold text-slate-900 uppercase tracking-wider truncate">
            Tìm địa điểm
          </h2>
        </div>

        <button
          type="button"
          class="w-8 h-8 rounded-xl bg-slate-100 hover:bg-slate-200/80 text-slate-600 hover:text-slate-900 flex items-center justify-center transition cursor-pointer flex-shrink-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-blue"
          title="Thu gọn bảng tìm kiếm"
          aria-label="Thu gọn bảng tìm kiếm"
          @click="emit('close')"
        >
          <PanelLeftClose class="w-4 h-4" aria-hidden="true" />
        </button>
      </div>

      <!-- Clean Search Input -->
      <div class="relative">
        <Search
          class="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
          aria-hidden="true"
        />
        <input
          ref="searchInputRef"
          v-model="searchQuery"
          type="text"
          aria-label="Tìm tên quán, địa chỉ hoặc dán link Google Maps"
          placeholder="Tìm quán, địa chỉ hoặc link GG Maps..."
          class="w-full h-9 bg-slate-50 border border-slate-200 text-xs rounded-xl pl-9 pr-8 focus:outline-none focus:ring-2 focus:ring-brand-blue/25 focus:border-brand-blue focus:bg-white transition placeholder:text-slate-400 text-slate-800"
        />

        <div class="absolute right-2 top-1/2 -translate-y-1/2 flex items-center">
          <Loader2 v-if="isSearching" class="w-4 h-4 text-brand-blue animate-spin" aria-hidden="true" />
          <button
            v-else-if="searchQuery"
            type="button"
            class="w-6 h-6 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-200/60 flex items-center justify-center transition cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-blue"
            title="Xóa từ khóa"
            aria-label="Xóa từ khóa tìm kiếm"
            @click="clearSearch"
          >
            <X class="w-3.5 h-3.5" aria-hidden="true" />
          </button>
        </div>
      </div>
    </div>

    <!-- Search Results Body (Pure Search Canvas) -->
    <div class="flex-1 overflow-y-auto p-3 min-h-0">
      <!-- Empty Search Prompt -->
      <div
        v-if="!searchQuery.trim()"
        class="h-full flex flex-col items-center justify-center text-center px-4 py-8"
      >
        <div class="w-10 h-10 rounded-2xl bg-slate-100 text-slate-500 flex items-center justify-center mb-2.5">
          <Search class="w-4 h-4" aria-hidden="true" />
        </div>
        <p class="text-xs font-bold text-slate-700">
          Tìm địa điểm cho chuyến đi
        </p>
        <p class="text-[11px] text-slate-500 mt-1 leading-relaxed max-w-[220px]">
          Nhập tên quán, điểm tham quan hoặc dán link Google Maps để thêm vào
          <span class="font-semibold text-slate-700">{{ targetDayLabel }}</span>.
        </p>
      </div>

      <!-- Results List -->
      <div v-else-if="searchResults.length > 0" class="space-y-1.5">
        <div
          v-for="res in searchResults"
          :key="res.id"
          class="p-2 rounded-xl hover:bg-slate-50 flex items-center justify-between cursor-pointer group transition gap-2.5 border border-transparent hover:border-slate-200/70"
          @click="handlePreviewPlace(res)"
        >
          <div class="flex items-center gap-2.5 min-w-0 flex-1">
            <img
              v-if="res.thumbnailUrl"
              :src="res.thumbnailUrl"
              :alt="res.placeName"
              class="w-10 h-10 rounded-xl object-cover border border-slate-100 flex-shrink-0"
            />
            <div v-else class="w-10 h-10 rounded-xl bg-blue-50 text-brand-blue flex items-center justify-center flex-shrink-0">
              <MapPin class="w-4 h-4" aria-hidden="true" />
            </div>

            <div class="min-w-0 flex-1">
              <p class="text-xs font-bold text-slate-900 truncate group-hover:text-brand-blue">
                {{ res.placeName }}
              </p>
              <p class="text-[11px] text-slate-500 truncate mt-0.5">
                {{ res.formattedAddress }}
              </p>
            </div>
          </div>

          <div v-if="!plannerStore.isReadOnly" class="flex-shrink-0">
            <button
              v-if="recentlyAddedId === res.id"
              type="button"
              class="h-8 px-2.5 rounded-xl bg-emerald-600 text-white text-[11px] font-bold flex items-center gap-1"
              aria-label="Đã thêm địa điểm"
            >
              <Check class="w-3.5 h-3.5" aria-hidden="true" />
              <span>Đã thêm</span>
            </button>
            <button
              v-else
              type="button"
              class="w-8 h-8 rounded-xl bg-slate-100 group-hover:bg-brand-blue group-hover:text-white text-slate-700 flex items-center justify-center transition cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-blue"
              :title="`Thêm vào ${targetDayLabel}`"
              :aria-label="`Thêm ${res.placeName} vào ${targetDayLabel}`"
              @click.stop="handleAddSearchPlace(res)"
            >
              <Plus class="w-4 h-4" aria-hidden="true" />
            </button>
          </div>
        </div>

        <a
          :href="googleMapsSearchUrl"
          target="_blank"
          rel="noopener noreferrer"
          class="flex items-center justify-center gap-1.5 pt-2.5 pb-1 mt-1 text-[11px] font-bold text-brand-blue hover:underline border-t border-slate-100"
        >
          <ExternalLink class="w-3.5 h-3.5" aria-hidden="true" />
          <span>Tìm thêm "{{ searchQuery.trim() }}" trên Google Maps</span>
        </a>
      </div>

      <!-- Short Google Maps Link Hint -->
      <div
        v-else-if="isShortGmapsInput"
        class="p-3 rounded-2xl bg-amber-50 border border-amber-200 text-left space-y-1.5"
      >
        <p class="text-xs font-bold text-amber-900">Link rút gọn maps.app.goo.gl chưa đọc được trực tiếp</p>
        <p class="text-[11px] text-amber-800 leading-relaxed">
          Mở link trên tab mới để đổi thành dạng <code class="font-mono">google.com/maps/place/.../@lat,lng</code> rồi dán lại.
        </p>
      </div>

      <!-- Loading First Search -->
      <div
        v-else-if="isSearching"
        class="py-10 flex flex-col items-center justify-center gap-2 text-slate-500 text-xs"
      >
        <Loader2 class="w-5 h-5 text-brand-blue animate-spin" aria-hidden="true" />
        <span>Đang tìm địa điểm...</span>
      </div>

      <!-- No Results Fallback -->
      <div
        v-else-if="searchQuery.trim().length >= 2"
        class="p-3.5 rounded-2xl bg-slate-50 border border-dashed border-slate-200 text-center space-y-2.5"
      >
        <div>
          <p class="text-xs font-bold text-slate-700">Không tìm thấy địa điểm</p>
          <p class="text-[11px] text-slate-500 mt-0.5">Tìm ngoài Google Maps hoặc thêm thủ công vào {{ targetDayLabel }}:</p>
        </div>
        <div class="flex flex-wrap items-center justify-center gap-2">
          <a
            :href="googleMapsSearchUrl"
            target="_blank"
            rel="noopener noreferrer"
            class="px-3 py-1.5 bg-blue-50 border border-blue-200 text-brand-blue hover:bg-blue-100 rounded-xl text-xs font-bold inline-flex items-center gap-1 transition"
          >
            <ExternalLink class="w-3.5 h-3.5" aria-hidden="true" />
            <span>Google Maps</span>
          </a>
          <button
            v-if="!plannerStore.isReadOnly"
            type="button"
            class="px-3 py-1.5 bg-white border border-slate-200 hover:border-brand-blue text-slate-700 rounded-xl text-xs font-bold transition cursor-pointer"
            @click="
              handleAddSearchPlace({
                id: `custom-${Date.now()}`,
                placeName: searchQuery.trim(),
                formattedAddress: plannerStore.tripDestination || 'Việt Nam',
                latitude: plannerStore.destinationCoordinates?.lat ?? 16.06,
                longitude: plannerStore.destinationCoordinates?.lng ?? 108.22,
                category: 'OTHER',
              })
            "
          >
            + Thêm thủ công
          </button>
        </div>
      </div>

      <!-- Too Short Query Hint (< 2 chars) -->
      <div
        v-else
        class="py-8 text-center text-[11px] text-slate-500"
      >
        Nhập thêm ký tự để bắt đầu tìm kiếm...
      </div>
    </div>
  </aside>
</template>
