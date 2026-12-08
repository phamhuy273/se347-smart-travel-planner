import apiClient from './api.client';

export type ChecklistCategory = 'CLOTHING' | 'PERSONAL' | 'ELECTRONICS' | 'MEDICAL' | 'DOCUMENTS';

export interface ChecklistItem {
  id: string;
  item_name: string;
  category: ChecklistCategory | null;
  is_checked: boolean;
}

const path = (tripId: string) => `/trips/${tripId}/checklists`;

export const getChecklist = async (tripId: string) =>
  (await apiClient.get<unknown, { data: ChecklistItem[] }>(path(tripId))).data;

export const addChecklistItem = async (tripId: string, item_name: string, category: ChecklistCategory) =>
  (await apiClient.post<unknown, { data: ChecklistItem }>(path(tripId), { item_name, category })).data;

export const toggleChecklistItem = async (tripId: string, item: ChecklistItem) =>
  (await apiClient.patch<unknown, { data: ChecklistItem }>(`${path(tripId)}/${item.id}`, {
    is_checked: !item.is_checked,
  })).data;

export const deleteChecklistItem = (tripId: string, itemId: string) =>
  apiClient.delete(`${path(tripId)}/${itemId}`);
