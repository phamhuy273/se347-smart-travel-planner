<script setup lang="ts">
import { RouterLink, type RouteLocationRaw } from 'vue-router';
import { ChevronRight, MapPin } from 'lucide-vue-next';
import { ref } from 'vue';
import bridge from '@/assets/trips/hoi-an.jpg';
import coast from '@/assets/trips/coastal-escape.jpg';
import dalat from '@/assets/my_planner/DaLat.png';
import { destinations } from './destinations';

const localPhotos: Record<string, string> = {
  'Đà Nẵng': bridge,
  'Phú Quốc': coast,
  'Đà Lạt': dalat,
};
const failedPhotos = ref(new Set<string>());
defineProps<{ destinationLink: (name: string) => RouteLocationRaw }>();
</script>

<template>
  <div class="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
    <RouterLink
      v-for="item in destinations"
      :key="item.name"
      :to="destinationLink(item.name)"
      class="group bg-white rounded-2xl border border-slate-200/80 shadow-xs hover:shadow-md hover:-translate-y-0.5 focus-visible:ring-2 focus-visible:ring-teal-600 transition-all duration-300 overflow-hidden flex flex-col cursor-pointer"
    >
      <!-- Card Image with Location Badge & Action Pill -->
      <div class="relative h-36 w-full overflow-hidden bg-teal-800">
        <img
          v-if="!failedPhotos.has(item.name)"
          :src="localPhotos[item.name] ?? item.image"
          @error="failedPhotos.add(item.name)"
          alt=""
          loading="lazy"
          class="w-full h-full object-cover group-hover:scale-[1.025] transition-transform duration-500"
        />
        <MapPin v-if="failedPhotos.has(item.name)" class="absolute left-4 top-4 text-white/50" :size="38" />
        <div class="absolute inset-0 bg-gradient-to-t from-black/70 via-transparent to-black/10"></div>

        <!-- Location Badge -->
        <div class="absolute bottom-2.5 left-2.5 flex items-center gap-1 text-white font-bold drop-shadow-sm text-lg">
          <MapPin class="w-3.5 h-3.5 text-teal-400" />
          <span>{{ item.name }}</span>
        </div>

        <!-- Arrow Action Button -->
        <div
          class="absolute bottom-2 right-2 w-6 h-6 rounded-full bg-white/90 text-teal-700 flex items-center justify-center shadow-xs group-hover:bg-teal-600 group-hover:text-white transition"
        >
          <ChevronRight class="w-3.5 h-3.5" />
        </div>
      </div>

      <!-- Card Body -->
      <p class="px-3 py-3 text-sm text-slate-600">{{ item.tags.slice(0, 2).join(' · ') }}</p>
    </RouterLink>
  </div>
</template>
