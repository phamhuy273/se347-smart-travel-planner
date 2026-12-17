<script setup lang="ts">
import TripLogo from '@/components/common/TripLogo.vue';
import { ref, computed, onMounted, onBeforeUnmount } from 'vue';
import { useRouter, useRoute } from 'vue-router';
import { useAuthStore } from '@/stores/auth.store';
import { useNotificationStore } from '@/stores/notification.store';
import {
  Home,
  Map,
  Compass,
  Globe,
  Search,
  SlidersHorizontal,
  Bell,
  Moon,
  Sun,
  User,
  LogOut,
  ChevronDown,
  CheckCheck,
  PanelLeftClose,
  PanelLeftOpen,
} from 'lucide-vue-next';
import dashboardBg from '@/assets/backgrounds/dashboard-bg.png';
import sidebarBg from '@/assets/backgrounds/sidebar-bg.png';

const router = useRouter();
const route = useRoute();

const showUserMenu = ref(false);
const showNotifications = ref(false);
const isDarkMode = ref(localStorage.getItem('wanderflow_theme') === 'dark');
const searchQuery = ref('');
const sidebarCollapsed = ref(localStorage.getItem('wanderflow_sidebar_collapsed') === 'true');

const toggleSidebar = () => {
  sidebarCollapsed.value = !sidebarCollapsed.value;
  localStorage.setItem('wanderflow_sidebar_collapsed', String(sidebarCollapsed.value));
};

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

const handleSearchSubmit = () => {
  const q = searchQuery.value.trim();
  router.push({ name: 'Explore', query: q ? { q } : undefined });
};

const closePopovers = () => {
  showUserMenu.value = false;
  showNotifications.value = false;
};

const isMenuActive = (path: string) => route.path === path || route.path.startsWith(`${path}/`);

// Dynamic user info from auth & notification store
const authStore = useAuthStore();
const notificationStore = useNotificationStore();
const userName = computed(() => authStore.displayName);
const userEmail = computed(() => authStore.user?.email ?? '');
const userAvatar = computed(() => authStore.user?.avatar_url || authStore.user?.avatarUrl || '');

const formatNotificationTime = (iso: string) => {
  if (!iso) return '';
  const diffMin = Math.floor((Date.now() - new Date(iso).getTime()) / 60000);
  if (diffMin < 1) return 'Vừa xong';
  if (diffMin < 60) return `${diffMin} phút trước`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr} giờ trước`;
  return new Date(iso).toLocaleDateString('vi-VN');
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

const menuItems = [
  { name: 'Trang chủ', short: 'Trang chủ', path: '/dashboard', icon: Home },
  { name: 'Chuyến đi của tôi', short: 'Chuyến đi', path: '/trips', icon: Map },
  { name: 'Khám phá', short: 'Khám phá', path: '/explore', icon: Compass },
  { name: 'Bản đồ thế giới', short: 'Bản đồ', path: '/map', icon: Globe },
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
    <!-- 1. TOPBAR -->
    <header class="max-sm:h-auto max-sm:flex-wrap max-sm:py-2 max-sm:gap-y-2 h-16 bg-white/95 backdrop-blur-md border-b border-slate-200/80 px-4 sm:px-6 flex items-center justify-between shadow-2xs z-30 flex-shrink-0">
      <!-- Brand Logo -->
      <router-link to="/dashboard" class="inline-flex min-h-11 shrink-0 items-center rounded-md focus-visible:ring-2 focus-visible:ring-sky-600" aria-label="TripPlanner · Tổng quan">
          <TripLogo />
        </router-link>

      <!-- Center: Pill Search Bar with Sliders/Filter icon -->
      <div class="relative w-full max-w-xs mx-6 max-sm:order-last max-sm:mx-0 max-sm:max-w-none">
        <div class="relative flex items-center">
          <Search class="w-4 h-4 text-slate-400 absolute left-4 pointer-events-none" />
          <input
            v-model="searchQuery"
            type="text"
            placeholder="Tìm kiếm địa điểm, thành phố, ..."
            class="w-full bg-slate-50 hover:bg-slate-100/80 text-slate-800 text-[13px] h-10 rounded-full pl-11 pr-11 py-2.5 transition focus:bg-white focus:outline-none focus:ring-2 focus:ring-brand-blue/30 border border-slate-200 focus:border-brand-blue placeholder:text-slate-400"
            @keydown.enter="handleSearchSubmit"
          />
          <button
            type="button"
            class="absolute right-3.5 p-1 rounded-full text-slate-400 hover:text-slate-700 hover:bg-slate-200 transition cursor-pointer"
            title="Tìm trên Khám phá"
            @click="handleSearchSubmit"
          >
            <SlidersHorizontal class="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      <!-- Right Actions: Darkmode, Bell, Profile Badge -->
      <div class="flex items-center gap-3 max-sm:gap-1">
        <!-- Moon / Sun (Darkmode Toggle) -->
        <button
          type="button"
          class="w-9 h-9 rounded-full border border-slate-200 text-slate-600 hover:text-slate-900 hover:bg-slate-100 flex items-center justify-center transition cursor-pointer"
          :title="isDarkMode ? 'Chế độ sáng' : 'Chế độ tối'"
          @click.stop="toggleDarkMode"
        >
          <Sun v-if="isDarkMode" class="w-4 h-4 text-amber-400" />
          <Moon v-else class="w-4 h-4" />
        </button>

        <!-- Bell (Notification) -->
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
              class="absolute -top-1 -right-1 min-w-[18px] h-[18px] px-1 bg-brand-orange text-white text-xs font-extrabold rounded-full ring-2 ring-white flex items-center justify-center"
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
                class="text-xs font-semibold text-teal-600 hover:underline flex items-center gap-1 cursor-pointer"
                @click="notificationStore.markAllRead()"
              >
                <CheckCheck class="w-3.5 h-3.5" />
                <span>Đọc tất cả</span>
              </button>
            </div>
            <div class="max-h-72 overflow-y-auto divide-y divide-slate-50">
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
              <div
                v-if="notificationStore.items.length === 0"
                class="px-4 py-6 text-center text-xs text-slate-400"
              >
                Chưa có thông báo mới nào.
              </div>
            </div>
          </div>
        </div>

        <!-- User Profile Pill Button -->
        <div class="relative" @click.stop>
          <button
            type="button"
            class="flex items-center gap-2 pl-1 pr-3 max-sm:pr-1 py-1 rounded-full bg-slate-50 hover:bg-slate-100 border border-slate-200 transition focus:outline-none cursor-pointer"
            @click="showNotifications = false; showUserMenu = !showUserMenu"
          >
            <img
              v-if="userAvatar"
              :src="userAvatar"
              :alt="userName"
              class="w-7 h-7 rounded-full object-cover ring-2 ring-emerald-500/20"
            />
            <div
              v-else
              class="w-7 h-7 rounded-full bg-[#0D9488] text-white flex items-center justify-center font-bold text-xs ring-2 ring-emerald-500/20"
            >
              {{ authStore.initials }}
            </div>
            <span class="text-sm font-semibold text-slate-800 hidden sm:inline max-w-32 truncate">{{ userName }}</span>
            <ChevronDown class="w-3.5 h-3.5 text-slate-400" />
          </button>

          <!-- Dropdown Menu -->
          <div
            v-if="showUserMenu"
            class="absolute right-0 mt-2 w-52 bg-white rounded-2xl shadow-xl border border-slate-100 py-1.5 z-50 animate-in fade-in slide-in-from-top-2 duration-150"
          >
            <div class="px-4 py-2 border-b border-slate-100">
              <p class="text-xs text-slate-500">Đăng nhập với</p>
              <p class="text-xs font-bold text-slate-900 truncate">{{ userEmail }}</p>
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

    <!-- 2. BODY -->
    <div
      class="flex-1 flex max-md:flex-col-reverse min-h-0 relative bg-cover bg-center overflow-hidden px-2 sm:px-4 py-3 sm:py-4 gap-2 sm:gap-4"
      :style="{ backgroundImage: `url(${dashboardBg})` }"
    >
      <aside
        class="mobile-dock flex-shrink-0 relative rounded-2xl shadow-md flex flex-col justify-between text-white z-20 overflow-hidden bg-cover bg-center transition-[width,padding] duration-250 ease-in-out border border-white/40"
        :class="sidebarCollapsed ? 'w-16 p-2' : 'w-52 p-3'"
        :style="{ backgroundImage: `url(${sidebarBg})` }"
      >
        <div aria-hidden="true" class="absolute inset-0 bg-gradient-to-b from-sky-950/60 via-slate-900/45 to-slate-950/55"></div>
        <!-- Navigation Menu -->
        <div class="relative z-10 space-y-3 md:pt-2">
          <nav aria-label="Điều hướng chính" class="grid grid-cols-4 gap-1 md:block md:space-y-1.5">
            <router-link
              v-for="item in menuItems"
              :key="item.path"
              :to="item.path"
              :aria-label="item.name"
              :title="sidebarCollapsed ? item.name : undefined"
              :class="[
                'flex min-h-10 items-center rounded-full text-sm font-semibold transition-all duration-200',
                sidebarCollapsed ? 'justify-center px-2' : 'gap-2.5 px-3 max-md:justify-center max-md:px-1',
                isMenuActive(item.path)
                  ? 'bg-white text-teal-800 shadow-sm'
                  : 'text-white/95 hover:bg-white/20 hover:text-white drop-shadow-sm',
              ]"
            >
              <component
                :is="item.icon"
                :class="['w-4 h-4 flex-shrink-0', isMenuActive(item.path) ? 'text-teal-600' : 'text-white']"
              />
              <span v-if="!sidebarCollapsed" class="whitespace-nowrap max-md:hidden">{{ item.name }}</span>
              <span class="md:hidden">{{ item.short }}</span>
            </router-link>
          </nav>
        </div>

        <!-- Explicit Sidebar Collapse/Expand Toggle -->
        <div class="hidden md:block relative z-10 pt-3 border-t border-white/15">
          <button
            type="button"
            class="w-full min-h-9 rounded-full bg-white/10 hover:bg-white/20 text-white/90 text-xs font-semibold flex items-center justify-center gap-2 transition cursor-pointer"
            :title="sidebarCollapsed ? 'Mở rộng thanh bên' : 'Thu gọn thanh bên'"
            @click="toggleSidebar"
          >
            <PanelLeftOpen v-if="sidebarCollapsed" class="w-4 h-4" />
            <template v-else>
              <PanelLeftClose class="w-4 h-4" />
              <span>Thu gọn</span>
            </template>
          </button>
        </div>
      </aside>

      <main class="flex-1 min-w-0 relative z-10 overflow-y-auto flex flex-col">
        <router-view />
      </main>
    </div>
  </div>
</template>

<style scoped>
@media (max-width: 767px) {
  aside.mobile-dock {
    width: 100%;
    padding: 4px;
    margin-bottom: env(safe-area-inset-bottom);
    background: #103c48 !important;
  }
  .mobile-dock > [aria-hidden] { display: none; }
  .mobile-dock nav a {
    flex-direction: column;
    justify-content: center;
    gap: 3px;
    padding: 5px 0;
    font-size: 12px;
    line-height: 16px;
    border-radius: 12px;
  }
}
</style>
