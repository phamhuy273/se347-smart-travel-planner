<script setup lang="ts">
import { ref } from 'vue';
import { MapPin, Users } from 'lucide-vue-next';

const days = [
  ['Biển Mỹ Khê', 'Bán đảo Sơn Trà', 'Cầu Rồng'],
  ['Cầu Vàng', 'Vườn hoa Le Jardin d’Amour', 'Làng Pháp'],
  ['Làng rau Trà Quế', 'Phố cổ Hội An', 'Sông Hoài'],
];
const selected = ref(0);
</script>

<template>
  <article class="trip-preview w-full max-w-[460px] rounded-[26px] bg-white p-2.5 sm:p-3" aria-label="Lịch trình mẫu">
    <div class="relative overflow-hidden rounded-[18px] text-white">
      <img src="@/assets/trips/hoi-an.jpg" alt="Cầu Vàng ở Bà Nà" class="w-full h-36 sm:h-48 object-cover" />
      <div class="absolute inset-0 bg-gradient-to-t from-slate-950/90 via-slate-900/10 to-transparent flex flex-col justify-end p-4 sm:p-5">
        <h2 class="font-bold text-xl sm:text-2xl">Đà Nẵng & Hội An</h2>
        <p class="flex items-center gap-2 mt-1 text-sm">
          3 ngày 2 đêm <span aria-hidden="true">·</span> <Users :size="15" /> 4 người
        </p>
      </div>
    </div>
    <div class="px-2 sm:px-3">
      <div class="grid grid-cols-3 gap-1 border-b border-slate-200" role="group" aria-label="Chọn ngày trong lịch trình mẫu">
        <button v-for="(_, i) in days" :key="i" type="button" :aria-pressed="selected === i"
          class="day-choice relative py-3.5 text-sm font-bold text-slate-500 hover:text-teal-800 transition-colors cursor-pointer"
          @click="selected = i">Ngày {{ i + 1 }}</button>
      </div>
      <div aria-live="polite" aria-atomic="true">
        <ol :key="selected" class="stops py-2">
          <li v-for="(stop, i) in days[selected]" :key="stop" class="flex items-center gap-3 py-1.5 text-sm font-semibold text-slate-800">
            <span class="text-slate-500 text-xs w-10 tabular-nums">{{ ['08:00', '14:00', '18:00'][i] }}</span>
            <MapPin class="shrink-0 text-teal-600" :size="16" />
            {{ stop }}
          </li>
        </ol>
      </div>
    </div>
  </article>
</template>

<style scoped>
.trip-preview { box-shadow: 0 20px 50px -16px rgb(8 47 73 / 35%), 0 3px 8px rgb(8 47 73 / 7%); }
.day-choice[aria-pressed="true"] { color: #0f766e; }
.day-choice::after {
  content: "";
  position: absolute;
  inset: auto 10% -1px;
  height: 3px;
  background: #0d9488;
  border-radius: 4px;
  transform: scaleX(0);
}
.day-choice[aria-pressed="true"]::after { transform: scaleX(1); }
@media (prefers-reduced-motion: no-preference) {
  .day-choice::after { transition: transform 180ms ease-out; }
  .stops { animation: show-stops 220ms ease-out; }
}
@keyframes show-stops {
  from { opacity: 0.4; transform: translateY(5px); }
}
</style>
