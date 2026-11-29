import type { UserInfo } from '@/stores/auth.store';
import apiClient from './api.client';

interface ProfileUpdate {
  full_name?: string;
  bio?: string | null;
  phone_number?: string | null;
  avatar_url?: string;
}

export const getProfile = async () =>
  (await apiClient.get<unknown, { data: UserInfo }>('/auth/me')).data;

export const updateProfile = async (payload: ProfileUpdate) =>
  (await apiClient.patch<unknown, { data: UserInfo }>('/auth/profile', payload)).data;

export const changePassword = async (current_password: string, new_password: string) =>
  (await apiClient.patch<unknown, { data: { accessToken: string; user: UserInfo } }>(
    '/auth/change-password',
    { current_password, new_password },
  )).data;
