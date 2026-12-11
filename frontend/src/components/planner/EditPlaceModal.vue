<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import {
  Camera,
  Utensils,
  Hotel,
  Bus,
  MapPin,
  X,
  Check,
  ImagePlus,
  Loader2,
  Link2,
} from 'lucide-vue-next';
import { usePlannerStore } from '@/stores/plannerStore';
import { uploadImage } from '@/services/trip.service';
import { apiErrorMessage } from '@/services/api-error';
import { imageInputHint, imageInputTypes, isSupportedImage } from '@/utils/image-input';
import type { PlaceCategory } from '@/types/planner.type';

const plannerStore = usePlannerStore();

const editPlaceName = ref('');
const editStartTime = ref('08:00');
const editDuration = ref(60);
const editCategory = ref<PlaceCategory>('ATTRACTION');
const editNotes = ref('');
const editThumbnailUrl = ref('');

const fileInputRef = ref<HTMLInputElement | null>(null);
const selectedFile = ref<File | null>(null);
const localPreviewUrl = ref('');
const isSaving = ref(false);
const errorMsg = ref('');

const canonicalCategories: Array<{ key: PlaceCategory; name: string; icon: any }> = [
  { key: 'ATTRACTION', name: 'Tham quan', icon: Camera },
  { key: 'RESTAURANT', name: 'Ăn uống', icon: Utensils },
  { key: 'HOTEL', name: 'Lưu trú', icon: Hotel },
  { key: 'TRANSPORT', name: 'Di chuyển', icon: Bus },
  { key: 'OTHER', name: 'Khác', icon: MapPin },
];

const clearSelectedFile = () => {
  if (localPreviewUrl.value) {
    URL.revokeObjectURL(localPreviewUrl.value);
  }
  selectedFile.value = null;
  localPreviewUrl.value = '';
};

watch(
  () => plannerStore.editingPlace,
  (place) => {
    clearSelectedFile();
    errorMsg.value = '';
    if (!place) return;
    editPlaceName.value = place.placeName || '';
    editStartTime.value = place.startTime || '';
    editDuration.value = place.durationMinutes || 60;
    editCategory.value =
      place.category === 'FOOD'
        ? 'RESTAURANT'
        : place.category === 'SIGHTSEEING'
          ? 'ATTRACTION'
          : place.category || 'ATTRACTION';
    editNotes.value = place.notes || '';
    editThumbnailUrl.value = place.thumbnailUrl || '';
  },
  { immediate: true },
);

onBeforeUnmount(clearSelectedFile);

const previewImageSrc = computed(() => localPreviewUrl.value || editThumbnailUrl.value.trim());

const handleSelectFile = (event: Event) => {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = '';
  if (!file) return;

  if (!isSupportedImage(file)) {
    errorMsg.value = `Ảnh không hợp lệ (${imageInputHint}).`;
    return;
  }

  errorMsg.value = '';
  clearSelectedFile();
  selectedFile.value = file;
  localPreviewUrl.value = URL.createObjectURL(file);
};

const closeModal = () => {
  if (isSaving.value) return;
  clearSelectedFile();
  plannerStore.closePlaceEdit();
};

const handleSave = async () => {
  const target = plannerStore.editingPlace;
  if (!target || isSaving.value) return;

  const trimmedName = editPlaceName.value.trim();
  if (!trimmedName) {
    errorMsg.value = 'Tên địa điểm không được để trống.';
    return;
  }

  const trimmedUrl = editThumbnailUrl.value.trim();
  if (!selectedFile.value && trimmedUrl && !/^https?:\/\/.+/i.test(trimmedUrl)) {
    errorMsg.value = 'Link ảnh phải bắt đầu bằng http:// hoặc https://';
    return;
  }

  errorMsg.value = '';
  isSaving.value = true;
  try {
    let finalThumbnail = trimmedUrl;
    if (selectedFile.value) {
      try {
        const uploadedUrl = await uploadImage(selectedFile.value);
        if (!uploadedUrl) {
          throw new Error('Không nhận được đường dẫn ảnh sau khi tải lên.');
        }
        finalThumbnail = uploadedUrl;
      } catch (uploadErr) {
        errorMsg.value = apiErrorMessage(
          uploadErr,
          'Không thể tải ảnh lên Cloudinary (kiểm tra cấu hình CLOUDINARY_* hoặc dán URL ảnh trực tiếp).',
        );
        isSaving.value = false;
        return;
      }
    }

    await plannerStore.updatePlace(target.id, {
      placeName: trimmedName,
      startTime: editStartTime.value || undefined,
      durationMinutes: Math.max(1, Number(editDuration.value) || 60),
      category: editCategory.value,
      notes: editNotes.value,
      ...(finalThumbnail ? { thumbnailUrl: finalThumbnail } : {}),
    });
    clearSelectedFile();
    plannerStore.closePlaceEdit();
  } catch (err) {
    errorMsg.value = apiErrorMessage(err, 'Không thể lưu thay đổi địa điểm.');
  } finally {
    isSaving.value = false;
  }
};
</script>

<template>
  <Teleport to="body">
    <div
      v-if="plannerStore.editingPlace"
      class="fixed inset-0 z-50 bg-slate-900/45 backdrop-blur-xs flex items-center justify-center p-4"
      @click.self="closeModal"
    >
      <div
        class="bg-white rounded-3xl shadow-2xl border border-slate-100 p-5 w-full max-w-md max-h-[92vh] overflow-y-auto"
        @click.stop
      >
        <div class="flex items-center justify-between pb-3 border-b border-slate-100">
          <h3 class="text-sm font-black text-slate-900 truncate">
            Chỉnh sửa địa điểm
          </h3>
          <button
            type="button"
            class="p-1.5 rounded-full text-slate-400 hover:bg-slate-100 hover:text-slate-700 transition cursor-pointer"
            :disabled="isSaving"
            @click="closeModal"
          >
            <X class="w-4 h-4" />
          </button>
        </div>

        <form class="space-y-3.5 pt-4" @submit.prevent="handleSave">
          <!-- Place Name -->
          <div>
            <label class="block text-[11px] font-bold text-slate-700 mb-1">Tên địa điểm</label>
            <input
              v-model="editPlaceName"
              type="text"
              required
              maxlength="255"
              class="w-full bg-slate-50 border border-slate-200 text-xs rounded-xl px-3 py-2 focus:bg-white focus:outline-none focus:ring-2 focus:ring-brand-blue/30"
            />
          </div>

          <!-- Thumbnail Preview + URL / Upload -->
          <div class="space-y-2">
            <label class="block text-[11px] font-bold text-slate-700">Ảnh địa điểm</label>
            <div class="flex items-center gap-3 p-2.5 rounded-2xl border border-slate-200 bg-slate-50/70">
              <div class="w-16 h-16 rounded-xl overflow-hidden bg-slate-200 flex items-center justify-center flex-shrink-0 border border-slate-200">
                <img
                  v-if="previewImageSrc"
                  :src="previewImageSrc"
                  alt="Ảnh xem trước"
                  class="w-full h-full object-cover"
                />
                <ImagePlus v-else class="w-5 h-5 text-slate-400" />
              </div>

              <div class="flex-1 min-w-0 space-y-1.5">
                <div class="relative">
                  <Link2 class="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2 pointer-events-none" />
                  <input
                    v-model="editThumbnailUrl"
                    type="url"
                    placeholder="Dán link ảnh (https://...)"
                    class="w-full bg-white border border-slate-200 text-[11px] rounded-xl pl-8 pr-2.5 py-1.5 focus:outline-none focus:ring-2 focus:ring-brand-blue/30"
                    @input="clearSelectedFile"
                  />
                </div>
                <div class="flex items-center gap-2 flex-wrap">
                  <input
                    ref="fileInputRef"
                    type="file"
                    :accept="imageInputTypes"
                    hidden
                    @change="handleSelectFile"
                  />
                  <button
                    type="button"
                    class="text-[11px] font-bold text-brand-blue hover:underline cursor-pointer"
                    @click="fileInputRef?.click()"
                  >
                    Tải ảnh từ máy
                  </button>
                  <button
                    v-if="selectedFile"
                    type="button"
                    class="text-[11px] font-semibold text-slate-500 hover:underline cursor-pointer"
                    @click="clearSelectedFile"
                  >
                    Hủy file chọn
                  </button>
                  <span v-else class="text-[10px] text-slate-400">{{ imageInputHint }}</span>
                </div>
              </div>
            </div>
          </div>

          <!-- Start Time & Duration -->
          <div class="grid grid-cols-2 gap-3">
            <div>
              <label class="block text-[11px] font-bold text-slate-700 mb-1">Giờ bắt đầu</label>
              <input
                v-model="editStartTime"
                type="time"
                class="w-full bg-slate-50 border border-slate-200 text-xs rounded-xl px-3 py-2 focus:bg-white focus:outline-none focus:ring-2 focus:ring-brand-blue/30"
              />
            </div>
            <div>
              <label class="block text-[11px] font-bold text-slate-700 mb-1">Thời lượng (phút)</label>
              <input
                v-model.number="editDuration"
                type="number"
                step="1"
                min="1"
                class="w-full bg-slate-50 border border-slate-200 text-xs rounded-xl px-3 py-2 focus:bg-white focus:outline-none focus:ring-2 focus:ring-brand-blue/30"
              />
            </div>
          </div>

          <!-- Category Buttons -->
          <div>
            <label class="block text-[11px] font-bold text-slate-700 mb-1.5">Danh mục</label>
            <div class="grid grid-cols-2 gap-2">
              <button
                v-for="cat in canonicalCategories"
                :key="cat.key"
                type="button"
                :class="[
                  'px-2.5 py-1.5 rounded-xl text-[11px] font-bold flex items-center gap-1.5 border transition cursor-pointer',
                  editCategory === cat.key
                    ? 'border-brand-blue bg-blue-50 text-brand-blue ring-2 ring-brand-blue/20'
                    : 'border-slate-200 text-slate-600 hover:bg-slate-50',
                ]"
                @click="editCategory = cat.key"
              >
                <component :is="cat.icon" class="w-3.5 h-3.5" />
                <span>{{ cat.name }}</span>
              </button>
            </div>
          </div>

          <!-- Notes Textarea -->
          <div>
            <label class="block text-[11px] font-bold text-slate-700 mb-1">Ghi chú riêng</label>
            <textarea
              v-model="editNotes"
              rows="2"
              placeholder="Mã đặt chỗ, link mua vé, lưu ý món ngon..."
              class="w-full bg-slate-50 border border-slate-200 text-xs rounded-xl p-2.5 focus:bg-white focus:outline-none focus:ring-2 focus:ring-brand-blue/30"
            ></textarea>
          </div>

          <p v-if="errorMsg" class="text-xs font-medium text-red-600 bg-red-50 border border-red-200 rounded-xl px-3 py-2">
            {{ errorMsg }}
          </p>

          <!-- Footer Actions -->
          <div class="flex items-center justify-end gap-2 pt-3 border-t border-slate-100">
            <button
              type="button"
              class="px-3.5 py-1.5 rounded-full text-xs font-bold text-slate-600 hover:bg-slate-100 transition cursor-pointer"
              :disabled="isSaving"
              @click="closeModal"
            >
              Hủy
            </button>
            <button
              type="submit"
              :disabled="isSaving"
              class="px-4 py-1.5 rounded-full text-xs font-bold bg-brand-blue hover:bg-blue-600 disabled:opacity-60 text-white flex items-center gap-1.5 shadow-sm transition cursor-pointer"
            >
              <Loader2 v-if="isSaving" class="w-3.5 h-3.5 animate-spin" />
              <Check v-else class="w-3.5 h-3.5" />
              <span>{{ isSaving ? 'Đang lưu...' : 'Lưu thay đổi' }}</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  </Teleport>
</template>
