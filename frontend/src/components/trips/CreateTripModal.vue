<script setup lang="ts">
import { imageInputHint, imageInputTypes, isSupportedImage } from '@/utils/image-input';
import { CalendarDays, Route, X, ImagePlus, LockKeyhole, Link2, Globe2 } from 'lucide-vue-next';
import AiPlanner from './AiPlanner.vue'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useAuthStore } from '@/stores/auth.store';
import { useActivityStore } from '@/stores/activity.store';
import { useToastStore } from '@/stores/toast.store';
import { createTrip, uploadImage } from '@/services/trip.service';
import { goongService } from '@/services/goong.service';
import { useDebounce } from '@/composables/useDebounce';
import { formatTripDate, getTripDays } from '@/utils/trip-date';
import type { Trip } from '@/types/trip';

const props = defineProps<{ startWithAi?: boolean }>();
const useAi = ref(!!props.startWithAi);
const errorNotice = ref<HTMLElement>();
watch(errorNotice, el => el?.scrollIntoView({ block: 'nearest' }), { flush: 'post' });
const aiOpened = ref(useAi.value);
watch(useAi, active => { if (active) aiOpened.value = true; });
const emit = defineEmits<{
  (e: 'close'): void;
  (e: 'created', trip: Trip): void;
}>();

const authStore = useAuthStore();
const activityStore = useActivityStore();
const toastStore = useToastStore();
const img = (name: string) => new URL(`../../assets/my_planner/${name}`, import.meta.url).href;

let keepPreview = false;
const title = ref('');
const destination = ref('');
const description = ref('');
const visibility = ref<'PRIVATE' | 'UNLISTED' | 'PUBLIC'>('PRIVATE');
const startDate = ref('');
const endDate = ref('');
const coverFile = ref<File | null>(null);
const coverPreview = ref('');
const isUploadingCover = ref(false);
const submitting = ref(false);
const formError = ref('');
const titleInput = ref<HTMLInputElement | null>(null);

// Destination Autocomplete
const destinationSuggestions = ref<Array<{ id: string; name: string; description: string; placeId?: string; lat?: number; lng?: number }>>([]);
const isSearchingDestination = ref(false);
const showDestinationDropdown = ref(false);
const debouncedDestination = useDebounce(destination, 250);

watch(debouncedDestination, async (val) => {
  const query = val?.trim() || '';
  if (query.length < 2) {
    destinationSuggestions.value = [];
    showDestinationDropdown.value = false;
    return;
  }
  isSearchingDestination.value = true;
  try {
    const results = await goongService.searchDestinations(query);
    destinationSuggestions.value = results;
    showDestinationDropdown.value = results.length > 0;
  } catch {
    destinationSuggestions.value = [];
  } finally {
    isSearchingDestination.value = false;
  }
});

const selectDestination = (item: { name: string; description: string }) => {
  destination.value = item.name;
  showDestinationDropdown.value = false;
};

const hideDropdown = () => {
  setTimeout(() => {
    showDestinationDropdown.value = false;
  }, 200);
};

const days = computed(() => getTripDays(startDate.value, endDate.value));
const canSubmit = computed(() => Boolean(title.value.trim() && destination.value.trim() && days.value.length > 0));

const dayLabel = (day: Date) =>
  new Intl.DateTimeFormat('vi-VN', { day: '2-digit', month: '2-digit' }).format(day);

// Nếu ngày bắt đầu lùi qua ngày kết thúc thì xoá ngày kết thúc
watch(startDate, (value) => {
  if (endDate.value && endDate.value < value) endDate.value = '';
});

const revokePreview = () => {
  if (coverPreview.value.startsWith('blob:')) URL.revokeObjectURL(coverPreview.value);
};

const handleEscape = (event: KeyboardEvent) => {
  if (event.key === 'Escape') emit('close');
};

onMounted(() => {
  document.body.style.overflow = 'hidden';
  window.addEventListener('keydown', handleEscape);
  if (!useAi.value) titleInput.value?.focus();
});

onBeforeUnmount(() => {
  document.body.style.overflow = '';
  window.removeEventListener('keydown', handleEscape);
  if (!keepPreview) revokePreview();
});

const onFileChange = async (event: Event) => {
  const file = (event.target as HTMLInputElement).files?.[0];
  if (!file) return;
  if (!isSupportedImage(file)) {
    formError.value = imageInputHint;
    return;
  }
  revokePreview();
  coverFile.value = file;
  coverPreview.value = URL.createObjectURL(file);
  formError.value = '';

  // Tự động tải ảnh lên Cloudinary
  isUploadingCover.value = true;
  try {
    const url = await uploadImage(file);
    if (url) {
      revokePreview();
      coverPreview.value = url;
    }
  } catch (err: any) {
    console.error('Lỗi khi tải ảnh:', err);
    formError.value = 'Không thể tải ảnh lên: ' + errorMessage(err, 'Lỗi kết nối máy chủ');
  } finally {
    isUploadingCover.value = false;
  }
};

const errorMessage = (error: unknown, fallback: string) => {
  const e = error as any;
  if (e?.message) {
    if (Array.isArray(e.message)) return e.message[0];
    return e.message;
  }
  if (e?.error) return e.error;
  return fallback;
};

const submitTrip = async () => {
  if (!canSubmit.value || submitting.value || isUploadingCover.value) return;
  submitting.value = true;
  formError.value = '';

  try {
    let finalCoverUrl = '';

    // Nếu ảnh vẫn là blob (chưa upload xong) và có file, thực hiện upload trước
    if (coverPreview.value.startsWith('blob:') && coverFile.value) {
      try {
        finalCoverUrl = await uploadImage(coverFile.value);
      } catch (err) {
        console.warn('Lỗi tải ảnh:', err);
      }
    } else if (coverPreview.value && !coverPreview.value.startsWith('blob:')) {
      finalCoverUrl = coverPreview.value;
    }

    const payload: any = {
      title: title.value.trim(),
      destination: destination.value.trim(),
      start_date: startDate.value,
      end_date: endDate.value,
      visibility: visibility.value,
    };

    if (description.value.trim()) payload.description = description.value.trim();
    if (finalCoverUrl) {
      payload.cover_image_url = finalCoverUrl;
    }

    const response: any = await createTrip(payload);
    const created = response?.data || response;

    const start = formatTripDate(startDate.value).slice(0, 5);
    const end = formatTripDate(endDate.value).slice(0, 5);

    keepPreview = Boolean(finalCoverUrl);
    activityStore.addActivity({
      type: 'CREATE_TRIP',
      text: `Bạn vừa tạo chuyến đi "${created?.title || title.value}"`,
    });
    toastStore.success(
      visibility.value === 'PUBLIC'
        ? `Đã tạo chuyến đi "${created?.title || title.value}" và đăng lên Khám phá!`
        : `Đã tạo chuyến đi "${created?.title || title.value}".`,
    );
    emit('created', {
      id: created?.id,
      title: created?.title || title.value,
      dates: `${start} - ${end}`,
      duration: `${days.value.length} ngày`,
      members: 1,
      location: created?.destination || destination.value,
      destination: created?.destination || destination.value,
      author: authStore.displayName,
      owner: authStore.user ? { id: authStore.user.id, full_name: authStore.displayName } : undefined,
      image: created?.cover_image_url || finalCoverUrl || '',
      cover_image_url: created?.cover_image_url || finalCoverUrl || undefined,
      visibility: created?.visibility || visibility.value,
      my_role: 'OWNER',
      status: visibility.value === 'PUBLIC' ? 'Công khai' : visibility.value === 'UNLISTED' ? 'Chia sẻ qua link' : 'Đang lên kế hoạch',
      secondary: 'Của tôi',
      start_date: created?.start_date || startDate.value,
      end_date: created?.end_date || endDate.value,
      days: created?.days || [],
      _count: created?._count,
    });
    emit('close');
  } catch (error) {
    formError.value = errorMessage(error, 'Không thể tạo chuyến đi.');
  } finally {
    submitting.value = false;
  }
};
</script>

<template>
  <Teleport to="body">
    <div class="modal-backdrop" role="presentation" @mousedown.self="emit('close')">
      <section class="create-trip-modal" role="dialog" aria-modal="true" aria-labelledby="create-trip-title">
        <header class="modal-header">
          <div>
            <h2 id="create-trip-title">Tạo chuyến đi mới</h2>
          </div>
          <button class="modal-close" type="button" aria-label="Đóng" @click="emit('close')"><X :size="20" /></button>
        </header>

        <div class="trip-mode" role="group" aria-label="Cách tạo chuyến đi">
          <button type="button" :aria-pressed="!useAi" @click="useAi=false"><CalendarDays :size="17" /> Tự lên lịch</button>
          <button type="button" :aria-pressed="useAi" @click="useAi=true"><Route :size="17" /> Trợ lý AI</button>
        </div>
        <AiPlanner v-if="aiOpened" v-show="useAi" @close="emit('close')" />
        <form v-show="!useAi" class="create-trip-form" @submit.prevent="submitTrip">
          <label class="form-field">
            <span>Tên chuyến đi <b>*</b></span>
            <input ref="titleInput" v-model="title" placeholder="Ví dụ: Khám phá Đà Lạt" maxlength="80" required />
            <small class="character-count">{{ title.length }}/80</small>
          </label>

          <div class="form-field">
            <span>Điểm đến chính <b>*</b></span>
            <div class="destination-container">
              <div class="input-with-icon">
                <img :src="img('icon_location.svg')" alt="" />
                <input
                  v-model="destination"
                  placeholder="Thành phố, quốc gia"
                  required
                  autocomplete="off"
                  @focus="showDestinationDropdown = destinationSuggestions.length > 0"
                  @blur="hideDropdown"
                />
              </div>

              <!-- Autocomplete Dropdown List -->
              <div
                v-if="showDestinationDropdown && destinationSuggestions.length > 0"
                class="autocomplete-dropdown"
              >
                <div
                  v-for="item in destinationSuggestions"
                  :key="item.id"
                  class="autocomplete-item"
                  @mousedown.prevent="selectDestination(item)"
                >
                  <img :src="img('icon_location.svg')" class="autocomplete-icon" alt="" />
                  <div class="autocomplete-text">
                    <div class="autocomplete-name">{{ item.name }}</div>
                    <div class="autocomplete-desc">{{ item.description }}</div>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <fieldset class="date-fieldset">
            <legend class="sr-only">Thời gian chuyến đi</legend>
            <div class="date-range">
              <label>
                <span>Ngày bắt đầu <b>*</b></span>
                <input v-model="startDate" type="date" required />
              </label>

              <label>
                <span>Ngày kết thúc <b>*</b></span>
                <input v-model="endDate" type="date" :min="startDate" required />
              </label>
            </div>
          </fieldset>

          <div v-if="days.length > 0" class="days-preview">
            <div class="days-preview-heading">
              <img :src="img('icon_calendar.png')" alt="" />
              <div>
                <strong>{{ formatTripDate(startDate) }} – {{ formatTripDate(endDate) }}</strong>
                <p>
                  Chuyến đi kéo dài {{ days.length }} ngày. Hệ thống sẽ tạo sẵn {{ days.length }} ngày trong lịch trình.
                </p>
              </div>
            </div>
            <div class="day-chips">
              <span v-for="(day, index) in days.slice(0, 5)" :key="day.toISOString()">
                Ngày {{ index + 1 }} · {{ dayLabel(day) }}
              </span>
              <span v-if="days.length > 5" class="more-days">+{{ days.length - 5 }} ngày nữa</span>
            </div>
          </div>

          <label class="form-field">
            <span>Mô tả ngắn</span>
            <textarea
              v-model="description"
              class="trip-description"
              placeholder="Bạn mong chờ điều gì trong chuyến đi này?"
              maxlength="300"
              rows="3"
            />
            <small class="description-count">{{ description.length }}/300</small>
          </label>

          <fieldset class="cover-fieldset">
            <legend>Ảnh bìa</legend>
            <label class="cover-dropzone" :class="{ 'has-preview': coverPreview, 'is-uploading': isUploadingCover }">
              <template v-if="coverPreview">
                <img :src="coverPreview" alt="Ảnh bìa xem trước" />
                <span class="cover-overlay">
                  {{ isUploadingCover ? 'Đang tải lên...' : 'Đổi ảnh bìa' }}
                </span>
              </template>
              <div v-else>
                <span class="upload-symbol" aria-hidden="true"><ImagePlus :size="21" /></span>
                <strong>{{ isUploadingCover ? 'Đang tải ảnh…' : 'Chọn ảnh bìa' }}</strong>
                <small>{{ imageInputHint }}</small>
              </div>
              <input type="file" :accept="imageInputTypes" :disabled="isUploadingCover" @change="onFileChange" />
            </label>
          </fieldset>

          <fieldset class="visibility-fieldset">
            <legend>Ai có thể xem?</legend>
            <div class="visibility-grid">
              <button
                type="button"
                class="vis-option"
                :aria-pressed="visibility === 'PRIVATE'"
                @click="visibility = 'PRIVATE'"
              >
                <strong><LockKeyhole :size="16" /> Riêng tư</strong>
                <small>Bạn và người được mời</small>
              </button>
              <button
                type="button"
                class="vis-option"
                :aria-pressed="visibility === 'UNLISTED'"
                @click="visibility = 'UNLISTED'"
              >
                <strong><Link2 :size="16" /> Qua liên kết</strong>
                <small>Người có đường dẫn</small>
              </button>
              <button
                type="button"
                class="vis-option"
                :aria-pressed="visibility === 'PUBLIC'"
                @click="visibility = 'PUBLIC'"
              >
                <strong><Globe2 :size="16" /> Công khai</strong>
                <small>Hiện trong Khám phá</small>
              </button>
            </div>
          </fieldset>

          <p v-if="formError" class="form-error" role="alert" ref="errorNotice">{{ formError }}</p>

          <footer class="modal-footer">
            <button class="cancel-button" type="button" @click="emit('close')">Hủy</button>
            <button class="create-button" type="submit" :disabled="!canSubmit || submitting || isUploadingCover">
              {{ submitting ? 'Đang tạo...' : isUploadingCover ? 'Đang tải ảnh...' : 'Tạo chuyến đi' }}
            </button>
          </footer>
        </form>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>

.modal-backdrop {
  position: fixed; inset: 0; z-index: 100; display: grid; place-items: center;
  grid-template-columns: minmax(0,1fr); padding: 16px;
  background: rgb(15 35 53 / 44%); backdrop-filter: blur(5px);
  animation: modal-fade-in 160ms ease-out;
}
.create-trip-modal {
  --gutter: 26px;
  width: min(760px,100%); max-height: calc(100dvh - 32px);
  display: flex; flex-direction: column; overflow: hidden;
  background: white; color: #0f172a; color-scheme: light;
  border-radius: 22px; box-shadow: 0 20px 64px #0f172a38;
  animation: modal-rise 200ms ease-out;
}
.modal-header { display:flex; justify-content:space-between; align-items:center; padding:18px var(--gutter) 12px; }
.modal-header h2 { font-size:23px; font-weight:800; letter-spacing:-.03em; }
.modal-close { display:grid; place-items:center; width:36px; height:36px; border-radius:50%; background:#f1f5f9; color:#475569; }
.modal-close:hover { background:#e2e8f0; }
.trip-mode { display:flex; background:#f1f5f9; border-radius:13px; padding:4px; margin:0 var(--gutter) 4px; }
.trip-mode button { flex:1; display:flex; align-items:center; justify-content:center; gap:8px; min-height:40px; color:#475569; font-size:14px; font-weight:600; border-radius:10px; transition:background .15s; }
.trip-mode button:hover { color:#0f766e; }
.trip-mode [aria-pressed=true] { background:white; color:#0f766e; box-shadow:0 1px 4px #0f172a20; }
button { cursor:pointer; }
.create-trip-form, .create-trip-modal > :deep(.assistant) {
  overflow-y:auto; overscroll-behavior:contain; scroll-padding-bottom:92px;
  padding:16px var(--gutter) 0;
}
.create-trip-form { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:16px; grid-auto-rows:max-content; }
.create-trip-form > * { min-width:0; }
.date-fieldset,.days-preview,.visibility-fieldset,.modal-footer,.form-error { grid-column:1/-1; }
.form-field { position: relative; display: block; margin-bottom: 0; }
.form-field > span, .date-fieldset legend, .cover-fieldset > legend { display: block; margin-bottom: 8px; padding: 0; color: #1e293b; font-size: 14px; font-weight: 600; }
.form-field b, .date-fieldset b { color: #df4d64; }
.form-field > input, .input-with-icon, .date-range input { width: 100%; height: 44px; border: 1px solid #cbd5e1; border-radius: 10px; background: white; color: #152d3a; font-size: 14px; font-weight: 400; outline: 0; transition: border-color 150ms ease, box-shadow 150ms ease; }
.form-field > input { padding: 0 54px 0 15px; }
.form-field > input:focus, .input-with-icon:focus-within, .date-range input:focus, .trip-description:focus { border-color: #128078; box-shadow: 0 0 0 3px #ccfbf1; }
.form-field input::placeholder, .form-field textarea::placeholder { color: #788597; }
.character-count { position: absolute; right: 13px; bottom: 13px; color: #788597; font-size: 12px; }

.destination-container { position: relative; width: 100%; }
.input-with-icon { display: flex; align-items: center; padding: 0 14px; }
.input-with-icon img { width: 21px; height: 21px; margin-right: 8px; flex-shrink: 0; }
.input-with-icon input { min-width: 0; flex: 1; border: 0; outline: 0; background: transparent; height: 100%; font-size: 14px; color: #152d3a; }

.autocomplete-dropdown {
  position: absolute;
  top: calc(100% + 5px);
  left: 0;
  right: 0;
  background: white;
  border: 1px solid rgb(107 195 242 / 45%);
  border-radius: 14px;
  box-shadow: 0 12px 30px rgba(4, 59, 92, 0.16);
  max-height: 220px;
  overflow-y: auto;
  z-index: 60;
  padding: 6px;
}
.autocomplete-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 12px;
  border-radius: 10px;
  cursor: pointer;
  transition: background 120ms ease;
}
.autocomplete-item:hover {
  background: rgb(107 195 242 / 14%);
}
.autocomplete-icon {
  width: 18px;
  height: 18px;
  flex-shrink: 0;
  opacity: 0.7;
}
.autocomplete-text {
  min-width: 0;
  flex: 1;
}
.autocomplete-name {
  font-size: 13px;
  font-weight: 700;
  color: #043b5c;
}
.autocomplete-desc {
  font-size: 12px;
  color: #475569;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.trip-description { width: 100%; display:block; height:100px; min-height:100px; resize: vertical; border: 1px solid #cbd5e1; border-radius: 10px; background: white; color: #152d3a; padding: 12px 15px 25px; font-size: 14px; outline: 0; }
.description-count { position: absolute; right: 13px; bottom: 9px; color: #788597; font-size: 12px; }

.cover-fieldset, .date-fieldset, .visibility-fieldset { min-width: 0; margin: 0; border: 0; padding: 0; }
.visibility-fieldset legend { display: block; margin-bottom: 8px; padding: 0; color: #1e293b; font-size: 14px; font-weight: 600; }
.visibility-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }
.vis-option { display: flex; flex-direction: column; align-items: flex-start; gap: 3px; padding: 11px 12px; border: 1px solid #cbd5e1; border-radius: 10px; background: white; text-align: left; cursor: pointer; transition: all 140ms ease; }
.vis-option strong { display:flex; align-items:center; gap:6px; font-size: 13px; color: #152d3a; }
.vis-option small { font-size: 12px; color: #475569; line-height: 1.35; }
.vis-option[aria-pressed=true] { border-color: #128078; background: rgb(18 128 120 / 8%);  }
@media (max-width: 600px) { .visibility-grid { grid-template-columns: 1fr; } }
.cover-dropzone { position: relative; display: grid; width: 100%; height: 100px; margin-top: 0; overflow: hidden; place-items: center; border: 1.5px dashed rgb(18 128 120 / 52%); border-radius: 15px; background:#f8fafc; cursor: pointer; transition: opacity 150ms ease; }
.cover-dropzone.is-uploading { opacity: 0.7; cursor: wait; }
.cover-dropzone > div { display: flex; align-items: center; flex-direction: column; gap: 3px; color: #0f766e; text-align: center; }
.cover-dropzone strong { font-size: 13px; font-weight: 600; }
.cover-dropzone small { color: #64748b; font-size: 12px; }
.cover-dropzone:hover, .cover-dropzone:focus-within { border-color:#0d9488; background:#f0fdfa; }
.cover-dropzone > img { position:absolute; inset:0; }
.cover-dropzone input { position: absolute; width: 1px; height: 1px; opacity: 0; }
.cover-dropzone.has-preview { border-style: solid; }
.cover-dropzone > img { width: 100%; height: 100%; object-fit: cover; }
.cover-overlay { position: absolute; right: 12px; bottom: 12px; border-radius: 9px; background: rgb(255 255 255 / 92%); color: #0a5954; padding: 7px 11px; font-size: 12px; font-weight: 600; box-shadow: 0 2px 8px rgb(0 0 0 / 18%); }

.date-range { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); align-items:end; gap:16px; }
.date-range label > span { display: block; margin-bottom:8px; color:#1e293b; font-size:14px; font-weight:600; }
.date-range input { padding: 0 13px; font-weight: 500; color-scheme: light; }
.days-preview { margin-top: 3px; padding: 16px; border: 1px solid rgb(107 195 242 / 42%); border-radius: 15px; background: #f0fdfa; }
.days-preview-heading { display: flex; align-items: flex-start; }
.days-preview-heading img { width: 25px; height: 25px; margin: 1px 10px 0 0; opacity: 0.68; }
.days-preview-heading strong { color: #0a5954; font-size: 14px; font-weight: 600; }
.days-preview-heading p { margin: 3px 0 0; color: #5f6f68; font-size: 12px; line-height: 1.6; }
.day-chips { display: flex; flex-wrap: wrap; gap: 7px; margin-top: 12px; }
.day-chips span { display: inline-flex; align-items: center; height: 28px; padding: 0 10px; border-radius: 14px; background: white; color: #175d70; font-size: 12px; font-weight: 500; box-shadow: 0 1px 3px rgb(0 0 0 / 8%); }
.day-chips .more-days { background: #128078; color: white; }

.form-error { margin: 14px 0 0; border-radius: 10px; background: rgb(244 65 96 / 10%); color: #a62f45; padding: 10px 12px; font-size: 12px; font-weight: 500; }

.modal-footer { display: flex; justify-content: flex-end; gap: 11px; position:sticky; bottom:0; background:white; z-index:2; border-top:1px solid #e2e8f0; padding:14px var(--gutter); margin-inline:calc(-1 * var(--gutter)); }
.modal-footer button { height: 44px; border-radius: 24px; padding: 0 22px; font-size: 14px; font-weight: 600; cursor: pointer; }
.cancel-button { border: 1px solid rgb(117 125 111 / 34%); background: white; color: #5b6862; }
.create-button { min-width: 148px; border: 0; background: #128078; box-shadow: 0 4px 10px rgb(18 128 120 / 22%); color: white; }
.create-button:not(:disabled):hover { background: #0d716a; }
.create-button:disabled { cursor: not-allowed; background:#e2e8f0; color:#475569; box-shadow: none; }

@keyframes modal-fade-in { from { opacity: 0; } }
@keyframes modal-rise { from { transform: translateY(14px) scale(0.985); opacity: 0; } }

@media (max-width: 640px) {
  .modal-backdrop { padding: 0; align-items:end; }
  .create-trip-modal { --gutter:16px; max-height:96dvh; border-radius:20px 20px 0 0; }
  .modal-header { padding-block:12px; }
  .modal-header h2 { font-size:20px; }
  .create-trip-form { grid-template-columns:minmax(0,1fr); gap:14px; }
  .date-range { gap:8px; }
  .date-range label { min-width:0; }
  .date-range input { padding:0 5px; min-width:0; }
  .modal-footer { padding-bottom:max(14px,env(safe-area-inset-bottom)); }
  .modal-footer button { flex:1; padding-inline:12px; }
  .form-field input, .form-field textarea { font-size:16px; }
}
@media (max-width:359px) { .date-range { grid-template-columns:1fr; } }
</style>
