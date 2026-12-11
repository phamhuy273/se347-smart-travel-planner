<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { CheckCircle2, AlertTriangle, Loader2, ArrowRight, Compass, RotateCw } from 'lucide-vue-next';
import { collabService } from '@/services/collab.service';
import { apiErrorMessage } from '@/services/api-error';
import type { TripRole } from '@/types/trip';

const route = useRoute();
const router = useRouter();

const status = ref<'loading' | 'success' | 'error'>('loading');
const tripId = ref('');
const assignedRole = ref<TripRole | null>(null);
const errorMessage = ref('');

const roleLabels: Record<TripRole, string> = {
  OWNER: 'Chủ chuyến đi',
  EDITOR: 'Cộng tác viên (Chỉnh sửa)',
  VIEWER: 'Người xem (Chỉ xem)',
};

const accept = async () => {
  const token = String(route.params.token || '').trim();
  if (!token) {
    status.value = 'error';
    errorMessage.value = 'Đường dẫn lời mời không hợp lệ.';
    return;
  }

  status.value = 'loading';
  errorMessage.value = '';
  try {
    const res = await collabService.acceptInvite(token);
    tripId.value = res.tripId;
    assignedRole.value = res.currentUserRole;
    status.value = 'success';
  } catch (err) {
    status.value = 'error';
    errorMessage.value = apiErrorMessage(
      err,
      'Link mời không tồn tại, đã bị tắt hoặc đã hết hạn.',
    );
  }
};

onMounted(() => {
  void accept();
});
</script>

<template>
  <div class="min-h-screen bg-gradient-to-br from-slate-50 via-blue-50/40 to-emerald-50/40 flex items-center justify-center p-4">
    <div class="w-full max-w-md bg-white rounded-3xl shadow-2xl border border-slate-200/80 p-8 text-center space-y-5">
      <!-- Loading -->
      <template v-if="status === 'loading'">
        <div class="w-16 h-16 mx-auto rounded-2xl bg-blue-50 text-brand-blue flex items-center justify-center">
          <Loader2 class="w-8 h-8 animate-spin" />
        </div>
        <div class="space-y-1.5">
          <h1 class="text-lg font-black text-slate-900">Đang xác nhận lời mời</h1>
          <p class="text-xs text-slate-500">
            Vui lòng chờ trong giây lát để hệ thống thêm bạn vào chuyến đi...
          </p>
        </div>
      </template>

      <!-- Success -->
      <template v-else-if="status === 'success'">
        <div class="w-16 h-16 mx-auto rounded-2xl bg-emerald-50 text-emerald-600 flex items-center justify-center border border-emerald-200">
          <CheckCircle2 class="w-8 h-8" />
        </div>
        <div class="space-y-2">
          <h1 class="text-lg font-black text-slate-900">Tham gia chuyến đi thành công!</h1>
          <p class="text-xs text-slate-600">
            Bạn đã tham gia chuyến đi với vai trò
            <span class="font-bold text-brand-blue">
              {{ assignedRole ? roleLabels[assignedRole] : 'Thành viên' }}
            </span>.
          </p>
        </div>

        <div class="flex flex-col gap-2 pt-2">
          <button
            type="button"
            class="w-full py-2.5 px-4 rounded-2xl bg-brand-blue hover:bg-blue-600 text-white text-xs font-bold flex items-center justify-center gap-2 shadow-sm transition cursor-pointer"
            @click="router.push(`/planner/${tripId}`)"
          >
            <span>Mở lịch trình ngay</span>
            <ArrowRight class="w-4 h-4" />
          </button>
          <button
            type="button"
            class="w-full py-2 px-4 rounded-2xl bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-bold transition cursor-pointer"
            @click="router.push('/trips')"
          >
            Xem danh sách chuyến đi
          </button>
        </div>
      </template>

      <!-- Error -->
      <template v-else>
        <div class="w-16 h-16 mx-auto rounded-2xl bg-red-50 text-red-500 flex items-center justify-center border border-red-200">
          <AlertTriangle class="w-8 h-8" />
        </div>
        <div class="space-y-2">
          <h1 class="text-lg font-black text-slate-900">Không thể nhận lời mời</h1>
          <p class="text-xs text-red-600 bg-red-50 border border-red-100 rounded-2xl p-3">
            {{ errorMessage }}
          </p>
        </div>

        <div class="flex flex-col sm:flex-row gap-2 pt-2">
          <button
            type="button"
            class="flex-1 py-2.5 px-4 rounded-2xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-bold flex items-center justify-center gap-1.5 transition cursor-pointer"
            @click="accept"
          >
            <RotateCw class="w-3.5 h-3.5" />
            <span>Thử lại</span>
          </button>
          <button
            type="button"
            class="flex-1 py-2.5 px-4 rounded-2xl bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-bold flex items-center justify-center gap-1.5 transition cursor-pointer"
            @click="router.push('/trips')"
          >
            <Compass class="w-3.5 h-3.5" />
            <span>Về Chuyến đi</span>
          </button>
        </div>
      </template>
    </div>
  </div>
</template>
