<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, watch } from 'vue';
import * as maplibregl from 'maplibre-gl';
import 'maplibre-gl/dist/maplibre-gl.css';
import { usePlannerStore } from '@/stores/plannerStore';
import {
  calculateDistance,
  buildGoogleMapsDayRouteUrl,
  buildGoogleMapsSegmentUrl,
} from '@/utils/distance.util';
import {
  drivingRouteVersion,
  fetchDrivingSegment,
  formatDistanceMeters,
  formatDurationSeconds,
  getCachedDrivingSegment,
} from '@/services/routing.service';
import { Maximize2, ExternalLink, Check, AlertCircle, Settings, X, Layers, Route, Navigation, PanelRightClose, ChevronDown } from 'lucide-vue-next';

interface MarkerRecord {
  marker: maplibregl.Marker;
  badgeEl: HTMLElement;
  lngLat: [number, number];
}

const emit = defineEmits<{
  (e: 'close'): void;
}>();

const plannerStore = usePlannerStore();
const isDayMenuOpen = ref(false);
const dayMenuRef = ref<HTMLElement | null>(null);

const selectedDayLabel = computed(() => {
  if (plannerStore.selectedDayNumber === null) return 'Tất cả ngày';
  const matched = plannerStore.days.find((d) => d.dayNumber === plannerStore.selectedDayNumber);
  return matched ? `Ngày ${matched.dayNumber} (${matched.places.length})` : `Ngày ${plannerStore.selectedDayNumber}`;
});

const handleSelectDayOption = (dayNumber: number | null) => {
  plannerStore.selectDay(dayNumber);
  isDayMenuOpen.value = false;
};

const handleOutsideDayMenuClick = (e: MouseEvent) => {
  if (isDayMenuOpen.value && dayMenuRef.value && !dayMenuRef.value.contains(e.target as Node)) {
    isDayMenuOpen.value = false;
  }
};

const handleEscapeDayMenu = (e: KeyboardEvent) => {
  if (e.key === 'Escape') {
    isDayMenuOpen.value = false;
  }
};
const mapContainer = ref<HTMLElement | null>(null);
let map: maplibregl.Map | null = null;
const markersMap = new Map<string, MarkerRecord>();
let distanceMarkers: maplibregl.Marker[] = [];
let resizeObserver: ResizeObserver | null = null;
let isInitialFitDone = false;
let routeRequestSeq = 0;

// OpenStreetMap High-Res Basemap (100% Free, Open, No API Key Required)
const FREE_MAP_STYLE: any = {
  version: 8,
  sources: {
    'osm-tiles': {
      type: 'raster',
      tiles: [
        'https://tile.openstreetmap.de/{z}/{x}/{y}.png',
      ],
      tileSize: 256,
      attribution: '© OpenStreetMap contributors',
      maxzoom: 19,
    },
  },
  layers: [
    {
      id: 'osm-tiles-layer',
      type: 'raster',
      source: 'osm-tiles',
      minzoom: 0,
      maxzoom: 19,
    },
  ],
};

// Token state & Live preview input
const envToken = import.meta.env.VITE_MAPBOX_TOKEN || '';
const envGoongTilesKey = import.meta.env.VITE_GOONG_MAPTILES_KEY || '';
const isDummyToken = !envToken || envToken.includes('wanderflow_dev_token') || envToken.includes('dev-user');
const isDummyGoongTiles = !envGoongTilesKey || envGoongTilesKey.includes('your_');
const currentToken = ref(isDummyToken ? '' : envToken);
const currentGoongTilesKey = ref(isDummyGoongTiles ? '' : envGoongTilesKey);
const showTokenModal = ref(false);
const isUsingCustomMapbox = ref(false);
const isUsingGoongTiles = ref(false);
const inputToken = ref(currentToken.value);
const inputGoongTilesKey = ref(currentGoongTilesKey.value);

const basemapLabel = computed(() => {
  if (isUsingGoongTiles.value) return 'Goong Maps Vector';
  if (isUsingCustomMapbox.value) return 'Mapbox Streets Engine';
  return 'Bản đồ Tương tác (OSM)';
});

const googleMapsRouteUrl = computed(() =>
  buildGoogleMapsDayRouteUrl(plannerStore.allMapPlaces),
);

const initMap = (tokenToUse: string, goongTilesKey = currentGoongTilesKey.value) => {
  if (!mapContainer.value) return;

  // Clean up existing map instance if reloading
  if (map) {
    markersMap.forEach((rec) => rec.marker.remove());
    markersMap.clear();
    map.remove();
    map = null;
  }

  const hasValidGoongTiles = Boolean(goongTilesKey && goongTilesKey.trim().length > 5 && !goongTilesKey.includes('your_'));
  const hasValidMapboxToken = !hasValidGoongTiles && Boolean(tokenToUse && tokenToUse.startsWith('pk.') && !isDummyToken);
  isUsingGoongTiles.value = hasValidGoongTiles;
  isUsingCustomMapbox.value = hasValidMapboxToken;

  const styleToUse = hasValidGoongTiles
    ? `https://tiles.goong.io/assets/goong_light_v2.json?api_key=${encodeURIComponent(goongTilesKey.trim())}`
    : hasValidMapboxToken
      ? `https://api.mapbox.com/styles/v1/mapbox/streets-v12?access_token=${tokenToUse}`
      : FREE_MAP_STYLE;

  const initialCenter: [number, number] = plannerStore.destinationCoordinates
    ? [plannerStore.destinationCoordinates.lng, plannerStore.destinationCoordinates.lat]
    : [108.22, 16.06];

  try {
    map = new maplibregl.Map({
      container: mapContainer.value,
      style: styleToUse,
      center: initialCenter,
      zoom: 12,
    });

    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'bottom-right');

    (window as any).__map = map;

    map.on('style.load', () => {
      console.log('[Map] Style loaded successfully');
      reconcileMarkersAndRoutes(false);
    });

    map.on('load', () => {
      console.log('[Map] Map load event fired');
      reconcileMarkersAndRoutes(true);
    });

    map.on('error', (e: any) => {
      console.error('[Map Error]', e?.error?.message || e?.message || e);
      const status = e?.error?.status ?? e?.status;
      if (
        (isUsingGoongTiles.value || isUsingCustomMapbox.value) &&
        (status === 401 || status === 403 || (typeof e?.error?.message === 'string' && e.error.message.includes('token')))
      ) {
        console.warn('Custom map tile key unauthorized, falling back to OpenStreetMap style');
        isUsingGoongTiles.value = false;
        isUsingCustomMapbox.value = false;
        map?.setStyle(FREE_MAP_STYLE);
      }
    });
  } catch (err) {
    console.error('Map init error:', err);
  }
};

const applyLiveToken = () => {
  const token = inputToken.value.trim();
  const goongKey = inputGoongTilesKey.value.trim();
  if (token && !token.startsWith('pk.')) {
    alert('Token Mapbox phải bắt đầu bằng "pk."');
    return;
  }
  currentToken.value = token;
  currentGoongTilesKey.value = goongKey;
  showTokenModal.value = false;
  initMap(token, goongKey);
};

const switchToFreeMap = () => {
  currentToken.value = '';
  currentGoongTilesKey.value = '';
  inputToken.value = '';
  inputGoongTilesKey.value = '';
  showTokenModal.value = false;
  initMap('', '');
};

onMounted(() => {
  document.addEventListener('click', handleOutsideDayMenuClick);
  document.addEventListener('keydown', handleEscapeDayMenu);
  initMap(currentToken.value);

  if (mapContainer.value) {
    resizeObserver = new ResizeObserver(() => {
      map?.resize();
    });
    resizeObserver.observe(mapContainer.value);
  }
});

onUnmounted(() => {
  document.removeEventListener('click', handleOutsideDayMenuClick);
  document.removeEventListener('keydown', handleEscapeDayMenu);
  if (resizeObserver && mapContainer.value) {
    resizeObserver.unobserve(mapContainer.value);
    resizeObserver.disconnect();
  }
  distanceMarkers.forEach((m) => m.remove());
  distanceMarkers = [];
  markersMap.forEach((rec) => rec.marker.remove());
  markersMap.clear();
  if (map) {
    map.remove();
    map = null;
  }
});

// Computed: Total driving route duration + road distance for currently shown day(s)
const totalDayRouteSummary = computed(() => {
  void drivingRouteVersion.value;
  const places = plannerStore.allMapPlaces;
  if (places.length < 2) return null;

  let totalMeters = 0;
  let totalSeconds = 0;
  let hasAnyLeg = false;

  for (let i = 0; i < places.length - 1; i++) {
    const p1 = places[i];
    const p2 = places[i + 1];
    if (
      p1.dayNumber &&
      p2.dayNumber &&
      p1.dayNumber === p2.dayNumber &&
      p1.latitude &&
      p1.longitude &&
      p2.latitude &&
      p2.longitude
    ) {
      hasAnyLeg = true;
      const cached = getCachedDrivingSegment(
        { lat: p1.latitude, lng: p1.longitude },
        { lat: p2.latitude, lng: p2.longitude }
      );
      if (cached) {
        totalMeters += cached.distanceMeters;
        totalSeconds += cached.durationSeconds;
      } else {
        const est = calculateDistance(p1.latitude, p1.longitude, p2.latitude, p2.longitude);
        totalMeters += est.km * 1000;
        totalSeconds += Math.max(3, Math.round((est.km / 30) * 60)) * 60;
      }
    }
  }

  if (!hasAnyLeg || totalMeters <= 0) return null;
  return `${formatDurationSeconds(totalSeconds)} · ${formatDistanceMeters(totalMeters)}`;
});

const buildDayRoutesAndBadges = (
  places: typeof plannerStore.allMapPlaces,
  fetchMissingRoutes = true
) => {
  if (!map) return;

  const dayCoordinates: Record<number, { coords: [number, number][]; color: string }> = {};
  const uncachedPairs: Array<{ from: { lat: number; lng: number }; to: { lat: number; lng: number } }> = [];

  for (let i = 0; i < places.length - 1; i++) {
    const p1 = places[i];
    const p2 = places[i + 1];
    if (
      p1.dayNumber &&
      p2.dayNumber &&
      p1.dayNumber === p2.dayNumber &&
      p1.latitude &&
      p1.longitude &&
      p2.latitude &&
      p2.longitude
    ) {
      if (!dayCoordinates[p1.dayNumber]) {
        dayCoordinates[p1.dayNumber] = {
          coords: [],
          color: p1.dayColor || '#3B82F6',
        };
      }

      const fromPt = { lat: p1.latitude, lng: p1.longitude };
      const toPt = { lat: p2.latitude, lng: p2.longitude };
      const cached = getCachedDrivingSegment(fromPt, toPt);

      if (cached && cached.coordinates.length >= 2) {
        const target = dayCoordinates[p1.dayNumber].coords;
        if (target.length === 0) {
          target.push(...cached.coordinates);
        } else {
          target.push(...cached.coordinates.slice(1));
        }
      } else {
        const target = dayCoordinates[p1.dayNumber].coords;
        if (target.length === 0) {
          target.push([p1.longitude, p1.latitude]);
        }
        target.push([p2.longitude, p2.latitude]);
        uncachedPairs.push({ from: fromPt, to: toPt });
      }
    }
  }

  try {
    if (map.isStyleLoaded()) {
      updateRouteLayers(dayCoordinates);
    }
  } catch (err) {
    console.warn('[Map Route Polylines Error]', err);
  }

  distanceMarkers.forEach((m) => m.remove());
  distanceMarkers = [];

  if (places.length >= 2) {
    for (let i = 0; i < places.length - 1; i++) {
      const p1 = places[i];
      const p2 = places[i + 1];

      if (
        p1.dayNumber &&
        p2.dayNumber &&
        p1.dayNumber === p2.dayNumber &&
        p1.latitude &&
        p1.longitude &&
        p2.latitude &&
        p2.longitude
      ) {
        const cached = getCachedDrivingSegment(
          { lat: p1.latitude, lng: p1.longitude },
          { lat: p2.latitude, lng: p2.longitude }
        );
        const est = calculateDistance(p1.latitude, p1.longitude, p2.latitude, p2.longitude);

        const posLng = cached ? cached.midpoint[0] : (p1.longitude + p2.longitude) / 2;
        const posLat = cached ? cached.midpoint[1] : (p1.latitude + p2.latitude) / 2;
        const durationLabel = cached
          ? cached.durationText
          : formatDurationSeconds(Math.max(3, Math.round((est.km / 30) * 60)) * 60);
        const distanceLabel = cached ? cached.distanceText : est.text;
        const segMapsUrl = buildGoogleMapsSegmentUrl(p1, p2, false);

        const badgeEl = document.createElement('a');
        badgeEl.href = segMapsUrl || '#';
        badgeEl.target = '_blank';
        badgeEl.rel = 'noopener noreferrer';
        badgeEl.title = `Chỉ đường xe ô tô: ${durationLabel} · ${distanceLabel} (nhấn để mở Google Maps)`;
        badgeEl.className = 'distance-map-badge select-none';
        badgeEl.style.cssText = `
          pointer-events: auto;
          text-decoration: none;
          cursor: pointer;
          background-color: rgba(255, 255, 255, 0.96);
          border: 1.5px solid ${p1.dayColor || '#3B82F6'};
          border-radius: 9999px;
          padding: 2px 8px;
          font-size: 10px;
          font-weight: 800;
          color: #0F172A;
          box-shadow: 0 2px 8px rgba(0, 0, 0, 0.16);
          display: flex;
          align-items: center;
          gap: 4px;
          white-space: nowrap;
          backdrop-filter: blur(4px);
        `;
        badgeEl.innerHTML = `<span>🚗</span><span>${durationLabel}</span><span style="color:#94A3B8">·</span><span style="color:#475569;font-weight:700">${distanceLabel}</span>`;
        badgeEl.addEventListener('click', (e) => e.stopPropagation());

        const distMarker = new maplibregl.Marker({ element: badgeEl })
          .setLngLat([posLng, posLat])
          .addTo(map!);

        distanceMarkers.push(distMarker);
      }
    }
  }

  if (fetchMissingRoutes && uncachedPairs.length > 0) {
    const seq = ++routeRequestSeq;
    Promise.all(uncachedPairs.map((pair) => fetchDrivingSegment(pair.from, pair.to))).then((results) => {
      if (seq !== routeRequestSeq || !map) return;
      if (results.some(Boolean)) {
        buildDayRoutesAndBadges(plannerStore.allMapPlaces, false);
      }
    });
  }
};

// ─── High Performance Marker Reconciliation (Diffing O(N)) ──────────────────
const reconcileMarkersAndRoutes = (shouldFitBounds = false) => {
  if (!map) return;

  const places = plannerStore.allMapPlaces;
  const currentPlaceIds = new Set(places.map((p) => p.id));

  // 1. Remove obsolete markers
  for (const [id, rec] of markersMap.entries()) {
    if (!currentPlaceIds.has(id)) {
      rec.marker.remove();
      markersMap.delete(id);
    }
  }

  // 2. Add or Update markers
  places.forEach((place, index) => {
    const lngLat: [number, number] = [place.longitude, place.latitude];

    const isSelected = plannerStore.activePlaceId === place.id;
    const existing = markersMap.get(place.id);

    if (existing) {
      if (existing.lngLat[0] !== lngLat[0] || existing.lngLat[1] !== lngLat[1]) {
        existing.marker.setLngLat(lngLat);
        existing.lngLat = lngLat;
      }
      existing.badgeEl.style.backgroundColor = place.dayColor || '#3B82F6';
      existing.badgeEl.style.width = isSelected ? '34px' : '26px';
      existing.badgeEl.style.height = isSelected ? '34px' : '26px';
      existing.badgeEl.style.fontSize = isSelected ? '12px' : '10px';
      existing.badgeEl.textContent = `${index + 1}`;
    } else {
      const el = document.createElement('div');
      el.className = 'custom-map-marker select-none';

      const badge = document.createElement('div');
      badge.style.cssText = `
        background-color: ${place.dayColor || '#3B82F6'};
        color: white;
        width: ${isSelected ? '34px' : '26px'};
        height: ${isSelected ? '34px' : '26px'};
        border-radius: 50%;
        display: flex;
        align-items: center;
        justify-content: center;
        font-weight: 800;
        font-size: ${isSelected ? '12px' : '10px'};
        box-shadow: 0 4px 10px rgba(0,0,0,0.25);
        border: 2px solid white;
        cursor: pointer;
        transition: transform 0.15s ease, width 0.15s ease, height 0.15s ease;
      `;
      badge.textContent = `${index + 1}`;
      el.appendChild(badge);

      el.addEventListener('click', (e) => {
        e.stopPropagation();
        plannerStore.openPlaceDetail(place);
      });

      const popup = new maplibregl.Popup({ offset: 25, closeButton: false }).setHTML(`
        <div style="font-family: sans-serif; padding: 2px;">
          <h4 style="font-weight: 700; font-size: 12px; margin: 0 0 2px 0; color: #0F172A;">${place.placeName}</h4>
          <p style="font-size: 10px; color: #64748B; margin: 0;">${place.formattedAddress || ''}</p>
        </div>
      `);

      const marker = new maplibregl.Marker({ element: el })
        .setLngLat(lngLat)
        .setPopup(popup)
        .addTo(map!);

      markersMap.set(place.id, { marker, badgeEl: badge, lngLat });
    }
  });

  // 3. Draw real car driving routes + road midpoint badges
  buildDayRoutesAndBadges(places, true);

  // 4. Fit bounds or fly to place on initial load or day switch
  if (shouldFitBounds && places.length > 0) {
    if (places.length === 1) {
      map.flyTo({
        center: [places[0].longitude, places[0].latitude],
        zoom: 14,
        duration: 700,
      });
    } else {
      const bounds = new maplibregl.LngLatBounds();
      places.forEach((p) => bounds.extend([p.longitude, p.latitude]));
      if (!bounds.isEmpty()) {
        map.fitBounds(bounds, { padding: 70, maxZoom: 14, duration: 700 });
      }
    }
    isInitialFitDone = true;
  }
};

const updateRouteLayers = (dayCoordinates: Record<number, { coords: [number, number][]; color: string }>) => {
  if (!map) return;

  for (let dayNum = 1; dayNum <= 10; dayNum++) {
    const sourceId = `route-source-day-${dayNum}`;
    const casingLayerId = `route-casing-layer-day-${dayNum}`;
    const layerId = `route-layer-day-${dayNum}`;
    const dayData = dayCoordinates[dayNum];

    const geojsonData: any = {
      type: 'Feature',
      properties: {},
      geometry: {
        type: 'LineString',
        coordinates: dayData && dayData.coords.length >= 2 ? dayData.coords : [],
      },
    };

    const existingSource = map.getSource(sourceId) as maplibregl.GeoJSONSource | undefined;
    if (existingSource) {
      existingSource.setData(geojsonData);
    } else if (dayData && dayData.coords.length >= 2) {
      map.addSource(sourceId, {
        type: 'geojson',
        data: geojsonData,
      });

      map.addLayer({
        id: casingLayerId,
        type: 'line',
        source: sourceId,
        layout: {
          'line-join': 'round',
          'line-cap': 'round',
        },
        paint: {
          'line-color': '#ffffff',
          'line-width': 6.5,
          'line-opacity': 0.92,
        },
      });

      map.addLayer({
        id: layerId,
        type: 'line',
        source: sourceId,
        layout: {
          'line-join': 'round',
          'line-cap': 'round',
        },
        paint: {
          'line-color': dayData.color,
          'line-width': 4,
          'line-opacity': 0.95,
        },
      });
    }
  }
};

const fitAllMarkers = () => {
  if (!map) return;
  const places = plannerStore.allMapPlaces;
  if (places.length === 0) return;
  if (places.length === 1) {
    map.flyTo({ center: [places[0].longitude, places[0].latitude], zoom: 14, duration: 700 });
    return;
  }
  const bounds = new maplibregl.LngLatBounds();
  places.forEach((p) => bounds.extend([p.longitude, p.latitude]));
  map.fitBounds(bounds, { padding: 70, maxZoom: 14, duration: 700 });
};

watch(
  () => plannerStore.activePlaceId,
  (newId) => {
    if (!newId || !map) return;
    const place = plannerStore.allMapPlaces.find((p) => p.id === newId);
    if (place) {
      map.flyTo({ center: [place.longitude, place.latitude], zoom: 14.5, duration: 600 });
      const rec = markersMap.get(newId);
      if (rec) {
        rec.marker.togglePopup();
      }
    }
  }
);

// Center map on trip destination if there are no markers yet
watch(
  () => plannerStore.destinationCoordinates,
  (coords) => {
    if (!map || !coords || plannerStore.allMapPlaces.length > 0) return;
    map.jumpTo({ center: [coords.lng, coords.lat], zoom: 12 });
  },
);

// Consolidated reactivity: update markers and fit camera smoothly whenever day or places change
watch(
  () => [plannerStore.selectedDayNumber, plannerStore.allMapPlaces] as const,
  ([newDay], [oldDay]) => {
    const isDayChanged = newDay !== oldDay;
    reconcileMarkersAndRoutes(isDayChanged || !isInitialFitDone);
  },
  { deep: true }
);
</script>

<template>
  <div class="relative w-full h-full overflow-hidden bg-slate-100 flex flex-col">
    <!-- Map Canvas -->
    <div ref="mapContainer" class="w-full h-full"></div>

    <!-- Compact Single-Row Top Overlay -->
    <div class="absolute top-3 left-3 right-3 z-10 flex items-center justify-between gap-2 pointer-events-none flex-wrap">
      <!-- Left: Compact Day Filter + Distance Pill -->
      <div
        ref="dayMenuRef"
        class="pointer-events-auto relative h-9 bg-white/95 backdrop-blur-md rounded-xl shadow-md border border-slate-200/80 flex items-center"
      >
        <button
          type="button"
          :class="[
            'h-full px-3 flex items-center gap-1.5 text-xs font-bold text-slate-800 hover:bg-slate-50 transition cursor-pointer whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-brand-blue',
            totalDayRouteSummary ? 'rounded-l-xl' : 'rounded-xl',
          ]"
          title="Lọc địa điểm trên bản đồ theo ngày"
          aria-label="Lọc địa điểm trên bản đồ theo ngày"
          aria-haspopup="listbox"
          :aria-expanded="isDayMenuOpen"
          @click.stop="isDayMenuOpen = !isDayMenuOpen"
        >
          <span>{{ selectedDayLabel }}</span>
          <ChevronDown
            :class="['w-3.5 h-3.5 text-slate-500 transition-transform duration-150', isDayMenuOpen ? 'rotate-180' : '']"
            aria-hidden="true"
          />
        </button>

        <div
          v-if="totalDayRouteSummary"
          class="h-full px-2.5 border-l border-slate-200/90 rounded-r-xl flex items-center gap-1.5 text-[11px] font-black text-brand-blue whitespace-nowrap bg-slate-50/70"
          title="Thời gian và quãng đường di chuyển bằng xe trong ngày"
        >
          <Route class="w-3.5 h-3.5 text-brand-blue" aria-hidden="true" />
          <span>{{ totalDayRouteSummary }}</span>
        </div>

        <!-- Custom Day Filter Dropdown Menu -->
        <div
          v-if="isDayMenuOpen"
          role="listbox"
          aria-label="Chọn ngày hiển thị trên bản đồ"
          class="absolute left-0 top-full mt-1.5 w-44 max-h-64 overflow-y-auto bg-white rounded-2xl shadow-xl border border-slate-200/80 py-1 z-30"
        >
          <button
            type="button"
            role="option"
            :aria-selected="plannerStore.selectedDayNumber === null"
            :class="[
              'w-full px-3 py-2 text-left text-xs flex items-center justify-between transition cursor-pointer',
              plannerStore.selectedDayNumber === null
                ? 'bg-blue-50 text-brand-blue font-bold'
                : 'text-slate-700 hover:bg-slate-50 font-medium',
            ]"
            @click="handleSelectDayOption(null)"
          >
            <span>Tất cả ngày</span>
            <Check v-if="plannerStore.selectedDayNumber === null" class="w-3.5 h-3.5" aria-hidden="true" />
          </button>

          <button
            v-for="d in plannerStore.days"
            :key="d.id"
            type="button"
            role="option"
            :aria-selected="plannerStore.selectedDayNumber === d.dayNumber"
            :class="[
              'w-full px-3 py-2 text-left text-xs flex items-center justify-between transition cursor-pointer',
              plannerStore.selectedDayNumber === d.dayNumber
                ? 'bg-blue-50 text-brand-blue font-bold'
                : 'text-slate-700 hover:bg-slate-50 font-medium',
            ]"
            @click="handleSelectDayOption(d.dayNumber)"
          >
            <span>Ngày {{ d.dayNumber }} ({{ d.places.length }})</span>
            <Check v-if="plannerStore.selectedDayNumber === d.dayNumber" class="w-3.5 h-3.5" aria-hidden="true" />
          </button>
        </div>
      </div>

      <!-- Right: Primary Google Maps CTA + Grouped Map Tools -->
      <div class="pointer-events-auto flex items-center gap-1.5 flex-shrink-0">
        <a
          v-if="googleMapsRouteUrl"
          :href="googleMapsRouteUrl"
          target="_blank"
          rel="noopener noreferrer"
          class="h-9 bg-brand-blue hover:bg-blue-600 text-white px-3 rounded-xl shadow-md text-xs font-bold flex items-center gap-1.5 transition cursor-pointer whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-offset-1 focus-visible:ring-brand-blue"
          title="Mở lộ trình ngày đang chọn trên Google Maps"
        >
          <Navigation class="w-3.5 h-3.5" aria-hidden="true" />
          <span>Chỉ đường</span>
        </a>

        <div class="h-9 p-1 bg-white/95 backdrop-blur-md rounded-xl shadow-md border border-slate-200/80 flex items-center gap-0.5">
          <button
            type="button"
            class="w-7 h-7 rounded-lg text-slate-600 hover:text-brand-blue hover:bg-slate-100 flex items-center justify-center transition cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-blue"
            title="Căn chỉnh toàn cảnh lịch trình"
            aria-label="Căn chỉnh toàn cảnh lịch trình"
            @click="fitAllMarkers"
          >
            <Maximize2 class="w-3.5 h-3.5" aria-hidden="true" />
          </button>

          <button
            type="button"
            class="w-7 h-7 rounded-lg text-slate-600 hover:text-brand-blue hover:bg-slate-100 flex items-center justify-center transition cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-blue"
            title="Cấu hình nguồn bản đồ"
            aria-label="Cấu hình nguồn bản đồ"
            @click="showTokenModal = true"
          >
            <Settings class="w-3.5 h-3.5" aria-hidden="true" />
          </button>

          <button
            type="button"
            class="w-7 h-7 rounded-lg text-slate-600 hover:text-slate-900 hover:bg-slate-100 flex items-center justify-center transition cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-blue"
            title="Thu gọn bản đồ"
            aria-label="Thu gọn bản đồ"
            @click="emit('close')"
          >
            <PanelRightClose class="w-3.5 h-3.5" aria-hidden="true" />
          </button>
        </div>
      </div>
    </div>

    <!-- Optional Token / Basemap Settings Modal -->
    <div
      v-if="showTokenModal"
      class="absolute inset-0 z-30 bg-slate-900/40 backdrop-blur-xs flex items-center justify-center p-6 animate-in fade-in duration-150"
    >
      <div class="bg-white rounded-3xl shadow-2xl border border-slate-100 p-6 max-w-md w-full animate-in zoom-in-95 duration-200 relative">
        <button
          type="button"
          class="absolute top-4 right-4 p-1.5 rounded-xl hover:bg-slate-100 text-slate-400 hover:text-slate-600 transition cursor-pointer"
          @click="showTokenModal = false"
        >
          <X class="w-4 h-4" />
        </button>

        <div class="w-12 h-12 rounded-2xl bg-blue-50 text-brand-blue flex items-center justify-center mx-auto mb-3.5 shadow-xs">
          <Layers class="w-6 h-6" />
        </div>

        <h3 class="text-sm font-black text-slate-900 text-center mb-1.5">
          Tùy chọn Nguồn Bản Đồ
        </h3>
        <p class="text-xs text-slate-500 text-center leading-relaxed mb-4">
          Bản đồ hiện đang hoạt động mượt mà với CARTO Voyager & OpenStreetMap. Bạn có thể tiếp tục sử dụng miễn phí hoặc kết nối Mapbox Token cá nhân.
        </p>

        <!-- Current Status -->
        <div class="mb-4 p-3 rounded-2xl bg-slate-50 border border-slate-200/80 flex items-center justify-between">
          <div class="flex items-center gap-2">
            <div :class="['w-2 h-2 rounded-full', isUsingGoongTiles || isUsingCustomMapbox ? 'bg-blue-500' : 'bg-emerald-500']"></div>
            <span class="text-xs font-semibold text-slate-700">
              Đang dùng: {{ basemapLabel }}
            </span>
          </div>
          <button
            v-if="isUsingGoongTiles || isUsingCustomMapbox"
            type="button"
            class="text-[11px] text-rose-500 hover:underline font-bold cursor-pointer"
            @click="switchToFreeMap"
          >
            Về bản đồ miễn phí
          </button>
        </div>

        <!-- Direct Live Paste Input -->
        <div class="space-y-2.5 mb-4 text-left">
          <div>
            <label class="block text-[11px] font-bold text-slate-700 mb-1">Goong MapTiles Key (tùy chọn — hiển thị bản đồ Goong VN):</label>
            <input
              v-model="inputGoongTilesKey"
              type="text"
              placeholder="Dán Goong MapTiles Key..."
              class="w-full bg-slate-50 border border-slate-200 text-xs rounded-xl px-3 py-2 focus:bg-white focus:outline-none focus:ring-2 focus:ring-brand-blue/30 font-mono"
            />
          </div>
          <div>
            <label class="block text-[11px] font-bold text-slate-700 mb-1">Hoặc Token Mapbox (tùy chọn):</label>
            <div class="flex gap-2">
              <input
                v-model="inputToken"
                type="text"
                placeholder="pk.eyJ1..."
                class="flex-1 bg-slate-50 border border-slate-200 text-xs rounded-xl px-3 py-2 focus:bg-white focus:outline-none focus:ring-2 focus:ring-brand-blue/30 font-mono"
              />
              <button
                type="button"
                class="px-4 py-2 rounded-xl text-xs font-bold bg-brand-blue hover:bg-blue-600 text-white flex items-center gap-1 shadow-sm transition cursor-pointer"
                @click="applyLiveToken"
              >
                <Check class="w-3.5 h-3.5" />
                <span>Lưu</span>
              </button>
            </div>
          </div>
        </div>

        <div class="bg-slate-50 rounded-2xl p-3 border border-slate-200/80 text-left text-[11px] text-slate-600 space-y-1.5">
          <p class="font-bold text-slate-800 flex items-center gap-1">
            <AlertCircle class="w-3.5 h-3.5 text-blue-600" />
            Lấy token Mapbox miễn phí:
          </p>
          <p class="text-slate-500">
            Đăng ký tài khoản miễn phí tại <a href="https://account.mapbox.com" target="_blank" class="text-brand-blue font-bold hover:underline inline-flex items-center gap-0.5">account.mapbox.com <ExternalLink class="w-2.5 h-2.5" /></a> để lấy token bắt đầu bằng <code class="text-blue-700">pk.</code>.
          </p>
        </div>
      </div>
    </div>
  </div>
</template>

<style>
.maplibregl-popup-content {
  border-radius: 16px !important;
  box-shadow: 0 10px 25px -5px rgba(0, 0, 0, 0.1) !important;
  border: 1px solid rgba(226, 232, 240, 0.8) !important;
}
</style>
