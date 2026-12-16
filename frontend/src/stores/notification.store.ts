import { defineStore } from 'pinia';
import { ref } from 'vue';
import { notificationService, type NotificationItem } from '@/services/notification.service';
import { useToastStore } from './toast.store';

const baseURL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:3000/api/v1';

export const useNotificationStore = defineStore('notifications', () => {
  const items = ref<NotificationItem[]>([]);
  const unreadCount = ref(0);
  const loading = ref(false);
  const streamConnected = ref(false);

  let eventSource: EventSource | null = null;

  const loadNotifications = async () => {
    const token = localStorage.getItem('access_token');
    if (!token) return;
    loading.value = true;
    try {
      const res = await notificationService.getNotifications(30);
      items.value = res?.items || [];
      unreadCount.value = res?.unread_count ?? 0;
    } catch {
      // Non-blocking
    } finally {
      loading.value = false;
    }
  };

  const markRead = async (id: string) => {
    const target = items.value.find((n) => n.id === id);
    if (target && !target.is_read) {
      target.is_read = true;
      unreadCount.value = Math.max(0, unreadCount.value - 1);
      try {
        const res = await notificationService.markAsRead(id);
        unreadCount.value = res?.unread_count ?? unreadCount.value;
      } catch {
        // Keep optimistic state
      }
    }
  };

  const markAllRead = async () => {
    items.value.forEach((n) => {
      n.is_read = true;
    });
    unreadCount.value = 0;
    try {
      await notificationService.markAllAsRead();
    } catch {
      // Ignore transient error
    }
  };

  const disconnectStream = () => {
    if (eventSource) {
      eventSource.close();
      eventSource = null;
    }
    streamConnected.value = false;
  };

  const connectStream = () => {
    const token = localStorage.getItem('access_token');
    if (!token || typeof EventSource === 'undefined') return;
    if (eventSource) return;

    const url = `${baseURL}/notifications/stream?token=${encodeURIComponent(token)}`;
    eventSource = new EventSource(url);

    eventSource.onopen = () => {
      streamConnected.value = true;
    };

    eventSource.onmessage = (event) => {
      try {
        const payload = JSON.parse(event.data);
        if (payload?.type === 'notification' && payload.notification) {
          const incoming: NotificationItem = payload.notification;
          if (!items.value.some((n) => n.id === incoming.id)) {
            items.value.unshift(incoming);
            unreadCount.value += 1;
            const toastStore = useToastStore();
            toastStore.info(incoming.message, incoming.title);
          }
        }
      } catch {
        // Ignore heartbeat or malformed payload
      }
    };

    eventSource.onerror = () => {
      streamConnected.value = false;
    };
  };

  const reset = () => {
    disconnectStream();
    items.value = [];
    unreadCount.value = 0;
  };

  return {
    items,
    unreadCount,
    loading,
    streamConnected,
    loadNotifications,
    markRead,
    markAllRead,
    connectStream,
    disconnectStream,
    reset,
  };
});
