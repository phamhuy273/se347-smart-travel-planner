<script setup lang="ts">
import { computed } from 'vue';
import {
  Utensils,
  Camera,
  Hotel,
  Bus,
  MapPin,
  Clock,
  Trash2,
  Edit3,
  GripVertical,
} from 'lucide-vue-next';
import type { PlaceItem } from '@/types/planner.type';
import { usePlannerStore } from '@/stores/plannerStore';

const props = defineProps<{
  place: PlaceItem;
  orderNumber?: number;
  dayColor?: string;
}>();

const plannerStore = usePlannerStore();
const isSelected = computed(() => plannerStore.activePlaceId === props.place.id);

// Category config: Colors & Icons
const categoryConfig: Record<string, { name: string; bgClass: string; textClass: string; borderClass: string; icon: any }> = {
  ATTRACTION: {
    name: 'Tham quan',
    bgClass: 'bg-blue-50 text-blue-700',
    textClass: 'text-blue-600',
    borderClass: 'border-blue-200/80',
    icon: Camera,
  },
  RESTAURANT: {
    name: 'Ăn uống',
    bgClass: 'bg-orange-50 text-orange-700',
    textClass: 'text-orange-600',
    borderClass: 'border-orange-200/80',
    icon: Utensils,
  },
  HOTEL: {
    name: 'Lưu trú',
    bgClass: 'bg-purple-50 text-purple-700',
    textClass: 'text-purple-600',
    borderClass: 'border-purple-200/80',
    icon: Hotel,
  },
  TRANSPORT: {
    name: 'Di chuyển',
    bgClass: 'bg-emerald-50 text-emerald-700',
    textClass: 'text-emerald-600',
    borderClass: 'border-emerald-200/80',
    icon: Bus,
  },
  OTHER: {
    name: 'Khác',
    bgClass: 'bg-slate-50 text-slate-700',
    textClass: 'text-slate-600',
    borderClass: 'border-slate-200/80',
    icon: MapPin,
  },
  // Backward compatibility
  FOOD: {
    name: 'Ăn uống',
    bgClass: 'bg-orange-50 text-orange-700',
    textClass: 'text-orange-600',
    borderClass: 'border-orange-200/80',
    icon: Utensils,
  },
  SIGHTSEEING: {
    name: 'Tham quan',
    bgClass: 'bg-blue-50 text-blue-700',
    textClass: 'text-blue-600',
    borderClass: 'border-blue-200/80',
    icon: Camera,
  },
};

const currentCat = computed(() => categoryConfig[props.place.category] || categoryConfig.OTHER);

const handleHover = () => {
  if (plannerStore.isDragging) return;
  plannerStore.setActivePlace(props.place.id);
};

const handleDelete = () => {
  if (plannerStore.isReadOnly) return;
  plannerStore.removePlace(props.place.id);
};

const openEditModal = () => {
  if (plannerStore.isReadOnly) return;
  plannerStore.openPlaceEdit(props.place);
};

const handleCardClick = () => {
  plannerStore.openPlaceDetail(props.place);
};
</script>

<template>
  <div
    :class="[
      'group relative bg-white rounded-2xl p-3 border transition-shadow duration-150 shadow-xs hover:shadow-md',
      plannerStore.isReadOnly ? 'cursor-pointer' : 'cursor-grab active:cursor-grabbing',
      isSelected
        ? 'border-brand-blue ring-2 ring-brand-blue/20 bg-blue-50/20'
        : 'border-slate-200/80 hover:border-slate-300',
    ]"
    @mouseenter="handleHover"
    @click="handleCardClick"
  >
    <!-- Top Row: Category Badge, Order Number & Actions -->
    <div class="flex items-center justify-between gap-1.5 pb-2 mb-2 border-b border-slate-100">
      <!-- Left: Drag Grip & Color-Coded Number Badge (Matching Mapbox Marker) -->
      <div class="flex items-center gap-1.5">
        <GripVertical
          v-if="!plannerStore.isReadOnly"
          class="w-3.5 h-3.5 text-slate-300 group-hover:text-slate-600"
        />
        <span
          v-if="orderNumber"
          class="w-5 h-5 rounded-full text-white font-extrabold text-[10px] flex items-center justify-center shadow-xs"
          :style="{ backgroundColor: dayColor || '#0F172A' }"
        >
          {{ orderNumber }}
        </span>
      </div>

      <!-- Center: Category Badge -->
      <span
        :class="[
          'px-2.5 py-0.5 rounded-full text-[10px] font-extrabold flex items-center gap-1 border',
          currentCat.bgClass,
          currentCat.borderClass,
        ]"
      >
        <component :is="currentCat.icon" class="w-3 h-3" />
        <span>{{ currentCat.name }}</span>
      </span>

      <!-- Right: Action Icons (Edit & Delete) -->
      <div
        v-if="!plannerStore.isReadOnly"
        class="opacity-0 group-hover:opacity-100 flex items-center gap-0.5 transition"
      >
        <button
          class="p-1 text-slate-400 hover:text-brand-blue hover:bg-blue-50 rounded-lg transition"
          title="Chỉnh sửa chi tiết"
          @click.stop="openEditModal"
        >
          <Edit3 class="w-3.5 h-3.5" />
        </button>
        <button
          class="p-1 text-slate-400 hover:text-red-500 hover:bg-red-50 rounded-lg transition"
          title="Xóa địa điểm"
          @click.stop="handleDelete"
        >
          <Trash2 class="w-3.5 h-3.5" />
        </button>
      </div>
    </div>

    <!-- Main Content Layout (Thumbnail Image + Title & Address) -->
    <div class="flex items-start gap-2.5">
      <!-- Thumbnail Image -->
      <img
        v-if="place.thumbnailUrl"
        :src="place.thumbnailUrl"
        :alt="place.placeName"
        class="w-12 h-12 rounded-xl object-cover border border-slate-100 shadow-2xs flex-shrink-0"
      />

      <!-- Text Container (Takes 100% remaining width so Title doesn't truncate prematurely) -->
      <div class="flex-1 min-w-0">
        <!-- Title (Full Width) -->
        <h4 class="text-xs font-black text-slate-900 leading-snug group-hover:text-brand-blue transition line-clamp-2">
          {{ place.placeName }}
        </h4>

        <!-- Address -->
        <p v-if="place.formattedAddress" class="text-[11px] text-slate-500 truncate mt-1 flex items-center gap-1">
          <MapPin class="w-3 h-3 text-slate-400 flex-shrink-0" />
          <span class="truncate">{{ place.formattedAddress }}</span>
        </p>

        <!-- Time & Duration Pill -->
        <div class="flex items-center gap-2 mt-2 text-[11px] text-slate-600 font-medium">
          <span
            :class="[
              'flex items-center gap-1 bg-blue-50/80 text-brand-blue font-bold px-2 py-0.5 rounded-md border border-blue-200/60 transition',
              !plannerStore.isReadOnly ? 'hover:bg-blue-100 cursor-pointer' : '',
            ]"
            :title="plannerStore.isReadOnly ? undefined : 'Bấm để chỉnh sửa giờ & thời lượng'"
            @click="!plannerStore.isReadOnly && ($event.stopPropagation(), openEditModal())"
          >
            <Clock class="w-3 h-3 text-brand-blue" />
            <span>{{ place.startTime || 'Chưa hẹn giờ' }}</span>
          </span>
          <span v-if="place.durationMinutes" class="text-slate-400">
            {{ place.durationMinutes }} phút
          </span>
        </div>

        <!-- Notes Pill (Amber Pastel Box for Booking code / Notes) -->
        <p v-if="place.notes" class="text-[11px] text-amber-900 bg-amber-50/80 p-2 rounded-xl mt-2 border border-amber-200/60 italic leading-tight">
          "{{ place.notes }}"
        </p>
      </div>
    </div>
  </div>
</template>
