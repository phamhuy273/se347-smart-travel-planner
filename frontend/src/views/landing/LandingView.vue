<script setup lang="ts">
import TripPreview from './TripPreview.vue';
import AgentIntro from './AgentIntro.vue';
import TripLogo from '@/components/common/TripLogo.vue';
import { ref, onMounted, onUnmounted } from 'vue';
import { useRouter } from 'vue-router';
import {
  User,
  Compass,
  Calendar,
  Users,
  ArrowRight,
  LogOut,
  LayoutDashboard,
} from 'lucide-vue-next';
import DestinationGrid from '@/components/explore/DestinationGrid.vue';
import landingBg from '@/assets/landing-bg.png';
import { useAuthStore } from '@/stores/auth.store';

const features = [
  { icon: Compass, title: 'Xem trên bản đồ', detail: 'Xem khoảng cách giữa các điểm dừng để chọn những nơi tiện ghé cùng ngày.' },
  { icon: Calendar, title: 'Sắp xếp từng ngày', detail: 'Đổi thứ tự các điểm đến và điều chỉnh giờ tham quan khi kế hoạch thay đổi.' },
  { icon: Users, title: 'Chia sẻ lịch trình', detail: 'Mời bạn bè vào chuyến đi để mọi người cùng xem và cập nhật kế hoạch.' },
];

const router = useRouter();
const authStore = useAuthStore();
type Section = 'home' | 'explore' | 'multi-agent' | 'features';
const activeNav = ref<Section>('home');
const isScrolled = ref(false);
const landing = ref<HTMLElement>();
let observer: IntersectionObserver | undefined;
const reduceMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;
let lastScrollY = 0;

const scrollToSection = (sectionId: Section) => {
  if (sectionId === 'home') {
    // Nếu đang ở top (< 30px) thì không có gì xảy ra
    if (window.scrollY <= 30) return;
    window.scrollTo({ top: 0, behavior: reduceMotion() ? 'instant' : 'smooth' });
    activeNav.value = 'home';
    return;
  }

  const target = document.getElementById(sectionId);
  if (target) {
    const navbarOffset = 90;
    const elementPosition = target.getBoundingClientRect().top;
    const offsetPosition = elementPosition + window.pageYOffset - navbarOffset;

    window.scrollTo({
      top: offsetPosition,
      behavior: reduceMotion() ? 'instant' : 'smooth',
    });
    activeNav.value = sectionId;
  }
};

const handleScroll = () => {
  const currentScrollY = window.scrollY;
  const delta = currentScrollY - lastScrollY;

  // Khi ở đỉnh trang (< 20px): luôn expand
  if (currentScrollY <= 20) {
    isScrolled.value = false;
  }
  // Khi kéo xuống và đã qua 50px: thu nhỏ header
  else if (delta > 6 && currentScrollY > 50) {
    isScrolled.value = true;
  }
  // Khi kéo lên: expand lại header
  else if (delta < -6) {
    isScrolled.value = false;
  }

  // Cập nhật lastScrollY khi có dịch chuyển đủ lớn
  if (Math.abs(delta) > 6 || currentScrollY <= 20) {
    lastScrollY = currentScrollY;
  }

  const scrollPos = currentScrollY + 130;
  const exploreEl = document.getElementById('explore');
  const agentEl = document.getElementById('multi-agent');
  const featuresEl = document.getElementById('features');

  if (featuresEl && scrollPos >= featuresEl.offsetTop) {
    activeNav.value = 'features';
  } else if (agentEl && scrollPos >= agentEl.offsetTop) {
    activeNav.value = 'multi-agent';
  } else if (exploreEl && scrollPos >= exploreEl.offsetTop) {
    activeNav.value = 'explore';
  } else {
    activeNav.value = 'home';
  }
};

onMounted(() => {
  if (authStore.token && !authStore.user) {
    authStore.fetchProfile();
  }
  if (!reduceMotion() && 'IntersectionObserver' in window) {
    observer = new IntersectionObserver((entries, current) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        entry.target.classList.add('revealed');
        current.unobserve(entry.target);
      }
    });
    landing.value?.querySelectorAll(':scope > section:not(.hero)').forEach(section => {
      if (section.getBoundingClientRect().top >= window.innerHeight) observer?.observe(section);
    });
  }
  window.addEventListener('scroll', handleScroll, { passive: true });
});

onUnmounted(() => {
  observer?.disconnect();
  window.removeEventListener('scroll', handleScroll);
});

const handleGetStarted = () => {
  if (authStore.isLoggedIn) {
    router.push('/dashboard');
  } else {
    router.push('/register');
  }
};
</script>

<template>
  <div ref="landing" class="min-h-screen w-full bg-white text-slate-800 font-sans select-none overflow-x-hidden">

    <!-- FIXED FLOATING NAVBAR (Thu nhỏ mượt mà khi cuộn xuống, mở rộng khi cuộn lên) -->
    <header class="fixed top-3 sm:top-4 left-0 right-0 z-50 px-4 sm:px-8 pointer-events-none transition-all duration-500 ease-out">
      <div
        :class="[
          'mx-auto flex items-center justify-between gap-2 max-sm:!px-4 rounded-full backdrop-blur-md border border-white/80 pointer-events-auto transition-all duration-500 ease-out will-change-[max-width,padding,box-shadow]',
          isScrolled
            ? 'max-w-5xl py-2 px-5 sm:px-6 bg-white/95 shadow-xl border-slate-200/60'
            : 'max-w-7xl py-3 sm:py-3.5 px-6 sm:px-8 bg-white/90 shadow-md'
        ]"
      >
        <!-- Logo -->
        <router-link to="/" class="flex items-center gap-1 group" @click="scrollToSection('home')">
          <TripLogo />
        </router-link>

        <!-- Nav Menu -->
        <nav
          :class="[
            'hidden md:flex items-center text-sm font-bold text-slate-600 transition-all duration-500 ease-out',
            isScrolled ? 'gap-6' : 'gap-8'
          ]"
        >
          <button
            type="button"
            class="transition pb-0.5 cursor-pointer outline-none"
            :class="activeNav === 'home' ? 'text-teal-600 font-extrabold border-b-2 border-teal-600' : 'hover:text-slate-900'"
            @click="scrollToSection('home')"
          >
            Trang chủ
          </button>
          <button
            type="button"
            class="transition pb-0.5 cursor-pointer outline-none"
            :class="activeNav === 'explore' ? 'text-teal-600 font-extrabold border-b-2 border-teal-600' : 'hover:text-slate-900'"
            @click="scrollToSection('explore')"
          >
            Khám phá
          </button>
          <button type="button" class="hidden lg:block transition pb-0.5 cursor-pointer"
            :class="activeNav === 'multi-agent' ? 'text-teal-600 font-extrabold border-b-2 border-teal-600' : 'hover:text-slate-900'"
            @click="scrollToSection('multi-agent')">
            Trợ lý AI
          </button>
          <button
            type="button"
            class="transition pb-0.5 cursor-pointer outline-none"
            :class="activeNav === 'features' ? 'text-teal-600 font-extrabold border-b-2 border-teal-600' : 'hover:text-slate-900'"
            @click="scrollToSection('features')"
          >
            Tính năng
          </button>
        </nav>

        <!-- Auth Actions -->
        <div class="flex items-center gap-2.5 sm:gap-3">
          <template v-if="!authStore.isLoggedIn">
            <!-- Login Pill Button -->
            <router-link
              to="/login"
              :class="[
                'hidden sm:flex items-center gap-1.5 rounded-full border border-slate-200 bg-white hover:bg-slate-50 text-xs font-semibold text-slate-700 transition-all duration-500 ease-out shadow-2xs',
                isScrolled ? 'px-3 py-1.5 text-[11px]' : 'px-4 py-2 text-xs'
              ]"
            >
              <User class="w-3.5 h-3.5 text-slate-400" />
              <span>Đăng nhập</span>
            </router-link>

            <!-- Get Started Orange Button -->
            <router-link
              to="/register"
              :class="[
                'flex items-center gap-1.5 rounded-full bg-gradient-to-r from-[#F97316] to-[#EA580C] hover:from-[#EA580C] hover:to-[#C2410C] text-white font-bold shadow-md shadow-orange-500/20 active:scale-95 transition-all duration-500 ease-out',
                isScrolled ? 'px-3.5 sm:px-4 py-1.5 sm:py-2 text-[11px]' : 'px-4 sm:px-5 py-2 sm:py-2.5 text-xs'
              ]"
            >
              <span class="whitespace-nowrap">Bắt đầu<span class="hidden sm:inline"> lên kế hoạch</span></span>
              <ArrowRight class="w-3.5 h-3.5" />
            </router-link>
          </template>

          <!-- When Logged In: Show Profile & Dashboard Link -->
          <template v-else>
            <router-link
              to="/dashboard"
              :class="[
                'flex items-center gap-2 rounded-full bg-teal-50 border border-teal-200 text-teal-800 font-bold hover:bg-teal-100 transition-all duration-500 ease-out shadow-2xs',
                isScrolled ? 'px-3 py-1.5 text-[11px]' : 'px-4 py-2 text-xs'
              ]"
            >
              <LayoutDashboard class="w-3.5 h-3.5 text-teal-600" />
              <span class="truncate max-w-32 max-sm:max-w-[18vw]">{{ authStore.displayName }}</span>
            </router-link>
            <button
              :class="[
                'rounded-full border border-slate-200 bg-white hover:bg-red-50 text-slate-500 hover:text-red-600 transition-all duration-500 ease-out',
                isScrolled ? 'p-1.5' : 'p-2'
              ]"
              title="Đăng xuất"
              @click="authStore.logout()"
            >
              <LogOut class="w-3.5 h-3.5" />
            </button>
          </template>
        </div>
      </div>
    </header>

    <!-- 1. HERO SECTION WITH SCENIC BACKGROUND -->
    <section
      class="hero relative w-full bg-cover bg-no-repeat pt-24 sm:pt-32 pb-16 sm:pb-24 lg:pb-36 overflow-hidden"
      :style="{ backgroundImage: `url(${landingBg})` }"
    >
      <!-- Subtle Overlay -->
      <div class="absolute inset-0 hero-light pointer-events-none"></div>

      <!-- HERO CONTENT (Split: Text CTA bên trái & Mockup UI bên phải) -->
      <div id="home" class="relative z-10 max-w-7xl mx-auto px-4 sm:px-8 grid grid-cols-1 lg:grid-cols-12 gap-8 items-center pt-2 pb-8">

        <!-- LEFT COLUMN: Heading and actions -->
        <div class="hero-copy lg:col-span-6 flex flex-col items-start text-left">

          <h1 class="text-3xl sm:text-4xl lg:text-[44px] xl:text-[54px] font-extrabold text-slate-900 tracking-tight leading-[1.14] mb-6">
            Lên kế hoạch cho<br />
            chuyến đi <span class="relative inline-block whitespace-nowrap">
              <span class="font-handwriting font-bold text-[#0D9488] text-4xl sm:text-5xl xl:text-6xl px-1">đáng nhớ</span>
              <svg class="absolute -bottom-1 sm:-bottom-2 left-0 w-full h-3 text-[#0D9488]" viewBox="0 0 100 12" preserveAspectRatio="none">
                <path class="ink" pathLength="1" d="M 2 10 Q 50 6 98 2" stroke="currentColor" stroke-width="4" stroke-linecap="round" fill="none" />
              </svg>
            </span>
          </h1>

          <!-- Description -->
          <p class="text-sm sm:text-base text-slate-700 leading-relaxed max-w-lg mb-6">
            Chọn nơi bạn muốn đến và mức chi dự kiến. Trợ lý AI sẽ gợi ý lịch trình từng ngày để bạn cùng bạn bè chỉnh sửa.
          </p>

          <!-- Buttons Row -->
          <div class="flex flex-wrap items-center gap-3 w-full max-sm:[&>button]:w-full max-sm:[&>button]:justify-center">
            <button
              class="px-5 sm:px-6 py-3 rounded-full bg-gradient-to-r from-[#F97316] to-[#EA580C] hover:from-[#EA580C] hover:to-[#C2410C] action-button shadow-md shadow-orange-500/20"
              @click="handleGetStarted"
            >
              <span>Tạo chuyến đi miễn phí</span>
              <ArrowRight class="w-3.5 h-3.5" />
            </button>

            <button
              type="button"
              class="px-4 sm:px-5 py-3 rounded-full bg-white/90 hover:bg-white border border-teal-500/50 text-teal-700 text-[13px] font-bold shadow-sm active:scale-95 transition flex items-center gap-2 cursor-pointer"
              @click="scrollToSection('explore')"
            >
              <Compass class="w-3.5 h-3.5 text-teal-600" />
              <span>Khám phá điểm đến</span>
            </button>
          </div>

        </div>

        <TripPreview class="hero-preview lg:col-span-6 justify-self-center lg:justify-self-end lg:mr-6" />
      </div>

      <!-- WAVY BOTTOM CURVE (Chuẩn Figma) -->
      <div class="absolute -bottom-px left-0 right-0 w-full overflow-hidden leading-none pointer-events-none">
        <svg
          class="relative block w-full h-10 sm:h-16 text-white fill-current"
          viewBox="0 0 1200 120"
          preserveAspectRatio="none"
        >
          <path d="M0,0 C150,90 350,-40 500,45 C650,130 900,10 1200,50 L1200,120 L0,120 Z"></path>
        </svg>
      </div>
    </section>

    <!-- 2. SECTION: KHÁM PHÁ THEO CẢM HỨNG (Chuẩn Figma 100%) -->
    <section id="explore" class="max-w-7xl mx-auto px-4 sm:px-8 pt-2 sm:pt-4 pb-12 sm:pb-16 scroll-mt-20">
      <!-- Section Title & Link -->
      <div class="flex items-end justify-between mb-6">
        <div>
          <h2 class="text-2xl sm:text-3xl font-extrabold text-slate-900 tracking-tight">
            Khám phá theo cảm hứng
          </h2>
          <p class="text-sm text-slate-600 mt-2">
            Chọn một điểm đến cho chuyến đi tiếp theo.
          </p>
        </div>

      </div>

      <DestinationGrid :destination-link="() => authStore.isLoggedIn ? '/dashboard' : '/register'" />
    </section>

    <AgentIntro />

    <section id="features" class="bg-slate-50 border-y border-slate-200/70">
      <div class="max-w-7xl mx-auto px-4 py-10 sm:px-8 sm:py-14">
        <h2 class="text-2xl sm:text-3xl font-extrabold tracking-tight text-slate-900 mb-7">
          Lên kế hoạch cùng cả nhóm
        </h2>
        <div class="grid gap-6 md:grid-cols-3 md:gap-10">
          <div v-for="feature in features" :key="feature.title" class="flex items-start gap-4">
            <component :is="feature.icon" class="shrink-0 text-teal-800 bg-teal-50 rounded-xl p-2.5 ring-1 ring-teal-100" :size="44" aria-hidden="true" />
            <div>
              <h3 class="text-lg font-bold text-slate-900">{{ feature.title }}</h3>
              <p class="mt-1.5 text-[15px] leading-6 text-slate-600">{{ feature.detail }}</p>
            </div>
          </div>
        </div>
      </div>
    </section>

    <!-- 4. BOTTOM BANNER CTA (Chuẩn Figma 100%) -->
    <section class="max-w-7xl mx-auto px-4 sm:px-8 py-10">
      <div
        class="relative w-full rounded-2xl overflow-hidden bg-cover bg-center bg-no-repeat p-8 sm:p-12 border border-slate-200"
        :style="{ backgroundImage: `url(${landingBg})` }"
      >
        <div class="absolute inset-0 bg-sky-950/55"></div>

        <div class="relative z-10 flex flex-col md:flex-row items-center justify-between gap-6">
          <!-- Text left -->
          <div class="text-left max-w-xl">
            <div class="font-handwriting text-3xl sm:text-4xl font-bold text-white tracking-wide mb-1 drop-shadow-sm">
              Sẵn sàng cho chuyến đi tiếp theo?
            </div>

          </div>

          <!-- Right Badge & Action -->
          <div class="flex items-center gap-4">

            <button
              class="px-6 py-3 rounded-full bg-gradient-to-r from-[#F97316] to-[#EA580C] hover:from-[#EA580C] hover:to-[#C2410C] text-white text-xs font-bold shadow-lg shadow-orange-500/30 active:scale-95 transition flex items-center gap-2 cursor-pointer"
              @click="handleGetStarted"
            >
              <span>Tạo chuyến đi</span>
              <ArrowRight class="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </div>
    </section>

    <!-- 5. FOOTER -->
    <footer class="w-full border-t border-slate-100 py-6 text-center text-xs text-slate-500">
      <div class="max-w-7xl mx-auto px-4 flex flex-col sm:flex-row items-center justify-between gap-3">
        <TripLogo class="small" />
        <div>
          © 2026 TripPlanner
        </div>
        <div class="flex gap-4 text-sm text-slate-600">
          <a href="#" class="hover:text-slate-600">Điều khoản</a>
          <a href="#" class="hover:text-slate-600">Bảo mật</a>
          <a href="#" class="hover:text-slate-600">Liên hệ</a>
        </div>
      </div>
    </footer>

  </div>
</template>

<style scoped>
.hero { background-position: center 73%; }
.hero-light {
  background: radial-gradient(ellipse 56% 55% at 28% 40%, rgb(240 249 255 / 64%), transparent);
}
@media (prefers-reduced-motion: no-preference) {
  .hero-copy, .hero-preview, .revealed {
    animation: arrive 520ms cubic-bezier(.2,.75,.25,1) backwards;
  }
  .hero-preview { animation-delay: 90ms; }
  .ink {
    stroke-dasharray: 1;
    animation: underline 460ms 280ms ease-out backwards;
  }
  .hero button svg { transition: transform 200ms ease-out; }
  .hero button:first-child:hover svg { transform: translateX(4px); }
  .hero button:nth-child(2):hover svg { transform: rotate(25deg); }
}
@keyframes arrive {
  from { opacity: 0; transform: translateY(14px); }
}
@keyframes underline {
  from { stroke-dashoffset: 1; }
  to { stroke-dashoffset: 0; }
}
</style>
