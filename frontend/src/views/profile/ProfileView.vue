<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue';
import { Camera, KeyRound, UserRound } from 'lucide-vue-next';
import { useAuthStore, type UserInfo } from '@/stores/auth.store';
import { getProfile, updateProfile, changePassword } from '@/services/profile.service';
import { uploadImage } from '@/services/trip.service';
import { apiErrorMessage } from '@/services/api-error';

const auth = useAuthStore();
const fileInput = ref<HTMLInputElement>();
const profile = reactive({ name: '', phone: '', bio: '' });
const passwords = reactive({ current: '', next: '', confirm: '' });
const loading = ref(true);
const loadError = ref('');
const pending = ref<'profile' | 'avatar' | 'password'>();
const profileResult = ref({ text: '', error: false });
const passwordResult = ref({ text: '', error: false });
const avatar = computed(() => auth.user?.avatar_url || auth.user?.avatarUrl);

function syncUser(user: UserInfo) {
  if (auth.user?.id === user.id && auth.token) {
    auth.setAuth(localStorage.getItem('access_token') || auth.token, user);
  }
}

function fillProfile(user: UserInfo) {
  syncUser(user);
  profile.name = user.full_name || user.fullName || '';
  profile.phone = user.phone_number || '';
  profile.bio = user.bio || '';
}

async function loadProfile() {
  loading.value = true;
  loadError.value = '';
  try {
    fillProfile(await getProfile());
  } catch (error) {
    loadError.value = apiErrorMessage(error, 'Không thể tải hồ sơ.');
  } finally {
    loading.value = false;
  }
}

onMounted(loadProfile);

async function saveProfile() {
  if (pending.value || !profile.name.trim()) return;
  pending.value = 'profile';
  profileResult.value.text = '';
  try {
    fillProfile(await updateProfile({
      full_name: profile.name.trim(),
      phone_number: profile.phone.trim() || null,
      bio: profile.bio.trim() || null,
    }));
    profileResult.value = { text: 'Đã lưu thông tin cá nhân.', error: false };
  } catch (error) {
    profileResult.value = { text: apiErrorMessage(error, 'Không thể lưu hồ sơ.'), error: true };
  } finally {
    pending.value = undefined;
  }
}

async function saveAvatar(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = '';
  if (!file || pending.value) return;
  if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type) || file.size > 5 * 1024 * 1024) {
    profileResult.value = { text: 'Vui lòng chọn ảnh JPG, PNG hoặc WebP tối đa 5 MB.', error: true };
    return;
  }

  pending.value = 'avatar';
  profileResult.value.text = '';
  try {
    const url = await uploadImage(file);
    if (!url) throw new Error('Không nhận được đường dẫn ảnh.');
    syncUser(await updateProfile({ avatar_url: url }));
    profileResult.value = { text: 'Đã cập nhật ảnh đại diện.', error: false };
  } catch (error) {
    profileResult.value = { text: apiErrorMessage(error, 'Không thể cập nhật ảnh đại diện.'), error: true };
  } finally {
    pending.value = undefined;
  }
}

async function savePassword() {
  if (pending.value) return;
  passwordResult.value.text = '';
  if (passwords.next !== passwords.confirm) {
    passwordResult.value = { text: 'Mật khẩu xác nhận chưa khớp.', error: true };
    return;
  }
  if (!/(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[^a-zA-Z\d])/.test(passwords.next)) {
    passwordResult.value = { text: 'Mật khẩu mới cần có chữ hoa, chữ thường, số và ký tự đặc biệt.', error: true };
    return;
  }
  pending.value = 'password';
  try {
    const session = await changePassword(passwords.current, passwords.next);
    if (auth.user?.id === session.user.id) auth.setAuth(session.accessToken, session.user);
    Object.assign(passwords, { current: '', next: '', confirm: '' });
    passwordResult.value = { text: 'Đã đổi mật khẩu.', error: false };
  } catch (error) {
    passwordResult.value = { text: apiErrorMessage(error, 'Không thể đổi mật khẩu.'), error: true };
  } finally {
    pending.value = undefined;
  }
}
</script>

<template>
  <section class="profile-page mx-auto w-full max-w-6xl select-text pb-6">
    <header class="profile-banner mb-5 rounded-2xl border border-white/30 px-6 py-7 text-white shadow-lg sm:px-8">
      <h1 class="text-2xl font-extrabold sm:text-3xl">Hồ sơ cá nhân</h1>
      <p class="mt-1 text-sm text-teal-50">Quản lý thông tin và bảo mật tài khoản TripPlanner.</p>
    </header>
    <div v-if="loading || loadError" class="rounded-2xl bg-white p-6 text-sm text-slate-700" aria-live="polite">
      {{ loading ? 'Đang tải hồ sơ…' : loadError }}
      <button v-if="loadError" class="ml-2 font-semibold text-teal-700 underline" @click="loadProfile">Thử lại</button>
    </div>
    <div v-else class="grid items-start gap-5 lg:grid-cols-[1.15fr_1fr]">
      <form class="profile-card" @submit.prevent="saveProfile">
        <h2 class="profile-heading"><UserRound :size="19" /> Thông tin cá nhân</h2>
        <fieldset :disabled="!!pending" class="mt-5 space-y-4">
          <div class="flex flex-wrap items-center gap-4">
            <div class="grid h-16 w-16 shrink-0 place-items-center overflow-hidden rounded-full bg-teal-50 text-xl font-bold text-teal-700 ring-4 ring-teal-50">
              <img v-if="avatar" :src="avatar" alt="Ảnh đại diện" class="h-full w-full object-cover" />
              <span v-else>{{ auth.displayName.trim().slice(0, 1).toUpperCase() }}</span>
            </div>
            <div>
              <input ref="fileInput" type="file" accept="image/jpeg,image/png,image/webp" hidden @change="saveAvatar" />
              <button type="button" class="inline-flex items-center gap-2 rounded-xl bg-teal-50 px-3 py-2 text-xs font-bold text-teal-800 transition hover:bg-teal-100" @click="fileInput?.click()">
                <Camera :size="15" /> {{ pending === 'avatar' ? 'Đang tải ảnh…' : 'Đổi ảnh đại diện' }}
              </button>
              <p class="mt-1 text-xs text-slate-500">JPG, PNG hoặc WebP · Tối đa 5 MB</p>
            </div>
          </div>
          <label>Họ và tên<input v-model.trim="profile.name" autocomplete="name" required maxlength="100" /></label>
          <div class="grid gap-4 sm:grid-cols-2">
            <label>Email<input :value="auth.user?.email" type="email" readonly /></label>
            <label>Số điện thoại<input v-model.trim="profile.phone" autocomplete="tel" type="tel" pattern="(0|[+]84)[0-9]{9}" placeholder="0912345678" /></label>
          </div>
          <label>Giới thiệu<textarea v-model="profile.bio" rows="3" maxlength="500" placeholder="Chia sẻ đôi điều về bạn..." /></label>
          <button class="profile-action" type="submit">{{ pending === 'profile' ? 'Đang lưu…' : 'Lưu thay đổi' }}</button>
        </fieldset>
        <p v-if="profileResult.text" :role="profileResult.error ? 'alert' : 'status'" class="mt-3 text-sm" :class="profileResult.error ? 'text-rose-700' : 'text-teal-700'">{{ profileResult.text }}</p>
      </form>
      <form class="profile-card" @submit.prevent="savePassword">
        <h2 class="profile-heading"><KeyRound :size="19" /> Đổi mật khẩu</h2>
        <fieldset :disabled="!!pending" class="mt-5 space-y-4">
          <label>Mật khẩu hiện tại<input v-model="passwords.current" type="password" autocomplete="current-password" required /></label>
          <label>Mật khẩu mới<input v-model="passwords.next" type="password" autocomplete="new-password" required minlength="8" maxlength="100" aria-describedby="password-rules" /></label>
          <p id="password-rules" class="text-xs leading-relaxed text-slate-500">Tối thiểu 8 ký tự, gồm chữ hoa, chữ thường, số và ký tự đặc biệt.</p>
          <label>Xác nhận mật khẩu mới<input v-model="passwords.confirm" type="password" autocomplete="new-password" required maxlength="100" /></label>
          <button class="profile-action" type="submit">{{ pending === 'password' ? 'Đang cập nhật…' : 'Đổi mật khẩu' }}</button>
        </fieldset>
        <p v-if="passwordResult.text" :role="passwordResult.error ? 'alert' : 'status'" class="mt-3 text-sm" :class="passwordResult.error ? 'text-rose-700' : 'text-teal-700'">{{ passwordResult.text }}</p>
      </form>
    </div>
  </section>
</template>

<style scoped>
.profile-banner { background: linear-gradient(105deg, #064e58, #0f766e 70%, #0e7490); }
.profile-card { @apply min-w-0 rounded-2xl border border-slate-100 bg-white p-5 shadow-sm sm:p-6; }
.profile-heading { @apply flex items-center gap-2.5 text-lg font-extrabold text-slate-900; }
.profile-heading svg { @apply text-teal-700; }
label { @apply block text-sm font-semibold text-slate-700; }
label input, textarea {
  @apply mt-1.5 w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5 text-sm font-normal text-slate-800 outline-none transition focus:border-teal-600 focus:bg-white focus:ring-2 focus:ring-teal-100;
}
input[readonly] { @apply text-slate-500; }
.profile-action {
  @apply rounded-xl bg-teal-700 px-4 py-2.5 text-sm font-bold text-white shadow-sm transition hover:bg-teal-800 focus-visible:ring-2 focus-visible:ring-teal-500 focus-visible:ring-offset-2 disabled:opacity-60;
}
@media (prefers-reduced-motion: no-preference) {
  .profile-page { animation: enter 220ms ease-out both; }
  @keyframes enter { from { opacity: 0; transform: translateY(6px); } }
}
</style>
