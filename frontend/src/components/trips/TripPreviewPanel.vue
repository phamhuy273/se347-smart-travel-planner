<script setup lang="ts">
import { Link2, X } from 'lucide-vue-next';
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useRouter } from 'vue-router';

const props = defineProps<{ tripId: string }>();
const emit = defineEmits<{ close: [] }>();
const SharedTripView = defineAsyncComponent(() => import('@/views/trips/SharedTripView.vue'));
const router = useRouter();
const dialog = ref<HTMLDialogElement | null>(null);
const shareButton = ref<HTMLButtonElement | null>(null);
const linkInput = ref<HTMLInputElement | null>(null);
const shareable = ref(false);
const shareOpen = ref(false);
const copyMessage = ref('');
const publicLink = computed(() => {
  const { href } = router.resolve({
    name: 'SharedTrip',
    params: { id: props.tripId },
  });
  return new URL(href, window.location.origin).href;
});

function selectLink() {
  linkInput.value?.focus();
  linkInput.value?.select();
}

function closeShare() {
  shareOpen.value = false;
  copyMessage.value = '';
  shareButton.value?.focus();
}

async function toggleShare() {
  if (shareOpen.value) {
    closeShare();
    return;
  }
  shareOpen.value = true;
  await nextTick();
  selectLink();
}

async function copyLink() {
  try {
    if (navigator.clipboard) {
      await navigator.clipboard.writeText(publicLink.value);
      copyMessage.value = 'Đã sao chép liên kết.';
      return;
    }
  } catch {
    // Select the link for manual copying when clipboard access is denied.
  }
  copyMessage.value = 'Hãy sao chép liên kết đã chọn.';
  selectLink();
}

function dismiss() {
  if (shareOpen.value) closeShare();
  else emit('close');
}

watch(shareable, (value) => {
  if (!value) {
    shareOpen.value = false;
    copyMessage.value = '';
  }
});

onMounted(() => dialog.value?.showModal());
onBeforeUnmount(() => dialog.value?.close());
</script>

<template>
  <Teleport to="body">
    <dialog ref="dialog" class="trip-preview border-0 bg-slate-50 p-0 text-slate-900 shadow-xl"
      aria-labelledby="trip-preview-title" @cancel.prevent="dismiss" @click.self="emit('close')">
      <div class="flex h-full min-h-0 flex-col">
        <header class="relative z-10 flex shrink-0 items-center justify-between gap-2 border-b border-slate-200 bg-white px-3 py-2 sm:px-5">
          <h2 id="trip-preview-title" class="text-sm font-extrabold sm:text-base">Chi tiết lịch trình</h2>
          <div class="flex shrink-0 items-center gap-1.5 sm:gap-3">
            <button v-if="shareable" ref="shareButton" type="button" :aria-expanded="shareOpen"
              :aria-controls="shareOpen ? 'trip-share-link' : undefined"
              class="inline-flex min-h-10 items-center gap-1 rounded-full px-2 text-xs font-semibold text-teal-700 hover:bg-teal-50"
              @click="toggleShare">
              <Link2 :size="16" aria-hidden="true" /> Trang chia sẻ
            </button>
            <button type="button" autofocus aria-label="Đóng chi tiết lịch trình"
              class="grid h-10 w-10 place-items-center rounded-full border border-slate-200 text-slate-600 hover:bg-slate-100 focus-visible:ring-2 focus-visible:ring-teal-600"
              @click="emit('close')">
              <X :size="19" aria-hidden="true" />
            </button>
          </div>
          <section v-if="shareOpen" id="trip-share-link" aria-labelledby="trip-share-link-title"
            class="absolute inset-x-3 top-full mt-2 rounded-2xl border border-slate-200 bg-white p-4 shadow-xl sm:left-auto sm:right-5 sm:w-96">
            <div class="mb-2 flex items-center justify-between gap-2">
              <label id="trip-share-link-title" for="public-trip-url" class="text-sm font-bold text-slate-900">Liên kết chia sẻ</label>
              <button type="button" aria-label="Đóng ô chia sẻ" class="grid h-8 w-8 place-items-center rounded-full text-slate-600 hover:bg-slate-100" @click="closeShare">
                <X :size="17" aria-hidden="true" />
              </button>
            </div>
            <div class="flex items-stretch gap-2">
              <input id="public-trip-url" ref="linkInput" :value="publicLink" readonly
                class="min-w-0 flex-1 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-2 text-sm text-slate-800 focus-visible:ring-2 focus-visible:ring-teal-600" />
              <button type="button" class="shrink-0 rounded-lg bg-teal-700 px-3 text-sm font-semibold text-white hover:bg-teal-800"
                @click="copyLink">Sao chép</button>
            </div>
            <p class="mt-2 text-xs text-slate-600">Ai có liên kết đều có thể xem lịch trình.</p>
            <p v-if="copyMessage" role="status" class="mt-1 text-xs font-medium text-teal-800">{{ copyMessage }}</p>
          </section>
        </header>
        <div class="min-h-0 flex-1 overflow-y-auto overscroll-contain">
          <SharedTripView :preview-trip-id="tripId" @shareable="shareable = $event" />
        </div>
      </div>
    </dialog>
  </Teleport>
</template>

<style scoped>
.trip-preview {
  position: fixed;
  inset: 0 0 0 auto;
  margin: 0;
  width: 100%;
  max-width: none;
  height: 100vh;
  height: 100dvh;
  max-height: none;
}

.trip-preview::backdrop {
  background: rgb(15 23 42 / 38%);
}

@media (min-width: 1024px) {
  .trip-preview {
    width: 50%;
  }
}
</style>
