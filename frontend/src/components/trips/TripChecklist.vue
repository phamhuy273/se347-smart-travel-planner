<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { BriefcaseMedical, ClipboardList, FileText, Plug, Plus, Shirt, Trash2, UserRound } from 'lucide-vue-next';
import { apiErrorMessage } from '@/services/api-error';
import { addChecklistItem, deleteChecklistItem, getChecklist, toggleChecklistItem, type ChecklistCategory, type ChecklistItem } from '@/services/checklist.service';
import { useActivityStore } from '@/stores/activity.store';

const props = defineProps<{ tripId: string }>();
const activity = useActivityStore();
const categories = [
  { id: 'CLOTHING', name: 'Quần áo', icon: Shirt },
  { id: 'PERSONAL', name: 'Đồ dùng cá nhân', icon: UserRound },
  { id: 'ELECTRONICS', name: 'Thiết bị điện tử', icon: Plug },
  { id: 'MEDICAL', name: 'Thuốc men và y tế', icon: BriefcaseMedical },
  { id: 'DOCUMENTS', name: 'Giấy tờ và tiền mặt', icon: FileText },
] as const;

const items = ref<ChecklistItem[]>([]);
const itemName = ref('');
const category = ref<ChecklistCategory>('CLOTHING');
const loading = ref(true);
const adding = ref(false);
const busy = ref(new Set<string>());
const loadError = ref('');
const actionError = ref('');
const completed = computed(() => items.value.filter((item) => item.is_checked).length);
const percent = computed(() => items.value.length ? Math.round(completed.value / items.value.length * 100) : 0);
const groups = computed(() => [
  ...categories,
  { id: null, name: 'Chưa phân nhóm', icon: ClipboardList },
].map((group) => ({
  ...group,
  items: items.value.filter((item) => (categories.some(({ id }) => id === item.category) ? item.category : null) === group.id),
})).filter((group) => group.items.length));

async function load() {
  loadError.value = '';
  loading.value = true;
  try {
    items.value = await getChecklist(props.tripId);
  } catch (error) {
    loadError.value = apiErrorMessage(error, 'Không thể tải checklist.');
  } finally {
    loading.value = false;
  }
}

onMounted(load);

async function add() {
  const name = itemName.value.trim();
  if (!name || adding.value) return;
  actionError.value = '';
  adding.value = true;
  try {
    const item = await addChecklistItem(props.tripId, name, category.value);
    items.value.push(item);
    itemName.value = '';
    activity.addActivity({ type: 'CHECKLIST', text: `Bạn đã thêm "${item.item_name}" vào checklist hành lý` });
  } catch (error) {
    actionError.value = apiErrorMessage(error, 'Không thể thêm vật dụng.');
  } finally {
    adding.value = false;
  }
}

async function changeItem(item: ChecklistItem, remove = false) {
  if (busy.value.has(item.id)) return;
  actionError.value = '';
  busy.value.add(item.id);
  try {
    if (remove) {
      await deleteChecklistItem(props.tripId, item.id);
      items.value = items.value.filter(({ id }) => id !== item.id);
    } else {
      const updated = await toggleChecklistItem(props.tripId, item);
      items.value = items.value.map((entry) => entry.id === item.id ? updated : entry);
      if (updated.is_checked) activity.addActivity({ type: 'CHECKLIST', text: `Bạn đã chuẩn bị "${updated.item_name}"` });
    }
  } catch (error) {
    actionError.value = apiErrorMessage(error, 'Không thể cập nhật checklist.');
  } finally {
    busy.value.delete(item.id);
  }
}
</script>

<template>
  <section aria-label="Checklist hành lý">
    <header class="mb-3 flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
      <h3 class="flex items-center gap-2 text-base font-extrabold text-slate-800"><ClipboardList :size="18" class="text-teal-700" /> Chuẩn bị hành lý</h3>
      <span v-if="!loading && !loadError" class="text-xs font-semibold text-slate-600">{{ completed }}/{{ items.length }} đã xong <strong class="ml-1 text-teal-700">{{ percent }}%</strong></span>
    </header>
    <p v-if="loading" role="status" class="py-2 text-sm text-slate-600">Đang tải checklist…</p>
    <div v-else-if="loadError" role="alert" class="rounded-xl bg-rose-50 p-3 text-xs text-rose-700">
      {{ loadError }} <button type="button" class="font-bold underline" @click="load">Thử lại</button>
    </div>
    <template v-else>
      <div class="mb-4 h-2 overflow-hidden rounded-full bg-teal-50" role="progressbar" aria-label="Tiến độ chuẩn bị hành lý" :aria-valuenow="percent" :aria-valuemin="0" :aria-valuemax="100">
        <div class="h-full rounded-full bg-teal-600 motion-safe:transition-[width] motion-safe:duration-300" :style="{ width: percent + '%' }"></div>
      </div>
      <div v-if="groups.length" class="space-y-2.5">
        <section v-for="group in groups" :key="group.id ?? 'other'" class="rounded-xl border border-slate-100 bg-slate-50/60 px-3 py-2">
          <h4 class="mb-1 flex items-center gap-1.5 text-xs font-bold text-teal-800"><component :is="group.icon" :size="14" /> {{ group.name }}</h4>
          <TransitionGroup name="checklist-item" tag="ul">
            <li v-for="item in group.items" :key="item.id" class="flex min-h-8 items-center justify-between gap-2">
              <label class="flex min-w-0 flex-1 cursor-pointer items-center gap-2 text-xs font-medium text-slate-700">
                <input type="checkbox" class="h-4 w-4 shrink-0 accent-teal-700" :checked="item.is_checked" :disabled="busy.has(item.id)"
                  @click.prevent="changeItem(item)" />
                <span class="break-all" :class="{ 'text-slate-500 line-through': item.is_checked }">{{ item.item_name }}</span>
              </label>
              <button type="button" :aria-label="'Xóa ' + item.item_name" :disabled="busy.has(item.id)"
                class="rounded-md p-1.5 text-slate-500 transition hover:bg-rose-50 hover:text-rose-600 disabled:opacity-50" @click="changeItem(item, true)">
                <Trash2 :size="14" />
              </button>
            </li>
          </TransitionGroup>
        </section>
      </div>
      <p v-else class="rounded-xl border border-dashed border-slate-200 p-3 text-center text-xs text-slate-600">Chưa có vật dụng nào. Thêm vật dụng bên dưới để bắt đầu.</p>
      <form class="mt-3 flex flex-wrap gap-2" @submit.prevent="add">
        <input v-model="itemName" required maxlength="255" aria-label="Tên vật dụng" placeholder="Thêm vật dụng…" :disabled="adding"
          class="min-w-28 flex-1 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs outline-none focus:border-teal-600" />
        <select v-model="category" aria-label="Danh mục hành lý" :disabled="adding"
          class="max-w-full rounded-lg border border-slate-200 bg-white px-2 py-2 text-xs text-slate-700 outline-none focus:border-teal-600">
          <option v-for="option in categories" :key="option.id" :value="option.id">{{ option.name }}</option>
        </select>
        <button type="submit" :disabled="adding || !itemName.trim()"
          class="inline-flex items-center gap-1 rounded-lg bg-teal-700 px-3 py-2 text-xs font-bold text-white transition hover:bg-teal-800 disabled:opacity-50">
          <Plus :size="15" /> {{ adding ? 'Đang thêm…' : 'Thêm' }}
        </button>
      </form>
      <p v-if="actionError" role="alert" class="mt-2 text-xs text-rose-700">{{ actionError }}</p>
    </template>
  </section>
</template>

<style scoped>
@media (prefers-reduced-motion: no-preference) {
  .checklist-item-enter-active, .checklist-item-leave-active { transition: opacity 160ms, transform 160ms; }
  .checklist-item-enter-from, .checklist-item-leave-to { opacity: 0; transform: translateY(3px); }
}
</style>
