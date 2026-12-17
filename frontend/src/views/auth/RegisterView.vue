<script setup lang="ts">
import TripLogo from '@/components/common/TripLogo.vue';
import { ref, reactive, onMounted } from 'vue';
import { useRouter } from 'vue-router';
import { User, Mail, Lock, Eye, EyeOff, Home, ArrowRight, AlertCircle, CheckCircle2 } from 'lucide-vue-next';
import authBg from '@/assets/auth-bg.png';
import authPolaroid from '@/assets/auth-polaroid.png';
import apiClient from '@/services/api.client';
import { useAuthStore } from '@/stores/auth.store';

const router = useRouter();
const authStore = useAuthStore();

const showPassword = ref(false);
const showConfirmPassword = ref(false);
const isLoading = ref(false);
const errorMessage = ref('');
const successMessage = ref('');

const form = reactive({
  full_name: '',
  email: '',
  password: '',
  confirmPassword: '',
});

const errors = reactive({
  full_name: '',
  email: '',
  password: '',
  confirmPassword: '',
});

const validate = () => {
  let isValid = true;
  errors.full_name = '';
  errors.email = '';
  errors.password = '';
  errors.confirmPassword = '';
  errorMessage.value = '';

  if (!form.full_name.trim()) {
    errors.full_name = 'Vui lòng nhập họ và tên';
    isValid = false;
  }

  if (!form.email.trim()) {
    errors.email = 'Vui lòng nhập email';
    isValid = false;
  } else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email)) {
    errors.email = 'Email không đúng định dạng';
    isValid = false;
  }

  if (!form.password) {
    errors.password = 'Vui lòng nhập mật khẩu';
    isValid = false;
  } else if (form.password.length < 8) {
    errors.password = 'Mật khẩu phải có tối thiểu 8 ký tự';
    isValid = false;
  } else if (!/(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[^a-zA-Z\d])/.test(form.password)) {
    errors.password = 'Mật khẩu cần ít nhất 1 chữ hoa, 1 chữ thường, 1 chữ số và 1 ký tự đặc biệt';
    isValid = false;
  }

  if (!form.confirmPassword) {
    errors.confirmPassword = 'Vui lòng xác nhận lại mật khẩu';
    isValid = false;
  } else if (form.password !== form.confirmPassword) {
    errors.confirmPassword = 'Mật khẩu xác nhận không trùng khớp';
    isValid = false;
  }

  return isValid;
};

const isRegistered = ref(false);
const registeredEmail = ref('');
const isResending = ref(false);
const resendSuccess = ref(false);

const handleRegister = async () => {
  if (!validate()) return;

  isLoading.value = true;
  errorMessage.value = '';
  successMessage.value = '';

  try {
    await apiClient.post('/auth/register', {
      full_name: form.full_name.trim(),
      email: form.email.trim(),
      password: form.password,
    });

    registeredEmail.value = form.email.trim();
    isRegistered.value = true;
  } catch (err: any) {
    errorMessage.value =
      err?.response?.data?.message ||
      err?.message ||
      'Đăng ký không thành công. Email có thể đã được sử dụng!';
  } finally {
    isLoading.value = false;
  }
};

const handleResend = async () => {
  if (!registeredEmail.value || isResending.value) return;
  isResending.value = true;
  resendSuccess.value = false;
  errorMessage.value = '';
  try {
    await apiClient.post('/auth/resend-verification', { email: registeredEmail.value });
    resendSuccess.value = true;
  } catch (err: any) {
    errorMessage.value =
      err?.response?.data?.message ||
      err?.message ||
      'Không thể gửi lại email xác nhận.';
  } finally {
    isResending.value = false;
  }
};

const googleClientId = ref(import.meta.env.VITE_GOOGLE_CLIENT_ID || '');
const isGoogleLoaded = ref(false);

const finishGoogleAuth = async (credential: string, email?: string, full_name?: string) => {
  isLoading.value = true;
  errorMessage.value = '';
  try {
    const response: any = await apiClient.post('/auth/google', {
      credential,
      email,
      full_name,
    });

    const authData = response.data || response;
    authStore.setAuth(authData.accessToken, authData.user);
    router.push('/dashboard');
  } catch (err: any) {
    errorMessage.value =
      err?.response?.data?.message ||
      err?.message ||
      'Đăng ký Google thất bại. Vui lòng thử lại!';
  } finally {
    isLoading.value = false;
  }
};

const initGoogleSignIn = () => {
  if (!googleClientId.value || typeof window === 'undefined') return;

  let retries = 0;
  const tryInit = () => {
    if ((window as any).google?.accounts?.id) {
      (window as any).google.accounts.id.initialize({
        client_id: googleClientId.value,
        callback: async (res: any) => {
          if (res?.credential) {
            await finishGoogleAuth(res.credential);
          }
        },
      });

      const container = document.getElementById('googleRegisterBtnContainer');
      if (container) {
        (window as any).google.accounts.id.renderButton(container, {
          theme: 'outline',
          size: 'large',
          width: 360,
          text: 'continue_with',
          shape: 'pill',
          locale: 'vi',
        });
        isGoogleLoaded.value = true;
      }
    } else if (retries < 20) {
      retries++;
      setTimeout(tryInit, 200);
    }
  };
  tryInit();
};

onMounted(() => {
  initGoogleSignIn();
});

const handleGoogleLogin = async () => {
  if (!googleClientId.value) {
    errorMessage.value =
      'Hệ thống chưa có Google OAuth Client ID! Vui lòng thêm VITE_GOOGLE_CLIENT_ID vào file frontend/.env để kích hoạt đăng ký Google.';
    return;
  }

  if ((window as any).google?.accounts?.id) {
    (window as any).google.accounts.id.prompt();
  }
};
</script>

<template>
  <div
    class="relative min-h-screen w-full flex flex-col justify-between overflow-x-hidden font-sans bg-cover bg-center bg-no-repeat select-none"
    :style="{ backgroundImage: `url(${authBg})` }"
  >
    <!-- Background overlay removed for crystal-clear Figma background -->

    <!-- 1. FLOATING HEADER (Chuẩn Figma) -->
    <header class="relative z-20 w-full px-4 sm:px-10 pt-5 sm:pt-7">
      <div
        class="max-w-7xl mx-auto flex items-center justify-between px-6 py-3 rounded-full bg-white/85 backdrop-blur-md border border-white/70 shadow-sm"
      >
        <!-- Logo -->
        <router-link to="/" class="flex items-center gap-1 group">
          <TripLogo />
        </router-link>

        <!-- Back to Home Button -->
        <router-link
          to="/"
          class="flex items-center gap-2 text-xs font-semibold text-slate-600 hover:text-brand-orange transition px-3 py-1.5 rounded-full hover:bg-slate-100/60"
        >
          <Home class="w-3.5 h-3.5" />
          <span class="whitespace-nowrap"><span class="hidden sm:inline">Về </span>Trang chủ</span>
          <ArrowRight class="w-3.5 h-3.5" />
        </router-link>
      </div>
    </header>

    <!-- 2. MAIN CONTENT (Split View: Postcard bên trái & Form Đăng ký bên phải) -->
    <main class="relative z-10 flex-1 max-w-7xl w-full mx-auto px-4 sm:px-8 py-6 flex items-center justify-between gap-8 lg:gap-16">
      
      <!-- LEFT SIDE: Tilted Polaroid Postcard & Slogan (Chuẩn Figma 100%) -->
      <div class="hidden lg:flex flex-col items-start max-w-xl pl-4">
        <!-- Handwriting Slogan -->
        <div class="mb-5 -rotate-2">
          <h2 class="font-handwriting text-3xl xl:text-4xl font-bold text-teal-800 tracking-wide leading-tight drop-shadow-xs">
            Bắt đầu hành trình<br />
            của bạn ngay hôm nay !!
          </h2>
          <!-- Curved underline matching Figma -->
          <svg class="w-56 h-3 text-teal-600 mt-1" viewBox="0 0 200 12" fill="none">
            <path d="M 2 8 Q 100 2 198 6" stroke="currentColor" stroke-width="3.5" stroke-linecap="round" />
          </svg>
        </div>

        <!-- Polaroid Postcard Graphic directly from Figma (Mini picture o Register + login.png) -->
        <div class="relative group transition-transform duration-300 hover:scale-[1.02] mt-2">
          <img
            :src="authPolaroid"
            alt="Bắt đầu hành trình - Good Trips Better Memories"
            class="w-full max-w-[470px] xl:max-w-[530px] h-auto drop-shadow-2xl select-none pointer-events-none"
          />
        </div>
      </div>

      <!-- RIGHT SIDE: REGISTER CARD (Chuẩn Figma 100%) -->
      <div class="w-full max-w-[430px] mx-auto lg:mx-0 my-2">
        <div class="bg-white/95 backdrop-blur-md rounded-3xl p-6 sm:p-8 shadow-2xl border border-white/80 transition-all">
          
          <!-- SUCCESS VERIFICATION NOTICE (Khi đăng ký thành công) -->
          <div v-if="isRegistered" class="py-2 text-center">
            <div class="w-16 h-16 rounded-full bg-teal-50 border-2 border-teal-200 flex items-center justify-center mx-auto mb-4 text-teal-600 shadow-md shadow-teal-500/10">
              <Mail class="w-8 h-8" />
            </div>

            <h1 class="text-2xl font-extrabold text-slate-800 tracking-tight mb-2">
              Xác nhận email của bạn
            </h1>

            <p class="text-xs text-slate-600 mb-4 leading-relaxed">
              Chúng tôi đã gửi một liên kết xác nhận tới địa chỉ:
            </p>

            <div class="px-3.5 py-2 rounded-xl bg-teal-50/80 border border-teal-200/80 text-teal-900 font-bold text-xs tracking-wide inline-block max-w-full truncate mb-5">
              {{ registeredEmail }}
            </div>

            <p class="text-xs text-slate-500 mb-6 leading-relaxed">
              Vui lòng mở hộp thư và nhấn vào nút <strong>"Kích hoạt tài khoản"</strong> trong email để hoàn tất đăng ký và bắt đầu trải nghiệm TripPlanner.
            </p>

            <div
              v-if="resendSuccess"
              class="mb-4 p-2.5 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-700 text-xs flex items-center justify-center gap-2"
            >
              <CheckCircle2 class="w-4 h-4 text-emerald-500 flex-shrink-0" />
              <span>Đã gửi lại email kích hoạt mới! Vui lòng kiểm tra hộp thư.</span>
            </div>

            <div
              v-if="errorMessage"
              class="mb-4 p-2.5 rounded-xl bg-red-50 border border-red-200 text-red-700 text-xs flex items-center justify-center gap-2"
            >
              <AlertCircle class="w-4 h-4 text-red-500 flex-shrink-0" />
              <span>{{ errorMessage }}</span>
            </div>

            <div class="space-y-2.5">
              <!-- Open Gmail button -->
              <a
                href="https://mail.google.com"
                target="_blank"
                rel="noopener noreferrer"
                class="auth-action from-[#F97316] to-[#EA580C] hover:from-[#EA580C] hover:to-[#C2410C] shadow-orange-500/25"
              >
                <span>Mở hộp thư Gmail</span>
                <ArrowRight class="w-4 h-4" />
              </a>

              <!-- Resend email button -->
              <button
                type="button"
                :disabled="isResending"
                class="w-full min-h-11 py-2.5 px-4 rounded-full border border-slate-200 hover:border-slate-300 bg-white hover:bg-slate-50 transition text-sm font-semibold text-slate-700 flex items-center justify-center gap-2 shadow-2xs active:scale-[0.99] cursor-pointer disabled:opacity-60"
                @click="handleResend"
              >
                <Mail class="w-3.5 h-3.5 text-slate-500" />
                <span>{{ isResending ? 'Đang gửi...' : 'Gửi lại email xác nhận' }}</span>
              </button>
            </div>

            <!-- Back to Login -->
            <div class="text-center mt-5 text-xs text-slate-500">
              Đã bấm xác nhận trên email?
              <router-link
                to="/login"
                class="font-bold text-teal-600 hover:text-teal-700 hover:underline ml-1 transition"
              >
                Đăng nhập ngay
              </router-link>
            </div>
          </div>

          <!-- REGISTRATION FORM (Khi chưa đăng ký) -->
          <div v-else>
            <!-- Card Header -->
            <div class="text-center mb-5">
              <h1 class="text-xl sm:text-3xl font-extrabold text-slate-800 tracking-tight">
                Tạo tài khoản <span class="text-teal-600">của bạn</span>
              </h1>
              <p class="text-xs text-slate-500 mt-1">
                Khởi đầu hành trình khám phá thế giới cùng TripPlanner ngay hôm nay!
              </p>
            </div>

            <!-- Alert Error / Success Message -->
            <div
              v-if="errorMessage"
              class="mb-3.5 p-2.5 rounded-xl bg-red-50 border border-red-200 text-red-700 text-xs flex items-center gap-2"
            >
              <AlertCircle class="w-4 h-4 flex-shrink-0 text-red-500" />
              <span>{{ errorMessage }}</span>
            </div>
            <div
              v-if="successMessage"
              class="mb-3.5 p-2.5 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-700 text-xs flex items-center gap-2"
            >
              <CheckCircle2 class="w-4 h-4 flex-shrink-0 text-emerald-500" />
              <span>{{ successMessage }}</span>
            </div>

            <!-- Google Login Button -->
            <div id="googleRegisterBtnContainer" class="w-full flex justify-center overflow-hidden"></div>
            <button
              v-if="!isGoogleLoaded"
              type="button"
              :disabled="isLoading"
              class="w-full min-h-11 py-2.5 px-4 rounded-full border border-slate-200 hover:border-slate-300 bg-white hover:bg-slate-50/80 transition text-[13px] font-semibold text-slate-700 flex items-center justify-center gap-2.5 shadow-2xs active:scale-[0.99] cursor-pointer disabled:opacity-70"
              @click="handleGoogleLogin"
            >
              <svg class="w-4 h-4" viewBox="0 0 24 24">
                <path
                  fill="#4285F4"
                  d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.8-2.4 3.66v3.05h3.88c2.27-2.09 3.665-5.17 3.665-9.15z"
                />
                <path
                  fill="#34A853"
                  d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.1-6.72-4.93H1.25v3.15C3.26 21.36 7.33 24 12 24z"
                />
                <path
                  fill="#FBBC05"
                  d="M5.28 14.27c-.25-.72-.38-1.49-.38-2.27s.13-1.55.38-2.27V6.58H1.25C.45 8.18 0 10.03 0 12s.45 3.82 1.25 5.42l4.03-3.15z"
                />
                <path
                  fill="#EA4335"
                  d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.33 0 3.26 2.64 1.25 6.58l4.03 3.15c.95-2.83 3.6-4.98 6.72-4.98z"
                />
              </svg>
              <span>Tiếp tục với Google</span>
            </button>

            <!-- Divider -->
            <div class="relative my-3.5 text-center">
              <div class="absolute inset-0 flex items-center">
                <div class="w-full border-t border-slate-200"></div>
              </div>
              <span class="relative bg-white px-3 text-xs font-medium text-slate-400 uppercase tracking-wider">
                hoặc
              </span>
            </div>

            <!-- Form Fields -->
            <form class="space-y-2.5" @submit.prevent="handleRegister">
              <!-- Full Name -->
              <div>
                <label class="block text-sm font-semibold text-slate-700 mb-0.5">
                  Họ và tên
                </label>
                <div class="relative rounded-xl">
                  <User class="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                  <input
                    v-model="form.full_name"
                    type="text"
                    placeholder="Nhập họ và tên của bạn"
                    autocomplete="name"
                    class="w-full pl-10 pr-3.5 form-control transition focus:outline-none focus:ring-2 placeholder:text-slate-400"
                    :class="errors.full_name ? 'border-red-300 focus:border-red-500 focus:ring-red-100' : 'border-slate-200 focus:border-brand-orange focus:ring-orange-100'"
                  />
                </div>
                <p v-if="errors.full_name" class="mt-0.5 text-xs text-red-500 font-medium">
                  {{ errors.full_name }}
                </p>
              </div>

              <!-- Email -->
              <div>
                <label class="block text-sm font-semibold text-slate-700 mb-0.5">
                  Email
                </label>
                <div class="relative rounded-xl">
                  <Mail class="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                  <input
                    v-model="form.email"
                    type="email"
                    placeholder="Nhập email của bạn"
                    autocomplete="email"
                    class="w-full pl-10 pr-3.5 form-control transition focus:outline-none focus:ring-2 placeholder:text-slate-400"
                    :class="errors.email ? 'border-red-300 focus:border-red-500 focus:ring-red-100' : 'border-slate-200 focus:border-brand-orange focus:ring-orange-100'"
                  />
                </div>
                <p v-if="errors.email" class="mt-0.5 text-xs text-red-500 font-medium">
                  {{ errors.email }}
                </p>
              </div>

              <!-- Password -->
              <div>
                <label class="block text-sm font-semibold text-slate-700 mb-0.5">
                  Mật khẩu
                </label>
                <div class="relative rounded-xl">
                  <Lock class="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                  <input
                    v-model="form.password"
                    :type="showPassword ? 'text' : 'password'"
                    placeholder="Tạo mật khẩu" aria-describedby="password-hint"
                    autocomplete="new-password"
                    class="w-full pl-10 pr-10 form-control transition focus:outline-none focus:ring-2 placeholder:text-slate-400"
                    :class="errors.password ? 'border-red-300 focus:border-red-500 focus:ring-red-100' : 'border-slate-200 focus:border-brand-orange focus:ring-orange-100'"
                  />
                  <button
                    type="button"
                    class="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 transition"
                    tabindex="-1"
                    @click="showPassword = !showPassword"
                  >
                    <EyeOff v-if="showPassword" class="w-4 h-4" />
                    <Eye v-else class="w-4 h-4" />
                  </button>
                </div>
                <p id="password-hint" class="mt-1 text-xs text-slate-600">
                  Từ 8 ký tự, gồm chữ hoa, chữ thường, số và ký tự đặc biệt.
                </p>
                <p v-if="errors.password" class="mt-0.5 text-xs text-red-500 font-medium">
                  {{ errors.password }}
                </p>
              </div>

              <!-- Confirm Password -->
              <div>
                <label class="block text-sm font-semibold text-slate-700 mb-0.5">
                  Xác nhận mật khẩu
                </label>
                <div class="relative rounded-xl">
                  <Lock class="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                  <input
                    v-model="form.confirmPassword"
                    :type="showConfirmPassword ? 'text' : 'password'"
                    placeholder="Nhập lại mật khẩu"
                    autocomplete="new-password"
                    class="w-full pl-10 pr-10 form-control transition focus:outline-none focus:ring-2 placeholder:text-slate-400"
                    :class="errors.confirmPassword ? 'border-red-300 focus:border-red-500 focus:ring-red-100' : 'border-slate-200 focus:border-brand-orange focus:ring-orange-100'"
                  />
                  <button
                    type="button"
                    class="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 transition"
                    tabindex="-1"
                    @click="showConfirmPassword = !showConfirmPassword"
                  >
                    <EyeOff v-if="showConfirmPassword" class="w-4 h-4" />
                    <Eye v-else class="w-4 h-4" />
                  </button>
                </div>
                <p v-if="errors.confirmPassword" class="mt-0.5 text-xs text-red-500 font-medium">
                  {{ errors.confirmPassword }}
                </p>
              </div>

              <!-- Terms & Conditions Disclaimer -->
              <p class="text-xs text-slate-400 text-center pt-1 leading-relaxed">
                Bằng việc đăng ký, bạn đồng ý với
                <a href="#" class="text-teal-600 hover:underline">Điều khoản</a> và
                <a href="#" class="text-teal-600 hover:underline">Chính sách bảo mật</a> của chúng tôi
              </p>

              <!-- Submit Button (Figma Orange Pill Button) -->
              <button
                type="submit"
                :disabled="isLoading"
                class="auth-action mt-3 from-[#F97316] to-[#EA580C] hover:from-[#EA580C] hover:to-[#C2410C] shadow-orange-500/25"
              >
                <svg
                  v-if="isLoading"
                  class="animate-spin -ml-1 mr-2 h-4 w-4 text-white"
                  fill="none"
                  viewBox="0 0 24 24"
                >
                  <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>
                  <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
                </svg>
                <span>{{ isLoading ? 'Đang tạo tài khoản...' : 'Đăng ký →' }}</span>
              </button>
            </form>

            <!-- Footer Switch to Login -->
            <div class="text-center mt-3 text-xs text-slate-500">
              Đã có tài khoản?
              <router-link
                to="/login"
                class="font-bold text-teal-600 hover:text-teal-700 hover:underline ml-1 transition"
              >
                Đăng nhập ngay
              </router-link>
            </div>
          </div>

        </div>
      </div>

    </main>

    <!-- 3. FOOTER COPYRIGHT / PADDING -->
    <footer class="relative z-10 w-full text-center py-3 text-xs text-slate-600/80">
      © 2026 TripPlanner
    </footer>
  </div>
</template>
