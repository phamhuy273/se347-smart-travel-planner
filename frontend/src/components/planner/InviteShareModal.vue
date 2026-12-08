<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import {
  X,
  Lock,
  Link2,
  Globe,
  UserPlus,
  Copy,
  Check,
  Trash2,
  Loader2,
  Users,
  Shield,
  Power,
  Mail,
} from 'lucide-vue-next';
import { usePlannerStore } from '@/stores/plannerStore';
import { collabService } from '@/services/collab.service';
import { apiErrorMessage } from '@/services/api-error';
import type { AssignableTripRole, TripInvite, TripRole, TripVisibility } from '@/types/trip';

const props = defineProps<{
  isOpen: boolean;
}>();

const emit = defineEmits<{
  (e: 'close'): void;
}>();

const plannerStore = usePlannerStore();

const isLoadingMembers = ref(false);
const membersError = ref('');

// Visibility state
const isSavingVisibility = ref(false);
const visibilityNotice = ref('');

// Invite by email state
const inviteEmail = ref('');
const inviteRole = ref<AssignableTripRole>('EDITOR');
const isInvitingEmail = ref(false);
const emailFeedback = ref<{ type: 'success' | 'error'; text: string } | null>(null);

// Invite link state
const linkRole = ref<AssignableTripRole>('VIEWER');
const isCreatingLink = ref(false);
const linkFeedback = ref<{ type: 'success' | 'error'; text: string } | null>(null);
const generatedLinks = ref<TripInvite[]>([]);
const copiedInviteId = ref<string | null>(null);
const togglingInviteId = ref<string | null>(null);

// Member management state
const updatingMemberId = ref<string | null>(null);
const removingMemberId = ref<string | null>(null);

const visibilityOptions: Array<{
  value: TripVisibility;
  label: string;
  desc: string;
  icon: any;
}> = [
  {
    value: 'PRIVATE',
    label: 'Riêng tư',
    desc: 'Chỉ chủ chuyến đi và thành viên được mời mới có thể xem.',
    icon: Lock,
  },
  {
    value: 'UNLISTED',
    label: 'Không công khai',
    desc: 'Người có đường dẫn chuyến đi có thể xem lịch trình chỉ đọc.',
    icon: Link2,
  },
  {
    value: 'PUBLIC',
    label: 'Công khai',
    desc: 'Mọi người đều có thể tìm thấy và xem lịch trình chỉ đọc.',
    icon: Globe,
  },
];

const roleLabelMap: Record<TripRole, string> = {
  OWNER: 'Chủ chuyến đi',
  EDITOR: 'Chỉnh sửa',
  VIEWER: 'Chỉ xem',
};

const storageKey = computed(() =>
  plannerStore.tripId ? `invite-links:${plannerStore.tripId}` : '',
);

const loadStoredLinks = () => {
  if (!storageKey.value) {
    generatedLinks.value = [];
    return;
  }
  try {
    const raw = window.sessionStorage.getItem(storageKey.value);
    const parsed = raw ? (JSON.parse(raw) as TripInvite[]) : [];
    generatedLinks.value = Array.isArray(parsed) ? parsed : [];
  } catch {
    generatedLinks.value = [];
  }
};

const saveStoredLinks = () => {
  if (!storageKey.value) return;
  try {
    window.sessionStorage.setItem(storageKey.value, JSON.stringify(generatedLinks.value));
  } catch {
    // Ignore storage quota errors
  }
};

const loadMembers = async () => {
  if (!plannerStore.tripId) return;
  isLoadingMembers.value = true;
  membersError.value = '';
  try {
    await plannerStore.fetchTripMembers();
  } catch (err) {
    membersError.value = apiErrorMessage(err, 'Không thể tải danh sách thành viên.');
  } finally {
    isLoadingMembers.value = false;
  }
};

watch(
  () => props.isOpen,
  (open) => {
    if (open) {
      emailFeedback.value = null;
      linkFeedback.value = null;
      visibilityNotice.value = '';
      loadStoredLinks();
      void loadMembers();
    }
  },
);

const handleChangeVisibility = async (visibility: TripVisibility) => {
  if (!plannerStore.isOwner || visibility === plannerStore.tripVisibility) return;
  isSavingVisibility.value = true;
  visibilityNotice.value = '';
  try {
    await plannerStore.updateTripVisibility(visibility);
    visibilityNotice.value = 'Đã cập nhật quyền riêng tư.';
  } catch (err) {
    visibilityNotice.value = apiErrorMessage(err, 'Không thể cập nhật quyền riêng tư.');
  } finally {
    isSavingVisibility.value = false;
  }
};

const handleInviteByEmail = async () => {
  const email = inviteEmail.value.trim();
  if (!email || !plannerStore.isOwner) return;

  emailFeedback.value = null;
  if (plannerStore.isDemoTrip) {
    emailFeedback.value = {
      type: 'error',
      text: 'Chuyến đi mẫu không hỗ trợ gửi lời mời tới backend.',
    };
    return;
  }

  isInvitingEmail.value = true;
  try {
    const member = await collabService.inviteByEmail(
      plannerStore.tripId,
      email,
      inviteRole.value,
    );
    const exists = plannerStore.tripMembers.some((m) => m.userId === member.userId);
    if (!exists) {
      plannerStore.tripMembers.push(member);
    }
    inviteEmail.value = '';
    emailFeedback.value = {
      type: 'success',
      text: `Đã thêm ${member.fullName || email} với quyền ${roleLabelMap[member.role]}.`,
    };
  } catch (err) {
    emailFeedback.value = {
      type: 'error',
      text: apiErrorMessage(err, 'Không thể mời thành viên qua email.'),
    };
  } finally {
    isInvitingEmail.value = false;
  }
};

const handleCreateInviteLink = async () => {
  if (!plannerStore.isOwner) return;
  linkFeedback.value = null;

  if (plannerStore.isDemoTrip) {
    linkFeedback.value = {
      type: 'error',
      text: 'Chuyến đi mẫu không hỗ trợ tạo link mời thật.',
    };
    return;
  }

  isCreatingLink.value = true;
  try {
    const invite = await collabService.createInviteLink(plannerStore.tripId, linkRole.value);
    generatedLinks.value.unshift(invite);
    saveStoredLinks();
    linkFeedback.value = {
      type: 'success',
      text: `Đã tạo link mời (${roleLabelMap[invite.role]}), hiệu lực 7 ngày.`,
    };
  } catch (err) {
    linkFeedback.value = {
      type: 'error',
      text: apiErrorMessage(err, 'Không thể tạo link mời.'),
    };
  } finally {
    isCreatingLink.value = false;
  }
};

const getInviteUrl = (token?: string) => {
  if (!token) return '';
  return `${window.location.origin}/invite/${token}`;
};

const copyInviteUrl = async (invite: TripInvite) => {
  const url = getInviteUrl(invite.token);
  if (!url) return;
  try {
    await navigator.clipboard.writeText(url);
    copiedInviteId.value = invite.id;
    setTimeout(() => {
      if (copiedInviteId.value === invite.id) copiedInviteId.value = null;
    }, 2000);
  } catch {
    linkFeedback.value = {
      type: 'error',
      text: 'Trình duyệt không cho phép sao chép tự động, vui lòng copy thủ công.',
    };
  }
};

const handleToggleInvite = async (invite: TripInvite) => {
  if (!plannerStore.isOwner || plannerStore.isDemoTrip) return;
  togglingInviteId.value = invite.id;
  linkFeedback.value = null;
  try {
    const updated = await collabService.updateInviteLink(
      plannerStore.tripId,
      invite.id,
      !invite.isActive,
    );
    const target = generatedLinks.value.find((item) => item.id === invite.id);
    if (target) {
      target.isActive = updated.isActive;
      target.expiresAt = updated.expiresAt;
    }
    saveStoredLinks();
  } catch (err) {
    linkFeedback.value = {
      type: 'error',
      text: apiErrorMessage(err, 'Không thể thay đổi trạng thái link mời.'),
    };
  } finally {
    togglingInviteId.value = null;
  }
};

const handleChangeMemberRole = async (userId: string, role: AssignableTripRole) => {
  if (!plannerStore.isOwner || plannerStore.isDemoTrip) return;
  updatingMemberId.value = userId;
  membersError.value = '';
  try {
    const updated = await collabService.updateMemberRole(plannerStore.tripId, userId, role);
    const idx = plannerStore.tripMembers.findIndex((m) => m.userId === userId);
    if (idx !== -1) {
      plannerStore.tripMembers[idx] = updated;
    }
  } catch (err) {
    membersError.value = apiErrorMessage(err, 'Không thể đổi vai trò thành viên.');
  } finally {
    updatingMemberId.value = null;
  }
};

const handleRemoveMember = async (userId: string, name: string | null) => {
  if (!plannerStore.isOwner || plannerStore.isDemoTrip) return;
  if (!window.confirm(`Xóa "${name || 'thành viên này'}" khỏi chuyến đi?`)) return;

  removingMemberId.value = userId;
  membersError.value = '';
  try {
    await collabService.removeMember(plannerStore.tripId, userId);
    plannerStore.tripMembers = plannerStore.tripMembers.filter((m) => m.userId !== userId);
  } catch (err) {
    membersError.value = apiErrorMessage(err, 'Không thể xóa thành viên.');
  } finally {
    removingMemberId.value = null;
  }
};

const getInitials = (name: string | null) => {
  const parts = (name || 'TV').trim().split(/\s+/).filter(Boolean);
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
  }
  return (parts[0]?.slice(0, 2) || 'TV').toUpperCase();
};

const formatDateShort = (iso?: string | null) => {
  if (!iso) return '';
  try {
    return new Date(iso).toLocaleDateString('vi-VN');
  } catch {
    return '';
  }
};
</script>

<template>
  <Teleport to="body">
    <div
      v-if="isOpen"
      class="fixed inset-0 z-50 bg-slate-900/45 backdrop-blur-xs flex items-center justify-center p-4"
      @click.self="emit('close')"
    >
      <div
        class="bg-white rounded-3xl shadow-2xl border border-slate-200/80 w-full max-w-2xl max-h-[90vh] flex flex-col overflow-hidden"
        @click.stop
      >
        <!-- Header -->
        <div class="px-6 py-4 border-b border-slate-100 flex items-center justify-between flex-shrink-0 bg-slate-50/70">
          <div class="flex items-center gap-2.5 min-w-0">
            <div class="w-9 h-9 rounded-2xl bg-blue-50 text-brand-blue flex items-center justify-center border border-blue-100 flex-shrink-0">
              <Users class="w-4 h-4" />
            </div>
            <div class="min-w-0">
              <h2 class="text-sm font-black text-slate-900 truncate">
                Chia sẻ & Thành viên nhóm
              </h2>
              <p class="text-[11px] text-slate-500 truncate">
                {{ plannerStore.tripTitle || 'Chuyến đi' }}
              </p>
            </div>
          </div>

          <button
            type="button"
            class="p-1.5 rounded-full text-slate-400 hover:text-slate-700 hover:bg-slate-200/60 transition"
            aria-label="Đóng"
            @click="emit('close')"
          >
            <X class="w-4 h-4" />
          </button>
        </div>

        <!-- Scrollable Body -->
        <div class="flex-1 overflow-y-auto p-6 space-y-6">
          <!-- Read-only notice for non-owners -->
          <div
            v-if="!plannerStore.isOwner"
            class="px-3.5 py-2.5 rounded-2xl bg-slate-50 border border-slate-200 text-xs text-slate-600 flex items-center gap-2"
          >
            <Shield class="w-4 h-4 text-slate-500 flex-shrink-0" />
            <span>
              Bạn đang truy cập với vai trò
              <strong class="text-slate-800">{{ roleLabelMap[plannerStore.currentUserRole || 'VIEWER'] }}</strong>.
              Chỉ chủ chuyến đi mới có thể thay đổi quyền riêng tư hoặc quản lý lời mời.
            </span>
          </div>

          <!-- 1. Trip Visibility -->
          <section class="space-y-2.5">
            <div class="flex items-center justify-between">
              <h3 class="text-xs font-extrabold uppercase tracking-wider text-slate-700">
                Quyền riêng tư chuyến đi
              </h3>
              <span v-if="isSavingVisibility" class="text-[11px] text-brand-blue font-semibold flex items-center gap-1">
                <Loader2 class="w-3 h-3 animate-spin" /> Đang lưu...
              </span>
              <span v-else-if="visibilityNotice" class="text-[11px] text-emerald-600 font-semibold">
                {{ visibilityNotice }}
              </span>
            </div>

            <div class="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
              <button
                v-for="opt in visibilityOptions"
                :key="opt.value"
                type="button"
                :disabled="!plannerStore.isOwner || isSavingVisibility"
                :class="[
                  'text-left p-3 rounded-2xl border transition flex flex-col gap-1',
                  plannerStore.tripVisibility === opt.value
                    ? 'border-brand-blue bg-blue-50/70 ring-2 ring-brand-blue/15'
                    : 'border-slate-200 bg-white',
                  plannerStore.isOwner
                    ? 'hover:border-brand-blue/60 cursor-pointer'
                    : 'opacity-80 cursor-default',
                ]"
                @click="handleChangeVisibility(opt.value)"
              >
                <div class="flex items-center gap-1.5">
                  <component
                    :is="opt.icon"
                    :class="[
                      'w-3.5 h-3.5',
                      plannerStore.tripVisibility === opt.value ? 'text-brand-blue' : 'text-slate-500',
                    ]"
                  />
                  <span
                    :class="[
                      'text-xs font-bold',
                      plannerStore.tripVisibility === opt.value ? 'text-brand-blue' : 'text-slate-800',
                    ]"
                  >
                    {{ opt.label }}
                  </span>
                </div>
                <p class="text-[10px] text-slate-500 leading-relaxed">
                  {{ opt.desc }}
                </p>
              </button>
            </div>
          </section>

          <!-- 2. Invite by Email (Owner Only) -->
          <section v-if="plannerStore.isOwner" class="space-y-2.5 pt-4 border-t border-slate-100">
            <h3 class="text-xs font-extrabold uppercase tracking-wider text-slate-700 flex items-center gap-1.5">
              <Mail class="w-3.5 h-3.5 text-brand-blue" />
              Mời thành viên qua Email
            </h3>

            <form class="flex flex-col sm:flex-row gap-2" @submit.prevent="handleInviteByEmail">
              <input
                v-model="inviteEmail"
                type="email"
                required
                placeholder="Nhập email tài khoản muốn mời..."
                class="flex-1 bg-slate-50 border border-slate-200 rounded-xl px-3.5 py-2 text-xs text-slate-800 focus:bg-white focus:outline-none focus:ring-2 focus:ring-brand-blue/30"
              />
              <select
                v-model="inviteRole"
                class="bg-slate-50 border border-slate-200 rounded-xl px-3 py-2 text-xs font-semibold text-slate-700 focus:bg-white focus:outline-none focus:ring-2 focus:ring-brand-blue/30"
              >
                <option value="EDITOR">Có thể chỉnh sửa</option>
                <option value="VIEWER">Chỉ xem</option>
              </select>
              <button
                type="submit"
                :disabled="isInvitingEmail || !inviteEmail.trim()"
                class="px-4 py-2 rounded-xl bg-brand-blue hover:bg-blue-600 disabled:opacity-50 text-white text-xs font-bold flex items-center justify-center gap-1.5 transition cursor-pointer"
              >
                <Loader2 v-if="isInvitingEmail" class="w-3.5 h-3.5 animate-spin" />
                <UserPlus v-else class="w-3.5 h-3.5" />
                <span>Mời</span>
              </button>
            </form>

            <p
              v-if="emailFeedback"
              :class="[
                'text-xs font-medium px-3 py-2 rounded-xl',
                emailFeedback.type === 'success'
                  ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                  : 'bg-red-50 text-red-600 border border-red-200',
              ]"
            >
              {{ emailFeedback.text }}
            </p>
          </section>

          <!-- 3. Invite Link Token (Owner Only) -->
          <section v-if="plannerStore.isOwner" class="space-y-3 pt-4 border-t border-slate-100">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 class="text-xs font-extrabold uppercase tracking-wider text-slate-700 flex items-center gap-1.5">
                  <Link2 class="w-3.5 h-3.5 text-emerald-600" />
                  Link mời tham gia (hạn dùng 7 ngày)
                </h3>
                <p class="text-[11px] text-slate-400 mt-0.5">
                  Bất kỳ thành viên nào có tài khoản mở link này đều có thể tham gia với vai trò đã chọn.
                </p>
              </div>

              <div class="flex items-center gap-2">
                <select
                  v-model="linkRole"
                  class="bg-slate-50 border border-slate-200 rounded-xl px-2.5 py-1.5 text-xs font-semibold text-slate-700 focus:bg-white focus:outline-none"
                >
                  <option value="VIEWER">Vai trò: Chỉ xem</option>
                  <option value="EDITOR">Vai trò: Chỉnh sửa</option>
                </select>
                <button
                  type="button"
                  :disabled="isCreatingLink"
                  class="px-3.5 py-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-xs font-bold flex items-center gap-1.5 transition cursor-pointer"
                  @click="handleCreateInviteLink"
                >
                  <Loader2 v-if="isCreatingLink" class="w-3.5 h-3.5 animate-spin" />
                  <Link2 v-else class="w-3.5 h-3.5" />
                  <span>Tạo link mời</span>
                </button>
              </div>
            </div>

            <p
              v-if="linkFeedback"
              :class="[
                'text-xs font-medium px-3 py-2 rounded-xl',
                linkFeedback.type === 'success'
                  ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                  : 'bg-red-50 text-red-600 border border-red-200',
              ]"
            >
              {{ linkFeedback.text }}
            </p>

            <div v-if="generatedLinks.length > 0" class="space-y-2">
              <div
                v-for="invite in generatedLinks"
                :key="invite.id"
                class="p-3 rounded-2xl border border-slate-200 bg-slate-50/70 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5"
              >
                <div class="min-w-0 flex-1 space-y-1">
                  <div class="flex items-center gap-2 flex-wrap">
                    <span
                      :class="[
                        'px-2 py-0.5 rounded-full text-[10px] font-bold',
                        invite.role === 'EDITOR'
                          ? 'bg-blue-100 text-brand-blue'
                          : 'bg-slate-200 text-slate-700',
                      ]"
                    >
                      {{ roleLabelMap[invite.role] }}
                    </span>
                    <span
                      :class="[
                        'px-2 py-0.5 rounded-full text-[10px] font-bold',
                        invite.isActive
                          ? 'bg-emerald-100 text-emerald-700'
                          : 'bg-red-100 text-red-600',
                      ]"
                    >
                      {{ invite.isActive ? 'Đang bật' : 'Đã tắt' }}
                    </span>
                    <span class="text-[10px] text-slate-400">
                      Hết hạn: {{ formatDateShort(invite.expiresAt) }}
                    </span>
                  </div>
                  <p class="text-[11px] font-mono text-slate-600 truncate select-all">
                    {{ getInviteUrl(invite.token) }}
                  </p>
                </div>

                <div class="flex items-center gap-1.5 flex-shrink-0">
                  <button
                    type="button"
                    class="px-2.5 py-1.5 rounded-xl bg-white hover:bg-slate-100 border border-slate-200 text-xs font-bold text-slate-700 flex items-center gap-1 transition cursor-pointer"
                    @click="copyInviteUrl(invite)"
                  >
                    <Check v-if="copiedInviteId === invite.id" class="w-3.5 h-3.5 text-emerald-600" />
                    <Copy v-else class="w-3.5 h-3.5" />
                    <span>{{ copiedInviteId === invite.id ? 'Đã chép' : 'Copy' }}</span>
                  </button>
                  <button
                    type="button"
                    :disabled="togglingInviteId === invite.id"
                    :class="[
                      'px-2.5 py-1.5 rounded-xl border text-xs font-bold flex items-center gap-1 transition cursor-pointer',
                      invite.isActive
                        ? 'bg-amber-50 hover:bg-amber-100 border-amber-200 text-amber-700'
                        : 'bg-emerald-50 hover:bg-emerald-100 border-emerald-200 text-emerald-700',
                    ]"
                    @click="handleToggleInvite(invite)"
                  >
                    <Loader2 v-if="togglingInviteId === invite.id" class="w-3.5 h-3.5 animate-spin" />
                    <Power v-else class="w-3.5 h-3.5" />
                    <span>{{ invite.isActive ? 'Tắt link' : 'Bật lại' }}</span>
                  </button>
                </div>
              </div>
            </div>
          </section>

          <!-- 4. Members List -->
          <section class="space-y-3 pt-4 border-t border-slate-100">
            <div class="flex items-center justify-between">
              <h3 class="text-xs font-extrabold uppercase tracking-wider text-slate-700">
                Danh sách thành viên ({{ plannerStore.tripMembers.length }})
              </h3>
              <Loader2 v-if="isLoadingMembers" class="w-4 h-4 text-brand-blue animate-spin" />
            </div>

            <p v-if="membersError" class="text-xs text-red-600 bg-red-50 border border-red-200 px-3 py-2 rounded-xl">
              {{ membersError }}
            </p>

            <div class="space-y-2">
              <div
                v-for="member in plannerStore.tripMembers"
                :key="member.userId"
                class="p-2.5 rounded-2xl border border-slate-200/80 bg-white flex items-center justify-between gap-3"
              >
                <div class="flex items-center gap-2.5 min-w-0">
                  <img
                    v-if="member.avatarUrl"
                    :src="member.avatarUrl"
                    :alt="member.fullName || 'Thành viên'"
                    class="w-9 h-9 rounded-full object-cover border border-slate-200 flex-shrink-0"
                  />
                  <div
                    v-else
                    class="w-9 h-9 rounded-full bg-teal-600 text-white font-bold text-xs flex items-center justify-center flex-shrink-0"
                  >
                    {{ getInitials(member.fullName) }}
                  </div>

                  <div class="min-w-0">
                    <p class="text-xs font-bold text-slate-900 truncate">
                      {{ member.fullName || 'Người dùng ẩn danh' }}
                    </p>
                    <p class="text-[10px] text-slate-400">
                      <template v-if="member.role === 'OWNER'">Chủ sở hữu chuyến đi</template>
                      <template v-else-if="member.joinedAt">Tham gia {{ formatDateShort(member.joinedAt) }}</template>
                      <template v-else>Thành viên</template>
                    </p>
                  </div>
                </div>

                <!-- Role badge or management controls -->
                <div class="flex items-center gap-2 flex-shrink-0">
                  <span
                    v-if="member.role === 'OWNER'"
                    class="px-2.5 py-1 rounded-full text-[11px] font-bold bg-amber-50 text-amber-700 border border-amber-200"
                  >
                    Chủ chuyến đi
                  </span>

                  <template v-else-if="plannerStore.isOwner">
                    <select
                      :value="member.role"
                      :disabled="updatingMemberId === member.userId"
                      class="bg-slate-50 border border-slate-200 rounded-xl px-2.5 py-1 text-xs font-semibold text-slate-700 focus:outline-none focus:ring-2 focus:ring-brand-blue/30"
                      @change="handleChangeMemberRole(member.userId, ($event.target as HTMLSelectElement).value as AssignableTripRole)"
                    >
                      <option value="EDITOR">Chỉnh sửa</option>
                      <option value="VIEWER">Chỉ xem</option>
                    </select>
                    <button
                      type="button"
                      :disabled="removingMemberId === member.userId"
                      class="p-1.5 rounded-xl text-slate-400 hover:text-red-600 hover:bg-red-50 transition cursor-pointer"
                      title="Xóa thành viên"
                      @click="handleRemoveMember(member.userId, member.fullName)"
                    >
                      <Loader2 v-if="removingMemberId === member.userId" class="w-4 h-4 animate-spin" />
                      <Trash2 v-else class="w-4 h-4" />
                    </button>
                  </template>

                  <span
                    v-else
                    :class="[
                      'px-2.5 py-1 rounded-full text-[11px] font-bold border',
                      member.role === 'EDITOR'
                        ? 'bg-blue-50 text-brand-blue border-blue-200'
                        : 'bg-slate-100 text-slate-600 border-slate-200',
                    ]"
                  >
                    {{ roleLabelMap[member.role] }}
                  </span>
                </div>
              </div>
            </div>
          </section>
        </div>

        <!-- Footer -->
        <div class="px-6 py-3.5 border-t border-slate-100 bg-slate-50/70 flex justify-end flex-shrink-0">
          <button
            type="button"
            class="px-5 py-2 rounded-full bg-slate-900 hover:bg-slate-800 text-white text-xs font-bold transition cursor-pointer"
            @click="emit('close')"
          >
            Xong
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>
