import apiClient from './api.client';

export interface NotificationItem {
  id: string;
  user_id: string;
  actor_id?: string | null;
  type: 'INVITE' | 'LIKE' | 'COMMENT' | 'CLONE' | 'ROLE_CHANGED' | 'SYSTEM';
  title: string;
  message: string;
  link?: string | null;
  is_read: boolean;
  created_at: string;
  actor?: {
    id: string;
    full_name: string;
    avatar_url?: string | null;
  } | null;
}

const unwrap = (res: any) => res?.data ?? res;

export const notificationService = {
  async getNotifications(limit = 30): Promise<{ items: NotificationItem[]; unread_count: number }> {
    const res = await apiClient.get('/notifications', { params: { limit } });
    return unwrap(res);
  },

  async markAsRead(id: string): Promise<{ id: string; is_read: boolean; unread_count: number }> {
    const res = await apiClient.patch(`/notifications/${id}/read`);
    return unwrap(res);
  },

  async markAllAsRead(): Promise<{ updated_count: number; unread_count: number }> {
    const res = await apiClient.patch('/notifications/read-all');
    return unwrap(res);
  },
};
