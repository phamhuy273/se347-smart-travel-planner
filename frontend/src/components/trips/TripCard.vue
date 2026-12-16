<script setup lang="ts">
import { computed, ref, onMounted, onBeforeUnmount } from 'vue';
import { useRouter } from 'vue-router';
import {
  CalendarDays,
  Users,
  MapPin,
  Globe,
  Lock,
  Link2,
  MoreHorizontal,
  ArrowRight,
  Edit3,
  Trash2,
  Eye,
} from 'lucide-vue-next';
import type { Trip } from '@/types/trip';
import defaultCover from '@/assets/landing-bg.png';

const props = defineProps<{ trip: Trip }>();
const emit = defineEmits<{
  (e: 'view-detail', trip: Trip): void;
  (e: 'edit', trip: Trip): void;
  (e: 'delete', trip: Trip): void;
}>();
const router = useRouter();

const menuOpen = ref(false);

const closeMenu = () => {
  menuOpen.value = false;
};

onMounted(() => {
  window.addEventListener('click', closeMenu);
});

onBeforeUnmount(() => {
  window.removeEventListener('click', closeMenu);
});

const cover = computed(() => {
  const source = props.trip.cover_image_url || props.trip.image;
  if (!source || source === 'DaLat.png') return defaultCover;
  if (/^(https?:|blob:|\/|data:)/.test(source)) return source;
  return defaultCover;
});

const displayLocation = computed(() => props.trip.destination || props.trip.location || 'Việt Nam');
const displayAuthor = computed(() => props.trip.author || props.trip.owner?.full_name || 'Người dùng');

const formatDate = (d?: string) => {
  if (!d) return '';
  try {
    return new Date(d).toLocaleDateString('vi-VN');
  } catch {
    return d;
  }
};

const dateRange = computed(() => {
  if (props.trip.dates) return props.trip.dates;
  if (props.trip.start_date && props.trip.end_date) {
    return `${formatDate(props.trip.start_date)} – ${formatDate(props.trip.end_date)}`;
  }
  return '';
});

const duration = computed(() => {
  if (props.trip.duration) return props.trip.duration;
  if (props.trip.days && props.trip.days.length > 0) {
    return `${props.trip.days.length} ngày`;
  }
  if (props.trip._count?.days) {
    return `${props.trip._count.days} ngày`;
  }
  return '';
});

const members = computed(() => props.trip.members_count ?? props.trip.members ?? 1);
const isOwner = computed(() => props.trip.my_role === 'OWNER' || props.trip.secondary === 'Của tôi');
const isSavedOnly = computed(() => !props.trip.my_role);

const visibilityMeta = computed(() => {
  if (!props.trip.my_role) return null;
  if (props.trip.visibility === 'PUBLIC') {
    return { label: 'Công khai', icon: Globe, cls: 'bg-emerald-500/90 text-white' };
  }
  if (props.trip.visibility === 'UNLISTED') {
    return { label: 'Có link', icon: Link2, cls: 'bg-amber-500/90 text-white' };
  }
  return { label: 'Riêng tư', icon: Lock, cls: 'bg-slate-900/75 text-white' };
});

const roleBadge = computed(() => {
  if (props.trip.secondary === 'Đã lưu') return { label: 'Đã lưu', cls: 'bg-rose-500/90 text-white' };
  if (props.trip.secondary === 'Được mời') return { label: 'Được mời', cls: 'bg-blue-600/90 text-white' };
  return { label: 'Của tôi', cls: 'bg-white/90 text-teal-800' };
});

const onEdit = () => {
  menuOpen.value = false;
  emit('edit', props.trip);
};

const onViewDetail = () => {
  menuOpen.value = false;
  if (props.trip.id) {
    if (!props.trip.my_role) {
      router.push(`/share/${props.trip.id}`);
    } else {
      router.push(`/planner/${props.trip.id}`);
    }
  }
  emit('view-detail', props.trip);
};

const onDelete = () => {
  menuOpen.value = false;
  emit('delete', props.trip);
};
</script>

<template>
  <article
    class="bg-white rounded-2xl border border-slate-200/80 shadow-xs hover:shadow-md hover:-translate-y-0.5 transition-all duration-200 overflow-hidden flex flex-col group"
  >
    <!-- Cover Header -->
    <div class="relative h-44 overflow-hidden cursor-pointer" @click="onViewDetail">
      <img
        :src="cover"
        :alt="trip.title"
        class="w-full h-full object-cover group-hover:scale-[1.025] transition-transform duration-500"
      />
      <div class="absolute inset-0 bg-gradient-to-t from-slate-950/80 via-slate-950/15 to-black/10"></div>

      <!-- Top-left Role & Visibility Badges -->
      <div class="absolute top-3 left-3 right-12 flex flex-wrap items-center gap-1.5">
        <span :class="['px-2.5 py-0.5 rounded-full text-xs font-bold backdrop-blur-xs shadow-xs', roleBadge.cls]">
          {{ roleBadge.label }}
        </span>
        <span
          v-if="visibilityMeta"
          :class="['px-2 py-0.5 rounded-full text-[10px] font-bold backdrop-blur-xs flex items-center gap-1 shadow-xs', visibilityMeta.cls]"
        >
          <component :is="visibilityMeta.icon" class="w-2.5 h-2.5" />
          <span>{{ visibilityMeta.label }}</span>
        </span>
      </div>

      <!-- Top-right Action Menu -->
      <div class="absolute top-3 right-3" @click.stop>
        <button
          type="button"
          class="w-8 h-8 rounded-full bg-white/90 hover:bg-white text-slate-700 backdrop-blur-xs shadow-sm flex items-center justify-center transition cursor-pointer"
          aria-label="Tùy chọn chuyến đi"
          :aria-expanded="menuOpen"
          @click.stop="menuOpen = !menuOpen"
        >
          <MoreHorizontal class="w-4 h-4" />
        </button>

        <div
          v-if="menuOpen"
          class="absolute right-0 mt-1.5 w-40 bg-white rounded-2xl shadow-xl border border-slate-100 py-1.5 z-20"
        >
          <button
            type="button"
            class="w-full px-3.5 py-2 text-left text-xs font-semibold text-slate-700 hover:bg-slate-50 flex items-center gap-2 cursor-pointer"
            @click="onViewDetail"
          >
            <Eye class="w-3.5 h-3.5 text-teal-600" />
            <span>{{ isSavedOnly ? 'Xem lịch trình' : 'Mở lịch trình' }}</span>
          </button>
          <button
            v-if="isOwner"
            type="button"
            class="w-full px-3.5 py-2 text-left text-xs font-semibold text-slate-700 hover:bg-slate-50 flex items-center gap-2 cursor-pointer"
            @click="onEdit"
          >
            <Edit3 class="w-3.5 h-3.5 text-sky-600" />
            <span>Chỉnh sửa</span>
          </button>
          <button
            v-if="isOwner"
            type="button"
            class="w-full px-3.5 py-2 text-left text-xs font-semibold text-rose-600 hover:bg-rose-50 flex items-center gap-2 border-t border-slate-100 mt-1 pt-2 cursor-pointer"
            @click="onDelete"
          >
            <Trash2 class="w-3.5 h-3.5" />
            <span>Xóa chuyến đi</span>
          </button>
        </div>
      </div>

      <!-- Bottom-left Location & Title -->
      <div class="absolute bottom-3 left-3.5 right-3.5 text-white">
        <p class="text-xs font-semibold text-white/90 flex items-center gap-1">
          <MapPin class="w-3 h-3 text-orange-400 flex-shrink-0" />
          <span class="truncate">{{ displayLocation }}</span>
        </p>
        <h2 class="text-lg font-bold leading-snug line-clamp-1 mt-0.5">{{ trip.title }}</h2>
      </div>
    </div>

    <!-- Body Info & Action -->
    <div class="p-4 flex-1 flex flex-col justify-between space-y-3">
      <div class="space-y-1.5 text-xs text-slate-600">
        <div v-if="dateRange" class="flex items-center gap-1.5">
          <CalendarDays class="w-3.5 h-3.5 text-teal-600 flex-shrink-0" />
          <span class="truncate font-medium">{{ dateRange }}</span>
          <span v-if="duration" class="px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 text-xs font-semibold flex-shrink-0">
            {{ duration }}
          </span>
        </div>

        <div class="flex items-center gap-1.5 text-xs text-slate-500">
          <Users class="w-3.5 h-3.5 text-sky-600 flex-shrink-0" />
          <span>{{ members }} thành viên</span>
        </div>
      </div>

      <div class="pt-3 border-t border-slate-100 flex items-center justify-between gap-2">
        <div class="flex items-center gap-2 min-w-0">
          <div class="w-6 h-6 rounded-full bg-teal-600 text-white text-[10px] font-bold flex items-center justify-center flex-shrink-0">
            {{ displayAuthor.charAt(0).toUpperCase() }}
          </div>
          <span class="text-xs font-semibold text-slate-600 truncate">{{ displayAuthor }}</span>
        </div>

        <button
          type="button"
          :class="[
            'px-3.5 py-1.5 rounded-full text-xs font-bold flex items-center gap-1 transition cursor-pointer flex-shrink-0',
            isSavedOnly
              ? 'bg-slate-900 hover:bg-slate-800 text-white'
              : 'bg-teal-50 hover:bg-teal-600 text-teal-800 hover:text-white border border-teal-200/80',
          ]"
          @click="onViewDetail"
        >
          <span>{{ isSavedOnly ? 'Xem lịch trình' : 'Mở lịch trình' }}</span>
          <ArrowRight class="w-3 h-3" />
        </button>
      </div>
    </div>
  </article>
</template>
