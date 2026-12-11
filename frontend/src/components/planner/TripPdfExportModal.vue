<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import {
  X,
  Printer,
  CalendarDays,
  MapPin,
  Users,
  PhoneCall,
  StickyNote,
  Briefcase,
  Loader2,
} from 'lucide-vue-next';
import { usePlannerStore } from '@/stores/plannerStore';
import { getChecklist, type ChecklistItem } from '@/services/checklist.service';
import type { TripRole } from '@/types/trip';

const props = defineProps<{
  isOpen: boolean;
}>();

const emit = defineEmits<{
  (e: 'close'): void;
}>();

const plannerStore = usePlannerStore();

const isPreparing = ref(false);
const checklistItems = ref<ChecklistItem[]>([]);
const customEmergencyContact = ref('');
const customTripNotes = ref('');

const roleLabels: Record<TripRole, string> = {
  OWNER: 'Chủ chuyến đi',
  EDITOR: 'Chỉnh sửa',
  VIEWER: 'Chỉ xem',
};

const categoryLabels: Record<string, string> = {
  ATTRACTION: 'Tham quan',
  SIGHTSEEING: 'Tham quan',
  RESTAURANT: 'Ăn uống',
  FOOD: 'Ăn uống',
  HOTEL: 'Lưu trú',
  TRANSPORT: 'Di chuyển',
  OTHER: 'Khác',
};

const formatDate = (dateStr?: string) => {
  if (!dateStr) return '';
  try {
    return new Date(dateStr).toLocaleDateString('vi-VN', {
      weekday: 'short',
      day: '2-digit',
      month: '2-digit',
      year: 'numeric',
    });
  } catch {
    return dateStr;
  }
};

const dateRangeLabel = computed(() => {
  if (plannerStore.tripStartDate && plannerStore.tripEndDate) {
    return `${formatDate(plannerStore.tripStartDate)} — ${formatDate(plannerStore.tripEndDate)}`;
  }
  return `${plannerStore.days.length} ngày`;
});

const totalPlacesCount = computed(() =>
  plannerStore.days.reduce((sum, day) => sum + day.places.length, 0),
);

const placeNotesList = computed(() => {
  const list: Array<{ dayNumber: number; placeName: string; startTime?: string; notes: string }> = [];
  for (const day of plannerStore.days) {
    for (const place of day.places) {
      if (place.notes?.trim()) {
        list.push({
          dayNumber: day.dayNumber,
          placeName: place.placeName,
          startTime: place.startTime,
          notes: place.notes.trim(),
        });
      }
    }
  }
  return list;
});

const emergencyNumbers = [
  { service: 'Công an / An ninh', number: '113', note: 'Hỗ trợ khẩn cấp về trật tự, mất giấy tờ' },
  { service: 'Cứu hỏa / PCCC', number: '114', note: 'Sự cố cháy nổ, cứu nạn' },
  { service: 'Cấp cứu y tế', number: '115', note: 'Tai nạn, cấp cứu y tế khẩn cấp' },
  { service: 'Tìm kiếm cứu nạn quốc gia', number: '112', note: 'Thiên tai, lạc đường vùng núi/biển' },
];

const prepareHandbookData = async () => {
  if (!plannerStore.tripId) return;
  isPreparing.value = true;
  try {
    const tasks: Array<Promise<unknown>> = [];
    if (plannerStore.isMember && plannerStore.tripMembers.length === 0) {
      tasks.push(plannerStore.fetchTripMembers().catch(() => []));
    }
    if (!plannerStore.isDemoTrip && plannerStore.isMember) {
      tasks.push(
        getChecklist(plannerStore.tripId)
          .then((items) => {
            checklistItems.value = Array.isArray(items) ? items : [];
          })
          .catch(() => {
            checklistItems.value = [];
          }),
      );
    } else {
      checklistItems.value = [];
    }
    await Promise.all(tasks);
  } finally {
    isPreparing.value = false;
  }
};

watch(
  () => props.isOpen,
  (open) => {
    if (typeof document !== 'undefined') {
      document.body.classList.toggle('printing-handbook', open);
    }
    if (open) {
      void prepareHandbookData();
    }
  },
  { immediate: true },
);

onBeforeUnmount(() => {
  if (typeof document !== 'undefined') {
    document.body.classList.remove('printing-handbook');
  }
});

const handlePrint = () => {
  window.print();
};
</script>

<template>
  <Teleport to="body">
    <div
      v-if="isOpen"
      class="pdf-handbook-modal-root fixed inset-0 z-50 bg-slate-900/65 backdrop-blur-xs flex items-center justify-center p-3 sm:p-6 overflow-hidden print:p-0"
      @click.self="emit('close')"
    >
      <div
        class="pdf-dialog-shell w-full max-w-[238mm] max-h-[92vh] bg-slate-100 rounded-3xl shadow-2xl border border-slate-200/80 flex flex-col overflow-hidden"
        @click.stop
      >
        <!-- Top Action Toolbar inside centered modal (Hidden when printing) -->
        <div class="no-print min-h-14 bg-slate-900 text-white px-4 sm:px-5 py-2.5 flex items-center justify-between gap-3 border-b border-slate-800 flex-shrink-0">
          <div class="flex items-center gap-2.5 min-w-0">
            <span class="px-2.5 py-1 rounded-full bg-brand-blue/25 text-blue-300 text-[11px] font-bold border border-blue-500/30 whitespace-nowrap flex-shrink-0">
              Khổ A4
            </span>
            <h2 class="text-xs sm:text-sm font-bold truncate">
              Xem trước Cẩm nang du lịch — {{ plannerStore.tripTitle }}
            </h2>
          </div>

          <div class="flex items-center gap-2 flex-shrink-0">
            <span v-if="isPreparing" class="hidden sm:flex text-xs text-slate-300 items-center gap-1.5 mr-1">
              <Loader2 class="w-3.5 h-3.5 animate-spin" /> Đang tải...
            </span>
            <button
              type="button"
              class="px-3.5 sm:px-4 py-1.5 rounded-full bg-brand-blue hover:bg-blue-500 text-white text-xs font-bold flex items-center gap-1.5 shadow-sm transition cursor-pointer whitespace-nowrap"
              @click="handlePrint"
            >
              <Printer class="w-3.5 h-3.5" />
              <span>In / Lưu thành PDF</span>
            </button>
            <button
              type="button"
              class="p-1.5 rounded-full text-slate-300 hover:text-white hover:bg-slate-800 transition cursor-pointer"
              aria-label="Đóng"
              @click="emit('close')"
            >
              <X class="w-4 h-4" />
            </button>
          </div>
        </div>

        <!-- Scrollable A4 Preview Canvas -->
        <div class="flex-1 overflow-y-auto p-4 sm:p-6 print:p-0 print:overflow-visible">
          <div class="pdf-sheet-container mx-auto w-full max-w-[210mm] space-y-6 print:space-y-0">
          <!-- ============================================================ -->
          <!-- PAGE 1: COVER + MEMBERS                                      -->
          <!-- ============================================================ -->
          <section class="pdf-page-break-after bg-white rounded-2xl print:rounded-none shadow-xl p-8 sm:p-10 print:p-0 space-y-6 border border-slate-200">
            <!-- Brand Header -->
            <div class="flex items-center justify-between border-b border-slate-200 pb-4">
              <div>
                <p class="text-[11px] font-extrabold uppercase tracking-widest text-brand-blue">
                  TripPlanner • Cẩm nang du lịch
                </p>
                <p class="text-[10px] text-slate-400 mt-0.5">
                  Xuất ngày {{ new Date().toLocaleDateString('vi-VN') }}
                </p>
              </div>
              <span class="px-3 py-1 rounded-full bg-slate-100 text-slate-700 text-[11px] font-bold">
                {{ plannerStore.days.length }} ngày • {{ totalPlacesCount }} điểm đến
              </span>
            </div>

            <!-- Cover Visual -->
            <div class="relative rounded-2xl overflow-hidden border border-slate-200 bg-gradient-to-br from-sky-700 via-teal-700 to-emerald-700 text-white">
              <img
                v-if="plannerStore.tripCoverUrl"
                :src="plannerStore.tripCoverUrl"
                :alt="plannerStore.tripTitle"
                class="w-full h-56 object-cover"
              />
              <div
                :class="[
                  'p-6',
                  plannerStore.tripCoverUrl
                    ? 'bg-gradient-to-t from-slate-950/90 via-slate-900/65 to-transparent absolute inset-0 flex flex-col justify-end'
                    : 'py-10',
                ]"
              >
                <p class="text-xs font-bold uppercase tracking-wider text-emerald-300 flex items-center gap-1.5">
                  <MapPin class="w-3.5 h-3.5" />
                  <span>{{ plannerStore.tripDestination || 'Điểm đến du lịch' }}</span>
                </p>
                <h1 class="text-2xl sm:text-3xl font-black tracking-tight mt-1 leading-tight">
                  {{ plannerStore.tripTitle || 'Lịch trình du lịch' }}
                </h1>
                <p class="text-xs text-slate-200 mt-2 flex items-center gap-1.5 font-medium">
                  <CalendarDays class="w-3.5 h-3.5 text-sky-300" />
                  <span>{{ dateRangeLabel }}</span>
                </p>
              </div>
            </div>

            <!-- Trip Description -->
            <div v-if="plannerStore.tripDescription" class="p-4 rounded-2xl bg-slate-50 border border-slate-200">
              <h3 class="text-[11px] font-extrabold uppercase tracking-wider text-slate-500 mb-1">
                Giới thiệu chuyến đi
              </h3>
              <p class="text-xs text-slate-700 leading-relaxed whitespace-pre-line">
                {{ plannerStore.tripDescription }}
              </p>
            </div>

            <!-- Summary Stats -->
            <div class="grid grid-cols-3 gap-3">
              <div class="p-3.5 rounded-2xl bg-blue-50/70 border border-blue-100">
                <p class="text-[10px] font-bold uppercase text-blue-600">Thời gian</p>
                <p class="text-lg font-black text-slate-900 mt-0.5">{{ plannerStore.days.length }} ngày</p>
              </div>
              <div class="p-3.5 rounded-2xl bg-emerald-50/70 border border-emerald-100">
                <p class="text-[10px] font-bold uppercase text-emerald-600">Điểm dừng</p>
                <p class="text-lg font-black text-slate-900 mt-0.5">{{ totalPlacesCount }} địa điểm</p>
              </div>
              <div class="p-3.5 rounded-2xl bg-amber-50/70 border border-amber-100">
                <p class="text-[10px] font-bold uppercase text-amber-600">Thành viên</p>
                <p class="text-lg font-black text-slate-900 mt-0.5">
                  {{ plannerStore.tripMembers.length || 1 }} người
                </p>
              </div>
            </div>

            <!-- Members Table -->
            <div class="space-y-2.5">
              <h3 class="text-xs font-extrabold uppercase tracking-wider text-slate-800 flex items-center gap-1.5">
                <Users class="w-4 h-4 text-brand-blue" />
                <span>Thành viên tham gia chuyến đi</span>
              </h3>

              <div v-if="plannerStore.tripMembers.length > 0" class="border border-slate-200 rounded-2xl overflow-hidden">
                <table class="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr class="bg-slate-50 border-b border-slate-200 text-[10px] uppercase tracking-wider text-slate-500">
                      <th class="py-2.5 px-3.5 font-extrabold">#</th>
                      <th class="py-2.5 px-3.5 font-extrabold">Thành viên</th>
                      <th class="py-2.5 px-3.5 font-extrabold">Vai trò</th>
                    </tr>
                  </thead>
                  <tbody class="divide-y divide-slate-100">
                    <tr v-for="(member, idx) in plannerStore.tripMembers" :key="member.userId">
                      <td class="py-2.5 px-3.5 text-slate-400 font-semibold w-10">{{ idx + 1 }}</td>
                      <td class="py-2.5 px-3.5 font-bold text-slate-800">
                        {{ member.fullName || 'Thành viên' }}
                      </td>
                      <td class="py-2.5 px-3.5">
                        <span
                          :class="[
                            'px-2.5 py-0.5 rounded-full text-[10px] font-bold border',
                            member.role === 'OWNER'
                              ? 'bg-amber-50 text-amber-700 border-amber-200'
                              : member.role === 'EDITOR'
                                ? 'bg-blue-50 text-brand-blue border-blue-200'
                                : 'bg-slate-100 text-slate-600 border-slate-200',
                          ]"
                        >
                          {{ roleLabels[member.role] }}
                        </span>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <p v-else class="text-xs text-slate-500 italic bg-slate-50 border border-slate-200 rounded-xl p-3">
                Danh sách thành viên chỉ hiển thị với thành viên nội bộ của chuyến đi.
              </p>
            </div>
          </section>

          <!-- ============================================================ -->
          <!-- PAGE 2+: DAILY ITINERARY TABLES                              -->
          <!-- ============================================================ -->
          <section class="bg-white rounded-2xl print:rounded-none shadow-xl p-8 sm:p-10 print:p-0 space-y-6 border border-slate-200">
            <div class="border-b border-slate-200 pb-3 flex items-center justify-between">
              <div>
                <h2 class="text-base font-black text-slate-900">Lịch trình chi tiết theo ngày</h2>
                <p class="text-[11px] text-slate-500">{{ plannerStore.tripTitle }}</p>
              </div>
              <span class="text-[11px] font-semibold text-slate-500">{{ dateRangeLabel }}</span>
            </div>

            <div v-for="day in plannerStore.days" :key="day.id" class="space-y-2.5">
              <!-- Day Banner -->
              <div class="pdf-avoid-break flex items-center justify-between px-3.5 py-2 rounded-xl bg-slate-900 text-white">
                <div class="flex items-center gap-2">
                  <span class="px-2 py-0.5 rounded-md bg-brand-blue text-[11px] font-black">
                    Ngày {{ day.dayNumber }}
                  </span>
                  <span class="text-xs font-bold">{{ formatDate(day.date) }}</span>
                </div>
                <span class="text-[11px] text-slate-300 font-semibold">
                  {{ day.places.length }} địa điểm
                </span>
              </div>

              <!-- Day Table -->
              <div v-if="day.places.length > 0" class="border border-slate-200 rounded-xl overflow-hidden">
                <table class="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr class="bg-slate-50 border-b border-slate-200 text-[10px] uppercase tracking-wider text-slate-500">
                      <th class="py-2 px-3 font-extrabold w-24">Giờ</th>
                      <th class="py-2 px-3 font-extrabold">Địa điểm & Địa chỉ</th>
                      <th class="py-2 px-3 font-extrabold w-24">Danh mục</th>
                      <th class="py-2 px-3 font-extrabold w-40">Ghi chú</th>
                    </tr>
                  </thead>
                  <tbody class="divide-y divide-slate-100">
                    <tr
                      v-for="(place, idx) in day.places"
                      :key="place.id"
                      class="pdf-avoid-break align-top"
                    >
                      <td class="py-2.5 px-3 whitespace-nowrap">
                        <p class="font-bold text-slate-800">{{ place.startTime || '--:--' }}</p>
                        <p v-if="place.durationMinutes" class="text-[10px] text-slate-400">
                          {{ place.durationMinutes }} phút
                        </p>
                      </td>
                      <td class="py-2.5 px-3">
                        <p class="font-bold text-slate-900">
                          {{ idx + 1 }}. {{ place.placeName }}
                        </p>
                        <p v-if="place.formattedAddress" class="text-[11px] text-slate-500 mt-0.5">
                          {{ place.formattedAddress }}
                        </p>
                      </td>
                      <td class="py-2.5 px-3">
                        <span class="inline-block px-2 py-0.5 rounded-md bg-slate-100 text-slate-700 text-[10px] font-bold">
                          {{ categoryLabels[place.category] || 'Khác' }}
                        </span>
                      </td>
                      <td class="py-2.5 px-3 text-[11px] text-slate-600">
                        {{ place.notes || '—' }}
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div v-else class="p-3 rounded-xl border border-dashed border-slate-200 text-xs text-slate-400 italic text-center">
                Chưa có điểm dừng nào được xếp lịch cho Ngày {{ day.dayNumber }}.
              </div>
            </div>
          </section>

          <!-- ============================================================ -->
          <!-- PAGE 3: NOTES, CHECKLIST & EMERGENCY INFORMATION             -->
          <!-- ============================================================ -->
          <section class="pdf-page-break-before bg-white rounded-2xl print:rounded-none shadow-xl p-8 sm:p-10 print:p-0 space-y-6 border border-slate-200">
            <div class="border-b border-slate-200 pb-3 flex items-center justify-between">
              <h2 class="text-base font-black text-slate-900">Ghi chú & Thông tin khẩn cấp</h2>
              <span class="text-[11px] font-semibold text-slate-500">{{ plannerStore.tripDestination }}</span>
            </div>

            <!-- Place & Custom Notes -->
            <div class="space-y-3">
              <h3 class="text-xs font-extrabold uppercase tracking-wider text-slate-800 flex items-center gap-1.5">
                <StickyNote class="w-4 h-4 text-amber-500" />
                <span>Ghi chú lịch trình & Lưu ý quan trọng</span>
              </h3>

              <div v-if="placeNotesList.length > 0" class="space-y-2">
                <div
                  v-for="(item, idx) in placeNotesList"
                  :key="idx"
                  class="pdf-avoid-break p-3 rounded-xl bg-amber-50/70 border border-amber-200/70 text-xs"
                >
                  <p class="font-bold text-amber-950">
                    Ngày {{ item.dayNumber }}
                    <span v-if="item.startTime">({{ item.startTime }})</span>
                    — {{ item.placeName }}
                  </p>
                  <p class="text-amber-900 mt-0.5">{{ item.notes }}</p>
                </div>
              </div>

              <!-- Optional Extra Printable Note -->
              <div class="space-y-1.5">
                <label class="no-print block text-[11px] font-bold text-slate-600">
                  Ghi chú bổ sung trước khi in (mã vé máy bay, địa chỉ khách sạn...):
                </label>
                <textarea
                  v-model="customTripNotes"
                  rows="3"
                  placeholder="Nhập thêm mã đặt phòng, giờ bay, lưu ý hành lý tại đây..."
                  class="no-print w-full rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs text-slate-800 focus:bg-white focus:outline-none focus:ring-2 focus:ring-brand-blue/30"
                ></textarea>
                <div
                  v-if="customTripNotes.trim()"
                  class="hidden print:block p-3 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-800 whitespace-pre-line"
                >
                  {{ customTripNotes }}
                </div>
                <div
                  v-else
                  class="hidden print:block border border-dashed border-slate-300 rounded-xl h-24 p-3 text-[10px] text-slate-400"
                >
                  Ghi chú viết tay:
                </div>
              </div>
            </div>

            <!-- Checklist Summary (if available) -->
            <div v-if="checklistItems.length > 0" class="pdf-avoid-break space-y-2.5">
              <h3 class="text-xs font-extrabold uppercase tracking-wider text-slate-800 flex items-center gap-1.5">
                <Briefcase class="w-4 h-4 text-emerald-600" />
                <span>Checklist hành lý ({{ checklistItems.length }} món)</span>
              </h3>
              <div class="grid grid-cols-2 gap-2 text-xs">
                <div
                  v-for="item in checklistItems"
                  :key="item.id"
                  class="flex items-center gap-2 p-2 rounded-xl border border-slate-200 bg-slate-50/50"
                >
                  <span class="font-mono font-bold text-slate-700">
                    {{ item.is_checked ? '[✓]' : '[ ]' }}
                  </span>
                  <span :class="item.is_checked ? 'line-through text-slate-400' : 'text-slate-800 font-medium'">
                    {{ item.item_name }}
                  </span>
                </div>
              </div>
            </div>

            <!-- Emergency Information Table -->
            <div class="pdf-avoid-break space-y-3">
              <h3 class="text-xs font-extrabold uppercase tracking-wider text-red-700 flex items-center gap-1.5">
                <PhoneCall class="w-4 h-4 text-red-600" />
                <span>Thông tin liên hệ khẩn cấp</span>
              </h3>

              <div class="border border-red-200 rounded-2xl overflow-hidden">
                <table class="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr class="bg-red-50 border-b border-red-200 text-[10px] uppercase tracking-wider text-red-700">
                      <th class="py-2 px-3.5 font-extrabold">Đơn vị hỗ trợ</th>
                      <th class="py-2 px-3.5 font-extrabold w-28">Số khẩn cấp</th>
                      <th class="py-2 px-3.5 font-extrabold">Ghi chú sử dụng</th>
                    </tr>
                  </thead>
                  <tbody class="divide-y divide-red-100">
                    <tr v-for="em in emergencyNumbers" :key="em.number">
                      <td class="py-2.5 px-3.5 font-bold text-slate-800">{{ em.service }}</td>
                      <td class="py-2.5 px-3.5 font-black text-red-600 text-sm">{{ em.number }}</td>
                      <td class="py-2.5 px-3.5 text-[11px] text-slate-600">{{ em.note }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <!-- Personal Emergency Contact -->
              <div>
                <label class="no-print block text-[11px] font-bold text-slate-600 mb-1">
                  Số người thân / Lễ tân khách sạn / Bảo hiểm du lịch:
                </label>
                <input
                  v-model="customEmergencyContact"
                  type="text"
                  placeholder="VD: Lễ tân KS Mường Thanh: 0236 3xxx xxx • Người thân: 09xx xxx xxx"
                  class="no-print w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-800 focus:bg-white focus:outline-none focus:ring-2 focus:ring-brand-blue/30"
                />
                <div class="hidden print:block p-3 rounded-xl border border-slate-200 bg-slate-50 text-xs text-slate-700">
                  <span class="font-bold">Liên hệ cá nhân / Khách sạn / Bảo hiểm: </span>
                  <span>{{ customEmergencyContact || '................................................................................' }}</span>
                </div>
              </div>
            </div>
          </section>
          </div>
        </div>
      </div>
    </div>
  </Teleport>
</template>
