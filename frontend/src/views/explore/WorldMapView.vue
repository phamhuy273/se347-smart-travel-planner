<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { Compass, MapPin, CalendarDays, ArrowRight, Globe2, Bookmark, Users, Loader2 } from 'lucide-vue-next';
import PlannerMap, { type WorldPin } from '@/components/map/PlannerMap.vue';
import { destinations } from '@/components/explore/destinations';
import { getTrips } from '@/services/trip.service';
import { useAuthStore } from '@/stores/auth.store';

const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();

const loading = ref(true);
const rawTrips = ref<any[]>([]);
const activeFilter = ref<'all' | 'mine' | 'saved'>('all');
const activeTripId = ref<string | null>(null);

const destination = computed(() =>
  destinations.find(({ name }) => name === route.query.destination),
);

const normalizeText = (s?: string) =>
  (s || '')
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/đ/g, 'd')
    .trim();

// Coordinate lookup for Vietnam provinces/cities & international hubs ([lng, lat])
const CITY_COORDS: Array<{ keys: string[]; coords: [number, number] }> = [
  { keys: ['da lat', 'lam dong'], coords: [108.4583, 11.9404] },
  { keys: ['phu quoc', 'kien giang'], coords: [103.984, 10.2899] },
  { keys: ['da nang'], coords: [108.2022, 16.0544] },
  { keys: ['hoi an', 'quang nam'], coords: [108.338, 15.8801] },
  { keys: ['hue', 'thua thien hue'], coords: [107.5909, 16.4637] },
  { keys: ['nha trang', 'khanh hoa'], coords: [109.1967, 12.2388] },
  { keys: ['vung tau', 'ba ria'], coords: [107.0843, 10.346] },
  { keys: ['ho chi minh', 'sai gon', 'tphcm', 'tp.hcm', 'hcm'], coords: [106.6297, 10.8231] },
  { keys: ['ha noi', 'hanoi'], coords: [105.8342, 21.0278] },
  { keys: ['sa pa', 'sapa', 'lao cai'], coords: [103.8438, 22.3364] },
  { keys: ['ha long', 'quang ninh'], coords: [107.0734, 20.9599] },
  { keys: ['ninh binh', 'trang an'], coords: [105.9745, 20.2506] },
  { keys: ['quy nhon', 'binh dinh'], coords: [109.2197, 13.782] },
  { keys: ['can tho'], coords: [105.7851, 10.0452] },
  { keys: ['phan thiet', 'mui ne', 'binh thuan'], coords: [108.1021, 10.9289] },
  { keys: ['con dao'], coords: [106.6095, 8.6869] },
  { keys: ['ha giang'], coords: [104.9836, 22.8026] },
  { keys: ['cao bang'], coords: [106.2579, 22.6657] },
  { keys: ['thanh hoa'], coords: [105.7852, 19.8067] },
  { keys: ['nghe an', 'vinh'], coords: [105.6813, 18.6796] },
  { keys: ['quang binh', 'phong nha'], coords: [106.6223, 17.4688] },
  { keys: ['phu yen', 'tuy hoa'], coords: [109.3137, 13.0955] },
  { keys: ['buon ma thuot', 'dak lak'], coords: [108.0378, 12.6667] },
  { keys: ['tay ninh'], coords: [106.0983, 11.3352] },
  { keys: ['bangkok', 'thai lan'], coords: [100.5018, 13.7563] },
  { keys: ['singapore'], coords: [103.8198, 1.3521] },
  { keys: ['tokyo', 'nhat ban', 'japan'], coords: [139.6917, 35.6895] },
  { keys: ['seoul', 'han quoc', 'korea'], coords: [126.978, 37.5665] },
  { keys: ['paris', 'phap', 'france'], coords: [2.3522, 48.8566] },
];

const resolveTripCoords = (destName?: string): [number, number] | null => {
  const norm = normalizeText(destName);
  if (!norm) return null;

  for (const d of destinations) {
    if (norm.includes(normalizeText(d.name))) {
      return d.coordinates;
    }
  }

  for (const entry of CITY_COORDS) {
    if (entry.keys.some((k) => norm.includes(k))) {
      return entry.coords;
    }
  }

  // Fallback central Vietnam if unknown Vietnamese city
  return [107.6, 15.8];
};

const loadAllTrips = async () => {
  loading.value = true;
  try {
    const res: any = await getTrips({ tab: 'all' });
    const data = res?.data || res;
    rawTrips.value = Array.isArray(data) ? data : data?.trips || [];
  } catch {
    rawTrips.value = [];
  } finally {
    loading.value = false;
  }
};

onMounted(loadAllTrips);

const classifiedTrips = computed(() => {
  return rawTrips.value.map((t) => {
    const isOwner = Boolean(t.my_role === 'OWNER' || (authStore.user?.id && t.owner_id === authStore.user.id));
    const isSaved = Boolean(t.is_bookmarked && !t.my_role);
    const coords = resolveTripCoords(t.destination);
    return {
      ...t,
      isOwner,
      isSaved,
      coords,
    };
  });
});

const filteredTrips = computed(() => {
  if (activeFilter.value === 'mine') return classifiedTrips.value.filter((t) => t.isOwner);
  if (activeFilter.value === 'saved') return classifiedTrips.value.filter((t) => t.isSaved);
  return classifiedTrips.value;
});

const worldPins = computed<WorldPin[]>(() =>
  filteredTrips.value
    .filter((t) => Boolean(t.coords))
    .map((t) => ({
      id: t.id,
      title: t.title,
      subtitle: `${t.destination} • ${t._count?.days || t.days?.length || 1} ngày`,
      lng: t.coords[0],
      lat: t.coords[1],
      status: t.isOwner ? 'Của tôi' : t.isSaved ? 'Đã lưu' : 'Được mời',
      color: t.isOwner ? '#0D9488' : t.isSaved ? '#E11D48' : '#2563EB',
    })),
);

const passportStats = computed(() => {
  const uniqueDestinations = new Set(
    classifiedTrips.value.map((t) => normalizeText(t.destination)).filter(Boolean),
  );
  const ownedCount = classifiedTrips.value.filter((t) => t.isOwner).length;
  const savedCount = classifiedTrips.value.filter((t) => t.isSaved).length;
  return {
    total: classifiedTrips.value.length,
    destinations: uniqueDestinations.size,
    owned: ownedCount,
    saved: savedCount,
  };
});

const openTripTarget = (t: any) => {
  if (!t.my_role) {
    router.push(`/share/${t.id}`);
  } else {
    router.push(`/planner/${t.id}`);
  }
};

const formatDate = (d?: string) => (d ? new Date(d).toLocaleDateString('vi-VN') : '');
</script>

<template>
  <section class="mx-auto flex w-full max-w-7xl flex-col sm:px-2 sm:py-2 lg:px-4 space-y-5">
    <!-- Top Tổng quan Header & Stats -->
    <div class="bg-white/90 backdrop-blur-md rounded-3xl border border-slate-100 shadow-sm p-4 sm:p-6 flex flex-col xl:flex-row xl:items-center justify-between gap-4">
      <div>
        <span class="section-label">Tổng quan</span>
        <h1 class="page-heading mt-0.5 flex items-center gap-2">
          <Globe2 class="w-6 h-6 text-teal-600" />
          <span>Bản đồ hành trình của bạn</span>
        </h1>
        <p v-if="destination" class="mt-1 text-xs text-slate-600 font-semibold">
          Đang tập trung vào điểm đến nổi bật: {{ destination.name }}
        </p>
        <p v-else class="mt-1 text-xs text-slate-500">
          Theo dõi toàn bộ các chuyến đi bạn đã tạo, tham gia hoặc lưu từ cộng đồng trên bản đồ.
        </p>
      </div>

      <div class="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
        <div class="px-3.5 py-2.5 rounded-2xl bg-slate-50 border border-slate-200/70">
          <p class="text-xs font-semibold text-slate-400">Chuyến đi</p>
          <p class="text-lg font-black text-slate-900">{{ passportStats.total }}</p>
        </div>
        <div class="px-3.5 py-2.5 rounded-2xl bg-teal-50/70 border border-teal-200/70">
          <p class="text-xs font-semibold text-teal-700">Điểm đến</p>
          <p class="text-lg font-black text-teal-800">{{ passportStats.destinations }}</p>
        </div>
        <div class="px-3.5 py-2.5 rounded-2xl bg-sky-50/70 border border-sky-200/70">
          <p class="text-xs font-semibold text-sky-700">Của tôi</p>
          <p class="text-lg font-black text-sky-800">{{ passportStats.owned }}</p>
        </div>
        <div class="px-3.5 py-2.5 rounded-2xl bg-rose-50/70 border border-rose-200/70">
          <p class="text-xs font-semibold text-rose-700">Đã lưu</p>
          <p class="text-lg font-black text-rose-800">{{ passportStats.saved }}</p>
        </div>
      </div>
    </div>

    <!-- Main 2-Column Split: Trips List + Interactive Map -->
    <div class="grid grid-cols-1 lg:grid-cols-12 gap-5 items-stretch">
      <!-- Sidebar Trip Pins List -->
      <aside class="lg:col-span-5 xl:col-span-4 bg-white/90 backdrop-blur-md rounded-3xl border border-slate-100 shadow-sm p-4 flex flex-col max-h-[68vh]">
        <div class="flex items-center justify-between gap-2 pb-3 border-b border-slate-100">
          <div class="flex items-center gap-1 bg-slate-100 p-1 rounded-full">
            <button
              type="button"
              :class="[
                'px-3 py-1 rounded-full text-xs font-semibold cursor-pointer transition',
                activeFilter === 'all' ? 'bg-white text-slate-900 shadow-2xs' : 'text-slate-600',
              ]"
              @click="activeFilter = 'all'"
            >
              Tất cả
            </button>
            <button
              type="button"
              :class="[
                'px-3 py-1 rounded-full text-xs font-semibold cursor-pointer transition',
                activeFilter === 'mine' ? 'bg-white text-slate-900 shadow-2xs' : 'text-slate-600',
              ]"
              @click="activeFilter = 'mine'"
            >
              Của tôi
            </button>
            <button
              type="button"
              :class="[
                'px-3 py-1 rounded-full text-xs font-semibold cursor-pointer transition',
                activeFilter === 'saved' ? 'bg-white text-slate-900 shadow-2xs' : 'text-slate-600',
              ]"
              @click="activeFilter = 'saved'"
            >
              Đã lưu
            </button>
          </div>

          <RouterLink
            v-if="destination"
            :to="{ name: 'WorldMap' }"
            class="text-xs font-semibold text-brand-blue hover:underline"
          >
            Xem tất cả
          </RouterLink>
        </div>

        <div class="flex-1 overflow-y-auto pt-3 space-y-2.5 pr-1">
          <div v-if="loading" class="py-10 text-center text-xs text-slate-400 flex flex-col items-center gap-2">
            <Loader2 class="w-5 h-5 animate-spin text-teal-600" />
            <span>Đang tải bản đồ hành trình...</span>
          </div>

          <div v-else-if="filteredTrips.length === 0" class="py-10 text-center space-y-2">
            <Compass class="w-8 h-8 text-slate-300 mx-auto" />
            <p class="text-xs font-bold text-slate-600">Chưa có chuyến đi nào ở mục này</p>
          </div>

          <div
            v-for="t in filteredTrips"
            :key="t.id"
            :class="[
              'p-3 rounded-2xl border transition cursor-pointer space-y-2',
              activeTripId === t.id
                ? 'border-teal-600 bg-teal-50/50 ring-2 ring-teal-500/15'
                : 'border-slate-200/80 bg-white hover:border-slate-300',
            ]"
            @click="activeTripId = t.id"
          >
            <div class="flex items-start justify-between gap-2">
              <div class="min-w-0">
                <h3 class="text-xs font-extrabold text-slate-900 truncate">{{ t.title }}</h3>
                <p class="text-[11px] text-slate-500 flex items-center gap-1 mt-0.5">
                  <MapPin class="w-3 h-3 text-orange-500 flex-shrink-0" />
                  <span class="truncate">{{ t.destination }}</span>
                </p>
              </div>
              <span
                :class="[
                  'px-2 py-0.5 rounded-full text-xs font-semibold flex-shrink-0 flex items-center gap-1',
                  t.isOwner
                    ? 'bg-teal-100 text-teal-800'
                    : t.isSaved
                    ? 'bg-rose-100 text-rose-700'
                    : 'bg-blue-100 text-blue-700',
                ]"
              >
                <Bookmark v-if="t.isSaved" class="w-2.5 h-2.5" />
                <Users v-else-if="!t.isOwner" class="w-2.5 h-2.5" />
                <span>{{ t.isOwner ? 'Của tôi' : t.isSaved ? 'Đã lưu' : 'Được mời' }}</span>
              </span>
            </div>

            <div class="flex items-center justify-between pt-1 border-t border-slate-100 text-xs text-slate-500">
              <span class="flex items-center gap-1">
                <CalendarDays class="w-3 h-3" />
                {{ formatDate(t.start_date) }}
              </span>
              <button
                type="button"
                class="font-bold text-teal-700 hover:underline flex items-center gap-1 cursor-pointer"
                @click.stop="openTripTarget(t)"
              >
                <span>{{ t.my_role ? 'Mở Planner' : 'Xem chi tiết' }}</span>
                <ArrowRight class="w-3 h-3" />
              </button>
            </div>
          </div>
        </div>
      </aside>

      <!-- Interactive Map Canvas -->
      <div class="lg:col-span-7 xl:col-span-8 h-[68vh] min-h-[420px] overflow-hidden rounded-3xl border border-slate-200 shadow-sm bg-white">
        <PlannerMap
          :key="destination?.name || 'passport'"
          world
          :initial-center="destination?.coordinates"
          :world-pins="worldPins"
          :active-pin-id="activeTripId"
          @select-pin="(id) => (activeTripId = id)"
        />
      </div>
    </div>
  </section>
</template>
