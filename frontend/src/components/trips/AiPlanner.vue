<script setup lang="ts">
import { ref, reactive, onMounted, nextTick } from 'vue';
import { useRouter } from 'vue-router';
import api from '@/services/api.client';
import axios from 'axios';
import AiPlaceField from './AiPlaceField.vue';
type PlaceIssue = {
  message: string;
  suggestions: { query: string; province: string; label: string }[];
};
const issues = reactive<Partial<Record<'origin' | 'destination', PlaceIssue>>>(
  {},
);

type Range = { lower: number; upper: number };
interface Summary {
  visits?: {
    name: string;
    day: number;
    notes: string;
    url: string | null;
    source: string | null;
  }[];
  preferences?: string[];
  scooter?: boolean;
  mode: string;
  status: string;
  feasibility: string;
  skipped: number;
  modelCalls: number;
  warnings: string[];
  total: Range | null;
  known: Range | null;
  missing: number;
  within: boolean | null;
}
interface Preview {
  draftId: string;
  summary: Summary;
  days: {
    date: string;
    places: {
      place_name: string;
      start_time: string | null;
      duration_minutes: number | null;
    }[];
  }[];
}
const props = defineProps<{
  sourceTripId?: string;
  destination?: string;
  start?: string;
  days?: number;
}>();
const emit = defineEmits<{ close: [] }>();
const router = useRouter();
const input = reactive({
  origin: '',
  originProvince: undefined as string | undefined,
  destinationProvince: undefined as string | undefined,
  destination: props.destination || '',
  startDate: props.start?.slice(0, 10) || '',
  days: Math.min(5, props.days || 2),
  travelers: 2,
  budget: 5000000,
  pace: 'balanced',
  intercity: 'car',
  local: 'car',
  interests: ['nature', 'culture'],
  note: '',
});
const choices = {
  nature: 'Thiên nhiên',
  culture: 'Văn hóa',
  food: 'Ẩm thực',
  family: 'Gia đình',
  relaxation: 'Nghỉ dưỡng',
  adventure: 'Khám phá',
};
const transport = { car: 'Ô tô', motorbike: 'Xe máy', suggest: 'Đề xuất' };
const draft = ref<Preview>();
const previous = ref<Summary>();
const versions = ref<
  { trip_id: string; created_at: string; trip: { title: string } }[]
>([]);
const capability = ref<{
  mode: string;
  pace: boolean;
  gemini: boolean;
  intercity: string[];
  motorbike: boolean;
}>();
const offline = ref(false);
const error = ref('');
const busy = ref(false);
const panel = ref<HTMLElement>();
const planning = ref(false);
async function focusPanel() {
  await nextTick();
  panel.value?.focus({ preventScroll: true });
  panel.value?.closest('dialog, [role="dialog"]')?.scrollTo({ top: 0 });
}
function edit() {
  draft.value = undefined;
  error.value = '';
  focusPanel();
}
const money = (v: number) => v.toLocaleString('vi-VN') + ' ₫';
function cost(s: Summary) {
  const range = s.total || s.known;
  if (!range) return 'Chưa có dự toán';
  return (
    (s.total ? 'Tổng dự kiến' : 'Phần đã có giá') +
    ' ' +
    money(range.lower) +
    (range.lower === range.upper ? '' : ' – ' + money(range.upper))
  );
}
async function run(action: () => Promise<void>) {
  if (busy.value) return;
  error.value = '';
  busy.value = true;
  try {
    await action();
  } catch (e) {
    const problem = axios.isAxiosError(e)
      ? e.response?.data
      : (e as {
          message?: string;
          field?: string;
          code?: string;
          suggestions?: PlaceIssue['suggestions'];
        } | null);
    if (
      problem?.code === 'LOCATION_AMBIGUOUS' &&
      (problem.field === 'origin' || problem.field === 'destination')
    ) {
      const field: 'origin' | 'destination' = problem.field;
      issues[field] = {
        message: problem.message,
        suggestions: problem.suggestions ?? [],
      };
      return;
    }
    const msg = Array.isArray(problem?.message)
      ? problem.message.join(' ')
      : problem?.message;
    error.value =
      typeof msg === 'string'
        ? msg
        : 'Không thể xử lý yêu cầu. Vui lòng kiểm tra thông tin và thử lại.';
  } finally {
    busy.value = false;
  }
}
onMounted(() => {
  api
    .get('/trips/ai/capabilities')
    .then(({ data }) => (capability.value = data))
    .catch(() => (offline.value = true));
  if (props.sourceTripId)
    run(async () => {
      const { data } = await api.get('/trips/' + props.sourceTripId + '/ai');
      versions.value = data.versions;
      previous.value = data.summary;
      if (data.request) Object.assign(input, data.request);
    });
});
async function preview() {
  if (busy.value) return;
  delete issues.origin;
  delete issues.destination;
  planning.value = true;
  await run(async () => {
    const { data } = await api.post('/trips/ai/preview', {
      ...input,
      sourceTripId: props.sourceTripId,
    });
    draft.value = data;
  });
  planning.value = false;
  if (draft.value) await focusPanel();
}
function open(id: string) {
  emit('close');
  router.push('/planner/' + id);
}
function save() {
  run(async () => {
    const { data } = await api.post('/trips/ai/apply', {
      draftId: draft.value?.draftId,
    });
    open(data.id);
  });
}
</script>

<template>
  <div
    class="assistant"
    ref="panel"
    tabindex="-1"
    aria-label="Trợ lý lập lịch"
    role="region"
  >
    <template v-if="!draft">
      <details v-if="previous || versions.length">
        <summary>Yêu cầu và phiên bản đã lưu ({{ versions.length }})</summary>
        <p v-if="previous">
          {{ previous.mode === 'fixture' ? 'Dữ liệu mẫu · ' : ''
          }}{{ cost(previous) }} cho cả nhóm khi lập lịch.
        </p>
        <button
          v-for="v in versions"
          :key="v.trip_id"
          type="button"
          :disabled="v.trip_id === sourceTripId"
          @click="open(v.trip_id)"
        >
          {{ v.trip.title }} ·
          {{ new Date(v.created_at).toLocaleString('vi-VN') }}
          {{ v.trip_id === sourceTripId ? '(đang mở)' : '' }}
        </button>
      </details>
      <p v-if="sourceTripId">
        Lập lại từ yêu cầu ban đầu. Chỉnh sửa thủ công và thành viên sẽ không
        được sao chép.
      </p>
      <p v-if="offline" class="notice">
        Chưa kết nối được VietRoute. Bạn vẫn có thể tự lên lịch.
      </p>
      <p v-else-if="capability?.mode === 'fixture'" class="notice">
        Đang dùng dữ liệu mẫu. Thử Hà Nội → Ninh Bình, 2 ngày, đi ô tô và di
        chuyển bằng ô tô tại điểm đến.
      </p>
      <p v-else-if="capability?.mode === 'live'">
        Đang dùng dữ liệu trực tuyến.
      </p>
      <form :aria-busy="busy" @submit.prevent="preview">
        <fieldset :disabled="busy">
          <AiPlaceField
            label="Khởi hành từ"
            placeholder="Hà Nội"
            v-model="input.origin"
            v-model:province="input.originProvince"
            :issue="issues.origin"
            @clear="delete issues.origin"
          />
          <AiPlaceField
            label="Điểm đến"
            placeholder="Ninh Bình"
            v-model="input.destination"
            v-model:province="input.destinationProvince"
            :issue="issues.destination"
            @clear="delete issues.destination"
          />
          <label
            >Ngày đi<input v-model="input.startDate" required type="date"
          /></label>
          <label
            >Số ngày (1–5)<input
              v-model.number="input.days"
              required
              type="number"
              min="1"
              max="5"
          /></label>
          <label
            >Số người (1–10)<input
              v-model.number="input.travelers"
              required
              type="number"
              min="1"
              max="10"
          /></label>
          <label
            >Ngân sách nhóm (₫)<input
              v-model.number="input.budget"
              type="number"
              required
              min="1"
              max="1000000000000"
            /><small v-if="input.budget > 0"
              >{{ money(input.budget) }} cho cả nhóm</small
            ></label
          >
          <label
            >Đi liên tỉnh<select v-model="input.intercity">
              <option v-for="(text, key) in transport" :key="key" :value="key">
                {{ text }}
              </option>
              <option
                v-if="capability?.intercity.includes('coach')"
                value="coach"
              >
                Xe khách
              </option>
              <option
                v-if="capability?.intercity.includes('train')"
                value="train"
              >
                Tàu hỏa
              </option>
              <option
                v-if="capability?.intercity.includes('flight')"
                value="flight"
              >
                Máy bay
              </option>
            </select></label
          >
          <label
            >Tại điểm đến<select v-model="input.local">
              <option v-for="(text, key) in transport" :key="key" :value="key">
                {{ text }}
              </option>
              <option value="walk">Đi bộ</option>
            </select></label
          >
          <p
            class="full notice"
            v-if="
              capability?.mode === 'live' &&
              !capability.motorbike &&
              [input.local, input.intercity].includes('motorbike')
            "
          >
            Xe máy chỉ có thông tin đường tham khảo. Một số chặng sẽ không có
            giờ đến.
          </p>
          <p
            class="full"
            v-if="
              capability?.mode === 'live' &&
              capability.motorbike &&
              [input.local, input.intercity].includes('motorbike')
            "
          >
            Thời gian xe máy được ước tính theo tuyến Valhalla, không bao gồm
            tình trạng giao thông hiện tại.
          </p>
          <label v-if="capability?.pace" class="full"
            >Nhịp độ<select v-model="input.pace">
              <option value="relaxed">Thong thả</option>
              <option value="balanced">Cân bằng</option>
              <option value="intensive">Dày lịch</option>
            </select></label
          >
          <div class="full">
            Sở thích (tối đa 5)
            <div class="row interests">
              <label v-for="(text, key) in choices" :key="key"
                ><input
                  v-model="input.interests"
                  type="checkbox"
                  :value="key"
                  :disabled="
                    input.interests.length >= 5 &&
                    !input.interests.includes(key)
                  "
                />
                {{ text }}</label
              >
            </div>
          </div>
          <label class="full"
            >Yêu cầu thêm (tùy chọn)<textarea
              v-model.trim="input.note"
              maxlength="300"
              placeholder="Ưu tiên điểm gần nhau, hạn chế đi bộ"
            ></textarea>
          </label>
          <p class="full">
            Khứ hồi · 08:00–18:00. Chỉ nhập địa danh công cộng và sở thích.
            {{
              capability?.gemini
                ? 'Yêu cầu thêm có thể được gửi tới Gemini.'
                : 'Khi Gemini chưa bật, hệ thống chỉ lọc theo từ khóa.'
            }}
          </p>
          <button class="primary full">
            {{
              planning
                ? 'Đang lập lịch…'
                : busy
                  ? 'Đang tải…'
                  : 'Xem trước lịch trình'
            }}
          </button>
        </fieldset>
      </form>
      <p role="status" v-if="planning">
        Đang kiểm tra tuyến đường, giờ tham quan và chi phí. Vui lòng giữ cửa sổ
        này mở.
      </p>
    </template>
    <template v-else>
      <b
        >{{ input.origin }} ⇄ {{ input.destination }} ·
        {{ input.travelers }} người</b
      >
      <p v-if="draft.summary.mode === 'fixture'" class="notice">
        Dữ liệu mẫu · Không dùng để đặt dịch vụ
      </p>
      <p v-if="input.note && !draft.summary.modelCalls">
        Gemini chưa xử lý yêu cầu thêm.
      </p>
      <div class="estimate">
        <strong>{{ cost(draft.summary) }}</strong>
        <span>Ngân sách nhóm {{ money(input.budget) }}</span>
      </div>
      <p v-if="draft.summary.within === false" class="notice">
        <template
          v-if="
            draft.summary.total && draft.summary.total.lower <= input.budget
          "
          >Chi phí có thể vượt ngân sách tới
          {{ money(draft.summary.total.upper - input.budget) }}. Hãy giảm chi
          phí hoặc điều chỉnh ngân sách để đủ cho mức dự kiến cao
          nhất.</template
        >
        <template v-else-if="draft.summary.total"
          >Ngay cả mức thấp nhất cũng vượt ngân sách
          {{ money(draft.summary.total.lower - input.budget) }}.</template
        >
        <template v-else>Chi phí đã biết vượt ngân sách nhóm.</template>
      </p>
      <p v-if="!draft.summary.total || draft.summary.missing">
        Chưa đủ giá để tính tổng. Số khoản thiếu giá
        {{ draft.summary.missing }}.
      </p>
      <p v-if="draft.summary.status === 'partial'">
        Lịch mới có một phần dữ liệu.
      </p>
      <p v-if="draft.summary.skipped">
        Đã bỏ {{ draft.summary.skipped }} điểm thiếu thông tin.
      </p>
      <p v-if="draft.summary.feasibility !== 'feasible'" class="notice">
        {{
          draft.summary.feasibility === 'infeasible'
            ? 'Lịch không khả thi. Hãy đổi yêu cầu.'
            : 'Tính khả thi chưa được xác minh.'
        }}
      </p>
      <details v-if="draft.summary.preferences?.length" open>
        <summary>Đối chiếu yêu cầu của bạn</summary>
        <p v-for="(line, index) in draft.summary.preferences" :key="index">
          {{ line }}
        </p>
      </details>
      <p v-if="draft.summary.scooter">
        Tuyến xe máy ước tính bởi Valhalla ·
        <a
          href="https://www.openstreetmap.org/copyright"
          target="_blank"
          rel="noopener noreferrer"
          >© OpenStreetMap contributors</a
        >
      </p>
      <section v-for="(day, i) in draft.days" :key="day.date">
        <b>Ngày {{ i + 1 }} · {{ day.date.split('-').reverse().join('/') }}</b>
        <p v-if="!day.places.length">Chưa có điểm phù hợp.</p>
        <div class="stop" v-for="(place, j) in day.places" :key="j">
          <time>{{ place.start_time || '—' }}</time>
          <span>{{ place.place_name }}</span>
          <small v-if="place.duration_minutes"
            >{{ place.duration_minutes }} phút</small
          >
          <div
            v-for="info in draft.summary.visits?.filter(
              (v) => v.day === i + 1 && v.name === place.place_name,
            )"
            :key="info.name"
            class="visit-details"
          >
            {{ info.notes }}
            <a
              v-if="info.url"
              :href="info.url"
              target="_blank"
              rel="noopener noreferrer"
              >{{ info.source }}</a
            >
          </div>
        </div>
      </section>
      <p v-if="draft.summary.mode === 'live'">
        Giá vé tính theo mức phổ thông, chưa trừ ưu đãi. Với điểm chưa xác minh,
        dự toán dùng mức tham khảo. Hãy kiểm tra lại trước ngày đi.
      </p>
      <p v-for="(warning, i) in draft.summary.warnings" :key="i">
        {{ warning }}
      </p>
      <p>
        Chỉ lưu các điểm tham quan và ăn uống. Dự toán gồm cả các chặng di
        chuyển. Bản nháp có hiệu lực 15 phút.
      </p>
      <div class="row actions">
        <button :disabled="busy" @click="edit">Đổi yêu cầu</button>
        <button
          class="primary"
          :disabled="busy || draft.summary.feasibility === 'infeasible'"
          @click="save"
        >
          {{ busy ? 'Đang lưu…' : 'Tạo chuyến riêng tư mới' }}
        </button>
      </div>
    </template>
    <p v-if="error" role="alert" class="notice">{{ error }}</p>
  </div>
</template>

<style scoped>
.assistant {
  padding: 16px clamp(16px, 4vw, 32px) 28px;
  color: #174740;
  font-size: 14px;
  line-height: 1.55;
  overflow-wrap: anywhere;
}
fieldset {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
  min-width: 0;
}
.full {
  grid-column: 1/-1;
}
label,
summary {
  font-weight: 600;
  min-width: 0;
}
input:not([type='checkbox']),
select,
textarea {
  display: block;
  width: 100%;
  min-width: 0;
  padding: 10px 12px;
  margin-top: 5px;
  border: 1px solid #bbd7d0;
  border-radius: 12px;
  background: white;
  font: inherit;
  font-weight: 400;
}
input {
  accent-color: #08776b;
}
.row {
  display: flex;
  gap: 10px 16px;
  flex-wrap: wrap;
  margin-top: 8px;
}
.row label,
p {
  font-weight: 400;
}
p,
details {
  margin: 6px 0;
  color: #496460;
}
section {
  border-top: 1px solid #d6e5de;
  padding-top: 12px;
  margin: 12px 0;
}
button,
summary {
  cursor: pointer;
}
button {
  padding: 10px 16px;
  border-radius: 24px;
  background: #e3f2eb;
  font-weight: 600;
}
.primary {
  background: #08776b;
  color: white;
}
button:disabled {
  opacity: 0.6;
  cursor: default;
}
.notice {
  color: #934012;
  font-weight: 600;
}
.assistant {
  scroll-margin-top: 12px;
}
.assistant:focus {
  outline: none;
}
.assistant :focus-visible {
  outline: 3px solid #0284c7;
  outline-offset: 3px;
}
button,
select,
input:not([type='checkbox']) {
  min-height: 44px;
}
button:hover:not(:disabled) {
  filter: brightness(0.95);
}
.interests {
  gap: 8px;
}
.interests label {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  border: 1px solid #bbd7d0;
  border-radius: 14px;
  min-height: 44px;
  padding: 6px 12px;
  cursor: pointer;
}
.interests label:has(:checked) {
  background: #e3f2eb;
  border-color: #08776b;
  color: #07584f;
}
.estimate {
  display: flex;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 4px 12px;
  padding: 12px 14px;
  border-radius: 12px;
  background: #e3f2eb;
  color: #124940;
  margin: 12px 0;
}
.stop {
  display: grid;
  grid-template-columns: 48px 1fr auto;
  gap: 10px;
  padding: 10px 0;
  align-items: baseline;
}
.visit-details {
  grid-column: 2/-1;
  font-size: 13px;
  color: #496460;
}
.visit-details a {
  display: block;
}
.assistant a {
  color: #075e59;
  text-decoration: underline;
  text-underline-offset: 3px;
}
.stop + .stop {
  border-top: 1px dashed #d6e5de;
}
time {
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  color: #08776b;
}
small {
  font-weight: 400;
  color: #496460;
}
@media (max-width: 500px) {
  input:not([type='checkbox']),
  textarea,
  select {
    font-size: 16px;
  }
  .stop {
    grid-template-columns: 46px 1fr;
    row-gap: 2px;
  }
  .stop small {
    grid-column: 2;
  }
  .actions button {
    width: 100%;
  }
  fieldset {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
