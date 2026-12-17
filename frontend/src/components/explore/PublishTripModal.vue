<script setup lang="ts">
import { ref, onMounted } from 'vue';
import { useRouter } from 'vue-router';
import { X, Globe, Lock, Link2, MapPin, CalendarDays, Loader2, ExternalLink } from 'lucide-vue-next';
import { getTrips, updateTrip } from '@/services/trip.service';
import { useToastStore } from '@/stores/toast.store';
import { tripCover, coverError } from '@/services/tripCover';

const emit = defineEmits<{
  (e: 'close'): void;
  (e: 'changed'): void;
}>();

const router = useRouter();
const toastStore = useToastStore();

const loading = ref(true);
const myTrips = ref<any[]>([]);
const updatingId = ref<string | null>(null);

const loadMyTrips = async () => {
  loading.value = true;
  try {
    const res: any = await getTrips({ tab: 'mine' });
    const data = res?.data || res;
    myTrips.value = Array.isArray(data) ? data : data?.trips || [];
  } catch (err: any) {
    toastStore.error(err?.message || 'Không thể tải danh sách chuyến đi của bạn.');
  } finally {
    loading.value = false;
  }
};

onMounted(loadMyTrips);

const changeVisibility = async (trip: any, nextVis: 'PRIVATE' | 'UNLISTED' | 'PUBLIC') => {
  if (trip.visibility === nextVis || updatingId.value) return;
  updatingId.value = trip.id;
  try {
    await updateTrip(trip.id, { visibility: nextVis });
    trip.visibility = nextVis;
    emit('changed');
    if (nextVis === 'PUBLIC') {
      toastStore.success(`Đã đăng "${trip.title}" lên bảng tin Khám phá!`);
    } else if (nextVis === 'UNLISTED') {
      toastStore.info(`"${trip.title}" đã chuyển sang chế độ Có link xem.`);
    } else {
      toastStore.info(`"${trip.title}" đã chuyển về Riêng tư.`);
    }
  } catch (err: any) {
    toastStore.error(err?.message || 'Không thể cập nhật quyền hiển thị.');
  } finally {
    updatingId.value = null;
  }
};

const formatDate = (d?: string) => (d ? new Date(d).toLocaleDateString('vi-VN') : '');
</script>

<template>
  <Teleport to="body">
    <div
      class="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-xs flex items-center justify-center p-4"
      @mousedown.self="emit('close')"
    >
      <section class="w-full max-w-2xl max-h-[85vh] bg-white rounded-3xl shadow-2xl border border-slate-100 flex flex-col overflow-hidden">
        <header class="px-6 py-4 border-b border-slate-100 flex items-center justify-between">
          <div class="flex items-center gap-2.5">
            <div class="w-9 h-9 rounded-2xl bg-teal-50 text-teal-700 flex items-center justify-center">
              <Globe class="w-4 h-4" />
            </div>
            <div>
              <h2 class="text-sm font-extrabold text-slate-900">Đăng lịch trình lên Khám phá</h2>
              <p class="text-xs text-slate-500">Bật "Công khai" để chia sẻ chuyến đi của bạn với cộng đồng TripPlanner</p>
            </div>
          </div>
          <button
            type="button"
            class="w-8 h-8 rounded-full hover:bg-slate-100 text-slate-500 flex items-center justify-center cursor-pointer"
            @click="emit('close')"
          >
            <X class="w-4 h-4" />
          </button>
        </header>

        <div class="p-5 overflow-y-auto space-y-3 flex-1">
          <div v-if="loading" class="py-10 text-center text-xs text-slate-500 flex flex-col items-center gap-2">
            <Loader2 class="w-6 h-6 animate-spin text-teal-600" />
            <span>Đang tải chuyến đi của bạn...</span>
          </div>

          <div v-else-if="myTrips.length === 0" class="py-10 text-center space-y-3">
            <p class="text-xs text-slate-500">Bạn chưa có chuyến đi nào do mình tạo.</p>
            <button
              type="button"
              class="px-4 py-2 rounded-full bg-teal-600 text-white text-xs font-bold cursor-pointer"
              @click="emit('close'); router.push('/trips')"
            >
              Tạo chuyến đi ngay
            </button>
          </div>

          <div
            v-for="trip in myTrips"
            :key="trip.id"
            class="p-3.5 rounded-2xl border border-slate-200/80 bg-slate-50/50 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
          >
            <div class="flex items-center gap-3 min-w-0">
              <img
                :src="tripCover(trip.destination, trip.cover_image_url)" @error="coverError"
                :alt="trip.title"
                class="w-14 h-14 rounded-xl object-cover flex-shrink-0 border border-slate-200"
              />
              <div class="min-w-0">
                <div class="flex items-center gap-1.5">
                  <h3 class="text-xs font-extrabold text-slate-900 truncate">{{ trip.title }}</h3>
                  <button
                    type="button"
                    class="text-slate-400 hover:text-teal-700 cursor-pointer flex-shrink-0"
                    title="Mở Planner"
                    @click="emit('close'); router.push(`/planner/${trip.id}`)"
                  >
                    <ExternalLink class="w-3.5 h-3.5" />
                  </button>
                </div>
                <p class="text-xs text-slate-500 flex items-center gap-1 mt-0.5 truncate">
                  <MapPin class="w-3 h-3 text-orange-500 flex-shrink-0" />
                  <span>{{ trip.destination }}</span>
                </p>
                <p class="text-xs text-slate-400 flex items-center gap-1 mt-0.5">
                  <CalendarDays class="w-3 h-3" />
                  <span>{{ formatDate(trip.start_date) }} – {{ formatDate(trip.end_date) }}</span>
                </p>
              </div>
            </div>

            <div class="flex items-center gap-1 bg-white p-1 rounded-full border border-slate-200 flex-shrink-0 self-start sm:self-center">
              <button
                type="button"
                :disabled="updatingId === trip.id"
                :class="[
                  'px-2.5 py-1 rounded-full text-xs font-bold flex items-center gap-1 transition cursor-pointer',
                  trip.visibility === 'PRIVATE' ? 'bg-slate-900 text-white' : 'text-slate-600 hover:bg-slate-100',
                ]"
                @click="changeVisibility(trip, 'PRIVATE')"
              >
                <Lock class="w-3 h-3" />
                <span>Riêng tư</span>
              </button>
              <button
                type="button"
                :disabled="updatingId === trip.id"
                :class="[
                  'px-2.5 py-1 rounded-full text-xs font-bold flex items-center gap-1 transition cursor-pointer',
                  trip.visibility === 'UNLISTED' ? 'bg-amber-500 text-white' : 'text-slate-600 hover:bg-slate-100',
                ]"
                @click="changeVisibility(trip, 'UNLISTED')"
              >
                <Link2 class="w-3 h-3" />
                <span>Có link</span>
              </button>
              <button
                type="button"
                :disabled="updatingId === trip.id"
                :class="[
                  'px-2.5 py-1 rounded-full text-xs font-bold flex items-center gap-1 transition cursor-pointer',
                  trip.visibility === 'PUBLIC' ? 'bg-teal-600 text-white' : 'text-slate-600 hover:bg-slate-100',
                ]"
                @click="changeVisibility(trip, 'PUBLIC')"
              >
                <Globe class="w-3 h-3" />
                <span>Công khai</span>
              </button>
            </div>
          </div>
        </div>
      </section>
    </div>
  </Teleport>
</template>
