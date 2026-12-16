<script setup lang="ts">
import { ref, computed, onMounted } from 'vue';
import {
  X,
  UserPlus,
  Link2,
  Copy,
  Check,
  Globe,
  Lock,
  Trash2,
  Loader2,
  Power,
  Mail,
} from 'lucide-vue-next';
import { collabService, type CollabMember, type CollabInviteLink } from '@/services/collab.service';
import { updateTrip } from '@/services/trip.service';
import { usePlannerStore, type TripVisibility } from '@/stores/plannerStore';

const emit = defineEmits<{
  (e: 'close'): void;
}>();

const plannerStore = usePlannerStore();

const loading = ref(true);
const owner = ref<{ id: string; full_name: string; email: string; avatar_url?: string | null } | null>(null);
const members = ref<CollabMember[]>([]);
const invites = ref<CollabInviteLink[]>([]);

const visibility = ref<TripVisibility>(plannerStore.visibility);
const savingVisibility = ref(false);

const inviteEmail = ref('');
const inviteEmailRole = ref<'EDITOR' | 'VIEWER'>('EDITOR');
const sendingEmailInvite = ref(false);

const linkRole = ref<'EDITOR' | 'VIEWER'>('EDITOR');
const creatingLink = ref(false);

const copiedKey = ref<string>('');
const statusMsg = ref('');
const errorMsg = ref('');

const shareViewUrl = computed(() => `${window.location.origin}/share/${plannerStore.tripId}`);

const copyText = async (text: string, key: string) => {
  try {
    await navigator.clipboard.writeText(text);
    copiedKey.value = key;
    setTimeout(() => {
      if (copiedKey.value === key) copiedKey.value = '';
    }, 2000);
  } catch {
    errorMsg.value = 'Trình duyệt không hỗ trợ copy tự động. Vui lòng copy thủ công.';
  }
};

const loadData = async () => {
  if (!plannerStore.tripId || plannerStore.tripId === 'demo-trip-1') {
    loading.value = false;
    return;
  }
  loading.value = true;
  errorMsg.value = '';
  try {
    const [membersRes, invitesRes] = await Promise.all([
      collabService.getMembers(plannerStore.tripId),
      plannerServiceLoadInvites(),
    ]);
    owner.value = membersRes?.owner || null;
    members.value = membersRes?.members || [];
    invites.value = invitesRes;
  } catch (err: any) {
    errorMsg.value = err?.message || 'Không thể tải danh sách thành viên.';
  } finally {
    loading.value = false;
  }
};

const plannerServiceLoadInvites = async () => {
  if (!plannerStore.isOwner) return [];
  try {
    return await collabService.getInviteLinks(plannerStore.tripId);
  } catch {
    return [];
  }
};

onMounted(loadData);

const handleChangeVisibility = async (nextVis: TripVisibility) => {
  if (!plannerStore.isOwner || savingVisibility.value || nextVis === visibility.value) return;
  savingVisibility.value = true;
  errorMsg.value = '';
  statusMsg.value = '';
  try {
    await updateTrip(plannerStore.tripId, { visibility: nextVis });
    visibility.value = nextVis;
    plannerStore.visibility = nextVis;
    statusMsg.value = 'Đã cập nhật chế độ hiển thị chuyến đi.';
  } catch (err: any) {
    errorMsg.value = err?.message || 'Không thể cập nhật quyền riêng tư.';
  } finally {
    savingVisibility.value = false;
  }
};

const handleInviteEmail = async () => {
  const email = inviteEmail.value.trim();
  if (!email || sendingEmailInvite.value) return;
  sendingEmailInvite.value = true;
  errorMsg.value = '';
  statusMsg.value = '';
  try {
    const res = await collabService.inviteMemberByEmail(plannerStore.tripId, email, inviteEmailRole.value);
    statusMsg.value = res?.message || 'Đã gửi lời mời thành công!';
    inviteEmail.value = '';
    await loadData();
  } catch (err: any) {
    const msg = err?.message;
    errorMsg.value = Array.isArray(msg) ? msg[0] : (msg || 'Không thể mời thành viên.');
  } finally {
    sendingEmailInvite.value = false;
  }
};

const handleRoleChange = async (member: CollabMember, nextRole: 'EDITOR' | 'VIEWER') => {
  errorMsg.value = '';
  try {
    await collabService.updateMemberRole(plannerStore.tripId, member.id, nextRole);
    member.role = nextRole;
    statusMsg.value = `Đã cập nhật vai trò của ${member.user.full_name}.`;
  } catch (err: any) {
    errorMsg.value = err?.message || 'Không thể thay đổi vai trò.';
  }
};

const handleRemoveMember = async (member: CollabMember) => {
  if (!window.confirm(`Xóa "${member.user.full_name}" khỏi chuyến đi này?`)) return;
  errorMsg.value = '';
  try {
    await collabService.removeMember(plannerStore.tripId, member.id);
    members.value = members.value.filter((m) => m.id !== member.id);
    statusMsg.value = `Đã xóa ${member.user.full_name} khỏi nhóm.`;
  } catch (err: any) {
    errorMsg.value = err?.message || 'Không thể xóa thành viên.';
  }
};

const handleCreateInviteLink = async () => {
  if (creatingLink.value) return;
  creatingLink.value = true;
  errorMsg.value = '';
  try {
    const created = await collabService.createInviteLink(plannerStore.tripId, {
      role: linkRole.value,
      expires_in_days: 7,
    });
    invites.value.unshift(created);
    statusMsg.value = 'Đã tạo đường link mời mới (hạn 7 ngày).';
  } catch (err: any) {
    errorMsg.value = err?.message || 'Không thể tạo đường link mời.';
  } finally {
    creatingLink.value = false;
  }
};

const handleToggleInvite = async (inv: CollabInviteLink) => {
  errorMsg.value = '';
  try {
    const updated = await collabService.toggleInviteLink(plannerStore.tripId, inv.id);
    inv.is_active = updated.is_active;
  } catch (err: any) {
    errorMsg.value = err?.message || 'Không thể thay đổi trạng thái link mời.';
  }
};

const formatInviteUrl = (token: string) => `${window.location.origin}/invite/${token}`;
</script>

<template>
  <Teleport to="body">
    <div
      class="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-xs flex items-center justify-center p-4"
      @mousedown.self="emit('close')"
    >
      <section class="w-full max-w-2xl max-h-[90vh] bg-white rounded-3xl shadow-2xl border border-slate-100 flex flex-col overflow-hidden">
        <header class="px-6 py-4 border-b border-slate-100 flex items-center justify-between flex-shrink-0">
          <div class="flex items-center gap-2.5">
            <div class="w-9 h-9 rounded-2xl bg-teal-50 text-teal-700 flex items-center justify-center">
              <UserPlus class="w-4 h-4" />
            </div>
            <div>
              <h2 class="text-sm font-extrabold text-slate-900">Chia sẻ & Cộng tác nhóm</h2>
              <p class="text-[11px] text-slate-500">Quản lý quyền riêng tư, mời bạn bè qua Email hoặc đường link</p>
            </div>
          </div>
          <button
            type="button"
            class="w-8 h-8 rounded-full hover:bg-slate-100 text-slate-500 flex items-center justify-center cursor-pointer"
            @click="emit('close')"
          >
            <X class="w-4 h-4" />
          </button>
        </header>

        <div class="p-6 overflow-y-auto space-y-5 flex-1">
          <div v-if="errorMsg" class="p-3 rounded-2xl bg-red-50 border border-red-200 text-xs text-red-700 font-medium">
            {{ errorMsg }}
          </div>
          <div v-if="statusMsg" class="p-3 rounded-2xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-700 font-medium">
            {{ statusMsg }}
          </div>

          <div v-if="plannerStore.tripId === 'demo-trip-1'" class="p-4 rounded-2xl bg-amber-50 border border-amber-200 text-xs text-amber-800">
            Chuyến đi mẫu (Demo) chỉ hỗ trợ xem cục bộ. Hãy tạo chuyến đi thật để mời thành viên và chia sẻ cộng đồng.
          </div>

          <template v-else>
            <!-- 1. Visibility Settings -->
            <div class="space-y-2">
              <div class="flex items-center justify-between">
                <h3 class="text-xs font-extrabold text-slate-900 uppercase tracking-wider">1. Quyền riêng tư (Visibility)</h3>
                <button
                  v-if="visibility !== 'PRIVATE'"
                  type="button"
                  class="text-[11px] font-bold text-brand-blue hover:underline flex items-center gap-1 cursor-pointer"
                  @click="copyText(shareViewUrl, 'share')"
                >
                  <Check v-if="copiedKey === 'share'" class="w-3.5 h-3.5 text-emerald-600" />
                  <Copy v-else class="w-3.5 h-3.5" />
                  <span>{{ copiedKey === 'share' ? 'Đã copy link xem!' : 'Copy link xem chỉ đọc' }}</span>
                </button>
              </div>
              <div class="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                <button
                  type="button"
                  :disabled="!plannerStore.isOwner || savingVisibility"
                  :class="[
                    'p-3 rounded-2xl border text-left transition cursor-pointer disabled:opacity-70',
                    visibility === 'PRIVATE'
                      ? 'border-teal-600 bg-teal-50/70 ring-2 ring-teal-500/20'
                      : 'border-slate-200 hover:bg-slate-50',
                  ]"
                  @click="handleChangeVisibility('PRIVATE')"
                >
                  <div class="flex items-center gap-1.5 text-xs font-bold text-slate-900">
                    <Lock class="w-3.5 h-3.5 text-slate-600" />
                    <span>Riêng tư</span>
                  </div>
                  <p class="text-[10px] text-slate-500 mt-1">Chỉ thành viên trong nhóm mới xem & sửa được.</p>
                </button>

                <button
                  type="button"
                  :disabled="!plannerStore.isOwner || savingVisibility"
                  :class="[
                    'p-3 rounded-2xl border text-left transition cursor-pointer disabled:opacity-70',
                    visibility === 'UNLISTED'
                      ? 'border-teal-600 bg-teal-50/70 ring-2 ring-teal-500/20'
                      : 'border-slate-200 hover:bg-slate-50',
                  ]"
                  @click="handleChangeVisibility('UNLISTED')"
                >
                  <div class="flex items-center gap-1.5 text-xs font-bold text-slate-900">
                    <Link2 class="w-3.5 h-3.5 text-amber-600" />
                    <span>Không công khai</span>
                  </div>
                  <p class="text-[10px] text-slate-500 mt-1">Ai có link chia sẻ đều mở xem được (chỉ đọc).</p>
                </button>

                <button
                  type="button"
                  :disabled="!plannerStore.isOwner || savingVisibility"
                  :class="[
                    'p-3 rounded-2xl border text-left transition cursor-pointer disabled:opacity-70',
                    visibility === 'PUBLIC'
                      ? 'border-teal-600 bg-teal-50/70 ring-2 ring-teal-500/20'
                      : 'border-slate-200 hover:bg-slate-50',
                  ]"
                  @click="handleChangeVisibility('PUBLIC')"
                >
                  <div class="flex items-center gap-1.5 text-xs font-bold text-slate-900">
                    <Globe class="w-3.5 h-3.5 text-emerald-600" />
                    <span>Công khai</span>
                  </div>
                  <p class="text-[10px] text-slate-500 mt-1">Hiển thị trên bảng tin Khám phá cho cộng đồng.</p>
                </button>
              </div>
            </div>

            <!-- 2. Invite by Email -->
            <div v-if="plannerStore.isOwner" class="space-y-2 pt-2 border-t border-slate-100">
              <h3 class="text-xs font-extrabold text-slate-900 uppercase tracking-wider">2. Mời qua Email</h3>
              <form class="flex flex-col sm:flex-row gap-2" @submit.prevent="handleInviteEmail">
                <div class="relative flex-1">
                  <Mail class="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                  <input
                    v-model="inviteEmail"
                    type="email"
                    required
                    placeholder="Nhập email bạn bè..."
                    class="w-full pl-9 pr-3 py-2 text-xs rounded-xl border border-slate-200 focus:outline-none focus:border-teal-600"
                  />
                </div>
                <select
                  v-model="inviteEmailRole"
                  class="px-3 py-2 text-xs font-bold rounded-xl border border-slate-200 bg-slate-50 focus:outline-none"
                >
                  <option value="EDITOR">Editor (Chỉnh sửa)</option>
                  <option value="VIEWER">Viewer (Chỉ xem)</option>
                </select>
                <button
                  type="submit"
                  :disabled="sendingEmailInvite"
                  class="px-4 py-2 rounded-xl bg-teal-600 hover:bg-teal-700 text-white text-xs font-bold flex items-center justify-center gap-1.5 cursor-pointer disabled:opacity-60"
                >
                  <Loader2 v-if="sendingEmailInvite" class="w-3.5 h-3.5 animate-spin" />
                  <span>Gửi lời mời</span>
                </button>
              </form>
            </div>

            <!-- 3. Invite Links -->
            <div v-if="plannerStore.isOwner" class="space-y-2.5 pt-2 border-t border-slate-100">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <h3 class="text-xs font-extrabold text-slate-900 uppercase tracking-wider">3. Link tham gia nhanh (Invite Link)</h3>
                <div class="flex items-center gap-2">
                  <select
                    v-model="linkRole"
                    class="px-2.5 py-1.5 text-[11px] font-bold rounded-xl border border-slate-200 bg-slate-50"
                  >
                    <option value="EDITOR">Quyền: Editor</option>
                    <option value="VIEWER">Quyền: Viewer</option>
                  </select>
                  <button
                    type="button"
                    :disabled="creatingLink"
                    class="px-3 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-[11px] font-bold flex items-center gap-1 cursor-pointer"
                    @click="handleCreateInviteLink"
                  >
                    <Loader2 v-if="creatingLink" class="w-3 h-3 animate-spin" />
                    <Link2 v-else class="w-3 h-3" />
                    <span>Tạo link mới</span>
                  </button>
                </div>
              </div>

              <div v-if="invites.length > 0" class="space-y-2 max-h-40 overflow-y-auto">
                <div
                  v-for="inv in invites"
                  :key="inv.id"
                  class="flex items-center justify-between gap-2 p-2.5 rounded-xl bg-slate-50 border border-slate-200/80 text-xs"
                >
                  <div class="min-w-0 flex-1">
                    <div class="flex items-center gap-1.5">
                      <span
                        :class="[
                          'px-1.5 py-0.5 rounded text-[10px] font-bold',
                          inv.role === 'EDITOR' ? 'bg-blue-100 text-blue-700' : 'bg-slate-200 text-slate-700',
                        ]"
                      >
                        {{ inv.role }}
                      </span>
                      <span v-if="inv.email" class="text-[11px] font-semibold text-slate-700 truncate">{{ inv.email }}</span>
                      <span v-else class="text-[11px] text-slate-500 font-mono truncate">/invite/{{ inv.invite_token.slice(0, 12) }}...</span>
                      <span
                        :class="[
                          'text-[10px] font-bold px-1.5 py-0.2 rounded-full',
                          inv.is_active ? 'bg-emerald-100 text-emerald-700' : 'bg-rose-100 text-rose-700',
                        ]"
                      >
                        {{ inv.is_active ? 'Đang bật' : 'Đã tắt' }}
                      </span>
                    </div>
                  </div>

                  <div class="flex items-center gap-1 flex-shrink-0">
                    <button
                      type="button"
                      class="p-1.5 rounded-lg bg-white border border-slate-200 text-slate-600 hover:text-teal-700 cursor-pointer"
                      title="Copy đường link mời"
                      @click="copyText(formatInviteUrl(inv.invite_token), inv.id)"
                    >
                      <Check v-if="copiedKey === inv.id" class="w-3.5 h-3.5 text-emerald-600" />
                      <Copy v-else class="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      class="p-1.5 rounded-lg bg-white border border-slate-200 text-slate-600 hover:text-orange-600 cursor-pointer"
                      :title="inv.is_active ? 'Tắt link mời' : 'Bật lại link mời'"
                      @click="handleToggleInvite(inv)"
                    >
                      <Power class="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              </div>
              <p v-else class="text-[11px] text-slate-400 italic">Chưa có link mời nào. Bấm "Tạo link mới" để gửi cho bạn bè.</p>
            </div>

            <!-- 4. Members List -->
            <div class="space-y-2.5 pt-2 border-t border-slate-100">
              <h3 class="text-xs font-extrabold text-slate-900 uppercase tracking-wider">
                4. Thành viên nhóm ({{ 1 + members.length }})
              </h3>

              <div v-if="loading" class="py-4 text-center text-xs text-slate-400">
                Đang tải danh sách thành viên...
              </div>
              <div v-else class="space-y-2">
                <!-- Owner row -->
                <div v-if="owner" class="flex items-center justify-between p-2.5 rounded-2xl bg-teal-50/50 border border-teal-200/70">
                  <div class="flex items-center gap-2.5 min-w-0">
                    <img v-if="owner.avatar_url" :src="owner.avatar_url" alt="" class="w-8 h-8 rounded-full object-cover" />
                    <div v-else class="w-8 h-8 rounded-full bg-teal-600 text-white font-bold text-xs flex items-center justify-center">
                      {{ owner.full_name?.charAt(0)?.toUpperCase() || 'O' }}
                    </div>
                    <div class="min-w-0">
                      <p class="text-xs font-bold text-slate-900 truncate">{{ owner.full_name }}</p>
                      <p class="text-[10px] text-slate-500 truncate">{{ owner.email }}</p>
                    </div>
                  </div>
                  <span class="px-2.5 py-1 rounded-full bg-teal-600 text-white text-[10px] font-extrabold">OWNER</span>
                </div>

                <!-- Invited members -->
                <div
                  v-for="m in members"
                  :key="m.id"
                  class="flex items-center justify-between p-2.5 rounded-2xl bg-white border border-slate-200/80 gap-2"
                >
                  <div class="flex items-center gap-2.5 min-w-0">
                    <img v-if="m.user.avatar_url" :src="m.user.avatar_url" alt="" class="w-8 h-8 rounded-full object-cover" />
                    <div v-else class="w-8 h-8 rounded-full bg-slate-700 text-white font-bold text-xs flex items-center justify-center">
                      {{ m.user.full_name?.charAt(0)?.toUpperCase() || 'M' }}
                    </div>
                    <div class="min-w-0">
                      <p class="text-xs font-bold text-slate-900 truncate">{{ m.user.full_name }}</p>
                      <p class="text-[10px] text-slate-500 truncate">{{ m.user.email }}</p>
                    </div>
                  </div>

                  <div class="flex items-center gap-1.5 flex-shrink-0">
                    <select
                      v-if="plannerStore.isOwner"
                      :value="m.role"
                      class="px-2 py-1 rounded-lg border border-slate-200 text-[11px] font-bold bg-slate-50"
                      @change="handleRoleChange(m, ($event.target as HTMLSelectElement).value as 'EDITOR' | 'VIEWER')"
                    >
                      <option value="EDITOR">EDITOR</option>
                      <option value="VIEWER">VIEWER</option>
                    </select>
                    <span v-else class="px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 text-[10px] font-bold">
                      {{ m.role }}
                    </span>

                    <button
                      v-if="plannerStore.isOwner"
                      type="button"
                      class="p-1.5 rounded-lg text-slate-400 hover:text-red-600 hover:bg-red-50 transition cursor-pointer"
                      title="Xóa thành viên"
                      @click="handleRemoveMember(m)"
                    >
                      <Trash2 class="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              </div>
            </div>
          </template>
        </div>
      </section>
    </div>
  </Teleport>
</template>
