import apiClient from './api.client';
import type { AssignableTripRole, TripInvite, TripMember, TripRole } from '@/types/trip';

export interface AcceptInviteResult {
  tripId: string;
  currentUserRole: TripRole;
}

export const collabService = {
  async listMembers(tripId: string): Promise<TripMember[]> {
    const res = await apiClient.get<unknown, { data: { members: TripMember[] } }>(
      `/trips/${tripId}/members`,
    );
    return res.data?.members ?? [];
  },

  async inviteByEmail(
    tripId: string,
    email: string,
    role: AssignableTripRole,
  ): Promise<TripMember> {
    const res = await apiClient.post<unknown, { data: { member: TripMember } }>(
      `/trips/${tripId}/members`,
      { email, role },
    );
    return res.data.member;
  },

  async updateMemberRole(
    tripId: string,
    userId: string,
    role: AssignableTripRole,
  ): Promise<TripMember> {
    const res = await apiClient.patch<unknown, { data: { member: TripMember } }>(
      `/trips/${tripId}/members/${userId}`,
      { role },
    );
    return res.data.member;
  },

  async removeMember(tripId: string, userId: string): Promise<{ userId: string; deleted: boolean }> {
    const res = await apiClient.delete<unknown, { data: { userId: string; deleted: boolean } }>(
      `/trips/${tripId}/members/${userId}`,
    );
    return res.data;
  },

  async createInviteLink(
    tripId: string,
    role: AssignableTripRole = 'VIEWER',
  ): Promise<TripInvite> {
    const res = await apiClient.post<unknown, { data: TripInvite }>(
      `/trips/${tripId}/invites`,
      { role },
    );
    return res.data;
  },

  async updateInviteLink(
    tripId: string,
    inviteId: string,
    isActive: boolean,
  ): Promise<TripInvite> {
    const res = await apiClient.patch<unknown, { data: TripInvite }>(
      `/trips/${tripId}/invites/${inviteId}`,
      { isActive },
    );
    return res.data;
  },

  async acceptInvite(token: string): Promise<AcceptInviteResult> {
    const res = await apiClient.post<unknown, { data: AcceptInviteResult }>(
      `/invites/${encodeURIComponent(token)}/accept`,
    );
    return res.data;
  },
};
