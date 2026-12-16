import apiClient from './api.client';

export type TripMemberRole = 'OWNER' | 'EDITOR' | 'VIEWER';

export interface CollabMember {
  id: string;
  user_id: string;
  role: TripMemberRole;
  joined_at: string;
  user: {
    id: string;
    email: string;
    full_name: string;
    avatar_url?: string | null;
  };
}

export interface CollabInviteLink {
  id: string;
  trip_id: string;
  invite_token: string;
  email?: string | null;
  role: 'EDITOR' | 'VIEWER';
  is_active: boolean;
  expires_at: string;
  created_at: string;
}

const unwrap = (res: any) => res?.data ?? res;

export const collabService = {
  async getMembers(tripId: string) {
    const res = await apiClient.get(`/workspace/trips/${tripId}/members`);
    return unwrap(res);
  },

  async inviteMemberByEmail(tripId: string, email: string, role: 'EDITOR' | 'VIEWER') {
    const res = await apiClient.post(`/workspace/trips/${tripId}/members`, { email, role });
    return unwrap(res);
  },

  async updateMemberRole(tripId: string, memberId: string, role: 'EDITOR' | 'VIEWER') {
    const res = await apiClient.patch(`/workspace/trips/${tripId}/members/${memberId}`, { role });
    return unwrap(res);
  },

  async removeMember(tripId: string, memberId: string) {
    const res = await apiClient.delete(`/workspace/trips/${tripId}/members/${memberId}`);
    return unwrap(res);
  },

  async getInviteLinks(tripId: string): Promise<CollabInviteLink[]> {
    const res = await apiClient.get(`/workspace/trips/${tripId}/invites`);
    return unwrap(res);
  },

  async createInviteLink(
    tripId: string,
    payload: { role?: 'EDITOR' | 'VIEWER'; expires_in_days?: number } = {},
  ): Promise<CollabInviteLink> {
    const res = await apiClient.post(`/workspace/trips/${tripId}/invites`, payload);
    return unwrap(res);
  },

  async toggleInviteLink(tripId: string, inviteId: string): Promise<CollabInviteLink> {
    const res = await apiClient.patch(`/workspace/trips/${tripId}/invites/${inviteId}/toggle`);
    return unwrap(res);
  },

  async getInviteInfo(token: string) {
    const res = await apiClient.get(`/workspace/invites/${token}`);
    return unwrap(res);
  },

  async acceptInvite(token: string) {
    const res = await apiClient.post(`/workspace/invites/${token}/accept`);
    return unwrap(res);
  },
};
