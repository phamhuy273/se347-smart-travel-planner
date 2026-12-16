import { defineStore } from 'pinia';
import { ref } from 'vue';

export type ToastType = 'success' | 'error' | 'info' | 'warning';

export interface ToastItem {
  id: number;
  type: ToastType;
  title?: string;
  message: string;
}

let nextId = 1;

export const useToastStore = defineStore('toast', () => {
  const toasts = ref<ToastItem[]>([]);

  const dismiss = (id: number) => {
    toasts.value = toasts.value.filter((t) => t.id !== id);
  };

  const show = (type: ToastType, message: string, title?: string, durationMs = 3600) => {
    const id = nextId++;
    toasts.value.push({ id, type, title, message });
    if (toasts.value.length > 5) {
      toasts.value.shift();
    }
    if (durationMs > 0) {
      setTimeout(() => dismiss(id), durationMs);
    }
    return id;
  };

  const success = (message: string, title?: string) => show('success', message, title);
  const error = (message: string, title?: string) => show('error', message, title, 5000);
  const info = (message: string, title?: string) => show('info', message, title);
  const warning = (message: string, title?: string) => show('warning', message, title, 4500);

  return {
    toasts,
    show,
    success,
    error,
    info,
    warning,
    dismiss,
  };
});
