<script setup lang="ts">
import { ref } from 'vue';
import { ArrowRight, MapPin, Route, Wallet, Sunrise, Sun, Moon, Mountain, Users } from 'lucide-vue-next';

const examples = [
  { label: 'Đi cùng gia đình', icon: Users, wish: 'Muốn đi thuyền, hạn chế leo bậc thang.',
    stops: ['Tràng An', 'Cố đô Hoa Lư', 'Phố cổ Hoa Lư'], reason: 'Ưu tiên đi thuyền và bỏ điểm leo núi ở Hang Múa.' },
  { label: 'Thích leo núi', icon: Mountain, wish: 'Muốn leo núi và chụp ảnh phong cảnh.',
    stops: ['Hang Múa', 'Tam Cốc', 'Phố cổ Hoa Lư'], reason: 'Leo Hang Múa vào buổi sáng, sau đó nghỉ chân trên thuyền ở Tam Cốc.' },
];
const example = ref(examples[0]!);
</script>

<template>
  <section id="multi-agent" aria-labelledby="agent-title" class="agent-section">
    <div class="mx-auto grid max-w-7xl items-center gap-8 px-4 py-12 sm:px-8 lg:grid-cols-2 lg:gap-16 lg:py-16">
    <div>
      <p class="flex items-center gap-2.5 text-base sm:text-lg font-bold text-teal-700">
        <span aria-hidden="true" class="h-0.5 w-7 rounded-full bg-teal-600"></span>
        Trợ lý Multi-Agent
      </p>
      <h2 id="agent-title" class="mt-3 text-2xl font-extrabold tracking-tight text-slate-900 sm:text-4xl lg:text-[40px] !leading-tight">Một ngày ở <span class="ink">Ninh Bình</span></h2>
      <p class="mt-3 max-w-lg text-base leading-7 text-slate-600">Đi thuyền ở Tràng An hay leo Hang Múa? Chọn sở thích để xem các trợ lý AI cùng sắp xếp một ngày cho bạn.</p>
      <ul class="my-6 grid gap-3 text-[15px] text-slate-700">
        <li><MapPin /> Chọn điểm dừng phù hợp với sở thích.</li>
        <li><Route /> Sắp xếp giờ tham quan và ước tính thời gian đi lại.</li>
        <li><Wallet /> Ước tính chi phí và cảnh báo khi vượt ngân sách.</li>
      </ul>
      <router-link to="/trips?create=ai" class="try-ai inline-flex min-h-11 items-center gap-3 rounded-full bg-teal-700 px-5 text-sm font-bold text-white transition hover:bg-teal-800">
        Thử lên lịch với AI <ArrowRight class="h-4 w-4" aria-hidden="true" />
      </router-link>
    </div>
    <div class="itinerary min-w-0 rounded-3xl border border-slate-200 bg-white overflow-hidden">
      <div class="scenery relative overflow-hidden">
        <img src="@/assets/my_planner/NinhBinh.png" loading="lazy" class="h-36 sm:h-44 w-full object-cover" alt="Đoàn thuyền giữa đồng lúa Ninh Bình" />
        <p class="absolute inset-x-0 bottom-0 bg-gradient-to-t from-slate-950/80 to-transparent px-5 pb-3 pt-10 text-sm font-semibold text-white">Lịch trình mẫu · Ninh Bình</p>
      </div>
      <div class="px-4 pb-5 sm:px-6">
      <div class="choices my-4 grid grid-cols-2 rounded-xl bg-slate-100 p-1" role="group" aria-label="Chọn kiểu chuyến đi">
        <button v-for="item in examples" :key="item.label" type="button" :aria-pressed="example.label===item.label"
          class="flex items-center justify-center gap-2 min-h-11 cursor-pointer rounded-lg px-1 text-sm font-semibold transition-colors"
          :class="example.label===item.label?'text-teal-800':'text-slate-600 hover:text-teal-800'"
          @click="example=item"><component :is="item.icon" class="hidden sm:block" :size="17" aria-hidden="true" />{{item.label}}</button>
      </div>
      <div aria-live="polite" aria-atomic="true">
        <p class="text-[15px] italic text-slate-600">“{{ example.wish }}”</p>
        <ol :key="example.label" class="my-5 grid gap-3">
          <li v-for="(stop,index) in example.stops" :key="stop" :style="{ animationDelay: index * 65 + 'ms' }" class="text-base font-semibold text-slate-900">
            <span class="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-teal-700 text-xs text-white">{{index+1}}</span>{{stop}}
            <span class="ml-auto flex items-center gap-2 text-sm font-medium text-slate-600"><component :is="[Sunrise, Sun, Moon][index]" :size="16" aria-hidden="true" />{{ ['Sáng', 'Chiều', 'Tối'][index] }}</span>
          </li>
        </ol>
        <p class="reason text-sm leading-6 text-slate-700">{{example.reason}}</p>
      </div>
      </div>
    </div>
    </div>
  </section>
</template>

<style scoped>
.agent-section {
  position: relative;
  isolation: isolate;
  background: linear-gradient(115deg, #f2faf8, #e2f4f1 64%, #fff8e7);
}
.agent-section::before {
  content: '';
  position: absolute;
  inset: 0;
  z-index: -1;
  background: url('@/assets/my_planner/NinhBinh.png') center 53% / cover;
  mask-image: linear-gradient(transparent 30%, #000);
  opacity: .11;
}
.ink { position: relative; color: #0f766e; white-space: nowrap; }
.ink::after {
  content: '';
  position: absolute;
  inset: auto 0 -6px;
  height: 10px;
  border-top: 4px solid #f5b44e;
  border-radius: 50%;
  transform: rotate(-2deg);
}
li { display:flex; align-items:center; gap:12px; }
ul svg {
  width:36px; height:36px; padding:8px; flex:none; color:#0f766e;
  background:#fff; border-radius:12px; box-shadow:0 2px 8px #103c4810;
}
.try-ai { box-shadow: 0 6px 14px #0f766e30; }
.itinerary { box-shadow:0 16px 48px -16px #154d5040, 0 3px 8px #154d5009; }
.choices { position:relative; isolation:isolate; }
.choices::before {
  content:''; position:absolute; inset:4px auto 4px 4px; width:calc(50% - 4px);
  background:white; border-radius:9px; box-shadow:0 2px 6px #12354d18; z-index:-1;
}
.choices:has(button:last-child[aria-pressed=true])::before { transform: translateX(100%); }
ol li { position:relative; }
ol li:not(:last-child)::after { content:''; position:absolute; left:13px; top:100%; height:12px; border-left:1px dashed #0d9488; }
ol svg { color:#cf7116; }
ol li:last-child svg { color:#6163ae; }
.reason { border-top:1px solid #cce5e1; padding-top:12px; min-height:61px; }
:global(html.dark .agent-section) { background: #102c34; }
:global(html.dark .agent-section .ink) { color:#5eead4; }
:global(html.dark .choices::before) { background:#155e63; }
:global(html.dark .choices button[aria-pressed=true]) { color:#fff; }
@media (prefers-reduced-motion: no-preference) {
  .choices::before, .try-ai svg { transition:transform .26s ease; }
  .try-ai:hover svg { transform:translateX(4px); }
  .scenery img { transition:transform .8s ease; }
  .itinerary:hover img { transform:scale(1.045); }
  ol li { animation: change-route .32s ease-out backwards; }
  .ink::after { transform-origin:left; animation:underline .65s ease-out; }
}
@keyframes change-route { from { opacity:0; transform:translateY(7px); } }
@keyframes underline { from { transform:rotate(-2deg) scaleX(0); } }
</style>
