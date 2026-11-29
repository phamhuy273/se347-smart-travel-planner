<script setup lang="ts">
import { computed, ref, onMounted, onBeforeUnmount } from 'vue';
import { useRouter } from 'vue-router';
import type { Trip } from '@/types/trip';
import { formatTripDate, getTripDayCount } from '@/utils/trip-date';

const props = defineProps<{ trip: Trip; canManage?: boolean }>();
const emit = defineEmits<{
  (e: 'view-detail', trip: Trip): void;
  (e: 'edit', trip: Trip): void;
  (e: 'delete', trip: Trip): void;
}>();
const router = useRouter();

const menuOpen = ref(false);
const img = (name?: string) => {
  if (!name) return '';
  try {
    return new URL(`../../assets/my_planner/${name}`, import.meta.url).href;
  } catch {
    return name;
  }
};

const closeMenu = () => {
  menuOpen.value = false;
};

onMounted(() => {
  window.addEventListener('click', closeMenu);
});

onBeforeUnmount(() => {
  window.removeEventListener('click', closeMenu);
});

// URL đầy đủ (http, blob, /...) dùng thẳng; tên file thì lấy từ assets
const cover = computed(() => {
  const source = props.trip.cover_image_url || props.trip.image;
  if (!source) return '';
  if (/^(https?:|blob:|\/)/.test(source)) return source;
  return img(source);
});

const displayLocation = computed(() => props.trip.destination || props.trip.location || '');
const displayAuthor = computed(() => props.trip.author || props.trip.owner?.full_name || 'Người dùng');

const dateRange = computed(() => {
  if (props.trip.dates) return props.trip.dates;
  if (props.trip.start_date && props.trip.end_date) {
    return `${formatTripDate(props.trip.start_date.slice(0, 10))} - ${formatTripDate(props.trip.end_date.slice(0, 10))}`;
  }
  return '';
});

const duration = computed(() => {
  if (props.trip.start_date && props.trip.end_date) {
    const days = getTripDayCount(props.trip.start_date, props.trip.end_date);
    if (Number.isInteger(days) && days > 0) return `${days} ngày`;
  }
  if (props.trip.duration) return props.trip.duration;
  if (props.trip.days && props.trip.days.length > 0) {
    return `${props.trip.days.length} ngày`;
  }
  if (props.trip._count?.days) {
    return `${props.trip._count.days} ngày`;
  }
  return '';
});

const collaboratorLabel = computed(() => {
  if (props.trip.my_role === 'EDITOR') return 'Cộng tác viên';
  if (props.trip.my_role === 'VIEWER') return 'Người xem';
  return '';
});
const members = computed(() => props.trip.members_count ?? props.trip.members);

const onViewDetail = () => {
  if (props.trip.id) {
    router.push(`/planner/${props.trip.id}`);
  }
  emit('view-detail', props.trip);
};

const onEdit = () => {
  menuOpen.value = false;
  emit('edit', props.trip);
};

const onDelete = () => {
  menuOpen.value = false;
  emit('delete', props.trip);
};
</script>

<template>
  <article class="trip-card">
    <div class="trip-image-wrap">
      <img class="trip-image" :src="cover" :alt="trip.title" />
      <button v-if="canManage" class="more-button" type="button" :aria-label="`Thao tác cho ${trip.title}`" :aria-expanded="menuOpen" @click.stop="menuOpen = !menuOpen">
        ...
      </button>
      <div v-if="menuOpen && canManage" class="card-menu" @keydown.escape.stop="closeMenu" @click.stop>
        <button type="button" @click="onViewDetail">Xem chi tiết</button>
        <button type="button" @click="onEdit">Chỉnh sửa chuyến đi</button>
        <button type="button" class="delete-btn" @click="onDelete">Xóa chuyến đi</button>
      </div>
    </div>

    <div class="trip-content">
      <h2>{{ trip.title }}</h2>
      <div class="trip-facts">
        <span v-if="dateRange"><img :src="img('icon_calendar.png')" alt="" />{{ dateRange }}<template v-if="duration"> ({{ duration }})</template></span>
        <span v-if="members != null"><img :src="img('icon_members.png')" alt="" />{{ members }} Thành viên</span>
        <span v-if="displayLocation" class="location"><img :src="img('icon_location.svg')" alt="" />{{ displayLocation }}</span>
      </div>

      <p class="author">Bởi {{ displayAuthor }}</p>
      <div class="tags">
        <span v-if="trip.status" class="tag blue">{{ trip.status }}</span>
        <span v-if="trip.secondary" class="tag" :class="{ saved: trip.secondary === 'Đã lưu', invited: trip.secondary === 'Được mời', owned: trip.secondary === 'Của tôi' }">
          {{ trip.secondary === 'Được mời' ? collaboratorLabel || trip.secondary : trip.secondary }}
        </span>
      </div>
      <button class="detail-button" type="button" @click="onViewDetail">Xem chi tiết</button>
    </div>
  </article>
</template>

<style scoped>
.trip-card { min-width: 0; border-radius: 18px; background: rgb(255 255 255 / 85%); box-shadow: 0 0 5px rgb(0 0 0 / 25%); font-family: 'Be Vietnam Pro', sans-serif; }
.trip-image-wrap { position: relative; height: 162px; margin: 13px 12px 0; }
.trip-image { display: block; width: 100%; height: 100%; border-radius: 10px; object-fit: cover; }
.more-button { position: absolute; top: 6px; right: 6px; display: grid; width: 35px; height: 35px; place-items: center; border: 0; border-radius: 8px; background: #fff; font-size: 18px; font-weight: 900; letter-spacing: 1px; line-height: 1; cursor: pointer; }
.card-menu { position: absolute; z-index: 8; top: 45px; right: 6px; width: 180px; overflow: hidden; border: 1px solid rgb(0 0 0 / 10%); border-radius: 10px; background: #fff; box-shadow: 0 5px 18px rgb(0 0 0 / 16%); font-size: 13px; font-weight: 500; }
.card-menu button { display: block; width: 100%; border: 0; padding: 10px 14px; background: #fff; text-align: left; cursor: pointer; transition: background 120ms ease; }
.card-menu button:hover { background: #eef8fd; }
.card-menu button.delete-btn { color: #dc2626; font-weight: 600; border-top: 1px solid #f1f5f9; }
.card-menu button.delete-btn:hover { background: #fef2f2; }
.trip-content { padding: 12px 13px; }
.trip-content h2 { margin: 0 0 4px; font-size: 20px; font-weight: 700; }
.trip-facts { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 190px), 1fr)); row-gap: 4px; color: #757d6f; font-size: 12px; }
.trip-facts span { display: flex; align-items: center; min-width: 0; }
.trip-facts img { width: 20px; height: 20px; margin-right: 6px; object-fit: contain; }
.trip-facts .location { grid-column: 1 / -1; }
.author { margin: 16px 3px 8px; font-size: 14px; font-weight: 500; }
.tags { display: flex; flex-wrap: wrap; gap: 7px; margin: 0 2px 9px; }
.tag { display: inline-flex; align-items: center; height: 29px; padding: 0 14px; border-radius: 20px; font-size: 13px; font-weight: 500; white-space: nowrap; }
.tag.blue { background: rgb(107 195 242 / 36%); }
.tag.owned { background: rgb(255 145 0 / 55%); }
.tag.invited { background: #ccfbf1; color: #115e59; }
.tag.saved { background: rgb(244 65 96 / 33%); }
.detail-button { width: 100%; height: 35px; border: 0; border-radius: 10px; background: rgb(107 195 242 / 36%); color: rgb(0 0 0 / 67%); font-size: 14px; font-weight: 600; cursor: pointer; }
</style>
