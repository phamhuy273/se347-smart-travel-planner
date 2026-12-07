<script setup lang="ts">
import { Copy } from 'lucide-vue-next';
import { computed } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import BaseButton from '@/components/common/BaseButton.vue';
import { useAuthStore } from '@/stores/auth.store';
import type { Trip } from '@/types/trip';

const props = defineProps<{ trip: Trip }>();
const auth = useAuthStore();
const route = useRoute();
const router = useRouter();
const isOwner = computed(() => {
  const ownerId = props.trip.owner_id || props.trip.owner?.id;
  return Boolean(ownerId && ownerId === auth.user?.id);
});

function requestLogin() {
  if (!auth.isLoggedIn) return router.push({ name: 'Login', query: { redirect: route.fullPath } });
}
</script>

<template>
  <BaseButton v-if="trip.visibility === 'PUBLIC' && !isOwner" variant="secondary" size="sm" :disabled="auth.isLoggedIn"
    class="min-h-10 gap-1.5" :title="auth.isLoggedIn ? 'Tính năng nhân bản đang chờ API' : 'Đăng nhập để dùng lịch trình'"
    @click="requestLogin">
    <Copy :size="15" aria-hidden="true" /> Dùng lịch trình này
  </BaseButton>
</template>
