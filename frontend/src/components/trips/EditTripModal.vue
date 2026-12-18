<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue';
import { CalendarDays, ImagePlus, Pencil, X } from 'lucide-vue-next';
import type { Trip } from '@/types/trip';
import { getTripDayCount } from '@/utils/trip-date';
import { updateTrip, uploadImage } from '@/services/trip.service';
import { apiErrorMessage } from '@/services/api-error';
import { imageInputHint, imageInputTypes, isSupportedImage } from '@/utils/image-input';

const props = defineProps<{ trip: Trip }>();
const emit = defineEmits<{ close: []; updated: [trip: Trip] }>();
const dialog = ref<HTMLDialogElement>();
const saving = ref(false);
const error = ref('');
const coverInput = ref<HTMLInputElement>();
const coverFile = ref<File>();
const localCover = ref('');
const uploadedCover = ref('');
const coverPreview = computed(() => localCover.value || props.trip.cover_image_url);
const form = reactive({
  title: props.trip.title,
  description: props.trip.description || '',
  start_date: props.trip.start_date?.slice(0, 10) || '',
  end_date: props.trip.end_date?.slice(0, 10) || '',
});

const isShortened = computed(() => {
  const days = getTripDayCount(form.start_date, form.end_date);
  return days > 0 && days < getTripDayCount(props.trip.start_date ?? '', props.trip.end_date ?? '');
});

onMounted(() => dialog.value?.showModal());
onBeforeUnmount(clearCoverSelection);

function clearCoverSelection() {
  if (localCover.value) URL.revokeObjectURL(localCover.value);
  coverFile.value = undefined;
  localCover.value = '';
  uploadedCover.value = '';
}

function selectCover(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = '';
  if (!file) return;
  if (!isSupportedImage(file)) {
    error.value = 'Vui lòng chọn ảnh JPG, PNG hoặc WebP tối đa 5 MB.';
    return;
  }

  error.value = '';
  clearCoverSelection();
  coverFile.value = file;
  localCover.value = URL.createObjectURL(file);
}

function close() {
  if (!saving.value) emit('close');
}

async function save() {
  if (saving.value || !props.trip.id || !form.title.trim()) return;
  error.value = '';
  const duration = getTripDayCount(form.start_date, form.end_date);
  if (duration < 1 || duration > 365) {
    error.value = 'Ngày về phải từ ngày đi trở đi. Chuyến đi tối đa 365 ngày.';
    return;
  }

  saving.value = true;
  try {
    if (coverFile.value && !uploadedCover.value) {
      uploadedCover.value = await uploadImage(coverFile.value);
      if (!uploadedCover.value) throw new Error('Không nhận được đường dẫn ảnh bìa.');
    }
    const response = await updateTrip(props.trip.id, {
      ...form,
      title: form.title.trim(),
      description: form.description.trim(),
      ...(uploadedCover.value ? { cover_image_url: uploadedCover.value } : {}),
    });
    emit('updated', response.data);
  } catch (cause) {
    error.value = apiErrorMessage(cause, 'Không thể lưu chuyến đi.');
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <Teleport to="body">
    <dialog ref="dialog" class="edit-dialog" aria-labelledby="edit-trip-title" @cancel.prevent="close" @click.self="close">
      <div class="rounded-2xl bg-white">
        <header class="flex items-start gap-3 border-b border-slate-100 px-5 py-5 sm:px-6">
          <span class="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-teal-50 text-teal-700"><Pencil :size="18" /></span>
          <div class="flex-1">
            <h2 id="edit-trip-title" class="text-lg font-extrabold text-slate-900">Chỉnh sửa chuyến đi</h2>
            <p v-if="trip.destination" class="mt-0.5 text-sm text-slate-500">{{ trip.destination }}</p>
          </div>
          <button type="button" aria-label="Đóng chỉnh sửa" class="rounded-lg p-2 text-slate-500 hover:bg-slate-100 disabled:opacity-60" :disabled="saving" @click="close"><X :size="18" /></button>
        </header>
        <form class="px-5 py-5 sm:px-6" @submit.prevent="save">
          <fieldset :disabled="saving" class="space-y-4">
            <label>Tên chuyến đi<input v-model.trim="form.title" autofocus required maxlength="255" /></label>
            <label>Mô tả<textarea v-model="form.description" rows="3" /></label>
            <div class="grid gap-4 sm:grid-cols-2">
              <label><span class="flex items-center gap-1.5"><CalendarDays :size="15" /> Ngày đi</span><input v-model="form.start_date" type="date" required /></label>
              <label><span class="flex items-center gap-1.5"><CalendarDays :size="15" /> Ngày về</span><input v-model="form.end_date" type="date" :min="form.start_date" required /></label>
            </div>
            <p v-if="isShortened" class="text-xs text-amber-700">Địa điểm ở những ngày bị cắt sẽ được chuyển vào Kho lưu tạm.</p>
            <div class="flex flex-wrap items-center gap-3 rounded-xl border border-slate-200 bg-slate-50 p-2.5">
              <div class="grid h-14 w-24 shrink-0 place-items-center overflow-hidden rounded-lg bg-teal-50 text-teal-700">
                <img v-if="coverPreview" :src="coverPreview" alt="Ảnh bìa xem trước" class="h-full w-full object-cover" />
                <ImagePlus v-else :size="20" aria-hidden="true" />
              </div>
              <div class="min-w-0 flex-1">
                <input ref="coverInput" type="file" :accept="imageInputTypes" hidden @change="selectCover" />
                <div class="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <button type="button" class="rounded-md text-sm font-bold text-teal-800 hover:underline" @click="coverInput?.click()">Đổi ảnh bìa</button>
                  <button v-if="coverFile" type="button" class="rounded-md text-xs font-semibold text-slate-600 hover:underline" @click="clearCoverSelection">Bỏ ảnh mới</button>
                </div>
                <p class="mt-1 break-words text-xs text-slate-500">{{ coverFile?.name || imageInputHint }}</p>
              </div>
            </div>
          </fieldset>
          <p v-if="error" role="alert" class="mt-3 text-sm text-rose-700">{{ error }}</p>
          <footer class="mt-5 flex flex-wrap justify-end gap-2 border-t border-slate-100 pt-4">
            <button type="button" class="rounded-xl px-4 py-2.5 text-sm font-bold text-slate-600 transition hover:bg-slate-100 disabled:opacity-60" :disabled="saving" @click="close">Hủy</button>
            <button type="submit" class="rounded-xl bg-teal-700 px-4 py-2.5 text-sm font-bold text-white transition hover:bg-teal-800 disabled:opacity-60" :disabled="saving || !form.title.trim()">
              {{ saving ? 'Đang lưu…' : 'Lưu thay đổi' }}
            </button>
          </footer>
        </form>
      </div>
    </dialog>
  </Teleport>
</template>

<style scoped>
.edit-dialog {
  @apply w-[calc(100%-2rem)] max-w-lg rounded-2xl bg-transparent p-0 shadow-2xl;
  max-height: calc(100dvh - 2rem);
}
.edit-dialog::backdrop { background: rgb(15 23 42 / 56%); backdrop-filter: blur(3px); }
label { @apply block text-sm font-semibold text-slate-700; }
input:not([type="file"]), textarea {
  @apply mt-1.5 w-full min-w-0 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5 text-sm font-normal text-slate-800 outline-none transition focus:border-teal-600 focus:ring-2 focus:ring-teal-100;
}
@media (prefers-reduced-motion: no-preference) {
  .edit-dialog[open] { animation: dialog-enter 180ms ease-out; }
  @keyframes dialog-enter { from { opacity: 0; transform: translateY(8px) scale(.98); } }
}
</style>
