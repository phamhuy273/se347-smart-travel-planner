import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router';
import MainLayout from '@/layouts/MainLayout.vue';
import PlannerLayout from '@/layouts/PlannerLayout.vue';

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
    component: () => import('@/views/explore/SharedTripView.vue'),
  },
  {
    path: '/invite/:token',
    name: 'AcceptInvite',
    component: () => import('@/views/collab/AcceptInviteView.vue'),
    meta: { requiresAuth: true },
  },

  // 2. Main Layout Routes (Màn 4 Dashboard & Màn 5 Chuyến đi)
  {
    path: '/',
    component: MainLayout,
    meta: { requiresAuth: true },
    children: [
      {
        path: 'dashboard',
        name: 'Dashboard',
        component: () => import('@/views/dashboard/DashboardView.vue'),
      },
      {
        path: 'trips',
        name: 'MyTrips',
        component: () => import('@/views/trips/MyTripsView.vue'),
      },
      {
        path: 'explore',
        name: 'Explore',
        component: () => import('@/views/explore/ExploreView.vue'),
      },
      {
        path: 'map',
        name: 'WorldMap',
        component: () => import('@/views/explore/WorldMapView.vue'),
      },
      {
        path: 'profile',
        name: 'Profile',
        component: () => import('@/views/profile/ProfileView.vue'),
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
router.beforeEach((to, _from, next) => {
  const token = localStorage.getItem('access_token');
  const requiresAuth = to.matched.some((record) => record.meta.requiresAuth);
  const guestOnly = to.matched.some((record) => record.meta.guestOnly);

  if (requiresAuth && !token) {
    // Chưa đăng nhập mà truy cập trang bảo vệ -> redirect về login kèm redirect query
    return next({
      path: '/login',
      query: { redirect: to.fullPath },
    });
  }

  if (guestOnly && token) {
    // Đã đăng nhập rồi mà vào login/register/forgot-password -> redirect vào dashboard
    return next('/dashboard');
  }

  next();
});

export default router;
