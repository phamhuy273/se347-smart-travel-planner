<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue';
import { LngLatBounds, Map, Marker, NavigationControl, Popup } from 'maplibre-gl';
import 'maplibre-gl/dist/maplibre-gl.css';
import { FREE_MAP_STYLE } from './free-map-style';
import type { SharedTripDay } from '@/types/trip';

const props = defineProps<{ days: SharedTripDay[] }>();
const canvas = ref<HTMLElement | null>(null);
const error = ref(false);
const markers: Marker[] = [];
const dayColors = ['#0F766E', '#2563EB', '#7C3AED', '#B45309', '#BE185D'];
let map: Map | undefined;
let resizeObserver: ResizeObserver | undefined;

function showItinerary(instance: Map) {
  const bounds = new LngLatBounds();
  const features = props.days.flatMap((day, dayIndex) => {
    const color = dayColors[dayIndex % dayColors.length];
    const lines: [number, number][][] = [[]];
    for (const [index, place] of day.places.entries()) {
      if (!place.coordinates) {
        lines.push([]);
        continue;
      }
      const badge = document.createElement('button');
      badge.type = 'button';
      badge.className = 'shared-trip-marker';
      badge.style.backgroundColor = color;
      badge.textContent = String(index + 1);
      badge.setAttribute('aria-label', `Ngày ${day.number}, điểm ${index + 1}: ${place.name}`);
      const marker = new Marker({ element: badge })
        .setLngLat(place.coordinates)
        .setPopup(new Popup({ offset: 16 }).setText(
          place.address ? `${place.name} · ${place.address}` : place.name,
        ))
        .addTo(instance);
      markers.push(marker);
      bounds.extend(place.coordinates);
      lines[lines.length - 1].push(place.coordinates);
    }
    const routes = lines.filter((line) => line.length > 1);
    if (!routes.length) return [];
    return [{
      type: 'Feature' as const,
      properties: { color },
      geometry: { type: 'MultiLineString' as const, coordinates: routes },
    }];
  });

  instance.addSource('shared-itinerary', {
    type: 'geojson',
    data: { type: 'FeatureCollection', features },
  });
  instance.addLayer({
    id: 'shared-itinerary',
    source: 'shared-itinerary',
    type: 'line',
    paint: { 'line-color': ['get', 'color'], 'line-width': 3, 'line-dasharray': [2, 1.5] },
  });
  if (!bounds.isEmpty()) instance.fitBounds(bounds, { padding: 42, maxZoom: 14, duration: 0 });
}

onMounted(() => {
  if (!canvas.value) return;
  const firstPlace = props.days.flatMap((day) => day.places).find((place) => place.coordinates);
  if (!firstPlace?.coordinates) return;

  try {
    const instance = new Map({
      container: canvas.value,
      style: FREE_MAP_STYLE,
      center: firstPlace.coordinates,
      zoom: 12,
      scrollZoom: false,
      cooperativeGestures: true,
    });
    map = instance;
    instance.addControl(new NavigationControl({ showCompass: false }), 'top-right');
    instance.once('load', () => {
      try {
        showItinerary(instance);
      } catch {
        error.value = true;
      }
    });
    instance.on('error', () => { error.value = true; });
    resizeObserver = new ResizeObserver(() => instance.resize());
    resizeObserver.observe(canvas.value);
  } catch {
    error.value = true;
  }
});

onUnmounted(() => {
  resizeObserver?.disconnect();
  markers.forEach((marker) => marker.remove());
  map?.remove();
});
</script>

<template>
  <div>
    <div ref="canvas" class="h-64 w-full overflow-hidden rounded-2xl bg-slate-100 sm:h-80" aria-label="Bản đồ lịch trình" />
    <p v-if="error" role="status" class="mt-2 text-sm text-slate-600">Một phần bản đồ chưa tải được.</p>
  </div>
</template>

<style scoped>
:deep(.shared-trip-marker) {
  @apply grid h-8 w-8 place-items-center rounded-full border-2 border-white text-xs font-bold text-white shadow-md;
}
:deep(.shared-trip-marker:focus-visible) {
  outline: 2px solid #0f172a;
  outline-offset: 2px;
}
</style>
