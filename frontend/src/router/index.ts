import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router';
import MainLayout from '@/layouts/MainLayout.vue';
import PlannerLayout from '@/layouts/PlannerLayout.vue';
import { ensureSession, getSafeRedirect, hasActiveSession } from '@/services/api.client';

const routes: Array<RouteRecordRaw> = [
  // 1. Public Routes
  {
    path: '/',
    name: 'Landing',
    component: () => import('@/views/landing/LandingView.vue'),
  },
  {
    path: '/login',
    name: 'Login',
    component: () => import('@/views/auth/LoginView.vue'),
    meta: { guestOnly: true },
  },
  {
    path: '/register',
    name: 'Register',
    component: () => import('@/views/auth/RegisterView.vue'),
    meta: { guestOnly: true },
  },
  {
    path: '/forgot-password',
    name: 'ForgotPassword',
    component: () => import('@/views/auth/ForgotPasswordView.vue'),
    meta: { guestOnly: true },
  },
  {
    path: '/verify-email',
    name: 'VerifyEmail',
    component: () => import('@/views/auth/VerifyEmailView.vue'),
  },
  {
    path: '/share/:id',
    name: 'SharedTrip',
    component: () => import('@/views/trips/SharedTripView.vue'),
    meta: { optionalAuth: true },
  },

  // 2. Main Layout Routes (Màn 4 Dashboard & Màn 5 Chuyến đi)
  {
    path: '/',
    component: MainLayout,
    children: [
      {
        path: 'dashboard',
        name: 'Dashboard',
        component: () => import('@/views/dashboard/DashboardView.vue'),
        meta: { requiresAuth: true },
      },
      {
        path: 'trips',
        name: 'MyTrips',
        component: () => import('@/views/trips/MyTripsView.vue'),
        meta: { requiresAuth: true },
      },
      {
        path: 'profile',
        name: 'Profile',
        component: () => import('@/views/profile/ProfileView.vue'),
        meta: { requiresAuth: true },
      },
      {
        path: 'explore',
        name: 'Explore',
        component: () => import('@/views/explore/ExploreView.vue'),
        meta: { optionalAuth: true },
      },
    ],
  },

  // 3. Planner Layout Routes (Màn 6 Xếp lịch & Mapbox)
  {
    path: '/planner',
    component: PlannerLayout,
    meta: { requiresAuth: true },
    children: [
      {
        path: '',
        name: 'PlannerDefault',
        component: () => import('@/views/planner/PlannerView.vue'),
      },
      {
        path: ':id',
        name: 'Planner',
        component: () => import('@/views/planner/PlannerView.vue'),
      },
    ],
  },

  // 4. Invite Accept Route (Module 4 Collab)
  {
    path: '/invite/:token',
    name: 'AcceptInvite',
    component: () => import('@/views/collab/AcceptInviteView.vue'),
    meta: { requiresAuth: true },
  },

  // Fallback redirect
  {
    path: '/:pathMatch(.*)*',
    redirect: '/dashboard',
  },
];

const router = createRouter({
  history: createWebHistory(),
  routes,
});

// Navigation Guards (SW-11: Auth Protection)
router.beforeEach(async (to) => {
  const requiresAuth = to.matched.some((record) => record.meta.requiresAuth);
  const guestOnly = to.matched.some((record) => record.meta.guestOnly);
  const isLanding = to.path === '/';
  const hasSession =
    requiresAuth || guestOnly || isLanding || to.meta.optionalAuth
      ? await ensureSession()
      : hasActiveSession();

  if (requiresAuth && !hasSession) {
    // Chưa đăng nhập mà truy cập trang bảo vệ -> redirect về login kèm redirect query
    return {
      path: '/login',
      query: { redirect: getSafeRedirect(to.fullPath) },
    };
  }

  if (guestOnly && hasSession) {
    // Đã đăng nhập rồi mà vào login/register/forgot-password -> redirect theo query hợp lệ hoặc dashboard
    const target = getSafeRedirect(to.query.redirect);
    const resolved = router.resolve(target);
    if (resolved.matched.some((record) => record.meta.guestOnly)) {
      return '/dashboard';
    }
    return target;
  }
});

export default router;
