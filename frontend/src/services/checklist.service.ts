import apiClient from './api.client';

export interface ChecklistItemApi {
  id: string;
  trip_id: string;
  item_name: string;
  category?: string | null;
  is_checked: boolean;
  order_index: number;
  created_at: string;
}

export const CHECKLIST_CATEGORIES = [
  'Quần áo',
  'Đồ dùng cá nhân',
  'Thiết bị điện tử',
  'Y tế & Thuốc',
  'Giấy tờ & Tiền mặt',
] as const;

const unwrap = (res: any) => res?.data ?? res;

export const checklistService = {
  async getChecklists(tripId: string): Promise<ChecklistItemApi[]> {
    const res = await apiClient.get(`/trips/${tripId}/checklists`);
    return unwrap(res);
  },

  async addItem(
    tripId: string,
    payload: { item_name: string; category?: string },
  ): Promise<ChecklistItemApi> {
    const res = await apiClient.post(`/trips/${tripId}/checklists`, payload);
    return unwrap(res);
  },

  async updateItem(
    tripId: string,
    itemId: string,
    payload: { item_name?: string; category?: string; is_checked?: boolean },
  ): Promise<ChecklistItemApi> {
    const res = await apiClient.patch(`/trips/${tripId}/checklists/${itemId}`, payload);
    return unwrap(res);
  },

  async deleteItem(tripId: string, itemId: string) {
    const res = await apiClient.delete(`/trips/${tripId}/checklists/${itemId}`);
    return unwrap(res);
  },
};
