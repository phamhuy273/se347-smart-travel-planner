<script setup lang="ts">
import { ref, useId, nextTick, onBeforeUnmount, watch } from 'vue';
import api from '@/services/api.client';

interface Choice {
  query: string;
  province: string;
  label: string;
}
const name = defineModel<string>({ required: true });
const province = defineModel<string>('province');
const props = defineProps<{
  label: string;
  placeholder: string;
  issue?: { message: string; suggestions: Choice[] };
}>();
const emit = defineEmits<{ clear: [] }>();
const id = useId();
const field = ref<HTMLInputElement>();
const options = ref<Choice[]>([]);
const active = ref(-1);
const shown = ref(false);
const feedback = ref('');
let timer: ReturnType<typeof setTimeout>;
let pending: AbortController | undefined;

function close() {
  clearTimeout(timer);
  pending?.abort();
  shown.value = false;
  active.value = -1;
  feedback.value = '';
}
onBeforeUnmount(close);
function show(rows: Choice[]) {
  options.value = rows;
  active.value = -1;
  shown.value = rows.length > 0;
}
function edit(event: Event) {
  const el = event.target as HTMLInputElement;
  close();
  emit('clear');
  name.value = el.value;
  province.value = undefined;
  const q = el.value.trim();
  if (q.length < 2 || (event as InputEvent).isComposing) return;
  const controller = new AbortController();
  pending = controller;
  timer = setTimeout(async () => {
    feedback.value = 'Đang tìm địa danh…';
    try {
      const { data } = await api.get('/trips/ai/places', {
        params: { q },
        signal: controller.signal,
      });
      if (controller.signal.aborted) return;
      show(data);
      feedback.value = data.length
        ? ''
        : 'Chưa tìm thấy. Thử nhập tên đầy đủ hơn.';
    } catch {
      if (!controller.signal.aborted)
        feedback.value =
          'Chưa tải được gợi ý. Bạn vẫn có thể nhập tên và xem trước.';
    }
  }, 420);
}
function choose(option: Choice) {
  close();
  name.value = option.query;
  province.value = option.province;
  emit('clear');
  field.value?.focus();
}
function key(event: KeyboardEvent) {
  if (!shown.value || event.isComposing) return;
  if (event.key === 'Escape') {
    event.stopPropagation();
    event.preventDefault();
    close();
    return;
  }
  if (event.key === 'Enter' && active.value >= 0) {
    event.preventDefault();
    const row = options.value[active.value];
    if (row) choose(row);
    return;
  }
  if (!['ArrowDown', 'ArrowUp'].includes(event.key)) return;
  event.preventDefault();
  const n = options.value.length;
  active.value =
    event.key === 'ArrowDown'
      ? (active.value + 1) % n
      : active.value <= 0
        ? n - 1
        : active.value - 1;
  nextTick(() =>
    document
      .getElementById(id + '-' + active.value)
      ?.scrollIntoView({ block: 'nearest' }),
  );
}
watch(
  () => props.issue,
  async (issue) => {
    if (!issue) return;
    close();
    await nextTick();
    field.value?.focus({ preventScroll: true });
    field.value?.scrollIntoView({ block: 'center' });
    show(issue.suggestions);
  },
  { flush: 'post' },
);
</script>

<template>
  <div class="place-field">
    <label :for="id">{{ label }}</label>
    <input
      :id="id"
      ref="field"
      :value="name"
      :placeholder="placeholder"
      autocomplete="off"
      required
      minlength="2"
      maxlength="120"
      role="combobox"
      aria-autocomplete="list"
      :aria-expanded="shown"
      :aria-controls="id + '-list'"
      :aria-describedby="id + '-status'"
      :aria-invalid="!!issue"
      :aria-activedescendant="
        shown && active >= 0 ? id + '-' + active : undefined
      "
      @input="edit"
      @compositionend="edit"
      @keydown="key"
      @blur="close"
      @focus="issue && show(issue.suggestions)"
      @click="issue && show(issue.suggestions)"
    />
    <div :id="id + '-status'" role="status" :class="{ problem: issue }">
      {{
        issue?.message ||
        feedback ||
        (province ? 'Khu vực đã chọn · ' + province : '')
      }}
    </div>
    <ul v-show="shown" :id="id + '-list'" role="listbox" :aria-label="label">
      <li
        v-for="(row, i) in options"
        :id="id + '-' + i"
        :key="row.label"
        role="option"
        :aria-selected="i === active"
        @mousedown.prevent
        @click="choose(row)"
      >
        {{ row.label }}
      </li>
    </ul>
  </div>
</template>

<style scoped>
.place-field {
  min-width: 0;
  position: relative;
}
label {
  font-weight: 600;
}
input {
  display: block;
  width: 100%;
  padding: 10px 12px;
  margin-top: 5px;
  min-height: 44px;
  border: 1px solid #bbd7d0;
  border-radius: 12px;
  background: white;
  font: inherit;
}
input:focus-visible {
  outline: 3px solid #0284c7;
  outline-offset: 2px;
}
[role='status'] {
  font-size: 13px;
  color: #38665f;
  margin-top: 5px;
}
[role='status']:empty {
  display: none;
}
[role='status'].problem {
  color: #934012;
}
input[aria-invalid='true'] {
  border-color: #b45309;
}
ul {
  position: absolute;
  top: 100%;
  z-index: 10;
  width: 100%;
  max-height: min(230px, 35dvh);
  overflow: auto;
  overscroll-behavior: contain;
  background: white;
  border: 1px solid #bbd7d0;
  border-radius: 12px;
  margin-top: 5px;
  box-shadow: 0 8px 22px #164e4422;
}
li {
  padding: 11px 12px;
  cursor: pointer;
  min-height: 44px;
}
li[aria-selected='true'],
li:hover {
  background: #e3f2eb;
  color: #07584f;
}
@media (max-width: 500px) {
  input {
    font-size: 16px;
  }
}
</style>
