<script setup lang="ts">
import { ref } from 'vue';
import { ArrowRight, MapPin, Route, Wallet } from 'lucide-vue-next';

const examples = [
  { label: 'Đi cùng gia đình', wish: 'Muốn đi thuyền, hạn chế leo bậc thang.',
    stops: ['Tràng An', 'Cố đô Hoa Lư', 'Phố cổ Hoa Lư'], reason: 'Ưu tiên đi thuyền và bỏ điểm leo núi ở Hang Múa.' },
  { label: 'Thích leo núi', wish: 'Muốn leo núi và chụp ảnh phong cảnh.',
    stops: ['Hang Múa', 'Tam Cốc', 'Phố cổ Hoa Lư'], reason: 'Leo Hang Múa vào buổi sáng, sau đó nghỉ chân trên thuyền ở Tam Cốc.' },
];
const example = ref(examples[0]!);
</script>

<template>
  <section id="multi-agent" aria-labelledby="agent-title" class="mx-auto grid max-w-7xl items-center gap-8 px-4 pb-14 pt-4 sm:px-8 sm:pb-20 lg:grid-cols-2 lg:gap-16">
    <div>
      <p class="flex items-center gap-2.5 text-base sm:text-lg font-bold text-teal-700">
        <span aria-hidden="true" class="h-0.5 w-7 rounded-full bg-teal-600"></span>
        Trợ lý Multi-Agent
      </p>
      <h2 id="agent-title" class="mt-3 text-2xl font-extrabold tracking-tight text-slate-900 sm:text-3xl">Một ngày ở Ninh Bình</h2>
      <p class="mt-3 max-w-lg text-base leading-7 text-slate-600">Bạn muốn ngồi thuyền ở Tràng An hay leo Hang Múa? Thử đổi sở thích để xem các trợ lý AI phối hợp lên lịch như thế nào.</p>
      <ul class="my-6 grid gap-3 text-sm text-slate-700">
        <li><MapPin /> Chọn điểm dừng phù hợp với sở thích.</li>
        <li><Route /> Sắp xếp giờ tham quan và ước tính thời gian đi lại.</li>
        <li><Wallet /> Ước tính chi phí và cảnh báo khi vượt ngân sách.</li>
      </ul>
      <router-link to="/trips?create=ai" class="inline-flex min-h-11 items-center gap-3 rounded-full bg-teal-700 px-5 text-sm font-bold text-white transition hover:bg-teal-800">
        Thử lên lịch với AI <ArrowRight class="h-4 w-4" aria-hidden="true" />
      </router-link>
    </div>
    <div class="min-w-0 rounded-2xl border border-slate-200 bg-white overflow-hidden shadow-sm">
      <div class="relative">
        <img src="@/assets/my_planner/NinhBinh.png" loading="lazy" class="h-32 sm:h-40 w-full object-cover" alt="Đoàn thuyền giữa đồng lúa Ninh Bình" />
        <p class="absolute inset-x-0 bottom-0 bg-gradient-to-t from-slate-950/80 to-transparent px-5 pb-3 pt-10 text-sm font-semibold text-white">Lịch trình mẫu · Ninh Bình</p>
      </div>
      <div class="px-4 pb-5 sm:px-6">
      <div class="my-4 grid grid-cols-2 rounded-xl bg-slate-100 p-1" role="group" aria-label="Chọn kiểu chuyến đi">
        <button v-for="item in examples" :key="item.label" type="button" :aria-pressed="example.label===item.label"
          class="min-h-11 cursor-pointer rounded-lg px-1 sm:px-5 text-sm font-semibold transition-colors"
          :class="example.label===item.label?'bg-white text-teal-800 shadow-sm':'text-slate-600 hover:text-teal-800'"
          @click="example=item">{{item.label}}</button>
      </div>
      <div aria-live="polite" aria-atomic="true">
        <p class="text-[15px] italic text-slate-600">“{{ example.wish }}”</p>
        <ol :key="example.label" class="my-5 grid gap-3">
          <li v-for="(stop,index) in example.stops" :key="stop" class="text-base font-semibold text-slate-900">
            <span class="grid h-7 w-7 shrink-0 place-items-center rounded-full border border-teal-200 bg-white text-xs text-teal-700">{{index+1}}</span>{{stop}}
            <span class="ml-auto text-sm font-normal text-slate-500">{{ ['Sáng', 'Chiều', 'Tối'][index] }}</span>
          </li>
        </ol>
        <p class="border-t border-teal-200/70 pt-4 text-sm leading-6 text-slate-600">{{example.reason}}</p>
      </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
li { display:flex; align-items:flex-start; gap:12px; }
li svg { width:17px; height:17px; margin-top:2px; flex:none; color:#0f766e; }
ol li { position:relative; align-items:center; }
ol li:not(:last-child)::after { content:''; position:absolute; left:13px; top:100%; height:12px; border-left:1px dashed #0d9488; }
@media (prefers-reduced-motion: no-preference) {
  ol { animation: change-route 200ms ease-out; }
}
@keyframes change-route {
  from { opacity: .45; transform: translateX(5px); }
}
</style>
