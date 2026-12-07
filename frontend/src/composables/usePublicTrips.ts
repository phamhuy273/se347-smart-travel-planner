import { isAxiosError } from 'axios';
import { ref, unref, watch, type MaybeRef } from 'vue';
import { getExploreTrips, type ExploreQueryParams } from '@/services/explore.service';
import { useAuthStore } from '@/stores/auth.store';
import type { PublicTrip } from '@/types/trip';

export function usePublicTrips(params?: MaybeRef<ExploreQueryParams>) {
  const auth = useAuthStore();
  const trips = ref<PublicTrip[]>([]);
  const total = ref(0);
  const loading = ref(true);
  const error = ref('');
  const requestVersion = ref(0);

  watch(
    [requestVersion, () => auth.isLoggedIn, () => auth.user?.id, () => unref(params)],
    async (_, __, onCleanup) => {
      const controller = new AbortController();
      onCleanup(() => controller.abort());
      loading.value = true;
      error.value = '';

      try {
        const query = unref(params) ?? { sort: 'likes', limit: 20 };
        const result = await getExploreTrips(query, { signal: controller.signal });
        if (controller.signal.aborted) return;
        if (!Array.isArray(result?.items)) {
          throw new Error('Danh sách lịch trình có định dạng không hợp lệ.');
        }
        trips.value = result.items.filter(
          (trip): trip is PublicTrip => Boolean(trip?.id) && trip.visibility === 'PUBLIC',
        );
        total.value = typeof result.total === 'number' ? result.total : trips.value.length;
      } catch (cause) {
        if (controller.signal.aborted) return;
        const status = isAxiosError(cause) ? cause.response?.status : undefined;
        error.value = status === 401 || status === 403
          ? 'Không có quyền tải danh sách lịch trình công khai.'
          : 'Không thể tải danh sách lịch trình công khai. Vui lòng thử lại.';
      } finally {
        if (!controller.signal.aborted) loading.value = false;
      }
    },
    { immediate: true, deep: true },
  );

  return { trips, total, loading, error, reload: () => { requestVersion.value++; } };
}
