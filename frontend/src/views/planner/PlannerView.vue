<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { usePlannerStore } from '@/stores/plannerStore';
import { getTripById, deleteTrip } from '@/services/trip.service';
import { placeService } from '@/services/place.service';
import { apiErrorMessage } from '@/services/api-error';
import PlaceSearchPanel from '@/components/planner/PlaceSearchPanel.vue';
import DayColumn from '@/components/planner/DayColumn.vue';
import PlannerMap from '@/components/map/PlannerMap.vue';
import PlaceDetailDrawer from '@/components/planner/PlaceDetailDrawer.vue';
import EditPlaceModal from '@/components/planner/EditPlaceModal.vue';
import InviteShareModal from '@/components/planner/InviteShareModal.vue';
import TripPdfExportModal from '@/components/planner/TripPdfExportModal.vue';
import {
  Plus,
  FileText,
  UserPlus,
  PanelLeftOpen,
  PanelRightOpen,
  ArrowLeft,
  Trash2,
  Eye,
  Loader2,
  AlertTriangle,
  MoreVertical,
} from 'lucide-vue-next';

const route = useRoute();
const router = useRouter();
const plannerStore = usePlannerStore();
const workspaceRef = ref<HTMLElement | null>(null);

const isLoadingTrip = ref(false);
const loadError = ref('');
const isAddingDay = ref(false);
const isInviteModalOpen = ref(false);
const isPdfModalOpen = ref(false);
const isMoreMenuOpen = ref(false);
const moreMenuRef = ref<HTMLElement | null>(null);

const handleOutsideMoreClick = (e: MouseEvent) => {
  if (isMoreMenuOpen.value && moreMenuRef.value && !moreMenuRef.value.contains(e.target as Node)) {
    isMoreMenuOpen.value = false;
  }
};

const handleKeydownMore = (e: KeyboardEvent) => {
  if (e.key === 'Escape') {
    isMoreMenuOpen.value = false;
  }
};

onMounted(() => {
  document.addEventListener('click', handleOutsideMoreClick);
  document.addEventListener('keydown', handleKeydownMore);
});

onBeforeUnmount(() => {
  document.removeEventListener('click', handleOutsideMoreClick);
  document.removeEventListener('keydown', handleKeydownMore);
});

const formatDate = (d?: string) => {
  if (!d) return '';
  try {
    return new Date(d).toLocaleDateString('vi-VN');
  } catch {
    return d;
  }
};

const tripDestination = computed(() => plannerStore.tripDestination);
const tripDateRange = computed(() => {
  if (plannerStore.tripStartDate && plannerStore.tripEndDate) {
    return `${formatDate(plannerStore.tripStartDate)} - ${formatDate(plannerStore.tripEndDate)}`;
  }
  return '';
});

const roleBadge = computed(() => {
  if (plannerStore.isDemoTrip || plannerStore.currentUserRole === 'OWNER') return null;
  if (plannerStore.currentUserRole === 'EDITOR') {
    return { label: 'Chỉnh sửa', cls: 'bg-blue-50 text-brand-blue border-blue-200' };
  }
  if (plannerStore.currentUserRole === 'VIEWER') {
    return { label: 'Chỉ xem', cls: 'bg-slate-100 text-slate-600 border-slate-200' };
  }
  return { label: 'Xem công khai', cls: 'bg-slate-100 text-slate-600 border-slate-200' };
});

const loadTripData = async (rawId: unknown) => {
  const id = typeof rawId === 'string' ? rawId : '';
  loadError.value = '';
  if (!id || id === 'demo-trip-1') {
    plannerStore.loadDemoData();
    return;
  }

  isLoadingTrip.value = true;
  try {
    const [tripRes, itineraryRes] = await Promise.allSettled([
      getTripById(id),
      placeService.getTripItinerary(id),
    ]);

    const tripData = tripRes.status === 'fulfilled' ? ((tripRes.value as any)?.data || tripRes.value) : null;
    const itineraryData = itineraryRes.status === 'fulfilled' ? ((itineraryRes.value as any)?.data || itineraryRes.value) : null;

    if (tripData) {
      plannerStore.initTrip(tripData, itineraryData);
    } else if (itineraryData?.trip) {
      plannerStore.initTrip(itineraryData.trip, itineraryData);
    } else {
      const reason = tripRes.status === 'rejected'
        ? tripRes.reason
        : itineraryRes.status === 'rejected'
          ? itineraryRes.reason
          : null;
      loadError.value = apiErrorMessage(reason, 'Bạn không có quyền xem hoặc chuyến đi không tồn tại.');
    }
  } catch (err) {
    loadError.value = apiErrorMessage(err, 'Lỗi khi tải dữ liệu chuyến đi.');
  } finally {
    isLoadingTrip.value = false;
  }
};

watch(
  () => route.params.id,
  (newId) => {
    void loadTripData(newId);
  },
  { immediate: true },
);

// Panel Collapsible States
const isSearchPanelOpen = ref(true);
const isMapPanelOpen = ref(true);

// Dynamic Width Percentage for Right Map Panel
const mapPanelWidthPercent = ref(45); // in %
const isDraggingRight = ref(false);

// Dynamic Width for Left Search Panel
const searchPanelWidthPx = ref(320); // in px
const isDraggingLeft = ref(false);

const toggleSearchPanel = () => {
  isSearchPanelOpen.value = !isSearchPanelOpen.value;
};

const toggleMapPanel = () => {
  isMapPanelOpen.value = !isMapPanelOpen.value;
};

const handleAddDay = async () => {
  if (plannerStore.isReadOnly || isAddingDay.value) return;
  isAddingDay.value = true;
  try {
    await plannerStore.addDay();
  } catch (err) {
    window.alert(apiErrorMessage(err, 'Không thể thêm ngày mới vào chuyến đi.'));
  } finally {
    isAddingDay.value = false;
  }
};

const handleDeleteTrip = async () => {
  isMoreMenuOpen.value = false;
  if (!plannerStore.isOwner) return;
  const id = plannerStore.tripId;
  if (!id || id === 'demo-trip-1') {
    alert('Không thể xóa chuyến đi mẫu.');
    return;
  }
  const isConfirmed = window.confirm(`Bạn có chắc chắn muốn xóa chuyến đi "${plannerStore.tripTitle}" không? Hành động này không thể hoàn tác.`);
  if (!isConfirmed) return;

  try {
    await deleteTrip(id);
    router.push('/trips');
  } catch (err: any) {
    alert(err?.message || 'Không thể xóa chuyến đi.');
  }
};

// ─── Left Search Panel Resizable Dragging Logic ─────────────────────────────
const startDragLeft = (e: MouseEvent) => {
  e.preventDefault();
  isDraggingLeft.value = true;
  document.addEventListener('mousemove', onDragLeft);
  document.addEventListener('mouseup', stopDragLeft);
};

const onDragLeft = (e: MouseEvent) => {
  if (!isDraggingLeft.value || !workspaceRef.value) return;
  const containerRect = workspaceRef.value.getBoundingClientRect();
  const newWidthPx = e.clientX - containerRect.left;
  // Bound search panel width between 240px and 560px
  searchPanelWidthPx.value = Math.max(240, Math.min(560, newWidthPx));
};

const stopDragLeft = () => {
  isDraggingLeft.value = false;
  document.removeEventListener('mousemove', onDragLeft);
  document.removeEventListener('mouseup', stopDragLeft);
};

// ─── Mapbox Map Resizable Handle Dragging Logic ─────────────────────────────
const startDragRight = (e: MouseEvent) => {
  e.preventDefault();
  isDraggingRight.value = true;
  document.addEventListener('mousemove', onDragRight);
  document.addEventListener('mouseup', stopDragRight);
};

const onDragRight = (e: MouseEvent) => {
  if (!isDraggingRight.value || !workspaceRef.value) return;
  const containerRect = workspaceRef.value.getBoundingClientRect();
  const rightEdge = containerRect.right;
  const newWidthPx = rightEdge - e.clientX;
  const newPercent = (newWidthPx / containerRect.width) * 100;
  // Bound map width between 20% and 70%
  mapPanelWidthPercent.value = Math.max(20, Math.min(70, newPercent));
};

const stopDragRight = () => {
  isDraggingRight.value = false;
  document.removeEventListener('mousemove', onDragRight);
  document.removeEventListener('mouseup', stopDragRight);
};
</script>

<template>
  <div class="flex-1 flex flex-col h-full w-full overflow-hidden bg-slate-50/50">
    <!-- Top Bar: Compact Trip Context & Grouped Action Controls -->
    <div class="h-14 bg-white border-b border-slate-200/80 px-3 sm:px-4 flex items-center justify-between gap-3 shadow-2xs z-20 flex-shrink-0">
      <!-- Left: Back Icon + Stacked Title & Metadata -->
      <div class="flex items-center gap-2.5 min-w-0 flex-1">
        <button
          type="button"
          class="w-8 h-8 rounded-xl border border-slate-200 bg-slate-50 hover:bg-slate-100 text-slate-600 hover:text-slate-900 flex items-center justify-center transition flex-shrink-0 cursor-pointer"
          title="Quay lại danh sách chuyến đi"
          aria-label="Quay lại danh sách chuyến đi"
          @click="router.push('/trips')"
        >
          <ArrowLeft class="w-4 h-4" />
        </button>

        <div class="min-w-0 flex-1">
          <div class="flex items-center gap-2 min-w-0">
            <h1 class="text-sm font-black text-slate-900 truncate">
              {{ plannerStore.tripTitle }}
            </h1>
            <span
              v-if="roleBadge"
              :class="['hidden sm:inline-flex items-center gap-1 px-2 py-0.5 rounded-full font-bold text-[10px] border whitespace-nowrap flex-shrink-0', roleBadge.cls]"
            >
              <Eye v-if="plannerStore.isReadOnly" class="w-2.5 h-2.5" />
              <span>{{ roleBadge.label }}</span>
            </span>
          </div>
          <p class="text-[11px] text-slate-500 font-medium truncate">
            <span>{{ tripDateRange || 'Chưa đặt ngày' }}</span>
            <span> · {{ plannerStore.days.length }} ngày</span>
            <span v-if="tripDestination"> · {{ tripDestination }}</span>
          </p>
        </div>
      </div>

      <!-- Right: Action Buttons + More Menu -->
      <div class="flex items-center gap-1.5 flex-shrink-0">

        <button
          v-if="plannerStore.isMember"
          type="button"
          class="flex items-center gap-1.5 px-2.5 sm:px-3 py-1.5 rounded-xl bg-slate-100 hover:bg-slate-200/80 text-slate-700 font-bold text-xs transition cursor-pointer whitespace-nowrap flex-shrink-0"
          title="Chia sẻ & xem thành viên nhóm"
          @click="isInviteModalOpen = true"
        >
          <UserPlus class="w-3.5 h-3.5" />
          <span class="hidden md:inline">Mời nhóm</span>
        </button>

        <button
          type="button"
          class="flex items-center gap-1.5 px-2.5 sm:px-3 py-1.5 rounded-xl bg-slate-100 hover:bg-slate-200/80 text-slate-700 font-bold text-xs transition cursor-pointer whitespace-nowrap flex-shrink-0"
          title="Xuất cẩm nang PDF A4"
          @click="isPdfModalOpen = true"
        >
          <FileText class="w-3.5 h-3.5" />
          <span class="hidden md:inline">Xuất PDF</span>
        </button>

        <button
          v-if="!plannerStore.isReadOnly"
          type="button"
          :disabled="isAddingDay"
          class="flex items-center gap-1 px-3 py-1.5 rounded-xl bg-brand-blue hover:bg-blue-600 disabled:opacity-60 text-white font-bold text-xs shadow-sm transition cursor-pointer whitespace-nowrap flex-shrink-0"
          @click="handleAddDay"
        >
          <Loader2 v-if="isAddingDay" class="w-3.5 h-3.5 animate-spin" />
          <Plus v-else class="w-3.5 h-3.5" />
          <span>Thêm Ngày</span>
        </button>

        <!-- Overflow Menu (Owner-only destructive actions) -->
        <div
          v-if="plannerStore.isOwner && !plannerStore.isDemoTrip"
          ref="moreMenuRef"
          class="relative flex-shrink-0"
        >
          <button
            type="button"
            class="w-8 h-8 rounded-xl border border-slate-200 bg-white hover:bg-slate-100 text-slate-600 flex items-center justify-center transition cursor-pointer"
            title="Tùy chọn khác"
            aria-label="Tùy chọn khác"
            :aria-expanded="isMoreMenuOpen"
            @click.stop="isMoreMenuOpen = !isMoreMenuOpen"
          >
            <MoreVertical class="w-4 h-4" />
          </button>

          <div
            v-if="isMoreMenuOpen"
            class="absolute right-0 mt-1.5 w-44 bg-white rounded-2xl shadow-xl border border-slate-200/80 py-1 z-50"
          >
            <button
              type="button"
              class="w-full px-3.5 py-2 text-left text-xs font-bold text-red-600 hover:bg-red-50 flex items-center gap-2 transition cursor-pointer"
              @click="handleDeleteTrip"
            >
              <Trash2 class="w-3.5 h-3.5" />
              <span>Xóa chuyến đi</span>
            </button>
          </div>
        </div>
      </div>
    </div>

    <!-- Loading / Access Error Banner -->
    <div v-if="isLoadingTrip" class="flex-1 flex items-center justify-center p-8 text-slate-500 gap-2 text-sm font-semibold">
      <Loader2 class="w-5 h-5 animate-spin text-brand-blue" />
      <span>Đang tải lịch trình chuyến đi...</span>
    </div>

    <div v-else-if="loadError" class="flex-1 flex flex-col items-center justify-center p-8 text-center gap-3">
      <div class="w-12 h-12 rounded-2xl bg-red-50 text-red-500 flex items-center justify-center border border-red-200">
        <AlertTriangle class="w-6 h-6" />
      </div>
      <p class="text-sm font-bold text-slate-800">{{ loadError }}</p>
      <button
        type="button"
        class="px-4 py-2 rounded-full bg-brand-blue text-white text-xs font-bold hover:bg-blue-600 transition cursor-pointer"
        @click="router.push('/trips')"
      >
        Quay lại danh sách chuyến đi
      </button>
    </div>

    <!-- Main Workspace Layout -->
    <div
      v-else
      ref="workspaceRef"
      :class="[
        'flex-1 flex min-h-0 w-full overflow-hidden relative',
        isDraggingLeft || isDraggingRight ? 'cursor-col-resize select-none' : '',
      ]"
    >
      <!-- 1. Left Resizable Column: Search Panel -->
      <div
        v-if="isSearchPanelOpen"
        class="h-full flex-shrink-0 relative overflow-hidden border-r border-slate-200/80"
        :style="{ width: `${searchPanelWidthPx}px` }"
      >
        <PlaceSearchPanel @close="toggleSearchPanel" />
      </div>

      <!-- Left Resizable Handle Bar -->
      <div
        v-if="isSearchPanelOpen"
        class="w-1.5 h-full cursor-col-resize bg-slate-200/60 hover:bg-brand-blue active:bg-blue-600 transition-colors flex items-center justify-center group z-30 flex-shrink-0"
        title="Kéo sang trái / phải để điều chỉnh độ rộng bảng tìm kiếm"
        @mousedown="startDragLeft"
      >
        <div class="w-0.5 h-8 bg-slate-400 group-hover:bg-white rounded-full"></div>
      </div>

      <!-- Collapsed Search Rail with Expand Button right in place -->
      <div
        v-else
        class="w-12 h-full flex-shrink-0 border-r border-slate-200/80 bg-white flex flex-col items-center pt-3.5 relative z-30"
      >
        <div class="relative group">
          <button
            type="button"
            class="w-8 h-8 rounded-xl bg-slate-100 hover:bg-blue-50 text-slate-700 hover:text-brand-blue flex items-center justify-center transition cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-blue"
            aria-label="Mở tìm kiếm"
            @click="toggleSearchPanel"
          >
            <PanelLeftOpen class="w-4 h-4" aria-hidden="true" />
          </button>
          <span
            role="tooltip"
            class="pointer-events-none absolute left-full top-1/2 -translate-y-1/2 ml-2.5 px-2.5 py-1.5 rounded-lg bg-slate-900 text-white text-xs font-semibold shadow-lg whitespace-nowrap opacity-0 -translate-x-1 group-hover:opacity-100 group-hover:translate-x-0 group-focus-within:opacity-100 group-focus-within:translate-x-0 transition-all duration-150"
          >
            Mở tìm kiếm
          </span>
        </div>
      </div>

      <!-- 2. Center Column: Horizontal Scrollable Days Canvas -->
      <div class="flex-1 min-w-0 bg-slate-100/40 overflow-x-auto overflow-y-hidden p-4 flex gap-4">
        <DayColumn
          v-for="day in plannerStore.days"
          :key="day.id"
          :day="day"
        />

        <!-- Button: Add Day Column -->
        <button
          v-if="!plannerStore.isReadOnly"
          type="button"
          :disabled="isAddingDay"
          class="w-72 flex-shrink-0 border-2 border-dashed border-slate-300 rounded-3xl h-full flex flex-col items-center justify-center text-slate-400 hover:border-brand-blue hover:text-brand-blue disabled:opacity-60 transition cursor-pointer p-6 bg-white/40 group"
          @click="handleAddDay"
        >
          <div class="w-12 h-12 rounded-full bg-white shadow-md flex items-center justify-center mb-2 group-hover:scale-110 transition">
            <Loader2 v-if="isAddingDay" class="w-6 h-6 text-brand-blue animate-spin" />
            <Plus v-else class="w-6 h-6 text-brand-blue" />
          </div>
          <span class="text-xs font-bold text-slate-700 group-hover:text-brand-blue">Thêm Ngày {{ plannerStore.days.length + 1 }}</span>
          <p class="text-[10px] text-slate-400 mt-1">Mở rộng thêm ngày cho lịch trình của bạn</p>
        </button>
      </div>

      <!-- Right Resizable Handle Bar for Mapbox Map -->
      <div
        v-if="isMapPanelOpen"
        class="w-1.5 h-full cursor-col-resize bg-slate-200/60 hover:bg-emerald-500 active:bg-emerald-600 transition-colors flex items-center justify-center group z-30 flex-shrink-0"
        title="Kéo sang trái / phải để điều chỉnh độ rộng bản đồ Mapbox"
        @mousedown="startDragRight"
      >
        <div class="w-0.5 h-8 bg-slate-400 group-hover:bg-white rounded-full"></div>
      </div>

      <!-- 3. Right Resizable Column: Sticky Map -->
      <div
        v-if="isMapPanelOpen"
        class="h-full flex-shrink-0 relative overflow-hidden"
        :style="{ width: `${mapPanelWidthPercent}%` }"
      >
        <PlannerMap @close="toggleMapPanel" />
      </div>

      <!-- Collapsed Map Rail with Expand Button right in place -->
      <div
        v-else
        class="w-12 h-full flex-shrink-0 border-l border-slate-200/80 bg-white flex flex-col items-center pt-3.5 relative z-30"
      >
        <div class="relative group">
          <button
            type="button"
            class="w-8 h-8 rounded-xl bg-slate-100 hover:bg-emerald-50 text-slate-700 hover:text-emerald-700 flex items-center justify-center transition cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-blue"
            aria-label="Xem bản đồ"
            @click="toggleMapPanel"
          >
            <PanelRightOpen class="w-4 h-4" aria-hidden="true" />
          </button>
          <span
            role="tooltip"
            class="pointer-events-none absolute right-full top-1/2 -translate-y-1/2 mr-2.5 px-2.5 py-1.5 rounded-lg bg-slate-900 text-white text-xs font-semibold shadow-lg whitespace-nowrap opacity-0 translate-x-1 group-hover:opacity-100 group-hover:translate-x-0 group-focus-within:opacity-100 group-focus-within:translate-x-0 transition-all duration-150"
          >
            Xem bản đồ
          </span>
        </div>
      </div>
    </div>

    <!-- 4. Wanderlog Place Detail Flyout Drawer -->
    <PlaceDetailDrawer
      :place="plannerStore.selectedDetailPlace"
      :is-open="plannerStore.isDetailDrawerOpen"
      @close="plannerStore.closePlaceDetail"
    />

    <!-- 5. Shared Edit Place Modal (supports photo URL/upload + notes) -->
    <EditPlaceModal />

    <!-- 5. Collab Invite & Share Modal -->
    <InviteShareModal
      :is-open="isInviteModalOpen"
      @close="isInviteModalOpen = false"
    />

    <!-- 6. A4 Travel Handbook PDF Preview & Print Modal -->
    <TripPdfExportModal
      :is-open="isPdfModalOpen"
      @close="isPdfModalOpen = false"
    />
  </div>
</template>
