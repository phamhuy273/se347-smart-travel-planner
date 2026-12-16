<script setup lang="ts">
import { CheckCircle2, AlertCircle, Info, AlertTriangle, X } from 'lucide-vue-next';
import { useToastStore, type ToastType } from '@/stores/toast.store';

const toastStore = useToastStore();

const styleMap: Record<ToastType, { box: string; iconColor: string; icon: any }> = {
  success: {
    box: 'bg-white border-emerald-200 text-slate-800 shadow-emerald-950/10',
    iconColor: 'text-emerald-600',
    icon: CheckCircle2,
  },
  error: {
    box: 'bg-white border-rose-200 text-slate-800 shadow-rose-950/10',
    iconColor: 'text-rose-600',
    icon: AlertCircle,
  },
  info: {
    box: 'bg-white border-sky-200 text-slate-800 shadow-sky-950/10',
    iconColor: 'text-sky-600',
    icon: Info,
  },
  warning: {
    box: 'bg-white border-amber-200 text-slate-800 shadow-amber-950/10',
    iconColor: 'text-amber-600',
    icon: AlertTriangle,
  },
};
</script>

<template>
  <Teleport to="body">
    <div
      class="fixed top-4 right-4 z-[9999] flex flex-col gap-2.5 w-[calc(100vw-2rem)] max-w-sm pointer-events-none"
      aria-live="polite"
    >
      <TransitionGroup name="toast-slide">
        <div
          v-for="item in toastStore.toasts"
          :key="item.id"
          :class="[
            'pointer-events-auto flex items-start gap-2.5 px-4 py-3 rounded-2xl border shadow-xl backdrop-blur-md transition-all duration-200',
            styleMap[item.type].box,
          ]"
        >
          <component
            :is="styleMap[item.type].icon"
            :class="['w-4 h-4 mt-0.5 flex-shrink-0', styleMap[item.type].iconColor]"
          />
          <div class="flex-1 min-w-0">
            <p v-if="item.title" class="text-xs font-extrabold text-slate-900 leading-tight">
              {{ item.title }}
            </p>
            <p class="text-xs font-medium text-slate-700 leading-snug break-words">
              {{ item.message }}
            </p>
          </div>
          <button
            type="button"
            class="p-0.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 cursor-pointer flex-shrink-0"
            @click="toastStore.dismiss(item.id)"
          >
            <X class="w-3.5 h-3.5" />
          </button>
        </div>
      </TransitionGroup>
    </div>
  </Teleport>
</template>

<style scoped>
.toast-slide-enter-active,
.toast-slide-leave-active {
  transition: all 0.22s ease;
}
.toast-slide-enter-from,
.toast-slide-leave-to {
  opacity: 0;
  transform: translateX(24px) scale(0.96);
}
</style>
