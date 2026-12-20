<script setup lang="ts">
import { imageInputHint, imageInputTypes, isSupportedImage } from '@/utils/image-input';
import { ref, computed, watch } from 'vue';
import { X, Loader2, Save, Globe, Lock, Link2, Upload, Trash2 } from 'lucide-vue-next';
import { updateTrip, uploadImage } from '@/services/trip.service';
import { useToastStore } from '@/stores/toast.store';
import type { Trip } from '@/types/trip';

const props = defineProps<{
  trip: Trip;
}>();

const emit = defineEmits<{
  (e: 'close'): void;
  (e: 'updated', updated: any): void;
}>();

const toastStore = useToastStore();
const toInputDate = (d?: string) => (d ? String(d).slice(0, 10) : '');

const title = ref(props.trip.title || '');
const destination = ref(props.trip.destination || props.trip.location || '');
const description = ref(props.trip.description || '');
const startDate = ref(toInputDate(props.trip.start_date));
const endDate = ref(toInputDate(props.trip.end_date));
const originalDuration = Date.parse(endDate.value) - Date.parse(startDate.value);
const coverImageUrl = ref(props.trip.cover_image_url || '');
const isUploadingCover = ref(false);
const coverInputRef = ref<HTMLInputElement | null>(null);
const visibility = ref<'PRIVATE' | 'UNLISTED' | 'PUBLIC'>(props.trip.visibility || 'PRIVATE');
const submitting = ref(false);
const errorMsg = ref('');

const isShortenedRange = computed(() =>
  Date.parse(endDate.value) - Date.parse(startDate.value) < originalDuration,
);

const onCoverFileChange = async (event: Event) => {
  const file = (event.target as HTMLInputElement).files?.[0];
  if (!file) return;
  if (!isSupportedImage(file)) {
    errorMsg.value = imageInputHint;
    return;
  }
  isUploadingCover.value = true;
  errorMsg.value = '';
  try {
    const url = await uploadImage(file);
    if (url) {
      coverImageUrl.value = url;
      toastStore.success('Đã tải ảnh bìa mới lên thành công.');
    }
  } catch (err: any) {
    errorMsg.value = err?.message || 'Không thể tải ảnh bìa lên Cloudinary.';
  } finally {
    isUploadingCover.value = false;
    if (coverInputRef.value) coverInputRef.value.value = '';
  }
};

watch(startDate, (val) => {
  if (endDate.value && val && endDate.value < val) {
    endDate.value = val;
  }
});

const canSubmit = computed(() => Boolean(title.value.trim() && destination.value.trim() && startDate.value && endDate.value));

const visibilityOptions = [
  { value: 'PRIVATE', label: 'Riêng tư', desc: 'Chỉ thành viên nhóm', icon: Lock },
  { value: 'UNLISTED', label: 'Không công khai', desc: 'Ai có link mới xem được', icon: Link2 },
  { value: 'PUBLIC', label: 'Công khai', desc: 'Hiển thị trên Khám phá', icon: Globe },
] as const;

const handleSubmit = async () => {
  if (!canSubmit.value || !props.trip.id || submitting.value || isUploadingCover.value) return;
  submitting.value = true;
  errorMsg.value = '';

  try {
    const res: any = await updateTrip(String(props.trip.id), {
      title: title.value.trim(),
      destination: destination.value.trim(),
      description: description.value.trim(),
      cover_image_url: coverImageUrl.value || '',
      start_date: startDate.value,
      end_date: endDate.value,
      visibility: visibility.value,
    });
    const updated = res?.data || res;
    toastStore.success(
      visibility.value === 'PUBLIC'
        ? 'Đã lưu thay đổi và công khai lên bảng tin Khám phá!'
        : 'Đã cập nhật thông tin chuyến đi.',
    );
    emit('updated', updated);
    emit('close');
  } catch (err: any) {
    const msg = err?.message;
    errorMsg.value = Array.isArray(msg) ? msg[0] : (msg || 'Không thể cập nhật thông tin chuyến đi.');
  } finally {
    submitting.value = false;
  }
};
</script>

<template>
  <Teleport to="body">
    <div class="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-xs flex items-center justify-center p-4" @mousedown.self="emit('close')">
      <section class="w-full max-w-lg bg-white rounded-3xl shadow-2xl border border-slate-100 overflow-hidden">
        <header class="px-6 py-4 border-b border-slate-100 flex items-center justify-between">
          <div>
            <h2 class="text-base font-extrabold text-slate-900">Chỉnh sửa chuyến đi</h2>
            <p class="text-xs text-slate-500">Cập nhật thông tin chung, thời gian và quyền riêng tư</p>
          </div>
          <button
            type="button"
            class="w-8 h-8 rounded-full hover:bg-slate-100 text-slate-500 flex items-center justify-center transition cursor-pointer"
            @click="emit('close')"
          >
            <X class="w-4 h-4" />
          </button>
        </header>

        <form class="p-6 space-y-4" @submit.prevent="handleSubmit">
          <div v-if="errorMsg" class="p-3 rounded-2xl bg-red-50 border border-red-200 text-xs text-red-700 font-medium">
            {{ errorMsg }}
          </div>

          <div>
            <label class="block text-xs font-bold text-slate-700 mb-1">Tên chuyến đi *</label>
            <input
              v-model="title"
              type="text"
              maxlength="120"
              required
              class="w-full px-3.5 py-2.5 text-xs rounded-xl border border-slate-200 focus:outline-none focus:border-teal-600"
            />
          </div>

          <div>
            <label class="block text-xs font-bold text-slate-700 mb-1">Điểm đến *</label>
            <input
              v-model="destination"
              type="text"
              maxlength="120"
              required
              class="w-full px-3.5 py-2.5 text-xs rounded-xl border border-slate-200 focus:outline-none focus:border-teal-600"
            />
          </div>

          <div>
            <label class="block text-xs font-bold text-slate-700 mb-1.5">Ảnh bìa chuyến đi</label>
            <div class="relative rounded-2xl border border-dashed border-slate-300 bg-slate-50 overflow-hidden">
              <img
                v-if="coverImageUrl"
                :src="coverImageUrl"
                alt="Ảnh bìa"
                class="w-full h-32 object-cover"
              />
              <div v-else class="h-24 flex items-center justify-center text-xs text-slate-400">
                Chưa có ảnh bìa riêng (đang dùng ảnh mặc định)
              </div>
              <div class="p-2.5 bg-white/95 border-t border-slate-100 flex items-center justify-between gap-2">
                <label class="px-3 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-bold flex items-center gap-1.5 cursor-pointer">
                  <Loader2 v-if="isUploadingCover" class="w-3.5 h-3.5 animate-spin" />
                  <Upload v-else class="w-3.5 h-3.5" />
                  <span>{{ isUploadingCover ? 'Đang tải...' : coverImageUrl ? 'Đổi ảnh bìa' : 'Tải ảnh bìa lên' }}</span>
                  <input
                    ref="coverInputRef"
                    type="file"
                    :accept="imageInputTypes"
                    class="hidden"
                    :disabled="isUploadingCover"
                    @change="onCoverFileChange"
                  />
                </label>
                <button
                  v-if="coverImageUrl"
                  type="button"
                  class="px-2.5 py-1.5 rounded-xl text-xs font-bold text-rose-600 hover:bg-rose-50 flex items-center gap-1 cursor-pointer"
                  @click="coverImageUrl = ''"
                >
                  <Trash2 class="w-3.5 h-3.5" />
                  <span>Gỡ ảnh</span>
                </button>
              </div>
            </div>
          </div>

          <div class="grid grid-cols-2 gap-3">
            <div>
              <label class="block text-xs font-bold text-slate-700 mb-1">Ngày đi *</label>
              <input
                v-model="startDate"
                type="date"
                required
                class="w-full px-3 py-2 text-xs rounded-xl border border-slate-200 focus:outline-none focus:border-teal-600"
              />
            </div>
            <div>
              <label class="block text-xs font-bold text-slate-700 mb-1">Ngày về *</label>
              <input
                v-model="endDate"
                type="date"
                :min="startDate"
                required
                class="w-full px-3 py-2 text-xs rounded-xl border border-slate-200 focus:outline-none focus:border-teal-600"
              />
            </div>
          </div>
          <p v-if="isShortenedRange" class="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-xl px-3 py-2">
            Lưu ý: Nếu rút ngắn số ngày, các địa điểm thuộc những ngày bị cắt sẽ được giữ lại trong Kho lưu tạm.
          </p>

          <div>
            <label class="block text-xs font-bold text-slate-700 mb-1">Mô tả ngắn</label>
            <textarea
              v-model="description"
              rows="2"
              placeholder="Ghi chú chung về hành trình..."
              class="w-full px-3.5 py-2 text-xs rounded-xl border border-slate-200 focus:outline-none focus:border-teal-600 resize-none"
            ></textarea>
          </div>

          <div>
            <label class="block text-xs font-bold text-slate-700 mb-1.5">Quyền riêng tư</label>
            <div class="grid grid-cols-3 gap-2">
              <button
                v-for="opt in visibilityOptions"
                :key="opt.value"
                type="button"
                :class="[
                  'p-2.5 rounded-xl border text-left transition cursor-pointer',
                  visibility === opt.value
                    ? 'border-teal-600 bg-teal-50/70 text-teal-900 ring-2 ring-teal-500/20'
                    : 'border-slate-200 hover:bg-slate-50 text-slate-700',
                ]"
                @click="visibility = opt.value"
              >
                <div class="flex items-center gap-1.5 text-xs font-bold">
                  <component :is="opt.icon" class="w-3.5 h-3.5" />
                  <span>{{ opt.label }}</span>
                </div>
                <p class="text-xs text-slate-500 mt-0.5">{{ opt.desc }}</p>
              </button>
            </div>
          </div>

          <div class="flex justify-end gap-2 pt-2">
            <button
              type="button"
              class="px-4 py-2 rounded-xl border border-slate-200 text-xs font-bold text-slate-600 hover:bg-slate-50 cursor-pointer"
              @click="emit('close')"
            >
              Hủy
            </button>
            <button
              type="submit"
              :disabled="!canSubmit || submitting || isUploadingCover"
              class="px-5 py-2 rounded-xl bg-teal-600 hover:bg-teal-700 text-white text-xs font-bold flex items-center gap-1.5 shadow-sm cursor-pointer disabled:opacity-60"
            >
              <Loader2 v-if="submitting" class="w-3.5 h-3.5 animate-spin" />
              <Save v-else class="w-3.5 h-3.5" />
              <span>{{ submitting ? 'Đang lưu...' : 'Lưu thay đổi' }}</span>
            </button>
          </div>
        </form>
      </section>
    </div>
  </Teleport>
</template>
