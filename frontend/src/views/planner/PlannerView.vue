<script setup lang="ts">
import { formatTravelDates } from '@/utils/trip-date';
import AiPlanner from '@/components/trips/AiPlanner.vue'
import { computed, ref, onMounted, onUnmounted, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { usePlannerStore } from '@/stores/plannerStore';
import { useToastStore } from '@/stores/toast.store';
import { getTripById, deleteTrip } from '@/services/trip.service';
import { placeService } from '@/services/place.service';
import { exploreService } from '@/services/explore.service';
import PlaceSearchPanel from '@/components/planner/PlaceSearchPanel.vue';
import DayColumn from '@/components/planner/DayColumn.vue';
import PlannerMap from '@/components/map/AsyncPlannerMap';
import PlaceDetailDrawer from '@/components/planner/PlaceDetailDrawer.vue';
import InviteShareModal from '@/components/planner/InviteShareModal.vue';
import ChecklistDrawer from '@/components/planner/ChecklistDrawer.vue';
import { collabService } from '@/services/collab.service';
import { checklistService } from '@/services/checklist.service';
import { exportTripToPdf } from '@/utils/exportTripPdf';
import {
  CalendarDays,
  MapPin,
  Plus,
  FileText,
  UserPlus,
  Search,
  Map as MapIcon,
  ChevronRight,
  ChevronLeft,
  ArrowLeft,
  Trash2,
  Luggage,
  AlertCircle,
  X,
  Eye,
  Copy,
  Package,

} from 'lucide-vue-next';

const baseURL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:3000/api/v1';

const route = useRoute();
const router = useRouter();
const aiDialog=ref<HTMLDialogElement>()
const showAi=ref(false)
const plannerStore = usePlannerStore();
const toastStore = useToastStore();
const workspaceRef = ref<HTMLElement | null>(null);

const tripDestination = ref('');
const tripDateRange = computed(() => {
  const { tripStartDate, tripEndDate } = plannerStore;
  return tripStartDate && tripEndDate ? formatTravelDates(tripStartDate, tripEndDate) : '';
});
const liveConnected = ref(false);
const isCloningTrip = ref(false);

let tripEventSource: EventSource | null = null;
let syncVersion = 0;
let syncDebounceTimer: ReturnType<typeof setTimeout> | null = null;



const disconnectTripStream = () => {
  if (syncDebounceTimer) {
    clearTimeout(syncDebounceTimer);
    syncDebounceTimer = null;
  }
  if (tripEventSource) {
    tripEventSource.close();
    tripEventSource = null;
  }
  liveConnected.value = false;
};

// A collaborator can edit while a local save is in flight. Coalesce events,
// then read once writes have settled instead of ignoring every recent event.
const scheduleTripSync = (id: string, source: EventSource) => {
  if (syncDebounceTimer) clearTimeout(syncDebounceTimer);
  const version = ++syncVersion;
  const recentEdit = Date.now() - plannerStore.lastLocalMutationAt < 1500;
  syncDebounceTimer = setTimeout(async () => {
    syncDebounceTimer = null;
    if (source !== tripEventSource || plannerStore.tripId !== id) return;
    if (plannerStore.hasPendingWrites()) return scheduleTripSync(id, source);

    const before = plannerStore.lastLocalMutationAt;
    try {
      const fresh = plannerStore.myRole === 'VIEWER'
        ? await exploreService.getPublicTrip(id).catch(() => placeService.getTripItinerary(id))
        : await placeService.getTripItinerary(id);
      if (version !== syncVersion || source !== tripEventSource || plannerStore.tripId !== id || !fresh?.days) return;
      if (plannerStore.hasPendingWrites() || plannerStore.lastLocalMutationAt !== before) {
        return scheduleTripSync(id, source);
      }
      const active = plannerStore.activePlaceId;
      const saveError = plannerStore.lastError;
      plannerStore.initTrip(
        { ...(fresh.trip || fresh), id, my_role: plannerStore.myRole },
        { days: fresh.days, unassigned_places: fresh.unassigned_places || [] },
      );
      plannerStore.lastError = saveError;
      if (active && plannerStore.allMapPlaces.some(p => p.id === active)) {
        plannerStore.setActivePlace(active);
      }
      if (!recentEdit) toastStore.info('Lịch trình vừa được đồng bộ từ cộng tác viên.');
    } catch {
      // Keep the current itinerary on transient network errors.
    }
  }, 350);
};

const connectTripStream = (id: string) => {
  disconnectTripStream();
  const token = localStorage.getItem('access_token');
  if (!id || id === 'demo-trip-1' || !token || typeof EventSource === 'undefined') return;

  tripEventSource = new EventSource(
    `${baseURL}/trips/${id}/stream?token=${encodeURIComponent(token)}`,
  );

  tripEventSource.onopen = () => {
    liveConnected.value = true;
  };

  tripEventSource.onmessage = (event) => {
    try {
      const payload = JSON.parse(event.data);
      if (payload?.type !== 'trip_update') return;
      if (tripEventSource === event.currentTarget && tripEventSource) {
        scheduleTripSync(id, tripEventSource);
      }
    } catch {
      // Ignore heartbeat ping
    }
  };

  tripEventSource.onerror = () => {
    liveConnected.value = false;
  };
};

const loadTripData = async (id: string) => {
  disconnectTripStream();
  if (!id || id === 'demo-trip-1') {
    plannerStore.loadDemoData();
    tripDestination.value = plannerStore.tripDestination;
    return;
  }

  try {
    const [tripRes, itineraryRes] = await Promise.allSettled([
      getTripById(id),
      placeService.getTripItinerary(id),
    ]);

    const tripData = tripRes.status === 'fulfilled' ? ((tripRes.value as any)?.data || tripRes.value) : null;
    const itineraryData = itineraryRes.status === 'fulfilled' ? ((itineraryRes.value as any)?.data || itineraryRes.value) : null;

    if (itineraryData) {
      const meta = tripData || itineraryData.trip || {};
      plannerStore.initTrip(meta, itineraryData);
      tripDestination.value = meta.destination || '';
      connectTripStream(id);
      return;
    }

    // Fallback for bookmarked/public trips where user is not a TripMember (itinerary returns 403)
    const publicTrip = await exploreService.getPublicTrip(id);
    if (publicTrip) {
      plannerStore.initTrip(
        { ...publicTrip, my_role: 'VIEWER' },
        { days: publicTrip.days || [], unassigned_places: publicTrip.unassigned_places || [] },
      );
      tripDestination.value = publicTrip.destination || '';
      connectTripStream(id);
    } else if (tripData) {
      plannerStore.initTrip(tripData, null);
      tripDestination.value = tripData.destination || '';
    }
  } catch (err) {
    console.error('Lỗi khi tải dữ liệu chuyến đi:', err);
  }
};

onMounted(() => {
  loadTripData(route.params.id as string);
});

watch(
  () => route.params.id,
  (newId) => {
    if (typeof newId === 'string') {
      loadTripData(newId);
    }
  },
);

onUnmounted(() => {
  disconnectTripStream();
});

// Panel Collapsible States
// Small screens can fit one workspace panel at a time.
const narrowScreen = window.matchMedia('(max-width: 1023px)');
const isSearchPanelOpen = ref(!narrowScreen.matches);
const isMapPanelOpen = ref(!narrowScreen.matches);
const resizePanels = () => {
  isSearchPanelOpen.value = !narrowScreen.matches;
  isMapPanelOpen.value = !narrowScreen.matches;
};
onMounted(() => narrowScreen.addEventListener('change', resizePanels));
onUnmounted(() => narrowScreen.removeEventListener('change', resizePanels));

// Dynamic Width Percentage for Right Map Panel
const mapPanelWidthPercent = ref(40); // in %
const isDraggingRight = ref(false);

// Dynamic Width for Left Search Panel
const searchPanelWidthPx = ref(320); // in px
const isDraggingLeft = ref(false);

const toggleSearchPanel = () => {
  if (narrowScreen.matches) isMapPanelOpen.value = false;
  isSearchPanelOpen.value = !isSearchPanelOpen.value;
};

const toggleMapPanel = () => {
  if (narrowScreen.matches) isSearchPanelOpen.value = false;
  isMapPanelOpen.value = !isMapPanelOpen.value;
};

const showInviteModal = ref(false);
const showChecklistDrawer = ref(false);
const isExportingPdf = ref(false);

const isAddingDay = ref(false);
const handleAddDay = async () => {
  if (isAddingDay.value) return;
  isAddingDay.value = true;
  try {
    await plannerStore.addDay();
  } finally {
    isAddingDay.value = false;
  }
};

const handleExportPdf = async () => {
  if (isExportingPdf.value) return;
  isExportingPdf.value = true;
  try {
    let memberNames: string[] = [];
    let checklists: Array<{ item_name: string; category?: string | null; is_checked: boolean }> = [];

    if (plannerStore.tripId && plannerStore.tripId !== 'demo-trip-1') {
      const [mRes, cRes] = await Promise.allSettled([
        collabService.getMembers(plannerStore.tripId),
        checklistService.getChecklists(plannerStore.tripId),
      ]);
      if (mRes.status === 'fulfilled' && mRes.value) {
        if (mRes.value.owner?.full_name) memberNames.push(`${mRes.value.owner.full_name} (Chủ chuyến)`);
        for (const m of mRes.value.members || []) {
          if (m.user_id && m.user_id === mRes.value.owner?.id) continue;
          if (m.user?.full_name) memberNames.push(`${m.user.full_name} (${m.role === 'EDITOR' ? 'Chỉnh sửa' : 'Chỉ xem'})`);
        }
      }
      if (cRes.status === 'fulfilled' && Array.isArray(cRes.value)) {
        checklists = cRes.value;
      }
    }

    exportTripToPdf({
      title: plannerStore.tripTitle || 'Lịch trình chuyến đi',
      destination: plannerStore.tripDestination || tripDestination.value || 'Việt Nam',
      description: plannerStore.tripDescription,
      startDate: plannerStore.tripStartDate,
      endDate: plannerStore.tripEndDate,
      coverImage: plannerStore.tripCoverImage,
      members: memberNames,
      days: plannerStore.days,
      checklists,
    });
  } finally {
    isExportingPdf.value = false;
  }
};

const handleCloneReadOnlyTrip = async () => {
  if (!plannerStore.tripId || plannerStore.tripId === 'demo-trip-1' || isCloningTrip.value) return;
  isCloningTrip.value = true;
  try {
    const cloned = await exploreService.cloneTrip(plannerStore.tripId);
    toastStore.success('Đã nhân bản lịch trình về Chuyến đi của tôi!');
    if (cloned?.id) {
      router.push(`/planner/${cloned.id}`);
    }
  } catch (err: any) {
    toastStore.error(err?.message || 'Không thể nhân bản lịch trình này.');
  } finally {
    isCloningTrip.value = false;
  }
};

const handleDeleteTrip = async () => {
  const id = plannerStore.tripId;
  if (!id || id === 'demo-trip-1') {
    toastStore.warning('Không thể xóa chuyến đi mẫu.');
    return;
  }
  const isConfirmed = window.confirm(`Bạn có chắc chắn muốn xóa chuyến đi "${plannerStore.tripTitle}" không? Hành động này không thể hoàn tác.`);
  if (!isConfirmed) return;

  try {
    await deleteTrip(id);
    toastStore.success(`Đã xóa chuyến đi "${plannerStore.tripTitle}".`);
    router.push('/trips');
  } catch (err: any) {
    toastStore.error(err?.message || 'Không thể xóa chuyến đi.');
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
  <Teleport to="body">
    <dialog ref="aiDialog" class="m-auto w-[min(94vw,700px)] max-h-[90dvh] rounded-3xl bg-white backdrop:bg-slate-900/40" @close="showAi=false">
      <div class="flex items-center justify-between px-6 pt-5 font-bold text-xl text-slate-900">
        <h2>Trợ lý AI</h2>
        <button type="button" aria-label="Đóng" class="cursor-pointer text-xl" @click="aiDialog?.close()">×</button>
      </div>
      <AiPlanner v-if="showAi" :key="plannerStore.tripId" :source-trip-id="plannerStore.tripId" :destination="plannerStore.tripDestination" :start="plannerStore.tripStartDate" :days="plannerStore.days.length" @close="aiDialog?.close()" />
    </dialog>
  </Teleport>
  <div class="flex-1 flex flex-col h-full w-full overflow-hidden bg-slate-50/50">
    <!-- Top Bar: Trip Info & Action Controls -->
    <div class="planner-tools min-h-14 py-2 max-lg:flex-col max-lg:!items-stretch bg-white/95 backdrop-blur-md border-b border-slate-200/80 px-4 flex items-center justify-between gap-3 shadow-2xs z-20 flex-shrink-0">
      <!-- Left: Navigation, Pool Toggle & Compact 2-Line Trip Metadata -->
      <div class="flex items-center gap-2.5 min-w-0">
        <!-- Back button to trips list -->
        <button
          type="button"
          class="h-8 px-2.5 rounded-xl border border-slate-200 bg-slate-50 hover:bg-slate-100 text-slate-700 text-xs font-bold flex items-center gap-1.5 transition shadow-2xs flex-shrink-0 cursor-pointer"
          title="Quay lại danh sách chuyến đi"
          @click="router.push('/trips')"
        >
          <ArrowLeft class="w-3.5 h-3.5" />
          <span class="hidden sm:inline">Chuyến đi</span>
        </button>

        <!-- Toggle Search & Unassigned Pool Button -->
        <button
          v-if="!plannerStore.isReadOnly"
          :class="[
            'h-8 px-2.5 rounded-xl border text-xs font-bold flex items-center gap-1.5 transition shadow-2xs flex-shrink-0 cursor-pointer',
            isSearchPanelOpen
              ? 'bg-blue-50 text-brand-blue border-blue-200 ring-2 ring-brand-blue/15'
              : 'bg-slate-100 text-slate-600 border-slate-200 hover:bg-slate-200',
          ]"
          :title="isSearchPanelOpen ? 'Ẩn tìm kiếm & kho lưu tạm' : 'Mở tìm kiếm & kho lưu tạm'"
          :aria-pressed="isSearchPanelOpen"
          @click="toggleSearchPanel"
        >
          <Package class="w-3.5 h-3.5 text-emerald-600" />
          <span class="hidden md:inline">Kho tạm ({{ plannerStore.unassignedPlaces.length }})</span>
          <Search class="w-3 h-3 opacity-70" />
        </button>

        <div class="trip-identity min-w-0 pl-1 space-y-1">
          <div class="flex items-center gap-2">
            <h1 :title="plannerStore.tripTitle" class="text-base sm:text-lg leading-tight font-bold tracking-tight text-slate-900 truncate max-w-full lg:max-w-xs">
              {{ plannerStore.tripTitle || 'Lịch trình chuyến đi' }}
            </h1>
            <span
              v-if="liveConnected"
              class="live-tag hidden xl:inline-flex items-center gap-1.5 text-teal-700 text-xs font-medium flex-shrink-0"
              title="Đang đồng bộ trực tiếp với cộng tác viên"
            >
              <span class="w-1.5 h-1.5 rounded-full bg-emerald-500"></span>
              <span>Trực tiếp</span>
            </span>
            <span
              v-if="plannerStore.isReadOnly"
              class="px-2 py-0.5 rounded-full bg-amber-50 text-amber-800 border border-amber-200 text-xs font-bold inline-flex items-center gap-1 flex-shrink-0"
              title="Bạn đang xem ở chế độ chỉ đọc (Viewer)"
            >
              <Eye class="w-3 h-3" />
              <span>Chỉ xem</span>
            </span>
          </div>
          <div class="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-slate-600 font-medium">
            <span class="inline-flex min-w-0 items-center gap-1 text-teal-700 font-semibold">
              <MapPin class="w-3.5 h-3.5 shrink-0" />
              <span class="truncate">{{ tripDestination || 'Việt Nam' }}</span>
            </span>
            <span class="hidden sm:block h-3 border-l border-slate-300"></span>
            <span class="inline-flex shrink-0 items-center gap-1">
              <CalendarDays class="w-3.5 h-3.5 text-slate-500" />
              {{ tripDateRange || 'Chưa chọn ngày' }}
              <span v-if="plannerStore.days.length" class="hidden sm:inline">· {{ plannerStore.days.length }} ngày</span>
            </span>
          </div>
        </div>
      </div>

      <!-- Right: Map Toggle & Action Buttons -->
      <div class="flex items-center gap-1.5 flex-shrink-0 max-lg:justify-between max-lg:flex-wrap">
        <button
          :class="[
            'h-8 px-3 rounded-full border text-xs font-bold flex items-center gap-1.5 transition shadow-2xs cursor-pointer',
            isMapPanelOpen
              ? 'bg-emerald-50 text-emerald-700 border-emerald-200 ring-2 ring-emerald-500/15'
              : 'bg-slate-100 text-slate-600 border-slate-200 hover:bg-slate-200',
          ]"
          :title="isMapPanelOpen ? 'Ẩn bản đồ' : 'Hiện bản đồ'"
          :aria-pressed="isMapPanelOpen"
          @click="toggleMapPanel"
        >
          <MapIcon class="w-3.5 h-3.5 text-emerald-600" />
          <span class="hidden lg:inline">{{ isMapPanelOpen ? 'Ẩn bản đồ' : 'Hiện bản đồ' }}</span>
        </button>

        <button
          type="button"
          class="h-8 flex items-center gap-1.5 px-3 rounded-full bg-slate-100 hover:bg-slate-200 text-slate-700 font-bold text-xs transition cursor-pointer"
          title="Checklist hành lý chuẩn bị"
          @click="showChecklistDrawer = true"
        >
          <Luggage class="w-3.5 h-3.5 text-teal-600" />
          <span class="hidden md:inline">Hành lý</span>
        </button>

        <button v-if="plannerStore.isOwner && plannerStore.tripId && plannerStore.tripId !== 'demo-trip-1'"
          class="h-8 px-3 rounded-full bg-teal-50 text-teal-800 font-bold text-xs cursor-pointer whitespace-nowrap"
          @click="showAi=true;aiDialog?.showModal()">Trợ lý AI</button>
        <button
          v-if="plannerStore.isOwner"
          type="button"
          class="h-8 flex items-center gap-1.5 px-3 rounded-full bg-slate-100 hover:bg-slate-200 text-slate-700 font-bold text-xs transition cursor-pointer"
          title="Mời bạn bè & Phân quyền nhóm"
          @click="showInviteModal = true"
        >
          <UserPlus class="w-3.5 h-3.5" />
          <span class="hidden md:inline">Mời nhóm</span>
        </button>

        <button
          type="button"
          :disabled="isExportingPdf"
          class="h-8 flex items-center gap-1.5 px-3 rounded-full bg-slate-100 hover:bg-slate-200 text-slate-700 font-bold text-xs transition cursor-pointer disabled:opacity-60"
          title="Xuất cẩm nang PDF A4"
          @click="handleExportPdf"
        >
          <FileText class="w-3.5 h-3.5" />
          <span class="hidden xl:inline">Xuất PDF</span>
        </button>

        <button
          v-if="plannerStore.isReadOnly && plannerStore.tripId && plannerStore.tripId !== 'demo-trip-1'"
          type="button"
          :disabled="isCloningTrip"
          class="h-8 flex items-center gap-1.5 px-3.5 rounded-full bg-teal-600 hover:bg-teal-700 text-white font-bold text-xs shadow-sm transition cursor-pointer disabled:opacity-60"
          @click="handleCloneReadOnlyTrip"
        >
          <Copy class="w-3.5 h-3.5" />
          <span>{{ isCloningTrip ? 'Đang sao chép...' : 'Dùng lịch trình này' }}</span>
        </button>

        <button
          v-if="!plannerStore.isReadOnly"
          type="button"
          class="h-8 flex items-center gap-1.5 px-3.5 rounded-full bg-brand-blue hover:bg-blue-600 text-white font-bold text-xs shadow-sm transition cursor-pointer"
          :disabled="isAddingDay"
          :aria-busy="isAddingDay"
          @click="handleAddDay"
        >
          <Plus class="w-3.5 h-3.5" />
          <span>Thêm ngày</span>
        </button>

        <button
          v-if="plannerStore.isOwner"
          type="button"
          class="w-8 h-8 rounded-full bg-rose-50 hover:bg-rose-100 text-rose-600 flex items-center justify-center transition border border-rose-200/80 cursor-pointer"
          title="Xóa chuyến đi này"
          aria-label="Xóa chuyến đi này"
          @click="handleDeleteTrip"
        >
          <Trash2 class="w-3.5 h-3.5" />
        </button>
      </div>
    </div>

    <!-- Error Banner for Optimistic UI rollback -->
    <div
      v-if="plannerStore.lastError"
      class="bg-rose-50 border-b border-rose-200 px-5 py-2 flex items-center justify-between text-xs text-rose-700 font-semibold z-20"
    >
      <div class="flex items-center gap-2">
        <AlertCircle class="w-4 h-4 flex-shrink-0 text-rose-600" />
        <span>{{ plannerStore.lastError }}</span>
      </div>
      <button type="button" class="p-1 hover:bg-rose-100 rounded-lg cursor-pointer" @click="plannerStore.clearError">
        <X class="w-3.5 h-3.5" />
      </button>
    </div>

    <!-- Main Workspace Layout -->
    <div
      ref="workspaceRef"
      :class="[
        'flex-1 flex min-h-0 w-full overflow-hidden relative',
        isDraggingLeft || isDraggingRight ? 'cursor-col-resize select-none' : '',
      ]"
    >
      <!-- 1. Left Resizable Column: Search & Unassigned Pool -->
      <div
        v-if="isSearchPanelOpen && !plannerStore.isReadOnly"
        class="max-lg:!w-full h-full flex-shrink-0 relative overflow-hidden border-r border-slate-200/80"
        :style="{ width: `${searchPanelWidthPx}px` }"
      >
        <PlaceSearchPanel />
      </div>

      <!-- Left Resizable Handle Bar -->
      <div
        v-if="isSearchPanelOpen && !plannerStore.isReadOnly"
        class="max-lg:hidden w-1.5 h-full cursor-col-resize bg-slate-200/60 hover:bg-brand-blue active:bg-blue-600 transition-colors flex items-center justify-center group z-30 flex-shrink-0"
        title="Kéo sang trái / phải để điều chỉnh độ rộng bảng tìm kiếm"
        @mousedown="startDragLeft"
      >
        <div class="w-0.5 h-8 bg-slate-400 group-hover:bg-white rounded-full"></div>
      </div>

      <!-- Floating Expand Button for Left Panel when closed -->
      <button
        v-if="!isSearchPanelOpen && !plannerStore.isReadOnly"
        class="max-lg:hidden absolute left-2 top-4 z-30 w-8 h-8 rounded-full bg-white shadow-lg border border-slate-200 flex items-center justify-center text-slate-600 hover:text-brand-blue transition"
        title="Mở bảng tìm kiếm"
        @click="toggleSearchPanel"
      >
        <ChevronRight class="w-4 h-4" />
      </button>

      <!-- 2. Center Column: Horizontal Scrollable Days Canvas -->
      <div  :class="{ 'max-lg:hidden': isMapPanelOpen || (isSearchPanelOpen && !plannerStore.isReadOnly) }"
        class="flex-1 min-w-0 bg-slate-100/40 overflow-x-auto overflow-y-hidden p-2 sm:p-4 flex gap-4">
        <DayColumn
          v-for="day in plannerStore.days"
          :key="day.id"
          :day="day"
        />

        <!-- Button: Add Day Column -->
        <button type="button"
          v-if="!plannerStore.isReadOnly"
          class="w-72 flex-shrink-0 border-2 border-dashed border-slate-300 rounded-3xl h-full flex flex-col items-center justify-center text-slate-400 hover:border-brand-blue hover:text-brand-blue transition cursor-pointer p-6 bg-white/40 group"
          :disabled="isAddingDay"
          :aria-busy="isAddingDay"
          @click="handleAddDay"
        >
          <span class="w-12 h-12 rounded-full bg-white shadow-md flex items-center justify-center mb-2 group-hover:scale-110 transition">
            <Plus class="w-6 h-6 text-brand-blue" />
          </span>
          <span class="text-xs font-bold text-slate-700 group-hover:text-brand-blue">Thêm ngày {{ plannerStore.days.length + 1 }}</span>
          <span class="text-xs text-slate-500 mt-1">Mở rộng thêm ngày cho lịch trình của bạn</span>
        </button>
      </div>

      <!-- Right Resizable Handle Bar for Mapbox Map -->
      <div
        v-if="isMapPanelOpen"
        class="max-lg:hidden w-1.5 h-full cursor-col-resize bg-slate-200/60 hover:bg-emerald-500 active:bg-emerald-600 transition-colors flex items-center justify-center group z-30 flex-shrink-0"
        title="Kéo sang trái / phải để điều chỉnh độ rộng bản đồ Mapbox"
        @mousedown="startDragRight"
      >
        <div class="w-0.5 h-8 bg-slate-400 group-hover:bg-white rounded-full"></div>
      </div>

      <!-- Floating Expand Button for Right Map Panel when closed -->
      <button
        v-if="!isMapPanelOpen"
        class="max-lg:hidden absolute right-2 top-4 z-30 w-8 h-8 rounded-full bg-white shadow-lg border border-slate-200 flex items-center justify-center text-slate-600 hover:text-emerald-600 transition"
        title="Mở bản đồ Mapbox"
        @click="toggleMapPanel"
      >
        <ChevronLeft class="w-4 h-4" />
      </button>

      <!-- 3. Right Resizable Column: Sticky Mapbox Map -->
      <div
        v-if="isMapPanelOpen"
        class="max-lg:!w-full h-full flex-shrink-0 relative overflow-hidden"
        :style="{ width: `${mapPanelWidthPercent}%` }"
      >
        <PlannerMap />
      </div>
    </div>

    <!-- 4. Wanderlog Place Detail Flyout Drawer -->
    <PlaceDetailDrawer
      :place="plannerStore.selectedDetailPlace"
      :is-open="plannerStore.isDetailDrawerOpen"
      @close="plannerStore.closePlaceDetail"
    />

    <!-- 5. Packing Checklist Drawer -->
    <ChecklistDrawer
      :is-open="showChecklistDrawer"
      @close="showChecklistDrawer = false"
    />

    <!-- 6. Invite & Share RBAC Modal -->
    <InviteShareModal
      v-if="showInviteModal"
      @close="showInviteModal = false"
    />
  </div>
</template>

<style scoped>
.planner-tools {
  background-image:linear-gradient(100deg,#ecfbf8 0%,transparent 53%,#eff8ff);
  border-bottom-color:#c7e6e2;
}
.trip-identity { padding-left:13px; position:relative; }
.trip-identity::before {
  content:''; position:absolute; inset:3px auto 3px 0; width:3px;
  border-radius:6px; background:linear-gradient(#0f766e,#2dd4bf);
}
.live-tag { padding:3px 8px; background:#d5f5e9; border-radius:8px; }
:global(html.dark .planner-tools) { background-image:none; }
:global(html.dark .live-tag) { color:#99f6e4; background:#124545; }
@media(max-width:480px) { .trip-identity { padding-left:8px; } }

.planner-tools button {
  min-height: 36px;
  border-radius: 12px;
}
@media (max-width: 1023px) {
  .planner-tools { gap: 8px; padding-inline: 10px; }
  .planner-tools button { padding-inline: 10px; }
}
@media (max-width: 360px) {
  .planner-tools button { padding-inline: 7px; }
}
</style>
