import { defineAsyncComponent } from 'vue';

export type { WorldPin } from './PlannerMap.vue';

// Only fetch MapLibre when the map panel is actually mounted.
export default defineAsyncComponent(() => import('./PlannerMap.vue'));
