<script setup lang="ts">
import TripLogo from '@/components/common/TripLogo.vue';
import { ref, computed, onMounted, onBeforeUnmount } from 'vue';
import { useRouter, useRoute } from 'vue-router';
import {
  Home,
  Map,
  Compass,
  Globe,
  Bell,
  Moon,
  Sun,
  User,
  ChevronDown,
  LogOut,
  CheckCheck,
} from 'lucide-vue-next';
import dashboardBg from '@/assets/backgrounds/dashboard-bg.png';
import { useAuthStore } from '@/stores/auth.store';
import { useNotificationStore } from '@/stores/notification.store';

const router = useRouter();
const route = useRoute();
const authStore = useAuthStore();
const notificationStore = useNotificationStore();

const showUserMenu = ref(false);
const showNotifications = ref(false);
const isDarkMode = ref(localStorage.getItem('wanderflow_theme') === 'dark');

const formatNotificationTime = (iso: string) => {
  if (!iso) return '';
  const diffMin = Math.floor((Date.now() - new Date(iso).getTime()) / 60000);
  if (diffMin < 1) return 'Vừa xong';
  if (diffMin < 60) return `${diffMin} phút trước`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr} giờ trước`;
  return new Date(iso).toLocaleDateString('vi-VN');
};

const userAvatar = computed(() => authStore.user?.avatar_url || authStore.user?.avatarUrl || '');

const applyTheme = (dark: boolean) => {
  if (typeof document !== 'undefined') {
    document.documentElement.classList.toggle('dark', dark);
  }
};

const toggleDarkMode = () => {
  isDarkMode.value = !isDarkMode.value;
  localStorage.setItem('wanderflow_theme', isDarkMode.value ? 'dark' : 'light');
  applyTheme(isDarkMode.value);
};

const closePopovers = () => {
  showUserMenu.value = false;
  showNotifications.value = false;
};

onMounted(() => {
  applyTheme(isDarkMode.value);
  window.addEventListener('click', closePopovers);
  notificationStore.loadNotifications();
  notificationStore.connectStream();
});

onBeforeUnmount(() => {
  window.removeEventListener('click', closePopovers);
  notificationStore.disconnectStream();
});

const toggleNotifications = () => {
  showUserMenu.value = false;
  showNotifications.value = !showNotifications.value;
  if (showNotifications.value) {
    notificationStore.loadNotifications();
  }
};

const handleNotificationClick = async (item: any) => {
  await notificationStore.markRead(item.id);
  showNotifications.value = false;
  if (item.link) {
    router.push(item.link);
  }
};

const navItems = [
  { name: 'Trang chủ', path: '/dashboard', icon: Home },
  { name: 'Chuyến đi', path: '/trips', icon: Map },
  { name: 'Khám phá', path: '/explore', icon: Compass },
  { name: 'Bản đồ', path: '/map', icon: Globe },
];

const handleLogout = async () => {
  showUserMenu.value = false;
  notificationStore.reset();
  await authStore.logout();
  router.push('/login');
};
</script>

<template>
  <div class="flex flex-col h-dvh w-screen overflow-hidden font-sans select-none">
    <!-- Top Header -->
    <header class="h-16 bg-white border-b border-slate-200/80 px-3 sm:px-6 flex items-center justify-between shadow-xs z-30 flex-shrink-0">
      <!-- Left: Brand Logo & Navigation Pill Tabs -->
      <div class="flex items-center gap-6">
        <router-link to="/dashboard" class="inline-flex min-h-11 shrink-0 items-center rounded-md focus-visible:ring-2 focus-visible:ring-sky-600" aria-label="TripPlanner · Tổng quan">
          <TripLogo />
        </router-link>

        <!-- Horizontal Navigation Tabs -->
        <nav class="hidden lg:flex items-center gap-1 bg-slate-100/80 p-1 rounded-full border border-slate-200/60">
          <button
            v-for="item in navItems"
            :key="item.path"
            :class="[
              'flex items-center gap-2 px-3.5 py-1.5 rounded-full text-xs font-bold transition-all duration-200',
              route.path.startsWith(item.path)
                ? 'bg-white text-slate-900 shadow-xs'
                : 'text-slate-600 hover:text-slate-900 hover:bg-slate-200/50',
            ]"
            @click="router.push(item.path)"
          >
            <component
              :is="item.icon"
              :class="['w-4 h-4', route.path.startsWith(item.path) ? 'text-emerald-600' : 'text-slate-500']"
            />
            <span>{{ item.name }}</span>
          </button>
        </nav>
      </div>

      <!-- Right Actions: Darkmode, Bell, Profile Badge -->
      <div class="flex items-center gap-1 sm:gap-3">
        <button
          type="button"
          class="w-9 h-9 rounded-full border border-slate-200 text-slate-600 hover:text-slate-900 hover:bg-slate-100 flex items-center justify-center transition cursor-pointer"
          :title="isDarkMode ? 'Chế độ sáng' : 'Chế độ tối'"
          @click.stop="toggleDarkMode"
        >
          <Sun v-if="isDarkMode" class="w-4 h-4 text-amber-400" />
          <Moon v-else class="w-4 h-4" />
        </button>

        <div class="relative" @click.stop>
          <button
            type="button"
            class="relative w-9 h-9 rounded-full border border-slate-200 text-slate-600 hover:text-slate-900 hover:bg-slate-100 flex items-center justify-center transition cursor-pointer"
            title="Hoạt động & Thông báo"
            @click="toggleNotifications"
          >
            <Bell class="w-4 h-4" />
            <span
              v-if="notificationStore.unreadCount > 0"
              class="absolute -top-1 -right-1 min-w-[18px] h-[18px] px-1 bg-brand-orange text-white text-[10px] font-extrabold rounded-full ring-2 ring-white flex items-center justify-center"
            >
              {{ notificationStore.unreadCount > 9 ? '9+' : notificationStore.unreadCount }}
            </span>
          </button>

          <div
            v-if="showNotifications"
            class="absolute right-0 mt-2 w-80 max-sm:fixed max-sm:top-14 max-sm:right-3 max-sm:max-w-[94vw] bg-white rounded-2xl shadow-xl border border-slate-100 py-2 z-50"
          >
            <div class="px-4 py-2 border-b border-slate-100 flex items-center justify-between">
              <span class="text-xs font-extrabold text-slate-900">
                Thông báo ({{ notificationStore.unreadCount }} chưa đọc)
              </span>
              <button
                v-if="notificationStore.unreadCount > 0"
                type="button"
                class="text-[11px] font-semibold text-teal-600 hover:underline flex items-center gap-1 cursor-pointer"
                @click="notificationStore.markAllRead()"
              >
                <CheckCheck class="w-3.5 h-3.5" />
                <span>Đọc tất cả</span>
              </button>
            </div>
            <div class="max-h-64 overflow-y-auto divide-y divide-slate-50">
              <button
                v-for="item in notificationStore.items"
                :key="item.id"
                type="button"
                :class="[
                  'w-full text-left px-4 py-2.5 hover:bg-slate-50/90 transition cursor-pointer flex items-start gap-2.5',
                  !item.is_read ? 'bg-teal-50/40' : '',
                ]"
                @click="handleNotificationClick(item)"
              >
                <span
                  :class="[
                    'w-2 h-2 rounded-full mt-1.5 flex-shrink-0',
                    !item.is_read ? 'bg-brand-orange' : 'bg-slate-200',
                  ]"
                ></span>
                <div class="min-w-0 flex-1">
                  <p class="text-sm font-semibold text-slate-900 truncate">{{ item.title }}</p>
                  <p class="text-xs text-slate-600 leading-snug">{{ item.message }}</p>
                  <span class="text-xs text-slate-500">{{ formatNotificationTime(item.created_at) }}</span>
                </div>
              </button>
              <div v-if="notificationStore.items.length === 0" class="px-4 py-5 text-center text-xs text-slate-400">
                Chưa có thông báo mới.
              </div>
            </div>
          </div>
        </div>

        <div class="relative" @click.stop>
          <button
            type="button"
            class="flex items-center gap-2 pl-1 pr-3 max-sm:pr-1 py-1 rounded-full bg-slate-50 hover:bg-slate-100 border border-slate-200 transition focus:outline-none cursor-pointer"
            @click="showNotifications = false; showUserMenu = !showUserMenu"
          >
            <img
              v-if="userAvatar"
              :src="userAvatar"
              :alt="authStore.displayName"
              class="w-7 h-7 rounded-full object-cover ring-2 ring-emerald-500/20"
            />
            <div
              v-else
              class="w-7 h-7 rounded-full bg-[#0D9488] text-white flex items-center justify-center font-bold text-xs ring-2 ring-emerald-500/20"
            >
              {{ authStore.initials }}
            </div>
            <span class="text-sm font-semibold text-slate-800 hidden sm:inline max-w-32 truncate">{{ authStore.displayName }}</span>
            <ChevronDown class="w-3.5 h-3.5 text-slate-400" />
          </button>

          <div
            v-if="showUserMenu"
            class="absolute right-0 mt-2 w-52 bg-white rounded-2xl shadow-xl border border-slate-100 py-1.5 z-50 animate-in fade-in slide-in-from-top-2 duration-150"
          >
            <div class="px-4 py-2 border-b border-slate-100">
              <p class="text-xs text-slate-500">Đăng nhập với</p>
              <p class="text-xs font-bold text-slate-900 truncate">{{ authStore.user?.email }}</p>
            </div>
            <button
              type="button"
              class="w-full px-4 py-2 text-left text-sm text-slate-700 hover:bg-slate-50 flex items-center gap-2 transition cursor-pointer"
              @click="showUserMenu = false; router.push('/profile')"
            >
              <User class="w-3.5 h-3.5 text-teal-600" />
              <span>Hồ sơ cá nhân</span>
            </button>
            <button
              type="button"
              class="w-full px-4 py-2 text-left text-sm text-red-600 hover:bg-red-50 flex items-center gap-2 transition cursor-pointer"
              @click="handleLogout"
            >
              <LogOut class="w-3.5 h-3.5" />
              <span>Đăng xuất</span>
            </button>
          </div>
        </div>
      </div>
    </header>

    <!-- Main Workspace Container -->
    <div
      class="flex-1 flex min-h-0 relative bg-cover bg-center overflow-hidden p-2 sm:p-4"
      :style="{ backgroundImage: `url(${dashboardBg})` }"
    >
      <div class="flex-1 flex w-full h-full rounded-3xl overflow-hidden shadow-2xl border border-white/60 bg-white/95 backdrop-blur-md">
        <router-view />
      </div>
    </div>
  </div>
</template>
