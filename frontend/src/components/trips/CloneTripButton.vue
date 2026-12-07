<script setup lang="ts">
import { Copy } from 'lucide-vue-next';
import { computed, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import BaseButton from '@/components/common/BaseButton.vue';
import { cloneTrip } from '@/services/explore.service';
import { useAuthStore } from '@/stores/auth.store';
import type { Trip } from '@/types/trip';

const props = defineProps<{ trip: Trip }>();
const emit = defineEmits<{ cloned: [tripId: string] }>();
const auth = useAuthStore();
const route = useRoute();
const router = useRouter();
const cloning = ref(false);
const errorMessage = ref('');

const isOwner = computed(() => {
  const ownerId = props.trip.owner_id || props.trip.owner?.id;
  return Boolean(ownerId && ownerId === auth.user?.id);
});

const canClone = computed(() =>
  Boolean(props.trip.id) &&
  (props.trip.visibility === 'PUBLIC' || props.trip.visibility === 'UNLISTED') &&
  !isOwner.value,
);

async function handleClone() {
  if (!auth.isLoggedIn) {
    return router.push({ name: 'Login', query: { redirect: route.fullPath } });
  }
  if (!props.trip.id || cloning.value) return;

  cloning.value = true;
  errorMessage.value = '';
  try {
    const cloned = await cloneTrip(props.trip.id);
    if (cloned?.id) {
      emit('cloned', cloned.id);
      await router.push({ name: 'Planner', params: { id: cloned.id } });
    }
  } catch (err) {
    errorMessage.value = err instanceof Error ? err.message : 'Không thể nhân bản lịch trình.';
  } finally {
    cloning.value = false;
  }
}
</script>

<template>
  <div v-if="canClone" class="inline-flex flex-col items-start gap-1">
    <BaseButton
      variant="secondary"
      size="sm"
      :disabled="cloning"
      class="min-h-10 gap-1.5"
      :title="auth.isLoggedIn ? 'Sao chép lịch trình này về tài khoản của bạn' : 'Đăng nhập để dùng lịch trình'"
      @click="handleClone"
    >
      <Copy :size="15" aria-hidden="true" />
      {{ cloning ? 'Đang sao chép…' : 'Dùng lịch trình này' }}
    </BaseButton>
    <p v-if="errorMessage" role="alert" class="text-xs font-medium text-rose-600">{{ errorMessage }}</p>
  </div>
</template>
