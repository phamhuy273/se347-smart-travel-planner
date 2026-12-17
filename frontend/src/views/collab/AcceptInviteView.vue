<script setup lang="ts">
import { tripCover, coverError } from '@/services/tripCover';
import { ref, onMounted } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { MapPin, CalendarDays, Users, CheckCircle2, AlertCircle, Loader2, ArrowRight } from 'lucide-vue-next';
import { collabService } from '@/services/collab.service';
import authBg from '@/assets/auth-bg.png';

const route = useRoute();
const router = useRouter();

const token = String(route.params.token || '');
const loading = ref(true);
const accepting = ref(false);
const inviteInfo = ref<any>(null);
const errorMsg = ref('');
const successMsg = ref('');

const formatDate = (d?: string) => (d ? new Date(d).toLocaleDateString('vi-VN') : '');

onMounted(async () => {
  if (!token) {
    errorMsg.value = 'Liên kết mời không hợp lệ.';
    loading.value = false;
    return;
  }
  try {
    inviteInfo.value = await collabService.getInviteInfo(token);
  } catch (err: any) {
    errorMsg.value = err?.message || 'Lời mời không tồn tại hoặc chuyến đi đã bị xóa.';
  } finally {
    loading.value = false;
  }
});

const handleAccept = async () => {
  if (accepting.value || !token) return;
  accepting.value = true;
  errorMsg.value = '';
  try {
    const res = await collabService.acceptInvite(token);
    successMsg.value = res?.message || 'Tham gia chuyến đi thành công!';
    const targetTripId = res?.trip_id || inviteInfo.value?.trip?.id;
    setTimeout(() => {
      if (targetTripId) {
        router.replace(`/planner/${targetTripId}`);
      } else {
        router.replace('/trips');
      }
    }, 900);
  } catch (err: any) {
    errorMsg.value = err?.message || 'Không thể tham gia chuyến đi qua liên kết này.';
  } finally {
    accepting.value = false;
  }
};
</script>

<template>
  <div
    class="min-h-screen w-full flex items-center justify-center p-4 bg-cover bg-center"
    :style="{ backgroundImage: `url(${authBg})` }"
  >
    <div class="w-full max-w-md bg-white/95 backdrop-blur-md rounded-2xl shadow-lg border border-white p-7 text-center">
      <div v-if="loading" class="py-10 flex flex-col items-center gap-3">
        <Loader2 class="w-8 h-8 animate-spin text-teal-600" />
        <p class="text-sm font-semibold text-slate-600">Đang kiểm tra thông tin lời mời...</p>
      </div>

      <div v-else-if="errorMsg && !inviteInfo" class="py-6 space-y-4">
        <AlertCircle class="w-12 h-12 text-rose-500 mx-auto" />
        <h1 class="text-lg font-extrabold text-slate-900">Không thể mở lời mời</h1>
        <p class="text-sm text-slate-600">{{ errorMsg }}</p>
        <button
          type="button"
          class="px-5 py-2.5 rounded-full bg-slate-900 text-white text-sm font-bold cursor-pointer"
          @click="router.push('/dashboard')"
        >
          Về Trang chủ
        </button>
      </div>

      <div v-else-if="inviteInfo" class="space-y-4">
        <div v-if="inviteInfo.trip" class="h-40 rounded-2xl overflow-hidden border border-slate-100">
          <img :src="tripCover(inviteInfo.trip.destination, inviteInfo.trip.cover_image_url)" @error="coverError" :alt="inviteInfo.trip.title" class="w-full h-full object-cover" />
        </div>

        <span class="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-teal-50 text-teal-700 text-sm font-extrabold border border-teal-200">
          <Users class="w-3.5 h-3.5" />
          <span>{{ inviteInfo.role === 'EDITOR' ? 'Mời cùng chỉnh sửa' : inviteInfo.role === 'VIEWER' ? 'Mời xem lịch trình' : 'Lời mời tham gia' }}</span>
        </span>

        <h1 class="text-xl font-extrabold text-slate-900">{{ inviteInfo.trip?.title }}</h1>

        <div class="flex flex-wrap items-center justify-center gap-3 text-sm text-slate-600">
          <span class="flex items-center gap-1">
            <MapPin class="w-3.5 h-3.5 text-brand-orange" />
            {{ inviteInfo.trip?.destination }}
          </span>
          <span class="flex items-center gap-1">
            <CalendarDays class="w-3.5 h-3.5 text-brand-blue" />
            {{ formatDate(inviteInfo.trip?.start_date) }} - {{ formatDate(inviteInfo.trip?.end_date) }}
          </span>
        </div>

        <p v-if="inviteInfo.trip?.owner?.full_name" class="text-sm text-slate-500 break-words">
          Tạo bởi <strong>{{ inviteInfo.trip?.owner?.full_name }}</strong>
        </p>

        <div v-if="!inviteInfo.is_active || inviteInfo.is_expired" class="p-3 rounded-2xl bg-rose-50 border border-rose-200 text-sm text-rose-700 font-semibold">
          {{ !inviteInfo.is_active ? 'Liên kết mời này đã bị tắt.' : 'Liên kết mời này đã hết hạn.' }}
        </div>

        <div v-if="errorMsg" class="p-3 rounded-2xl bg-rose-50 border border-rose-200 text-sm text-rose-700 font-medium">
          {{ errorMsg }}
        </div>
        <div v-if="successMsg" class="p-3 rounded-2xl bg-emerald-50 border border-emerald-200 text-sm text-emerald-700 font-semibold flex items-center justify-center gap-1.5">
          <CheckCircle2 class="w-4 h-4" />
          <span>{{ successMsg }}</span>
        </div>

        <div class="flex max-sm:flex-col-reverse gap-2.5 pt-2">
          <button
            type="button"
            class="flex-1 py-2.5 rounded-full border border-slate-200 text-sm font-bold text-slate-600 hover:bg-slate-50 cursor-pointer"
            @click="router.push('/dashboard')"
          >
            Để sau
          </button>
          <button
            type="button"
            :disabled="accepting || !inviteInfo.is_active || inviteInfo.is_expired"
            class="flex-1 py-2.5 rounded-full bg-teal-600 hover:bg-teal-700 text-white text-sm font-bold flex items-center justify-center gap-1.5 shadow-md cursor-pointer disabled:opacity-50"
            @click="handleAccept"
          >
            <Loader2 v-if="accepting" class="w-4 h-4 animate-spin" />
            <span>{{ accepting ? 'Đang tham gia...' : 'Tham gia' }}</span>
            <ArrowRight v-if="!accepting" class="w-4 h-4" />
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
