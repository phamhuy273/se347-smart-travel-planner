<script setup lang="ts">
import { ref, computed, watch } from 'vue';
import { X, Luggage, Plus, Trash2, Check, Loader2 } from 'lucide-vue-next';
import {
  checklistService,
  CHECKLIST_CATEGORIES,
  type ChecklistItemApi,
} from '@/services/checklist.service';
import { usePlannerStore } from '@/stores/plannerStore';

const props = defineProps<{
  isOpen: boolean;
}>();

const emit = defineEmits<{
  (e: 'close'): void;
}>();

const plannerStore = usePlannerStore();

const items = ref<ChecklistItemApi[]>([]);
const loading = ref(false);
const saving = ref(false);
const errorMsg = ref('');
const newItemName = ref('');
const selectedCategory = ref<string>(CHECKLIST_CATEGORIES[0]);

const doneCount = computed(() => items.value.filter((i) => i.is_checked).length);
const progressPercent = computed(() =>
  items.value.length > 0 ? Math.round((doneCount.value / items.value.length) * 100) : 0,
);

const groupedItems = computed(() => {
  const groups: Record<string, ChecklistItemApi[]> = {};
  for (const item of items.value) {
    const cat = item.category || 'Đồ dùng cá nhân';
    if (!groups[cat]) groups[cat] = [];
    groups[cat].push(item);
  }
  return groups;
});

const fetchItems = async () => {
  if (!plannerStore.tripId || plannerStore.tripId === 'demo-trip-1') return;
  loading.value = true;
  errorMsg.value = '';
  try {
    items.value = await checklistService.getChecklists(plannerStore.tripId);
  } catch (err: any) {
    errorMsg.value = err?.message || 'Không thể tải danh sách hành lý.';
  } finally {
    loading.value = false;
  }
};

watch(
  () => props.isOpen,
  (open) => {
    if (open) fetchItems();
  },
);

const handleAdd = async () => {
  const name = newItemName.value.trim();
  if (!name || plannerStore.isReadOnly || saving.value) return;

  if (!plannerStore.tripId || plannerStore.tripId === 'demo-trip-1') {
    items.value.push({
      id: `demo-${Date.now()}`,
      trip_id: 'demo-trip-1',
      item_name: name,
      category: selectedCategory.value,
      is_checked: false,
      order_index: items.value.length + 1,
      created_at: new Date().toISOString(),
    });
    newItemName.value = '';
    return;
  }

  saving.value = true;
  errorMsg.value = '';
  try {
    const created = await checklistService.addItem(plannerStore.tripId, {
      item_name: name,
      category: selectedCategory.value,
    });
    items.value.push(created);
    newItemName.value = '';
  } catch (err: any) {
    errorMsg.value = err?.message || 'Không thể thêm mục hành lý.';
  } finally {
    saving.value = false;
  }
};

const handleToggle = async (item: ChecklistItemApi) => {
  if (plannerStore.isReadOnly) return;
  const nextChecked = !item.is_checked;
  item.is_checked = nextChecked;

  if (!plannerStore.tripId || plannerStore.tripId === 'demo-trip-1') return;
  try {
    await checklistService.updateItem(plannerStore.tripId, item.id, { is_checked: nextChecked });
  } catch (err: any) {
    item.is_checked = !nextChecked;
    errorMsg.value = err?.message || 'Không thể cập nhật trạng thái.';
  }
};

const handleDelete = async (item: ChecklistItemApi) => {
  if (plannerStore.isReadOnly) return;
  const prev = [...items.value];
  items.value = items.value.filter((i) => i.id !== item.id);

  if (!plannerStore.tripId || plannerStore.tripId === 'demo-trip-1') return;
  try {
    await checklistService.deleteItem(plannerStore.tripId, item.id);
  } catch (err: any) {
    items.value = prev;
    errorMsg.value = err?.message || 'Không thể xóa mục hành lý.';
  }
};
</script>

<template>
  <Transition
    enter-active-class="transition-all duration-300 ease-out"
    enter-from-class="translate-x-full opacity-0"
    enter-to-class="translate-x-0 opacity-100"
    leave-active-class="transition-all duration-200 ease-in"
    leave-from-class="translate-x-0 opacity-100"
    leave-to-class="translate-x-full opacity-0"
  >
    <div
      v-if="isOpen"
      class="fixed right-0 top-0 bottom-0 z-40 w-full sm:w-96 bg-white shadow-2xl border-l border-slate-200 flex flex-col overflow-hidden"
    >
      <header class="px-5 py-4 border-b border-slate-100 flex items-center justify-between flex-shrink-0">
        <div class="flex items-center gap-2.5">
          <div class="w-8 h-8 rounded-xl bg-teal-50 text-teal-700 flex items-center justify-center">
            <Luggage class="w-4 h-4" />
          </div>
          <div>
            <h2 class="text-sm font-extrabold text-slate-900">Checklist Hành lý</h2>
            <p class="text-[11px] text-slate-500">Đã chuẩn bị {{ doneCount }}/{{ items.length }} ({{ progressPercent }}%)</p>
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

      <!-- Progress bar -->
      <div class="px-5 pt-3 pb-2 flex-shrink-0">
        <div class="w-full h-2 bg-slate-100 rounded-full overflow-hidden">
          <div
            class="h-full bg-teal-600 rounded-full transition-all duration-300"
            :style="{ width: `${progressPercent}%` }"
          ></div>
        </div>
      </div>

      <!-- Add form (hidden if VIEWER) -->
      <form
        v-if="!plannerStore.isReadOnly"
        class="px-5 py-3 border-b border-slate-100 space-y-2 flex-shrink-0 bg-slate-50/70"
        @submit.prevent="handleAdd"
      >
        <select
          v-model="selectedCategory"
          class="w-full px-3 py-1.5 text-xs font-semibold rounded-xl border border-slate-200 bg-white focus:outline-none"
        >
          <option v-for="cat in CHECKLIST_CATEGORIES" :key="cat" :value="cat">{{ cat }}</option>
        </select>
        <div class="flex gap-2">
          <input
            v-model="newItemName"
            type="text"
            placeholder="Nhập đồ dùng cần mang..."
            class="flex-1 px-3 py-2 text-xs rounded-xl border border-slate-200 bg-white focus:outline-none focus:border-teal-600"
          />
          <button
            type="submit"
            :disabled="!newItemName.trim() || saving"
            class="px-3.5 py-2 rounded-xl bg-teal-600 hover:bg-teal-700 text-white text-xs font-bold flex items-center gap-1 cursor-pointer disabled:opacity-50"
          >
            <Loader2 v-if="saving" class="w-3.5 h-3.5 animate-spin" />
            <Plus v-else class="w-3.5 h-3.5" />
            <span>Thêm</span>
          </button>
        </div>
      </form>

      <div v-if="errorMsg" class="mx-5 mt-3 p-2.5 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-700">
        {{ errorMsg }}
      </div>

      <div class="flex-1 overflow-y-auto p-5 space-y-4">
        <div v-if="loading" class="py-8 text-center text-xs text-slate-400">
          Đang tải danh sách hành lý...
        </div>

        <div v-else-if="items.length === 0" class="py-10 text-center text-xs text-slate-400 italic">
          Chưa có vật dụng nào trong hành lý của chuyến đi này.
        </div>

        <div v-else v-for="(catItems, catName) in groupedItems" :key="catName" class="space-y-1.5">
          <h3 class="text-[11px] font-extrabold text-slate-500 uppercase tracking-wider px-1">{{ catName }}</h3>
          <div
            v-for="item in catItems"
            :key="item.id"
            class="flex items-center justify-between gap-2 p-2.5 rounded-xl border border-slate-100 bg-white hover:border-slate-200 group transition"
            :class="plannerStore.isReadOnly ? '' : 'cursor-pointer'"
            @click="handleToggle(item)"
          >
            <div class="flex items-center gap-2.5 min-w-0">
              <div
                class="w-4 h-4 rounded flex items-center justify-center flex-shrink-0 transition"
                :class="item.is_checked ? 'bg-teal-600 text-white' : 'border border-slate-300 bg-white'"
              >
                <Check v-if="item.is_checked" class="w-3 h-3 stroke-[3]" />
              </div>
              <span
                class="text-xs font-medium truncate"
                :class="item.is_checked ? 'line-through text-slate-400' : 'text-slate-800'"
              >
                {{ item.item_name }}
              </span>
            </div>

            <button
              v-if="!plannerStore.isReadOnly"
              type="button"
              class="p-1 text-slate-300 hover:text-rose-500 opacity-0 group-hover:opacity-100 transition cursor-pointer"
              title="Xóa"
              @click.stop="handleDelete(item)"
            >
              <Trash2 class="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </div>
    </div>
  </Transition>
</template>
