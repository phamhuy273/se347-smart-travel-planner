import { isAxiosError } from 'axios';
import { ref, watch } from 'vue';
import { getTrips } from '@/services/trip.service';
import { useAuthStore } from '@/stores/auth.store';
import type { PublicTrip } from '@/types/trip';

export function usePublicTrips() {
  const auth = useAuthStore();
  const trips = ref<PublicTrip[]>([]);
  const loading = ref(true);
  const error = ref('');
  const requestVersion = ref(0);

  watch([requestVersion, () => auth.isLoggedIn, () => auth.user?.id], async (_, __, onCleanup) => {
    const controller = new AbortController();
    onCleanup(() => controller.abort());
    loading.value = true;
    trips.value = [];
    error.value = '';

    try {
      const { data } = await getTrips({ tab: 'all' }, {
        publicTripRead: true,
        signal: controller.signal,
      });
      if (controller.signal.aborted) return;
      if (!Array.isArray(data)) throw new Error('Danh sách lịch trình có định dạng không hợp lệ.');
      trips.value = data.filter((trip): trip is PublicTrip =>
        Boolean(trip?.id) && trip.visibility === 'PUBLIC',
      );
    } catch (cause) {
      if (controller.signal.aborted) return;
      const status = isAxiosError(cause) ? cause.response?.status : undefined;
      error.value = status === 401 || status === 403
        ? 'Không có quyền tải danh sách lịch trình công khai.'
        : 'Không thể tải danh sách lịch trình công khai. Vui lòng thử lại.';
    } finally {
      if (!controller.signal.aborted) loading.value = false;
    }
  }, { immediate: true });

  return { trips, loading, error, reload: () => { requestVersion.value++; } };
}
