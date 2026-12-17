<script setup lang="ts">
import { ref, watch, computed } from 'vue';
import draggable from 'vuedraggable';
import {
  Search,
  Plus,
  Package,
  MapPin,
  Utensils,
  Camera,
  Hotel,
  X,
  Loader2,
  Sparkles,
  Check,
  Compass,
} from 'lucide-vue-next';
import { usePlannerStore } from '@/stores/plannerStore';
import { useToastStore } from '@/stores/toast.store';
import { useDebounce } from '@/composables/useDebounce';
import type { SearchPlaceResult, PlaceCategory } from '@/types/planner.type';
import PlaceCard from './PlaceCard.vue';
import { localHighlights } from '@/services/verifiedPlacePhotos';
import { destinationPhoto } from '@/services/tripCover';
import { cardPhotos, isPlacePhoto, goongService } from '@/services/goong.service';

const plannerStore = usePlannerStore();
const toastStore = useToastStore();

const failedPhotos = ref(new Set<string>());
function previewPhoto(res: SearchPlaceResult) {
  const candidates = [...cardPhotos(res), res.thumbnailUrl, ...(res.photos || [])];
  if (!res.placeName.includes(',')) candidates.push(destinationPhoto(res.placeName));
  return candidates.find(url => isPlacePhoto(url) && !failedPhotos.value.has(url));
}
function discardPhoto(event: Event) {
  failedPhotos.value.add((event.target as HTMLImageElement).getAttribute('src') || '');
}

const handleQuickMoveToDay = async (placeId: string, placeName: string, event: Event) => {
  const select = event.target as HTMLSelectElement;
  const targetDayId = select.value;
  if (!targetDayId) return;
  const day = plannerStore.days.find((d) => d.id === targetDayId);
  const moved = await plannerStore.moveUnassignedPlaceToDay(placeId, targetDayId);
  select.value = '';
  if (moved && day) {
    toastStore.success(`Đã chuyển "${placeName}" vào Ngày ${day.dayNumber}.`);
  }
};

const searchQuery = ref('');
const customLat = ref<number | ''>('');
const customLng = ref<number | ''>('');
watch(searchQuery, () => { customLat.value = ''; customLng.value = ''; });
const debouncedSearch = useDebounce(searchQuery, 250);
const searchResults = ref<SearchPlaceResult[]>([]);
const isSearching = ref(false);
const isFocused = ref(false);
const activeCategoryFilter = ref<PlaceCategory | 'ALL'>('ALL');
const recentlyAddedId = ref<string | null>(null);

// Destination / Nearby Recommendations
const nearbySuggestions = ref<SearchPlaceResult[]>([]);
const isLoadingNearby = ref(false);

const loadNearbyPlaces = async (destinationName: string) => {
  const dest = destinationName?.trim();
  if (!dest) return;
  isLoadingNearby.value = true;
  try {
    const highlights: SearchPlaceResult[] = localHighlights(dest).slice(0, 6).map(item => ({
      id: 'landmark-' + item.source,
      placeName: item.names[0],
      latitude: item.lat,
      longitude: item.lng,
      category: 'ATTRACTION',
      formattedAddress: item.city,
      thumbnailUrl: item.url,
    }));
    nearbySuggestions.value = highlights;
    if (highlights.length < 6) {
      const results = await goongService.searchPlaces(dest);
      if (plannerStore.tripDestination?.trim() !== dest) return;
      const extra = results.filter(r => !highlights.some(h => h.placeName === r.placeName));
      nearbySuggestions.value = [...highlights, ...extra].slice(0, 6);
    }
  } catch {
    // Keep local suggestions available when the search provider is offline.
  } finally {
    isLoadingNearby.value = false;
  }
};

watch(
  () => plannerStore.tripDestination,
  (newDest) => {
    nearbySuggestions.value = [];
    if (newDest) void loadNearbyPlaces(newDest);
  },
  { immediate: true }
);

// In-Memory Search Cache for instantaneous response
const searchCache = new Map<string, SearchPlaceResult[]>();
let currentAbortController: AbortController | null = null;

const isGoongConnected = computed(() => {
  const k = import.meta.env.VITE_GOONG_API_KEY;
  return Boolean(k && k.trim().length > 5 && !k.includes('your_'));
});

// Watch debounced query for autocomplete with race condition guard
watch(debouncedSearch, async (val) => {
  const query = val?.trim() || '';
  if (query.length < 2) {
    searchResults.value = [];
    return;
  }

  const cacheKey = query.toLowerCase();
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
    const results = await goongService.searchPlaces(query, currentAbortController.signal);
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

// Category Filtered Results
const filteredSearchResults = computed(() => {
  if (activeCategoryFilter.value === 'ALL') return searchResults.value;
  return searchResults.value.filter((r) => r.category === activeCategoryFilter.value);
});

const clearSearch = () => {
  searchQuery.value = '';
  searchResults.value = [];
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

const handleAddSearchPlace = async (res: SearchPlaceResult, targetDayId: string | null = null) => {
  let lat = res.latitude;
  let lng = res.longitude;
  let formattedAddress = res.formattedAddress;
  let photos = res.photos;
  let tips = res.tips;

  // Lấy chi tiết toạ độ nếu là Goong place
  if (res.fsqId && !Number.isFinite(lat)) {
    try {
      const details = await goongService.getPlaceDetails(res);
      if (details.latitude && details.longitude) {
        lat = details.latitude;
        lng = details.longitude;
      }
      if (details.formattedAddress) formattedAddress = details.formattedAddress;
      if (details.photos) photos = details.photos;
      if (details.tips) tips = details.tips;
    } catch {
      // ignore
    }
  }

  if (!Number.isFinite(lat) || !Number.isFinite(lng) || Math.abs(lat) > 90 || Math.abs(lng) > 180) {
    toastStore.error('Chưa xác định được tọa độ. Hãy chọn lại địa điểm.');
    return;
  }
  plannerStore.addPlaceToDay(
    {
      placeName: res.placeName,
      formattedAddress,
      latitude: lat,
      longitude: lng,
      thumbnailUrl: res.thumbnailUrl,
      category: res.category,
      tripDayId: targetDayId,
      photos,
      tips,
      rating: res.rating,
      fsqId: res.fsqId,
    },
    targetDayId
  );

  // Flash added feedback
  recentlyAddedId.value = res.id;
  setTimeout(() => {
    if (recentlyAddedId.value === res.id) {
      recentlyAddedId.value = null;
    }
  }, 1800);
};

const onUnassignedDragChange = (evt: any) => {
  const target = evt.moved || evt.added;
  if (!target) return;

  const { element, newIndex } = target;
  const places = plannerStore.unassignedPlaces;
  const prevOrder = newIndex > 0 ? places[newIndex - 1].orderIndex : null;
  const nextOrder = newIndex < places.length - 1 ? places[newIndex + 1].orderIndex : null;

  plannerStore.reorderPlaceItem(element, null, prevOrder, nextOrder);
};
</script>

<template>
  <div class="w-full bg-white flex flex-col h-full overflow-hidden select-none">
    <!-- Header: Smart Search Section -->
    <div class="p-3.5 border-b border-slate-100 flex-shrink-0 bg-white">
      <div class="flex items-center justify-between mb-2">
        <h2 class="text-xs font-black text-slate-900 uppercase tracking-wider flex items-center gap-1.5">
          <Sparkles class="w-3.5 h-3.5 text-brand-blue" />
          <span>Tìm địa điểm</span>
        </h2>
        <span
          class="text-xs font-semibold px-2 py-0.5 rounded-full border flex items-center gap-1 transition-all"
          :class="isGoongConnected ? 'text-emerald-700 bg-emerald-50 border-emerald-200' : 'text-slate-400 bg-slate-50 border-slate-100'"
        >
          <span v-if="isGoongConnected" class="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse"></span>
          {{ isGoongConnected ? 'Goong.io' : 'OSM' }}
        </span>
      </div>

      <!-- Search Input Box -->
      <div class="relative">
        <Search class="w-4 h-4 text-slate-400 absolute left-3 top-2.5 pointer-events-none" />
        <input
          v-model="searchQuery"
          type="text"
          placeholder="Tìm quán ăn, điểm ngắm cảnh, khách sạn..."
          class="w-full bg-slate-50 border border-slate-200 text-xs rounded-2xl pl-9 pr-8 py-2 focus:outline-none focus:ring-2 focus:ring-brand-blue/30 focus:bg-white transition placeholder:text-slate-400 text-slate-800"
          @focus="isFocused = true"
        />

        <!-- Loading spinner or Clear Button -->
        <div class="absolute right-2.5 top-2.5 flex items-center">
          <Loader2 v-if="isSearching" class="w-4 h-4 text-brand-blue animate-spin" />
          <button
            v-else-if="searchQuery"
            type="button"
            class="text-slate-400 hover:text-slate-600 p-0.5 rounded-full hover:bg-slate-200/60 transition cursor-pointer"
            @click="clearSearch"
          >
            <X class="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      <!-- Quick Filter Chips -->
      <div class="flex items-center gap-1 mt-2.5 overflow-x-auto no-scrollbar pb-0.5">
        <button
          type="button"
          :class="[
            'px-2.5 py-1 rounded-xl text-xs font-bold whitespace-nowrap transition cursor-pointer flex items-center gap-1',
            activeCategoryFilter === 'ALL'
              ? 'bg-slate-900 text-white shadow-2xs'
              : 'bg-slate-100 text-slate-600 hover:bg-slate-200/70',
          ]"
          @click="activeCategoryFilter = 'ALL'"
        >
          Tất cả
        </button>
        <button
          type="button"
          :class="[
            'px-2.5 py-1 rounded-xl text-xs font-bold whitespace-nowrap transition cursor-pointer flex items-center gap-1',
            activeCategoryFilter === 'ATTRACTION'
              ? 'bg-blue-600 text-white shadow-2xs'
              : 'bg-blue-50 text-blue-700 hover:bg-blue-100',
          ]"
          @click="activeCategoryFilter = 'ATTRACTION'"
        >
          <Camera class="w-3 h-3" />
          <span>Tham quan</span>
        </button>
        <button
          type="button"
          :class="[
            'px-2.5 py-1 rounded-xl text-xs font-bold whitespace-nowrap transition cursor-pointer flex items-center gap-1',
            activeCategoryFilter === 'RESTAURANT'
              ? 'bg-amber-600 text-white shadow-2xs'
              : 'bg-amber-50 text-amber-700 hover:bg-amber-100',
          ]"
          @click="activeCategoryFilter = 'RESTAURANT'"
        >
          <Utensils class="w-3 h-3" />
          <span>Ăn uống</span>
        </button>
        <button
          type="button"
          :class="[
            'px-2.5 py-1 rounded-xl text-xs font-bold whitespace-nowrap transition cursor-pointer flex items-center gap-1',
            activeCategoryFilter === 'HOTEL'
              ? 'bg-purple-600 text-white shadow-2xs'
              : 'bg-purple-50 text-purple-700 hover:bg-purple-100',
          ]"
          @click="activeCategoryFilter = 'HOTEL'"
        >
          <Hotel class="w-3 h-3" />
          <span>Khách sạn</span>
        </button>
      </div>

      <!-- Autocomplete Search Dropdown Results -->
      <div
        v-if="searchQuery && filteredSearchResults.length > 0"
        class="mt-2.5 bg-white rounded-2xl shadow-xl border border-slate-100 p-2 space-y-1.5 max-h-72 overflow-y-auto"
      >
        <div
          v-for="res in filteredSearchResults"
          :key="res.id"
          class="p-2 rounded-xl hover:bg-slate-50 flex items-center justify-between cursor-pointer group transition gap-2 border border-transparent hover:border-slate-200/60"
          @click="handlePreviewPlace(res)"
        >
          <div class="flex items-center gap-2.5 min-w-0 flex-1">
            <img
              v-if="previewPhoto(res)" loading="lazy"
                @error="discardPhoto"
              :src="previewPhoto(res)"
              :alt="res.placeName"
              class="w-10 h-10 rounded-xl object-cover border border-slate-100 flex-shrink-0 shadow-2xs"
            />
            <div v-else class="w-10 h-10 rounded-xl bg-blue-50 text-blue-600 flex items-center justify-center flex-shrink-0">
              <MapPin class="w-5 h-5" />
            </div>

            <div class="min-w-0 flex-1">
              <div class="flex items-center gap-1.5">
                <p class="text-xs font-bold text-slate-900 truncate group-hover:text-brand-blue">
                  {{ res.placeName }}
                </p>
                <span
                  v-if="res.rating"
                  class="px-1.5 py-0.2 rounded-md bg-amber-50 text-amber-800 border border-amber-200/60 font-black text-xs flex items-center gap-0.5 flex-shrink-0"
                >
                  ★ {{ res.rating }}
                </span>
              </div>
              <p class="text-xs text-slate-400 truncate mt-0.5">
                {{ res.formattedAddress }}
              </p>
            </div>
          </div>

          <div class="flex items-center gap-1 flex-shrink-0">
            <button
              v-if="recentlyAddedId === res.id"
              type="button"
              class="px-2 py-1 rounded-xl bg-emerald-500 text-white text-xs font-bold flex items-center gap-1 shadow-2xs"
            >
              <Check class="w-3 h-3" />
              <span>Đã thêm</span>
            </button>
            <button
              v-else
              type="button"
              class="p-1.5 rounded-xl bg-slate-100 group-hover:bg-brand-blue group-hover:text-white text-slate-600 transition shadow-2xs cursor-pointer"
              title="Thêm vào kho lưu tạm"
              @click.stop="handleAddSearchPlace(res, null)"
            >
              <Plus class="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </div>

      <!-- No Results State -->
      <div
        v-else-if="searchQuery && !isSearching && filteredSearchResults.length === 0"
        class="mt-2.5 p-3 rounded-2xl bg-slate-50 border border-dashed border-slate-200 text-center"
      >
        <p class="text-xs font-bold text-slate-700">Không tìm thấy địa điểm</p>
        <p class="text-xs text-slate-400 mt-0.5 mb-2">Thử tên khác hoặc nhập tọa độ để thêm điểm.</p>
        <div class="flex gap-2 my-2">
          <input class="w-1/2 p-2 rounded-lg border text-xs" aria-label="Vĩ độ" placeholder="Vĩ độ" type="number" step="any" v-model.number="customLat" />
          <input class="w-1/2 p-2 rounded-lg border text-xs" aria-label="Kinh độ" placeholder="Kinh độ" type="number" step="any" v-model.number="customLng" />
        </div>
        <button
          type="button"
          class="px-3 py-1.5 bg-white border border-slate-200 hover:border-brand-blue text-brand-blue rounded-xl text-xs font-bold shadow-2xs transition cursor-pointer"
          :disabled="customLat === '' || customLng === ''"
          @click="
            handleAddSearchPlace({
              id: `custom-${Date.now()}`,
              placeName: searchQuery,
              formattedAddress: '',
              latitude: Number(customLat),
              longitude: Number(customLng),
              category: 'OTHER',
            })
          "
        >
          + Thêm "{{ searchQuery }}" vào kho tạm
        </button>
      </div>

      <!-- Nearby / Curated Suggestions for Destination (shown when searchQuery is empty) -->
      <div v-if="!searchQuery && nearbySuggestions.length > 0" class="mt-3">
        <div class="flex items-center justify-between mb-2">
          <span class="text-xs font-black text-slate-800 flex items-center gap-1">
            <Compass class="w-3.5 h-3.5 text-brand-blue" />
            Gợi ý tại {{ plannerStore.tripDestination || 'điểm đến' }}
          </span>
          <span class="text-xs text-slate-400 font-semibold">{{ nearbySuggestions.length }} địa điểm</span>
        </div>

        <div class="space-y-1.5 max-h-52 overflow-y-auto pr-0.5">
          <div
            v-for="res in nearbySuggestions"
            :key="res.id"
            class="p-2 rounded-xl bg-slate-50 hover:bg-blue-50/50 flex items-center justify-between cursor-pointer group transition gap-2 border border-slate-100 hover:border-blue-200"
            @click="handlePreviewPlace(res)"
          >
            <div class="flex items-center gap-2 min-w-0 flex-1">
              <img
                v-if="previewPhoto(res)" loading="lazy"
                @error="discardPhoto"
                :src="previewPhoto(res)"
                :alt="res.placeName"
                class="w-8 h-8 rounded-lg object-cover border border-slate-200 flex-shrink-0"
              />
              <div v-else class="w-8 h-8 rounded-lg bg-blue-100 text-brand-blue flex items-center justify-center flex-shrink-0">
                <MapPin class="w-3.5 h-3.5" />
              </div>

              <div class="min-w-0 flex-1">
                <div class="flex items-center gap-1">
                  <p class="text-xs font-bold text-slate-800 truncate group-hover:text-brand-blue">
                    {{ res.placeName }}
                  </p>
                  <span v-if="res.rating" class="text-xs font-bold text-amber-700 bg-amber-50 px-1 rounded flex-shrink-0">
                    ★{{ res.rating }}
                  </span>
                </div>
                <p class="text-xs text-slate-400 truncate">{{ res.formattedAddress }}</p>
              </div>
            </div>

            <!-- Add button -->
            <button
              v-if="recentlyAddedId === res.id"
              type="button"
              class="px-2 py-1 rounded-lg bg-emerald-500 text-white text-xs font-bold flex items-center gap-0.5 flex-shrink-0"
            >
              <Check class="w-3 h-3" />
              <span>Đã thêm</span>
            </button>
            <button
              v-else
              type="button"
              class="p-1 rounded-lg bg-white border border-slate-200 group-hover:bg-brand-blue group-hover:text-white text-slate-600 transition flex-shrink-0 shadow-2xs"
              title="Thêm vào kho lưu tạm"
              @click.stop="handleAddSearchPlace(res, null)"
            >
              <Plus class="w-3 h-3" />
            </button>
          </div>
        </div>
      </div>
    </div>

    <!-- Unassigned Pool (Kho lưu tạm) Header & List -->
    <div class="flex-1 flex flex-col min-h-0 p-3.5 bg-slate-50/60">
      <div class="flex items-center justify-between mb-2.5 flex-shrink-0">
        <div class="flex items-center gap-2">
          <Package class="w-4 h-4 text-emerald-600" />
          <h3 class="text-xs font-bold text-slate-800">Kho lưu tạm</h3>
        </div>
        <span class="px-2 py-0.5 rounded-full text-xs font-bold bg-emerald-100 text-emerald-800 border border-emerald-200/60">
          {{ plannerStore.unassignedPlaces.length }} địa điểm
        </span>
      </div>

      <!-- Draggable Unassigned List -->
      <draggable
        :list="plannerStore.unassignedPlaces"
        group="places"
        item-key="id"
        :disabled="plannerStore.isReadOnly"
        class="flex-1 overflow-y-auto space-y-2.5 pr-1 min-h-[100px]"
        ghost-class="drop-ghost"
        chosen-class="sortable-chosen"
        drag-class="sortable-drag"
        animation="250"
        @change="onUnassignedDragChange"
      >
        <template #item="{ element }">
          <div class="space-y-1">
            <PlaceCard :key="element.id" :place="element" />
            <div
              v-if="!plannerStore.isReadOnly && plannerStore.days.length > 0"
              class="flex justify-end px-1"
            >
              <select
                class="text-xs font-semibold text-teal-700 bg-white border border-slate-200 rounded-lg px-2 py-1.5 cursor-pointer hover:border-teal-500 focus:outline-none"
                @change="handleQuickMoveToDay(element.id, element.placeName, $event)"
              >
                <option value="">+ Đưa vào Ngày...</option>
                <option v-for="d in plannerStore.days" :key="d.id" :value="d.id">
                  Ngày {{ d.dayNumber }} ({{ d.places.length }} điểm)
                </option>
              </select>
            </div>
          </div>
        </template>

        <!-- Empty State -->
        <template #footer>
          <div
            v-if="plannerStore.unassignedPlaces.length === 0"
            class="h-32 border-2 border-dashed border-slate-200 rounded-2xl flex flex-col items-center justify-center text-slate-400 p-4 text-center bg-white/50"
          >
            <Package class="w-6 h-6 mb-1 text-slate-300" />
            <p class="text-xs font-bold text-slate-600">Kho tạm đang trống</p>
            <p class="text-xs text-slate-400 mt-0.5">Tìm kiếm ở trên hoặc kéo thả địa điểm vào đây</p>
          </div>
        </template>
      </draggable>
    </div>
  </div>
</template>

<style scoped>
.no-scrollbar::-webkit-scrollbar {
  display: none;
}
.no-scrollbar {
  -ms-overflow-style: none;
  scrollbar-width: none;
}
</style>
