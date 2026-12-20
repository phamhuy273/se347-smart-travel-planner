<script setup lang="ts">
import { imageInputHint, imageInputTypes, isSupportedImage } from '@/utils/image-input';
import { ref, reactive, onMounted } from 'vue';
import { User, Mail, Phone, Camera, Lock, Eye, EyeOff, CheckCircle2, AlertCircle, Loader2, Save } from 'lucide-vue-next';
import apiClient from '@/services/api.client';
import { uploadImage } from '@/services/trip.service';
import { useAuthStore } from '@/stores/auth.store';
import { useToastStore } from '@/stores/toast.store';

const authStore = useAuthStore();
const toastStore = useToastStore();

const profileForm = reactive({
  full_name: '',
  phone_number: '',
  bio: '',
  avatar_url: '',
});

const isSavingProfile = ref(false);
const isUploadingAvatar = ref(false);
const profileSuccess = ref('');
const profileError = ref('');
const avatarInputRef = ref<HTMLInputElement | null>(null);

const passwordForm = reactive({
  current_password: '',
  new_password: '',
  confirm_password: '',
});

const showCurrentPw = ref(false);
const showNewPw = ref(false);
const showConfirmPw = ref(false);
const isSavingPassword = ref(false);
const passwordSuccess = ref('');
const passwordError = ref('');

const syncFromUser = (u: any) => {
  if (!u) return;
  profileForm.full_name = u.full_name || u.fullName || '';
  profileForm.phone_number = u.phone_number || '';
  profileForm.bio = u.bio || '';
  profileForm.avatar_url = u.avatar_url || u.avatarUrl || '';
};

onMounted(async () => {
  syncFromUser(authStore.user);
  const fresh = await authStore.fetchProfile();
  if (fresh) syncFromUser(fresh);
});

const onAvatarSelected = async (event: Event) => {
  const file = (event.target as HTMLInputElement).files?.[0];
  if (!file) return;
  if (!isSupportedImage(file)) {
    profileError.value = imageInputHint;
    return;
  }

  isUploadingAvatar.value = true;
  profileError.value = '';
  try {
    const url = await uploadImage(file);
    if (url) {
      profileForm.avatar_url = url;
      toastStore.success('Đã tải ảnh đại diện mới lên. Nhớ bấm "Lưu thay đổi" để cập nhật.');
    }
  } catch (err: any) {
    profileError.value = err?.message || 'Không thể tải ảnh đại diện lên.';
  } finally {
    isUploadingAvatar.value = false;
    if (avatarInputRef.value) avatarInputRef.value.value = '';
  }
};

const handleSaveProfile = async () => {
  profileSuccess.value = '';
  profileError.value = '';

  if (!profileForm.full_name.trim()) {
    profileError.value = 'Họ và tên không được để trống.';
    return;
  }

  isSavingProfile.value = true;
  try {
    const res: any = await apiClient.patch('/auth/profile', {
      full_name: profileForm.full_name.trim(),
      phone_number: profileForm.phone_number.trim(),
      bio: profileForm.bio.trim(),
      avatar_url: profileForm.avatar_url.trim(),
    });
    const updatedUser = res?.data || res;
    if (authStore.token && updatedUser) {
      authStore.setAuth(authStore.token, updatedUser);
    }
    profileSuccess.value = 'Đã cập nhật thông tin hồ sơ thành công!';
    toastStore.success('Đã cập nhật hồ sơ cá nhân.');
  } catch (err: any) {
    const msg = err?.message;
    profileError.value = Array.isArray(msg) ? msg[0] : (msg || 'Không thể cập nhật hồ sơ.');
  } finally {
    isSavingProfile.value = false;
  }
};

const handleChangePassword = async () => {
  passwordSuccess.value = '';
  passwordError.value = '';

  if (!passwordForm.current_password) {
    passwordError.value = 'Vui lòng nhập mật khẩu hiện tại.';
    return;
  }
  if (passwordForm.new_password.length < 8) {
    passwordError.value = 'Mật khẩu mới phải có tối thiểu 8 ký tự.';
    return;
  }
  if (!/(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[^a-zA-Z\d])/.test(passwordForm.new_password)) {
    passwordError.value = 'Mật khẩu mới phải có chữ hoa, chữ thường, chữ số và ký tự đặc biệt.';
    return;
  }
  if (passwordForm.new_password !== passwordForm.confirm_password) {
    passwordError.value = 'Mật khẩu xác nhận không trùng khớp.';
    return;
  }

  isSavingPassword.value = true;
  try {
    const res: any = await apiClient.patch('/auth/change-password', {
      current_password: passwordForm.current_password,
      new_password: passwordForm.new_password,
    });
    const data = res?.data || res;
    if (data?.accessToken && authStore.user) {
      authStore.setAuth(data.accessToken, data.user ?? authStore.user);
    }
    passwordSuccess.value = data?.message || 'Đổi mật khẩu thành công!';
    toastStore.success(passwordSuccess.value);
    passwordForm.current_password = '';
    passwordForm.new_password = '';
    passwordForm.confirm_password = '';
  } catch (err: any) {
    const msg = err?.message;
    passwordError.value = Array.isArray(msg) ? msg[0] : (msg || 'Không thể đổi mật khẩu.');
  } finally {
    isSavingPassword.value = false;
  }
};
</script>

<template>
  <section class="max-w-4xl mx-auto w-full pb-8 space-y-5">
    <div class="workspace-panel bg-white/90 backdrop-blur-md border p-4 sm:p-6">
      <div class="flex flex-col sm:flex-row sm:items-center gap-5 pb-6 border-b border-slate-100">
        <div class="relative w-20 h-20 flex-shrink-0">
          <img
            v-if="profileForm.avatar_url"
            :src="profileForm.avatar_url"
            alt="Avatar"
            class="w-20 h-20 rounded-full object-cover border-2 border-teal-500/30 shadow-md"
          />
          <div
            v-else
            class="w-20 h-20 rounded-full bg-[#0D9488] text-white flex items-center justify-center font-black text-2xl shadow-md"
          >
            {{ authStore.initials }}
          </div>
          <button
            type="button"
            :disabled="isUploadingAvatar"
            class="absolute -bottom-1 -right-1 w-8 h-8 rounded-full bg-white border border-slate-200 shadow-md flex items-center justify-center text-slate-700 hover:text-teal-700 hover:bg-teal-50 transition cursor-pointer"
            title="Đổi ảnh đại diện"
            @click="avatarInputRef?.click()"
          >
            <Loader2 v-if="isUploadingAvatar" class="w-4 h-4 animate-spin text-teal-600" />
            <Camera v-else class="w-4 h-4" />
          </button>
          <input
            ref="avatarInputRef"
            type="file"
            :accept="imageInputTypes"
            class="hidden"
            @change="onAvatarSelected"
          />
        </div>

        <div>
          <h1 class="page-heading">Hồ sơ cá nhân</h1>
          <p class="text-[13px] text-slate-600 mt-1">Cập nhật thông tin hiển thị và mật khẩu của bạn.</p>
          <div v-if="authStore.user?.email" class="inline-flex max-w-full break-all items-center gap-1.5 mt-2 px-2.5 py-0.5 rounded-full bg-slate-100 text-slate-600 text-xs font-medium">
            <Mail class="w-3 h-3" />
            <span>{{ authStore.user?.email }}</span>
          </div>
        </div>
      </div>

      <!-- Profile Form -->
      <form class="mt-6 space-y-4" @submit.prevent="handleSaveProfile">
        <div v-if="profileError" class="p-3 rounded-2xl bg-red-50 border border-red-200 text-xs text-red-700 flex items-center gap-2">
          <AlertCircle class="w-4 h-4 flex-shrink-0" />
          <span>{{ profileError }}</span>
        </div>
        <div v-if="profileSuccess" class="p-3 rounded-2xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-700 flex items-center gap-2">
          <CheckCircle2 class="w-4 h-4 flex-shrink-0" />
          <span>{{ profileSuccess }}</span>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label class="block text-sm font-semibold text-slate-700 mb-1.5">Họ và tên <span class="text-red-500">*</span></label>
            <div class="relative">
              <User class="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                v-model="profileForm.full_name"
                type="text"
                maxlength="100"
                required
                class="w-full pl-10 pr-3.5 form-control border-slate-200 bg-white focus:outline-none focus:border-teal-600 focus:ring-2 focus:ring-teal-500/20"
              />
            </div>
          </div>

          <div>
            <label class="block text-sm font-semibold text-slate-700 mb-1.5">Số điện thoại</label>
            <div class="relative">
              <Phone class="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                v-model="profileForm.phone_number"
                type="tel"
                maxlength="20"
                placeholder="Ví dụ: 0901234567"
                class="w-full pl-10 pr-3.5 form-control border-slate-200 bg-white focus:outline-none focus:border-teal-600 focus:ring-2 focus:ring-teal-500/20"
              />
            </div>
          </div>
        </div>

        <div>
          <label class="block text-sm font-semibold text-slate-700 mb-1.5">Giới thiệu ngắn</label>
          <textarea
            v-model="profileForm.bio"
            rows="3"
            maxlength="500"
            placeholder="Giới thiệu một chút về phong cách du lịch của bạn..."
            class="w-full px-3.5 form-control border-slate-200 bg-white focus:outline-none focus:border-teal-600 focus:ring-2 focus:ring-teal-500/20 resize-none"
          ></textarea>
        </div>

        <div class="flex justify-end">
          <button
            type="submit"
            :disabled="isSavingProfile || isUploadingAvatar"
            class="action-button rounded-full bg-teal-700 hover:bg-teal-800"
          >
            <Loader2 v-if="isSavingProfile" class="w-4 h-4 animate-spin" />
            <Save v-else class="w-4 h-4" />
            <span>{{ isSavingProfile ? 'Đang lưu...' : 'Lưu thay đổi' }}</span>
          </button>
        </div>
      </form>
    </div>

    <!-- Change Password Card -->
    <div class="workspace-panel bg-white/90 backdrop-blur-md border p-4 sm:p-6">
      <div class="flex items-center gap-2.5 pb-4 border-b border-slate-100">
        <div class="w-8 h-8 rounded-xl bg-orange-50 text-orange-600 flex items-center justify-center">
          <Lock class="w-4 h-4" />
        </div>
        <div>
          <h2 class="text-lg font-bold text-slate-900">Đổi mật khẩu</h2>
          <p class="text-xs text-slate-500">Bảo vệ tài khoản bằng mật khẩu mạnh gồm chữ hoa, chữ thường, số và ký tự đặc biệt.</p>
        </div>
      </div>

      <form class="mt-5 space-y-4" @submit.prevent="handleChangePassword">
        <div v-if="passwordError" class="p-3 rounded-2xl bg-red-50 border border-red-200 text-xs text-red-700 flex items-center gap-2">
          <AlertCircle class="w-4 h-4 flex-shrink-0" />
          <span>{{ passwordError }}</span>
        </div>
        <div v-if="passwordSuccess" class="p-3 rounded-2xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-700 flex items-center gap-2">
          <CheckCircle2 class="w-4 h-4 flex-shrink-0" />
          <span>{{ passwordSuccess }}</span>
        </div>

        <div class="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <div>
            <label class="block text-sm font-semibold text-slate-700 mb-1.5">Mật khẩu hiện tại</label>
            <div class="relative">
              <input
                v-model="passwordForm.current_password"
                :type="showCurrentPw ? 'text' : 'password'"
                placeholder="••••••••"
                class="w-full px-3.5 pr-9 form-control border-slate-200 bg-white focus:outline-none focus:border-orange-500"
              />
              <button
                type="button"
                class="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600"
                @click="showCurrentPw = !showCurrentPw"
              >
                <EyeOff v-if="showCurrentPw" class="w-3.5 h-3.5" />
                <Eye v-else class="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          <div>
            <label class="block text-sm font-semibold text-slate-700 mb-1.5">Mật khẩu mới</label>
            <div class="relative">
              <input
                v-model="passwordForm.new_password"
                :type="showNewPw ? 'text' : 'password'"
                placeholder="Tối thiểu 8 ký tự"
                class="w-full px-3.5 pr-9 form-control border-slate-200 bg-white focus:outline-none focus:border-orange-500"
              />
              <button
                type="button"
                class="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600"
                @click="showNewPw = !showNewPw"
              >
                <EyeOff v-if="showNewPw" class="w-3.5 h-3.5" />
                <Eye v-else class="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          <div>
            <label class="block text-sm font-semibold text-slate-700 mb-1.5">Xác nhận mật khẩu mới</label>
            <div class="relative">
              <input
                v-model="passwordForm.confirm_password"
                :type="showConfirmPw ? 'text' : 'password'"
                placeholder="Nhập lại mật khẩu mới"
                class="w-full px-3.5 pr-9 form-control border-slate-200 bg-white focus:outline-none focus:border-orange-500"
              />
              <button
                type="button"
                class="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600"
                @click="showConfirmPw = !showConfirmPw"
              >
                <EyeOff v-if="showConfirmPw" class="w-3.5 h-3.5" />
                <Eye v-else class="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        </div>

        <div class="flex justify-end">
          <button
            type="submit"
            :disabled="isSavingPassword"
            class="action-button rounded-full bg-teal-700 hover:bg-teal-800"
          >
            <Loader2 v-if="isSavingPassword" class="w-4 h-4 animate-spin" />
            <span>{{ isSavingPassword ? 'Đang cập nhật...' : 'Cập nhật mật khẩu' }}</span>
          </button>
        </div>
      </form>
    </div>
  </section>
</template>
