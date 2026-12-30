<script setup>
import { computed, onMounted, ref, watch } from 'vue';
import { Download, Plus, RefreshCw, Search, X, WalletCards } from 'lucide-vue-next';
import BaseDialog from './components/BaseDialog.vue';
import { today } from './utils/date.js';
import { downloadCsv } from './utils/export.js';
import { sum, usageSuggestion } from './utils/financeMath.js';
import { useDebounce } from './utils/useDebounce.js';

const props = defineProps({
  api: Function,
  user: Object,
  db: Object,
  toast: Function,
  week: String,
  routeTab: String,
});
const emit = defineEmits(['tab']);
const role = props.user.role;
const cashier = ['admin', 'finance'].includes(role);
const contracts = cashier || role === 'academic';
const reviewer = ['admin', 'director'].includes(role);
const pages = {
  accounts: '購課賬戶',
  usage: '逐人消課',
  refunds: '退費管理',
  pay: '實授課酬',
  summary: '月結核對',
  batches: '結算批次',
  ledger: '收支流水',
};
const tabs =
  role === 'teacher'
    ? ['pay', 'summary', 'batches']
    : role === 'academic'
      ? ['accounts', 'refunds']
      : Object.keys(pages);
const explanations = {
  accounts: '每份合同獨立核算。可用餘額已扣除消課、退款和退費預留。金額以元計。',
  usage: '按實授月份列出已覆核課次。依合同逐人核定數量和金額，缺席、請假及試聽也須明確核定。',
  refunds: '提交後預留金額及數量，由另一位主管審核。財務完成線下退款後再登記憑證。',
  pay: '按實授月份核定課酬，課時和應付金額依實際約定填寫。已結算的流水鎖定。',
  summary: '按教師核對當月已覆核課次。核定完整後，可將所有未結算課酬一次結算，遲交課次可另行補結。',
  batches: '依實授月份列出已結算批次。點選批次編號可查看課次明細。',
  ledger: '按入賬月份加總，沖銷記在操作當月，原流水保留原額並顯示最新狀態。收付款僅作登記。',
};
const actions = {
  contract: '新增合同',
  receipt: '登記收款',
  request: '申請退費',
  reject: '駁回',
  approve: '批准',
  refund: '登記退款',
  usage: '核定消課',
  pay: '核定課酬',
  settle: '確認結算',
  reverse: '沖銷',
};
const states = {
  pending: '待審核',
  approved: '待退款',
  rejected: '已駁回',
  paid: '已退款',
  reversed: '已沖銷',
  present: '到課',
  absent: '缺席',
  early: '早退',
  late: '遲到',
  leave: '請假',
};
const kinds = { receipt: '收款', refund: '退款', usage: '消課', pay: '課酬' };
const currentMonth = today().slice(0, 7);
const validTab = (key) => (tabs.includes(key) ? key : tabs[0]);
const page = ref(validTab(props.routeTab));
const lessonMonth = ref(props.week?.slice(0, 7) || currentMonth);
const postedMonth = ref(currentMonth);
const allDates = computed(() => ['accounts', 'refunds'].includes(page.value));
const month = computed({
  get: () => (page.value === 'ledger' ? postedMonth.value : lessonMonth.value),
  set: (value) => {
    if (value) (page.value === 'ledger' ? postedMonth : lessonMonth).value = value;
  },
});
const model = ref({}),
  loading = ref(false),
  loadError = ref(''),
  filter = ref('');
const debouncedFilter = useDebounce(filter);
const pending = ref(false),
  batchFilter = ref(null),
  teacherFilter = ref('');
const action = ref(''),
  target = ref({}),
  form = ref({}),
  edited = ref({ qty: false, amount: false });
const saving = ref(false),
  error = ref('');
defineExpose({ changedView: () => !saving.value });
let revision = 0;
async function load() {
  const current = ++revision;
  loading.value = true;
  loadError.value = '';
  try {
    const data = await props.api('finance/board?month=' + month.value);
    if (current === revision) model.value = data;
  } catch (e) {
    if (current === revision) loadError.value = e.message;
  } finally {
    if (current === revision) loading.value = false;
  }
}
onMounted(load);
function setPage(key, batch = null, teacher = '') {
  page.value = key;
  filter.value = '';
  pending.value = false;
  batchFilter.value = batch;
  teacherFilter.value = teacher;
  // A ledger fetch may still be in flight when returning to the lesson month.
  if (loading.value || month.value !== model.value.month || loadError.value) load();
}
function switchPage(key, batch, teacher) {
  setPage(key, batch, teacher);
  if (key !== props.routeTab) emit('tab', key);
}
watch(
  () => props.routeTab,
  (value) => {
    const key = validTab(value);
    // 回寫同一頁籤時保留由月結核對或結算批次帶入的篩選條件。
    if (key !== page.value) {
      close();
      setPage(key);
    }
  },
);
watch(
  () => props.week,
  (week) => {
    if (!week || week.slice(0, 7) === lessonMonth.value) return;
    close();
    lessonMonth.value = week.slice(0, 7);
    batchFilter.value = null;
    if (page.value !== 'ledger') load();
  },
);
function changeMonth(e) {
  if (!e.target.value) e.target.value = month.value;
  month.value = e.target.value;
  batchFilter.value = null;
  load();
}
function time(v) {
  return v?.slice(0, 16).replace('T', ' ') || '—';
}
function qty(v) {
  return v == null ? '—' : String(v).replace(/(\.\d*?[1-9])0+$|\.0+$/, '$1');
}
function money(v) {
  if (v == null) return '—';
  const [whole, frac = ''] = String(v).split('.');
  return whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',') + '.' + frac.padEnd(2, '0');
}
const summary = computed(() => {
  const groups = new Map();
  for (const row of model.value.pay || []) {
    if (!groups.has(row.teacher)) groups.set(row.teacher, []);
    groups.get(row.teacher).push(row);
  }
  return [...groups].map(([teacher, lessons]) => {
    const open = lessons.filter((x) => x.id && !x.batch_id);
    return {
      teacher,
      count: lessons.length,
      missing: lessons.filter((x) => !x.id).length,
      total: sum(lessons, 'amount'),
      settled: sum(
        lessons.filter((x) => x.batch_id),
        'amount',
      ),
      amount: sum(open, 'amount'),
      qty: sum(open, 'qty', 3),
      ids: open.map((x) => x.id),
    };
  });
});
const all = computed(() => (page.value === 'summary' ? summary.value : model.value[page.value] || []));
const waiting = (x) => (page.value === 'refunds' ? ['pending', 'approved'].includes(x.status) : !x.id);
const rows = computed(() => {
  const q = debouncedFilter.value.trim().toLowerCase();
  return all.value.filter(
    (row) =>
      (!batchFilter.value || row.batch_id === batchFilter.value) &&
      (!teacherFilter.value || row.teacher === teacherFilter.value) &&
      (!pending.value || waiting(row)) &&
      (!q ||
        [...Object.values(row), states[row.status], kinds[row.kind]].join(' ').toLowerCase().includes(q)),
  );
});
const metrics = computed(() => {
  const v = all.value,
    total = model.value.total || {};
  if (page.value === 'ledger')
    return {
      收款: money(total.received),
      退款: money(total.refunded),
      消課金額: money(total.consumed),
      核定課酬: money(total.remuneration),
    };
  if (page.value === 'accounts')
    return {
      合同份數: v.length,
      累計收款: money(sum(v, 'received')),
      退費預留: money(sum(v, 'reserved')),
      可用餘額: money(sum(v, 'available')),
    };
  if (page.value === 'refunds')
    return {
      待審核: v.filter((x) => x.status === 'pending').length,
      待退款: v.filter((x) => x.status === 'approved').length,
      已退款: money(
        sum(
          v.filter((x) => x.status === 'paid'),
          'amount',
        ),
      ),
    };
  if (page.value === 'usage')
    return { 應核定人次: v.length, 待核定: v.filter(waiting).length, 已消課金額: money(sum(v, 'amount')) };
  if (page.value === 'batches')
    return { 批次: v.length, 已結課時: qty(sum(v, 'qty', 3)), 已結課酬: money(sum(v, 'amount')) };
  const s = summary.value;
  return {
    實授課次: model.value.pay?.length || 0,
    待核定: s.reduce((n, x) => n + x.missing, 0),
    待結課酬: money(sum(s, 'amount')),
    已結課酬: money(sum(s, 'settled')),
  };
});
const matching = computed(() =>
  (model.value.accounts || []).filter(
    (a) => a.student === target.value.student && ['全科', target.value.subject].includes(a.subject),
  ),
);
const selected = computed(() => model.value.accounts?.find((x) => x.id === form.value.account));
// 金額和數量各自記錄手動輸入。切換合同不覆寫手動 0 或自訂金額。
watch(
  [action, selected, () => (edited.value.qty ? form.value.qty : undefined)],
  ([op, account, customQty]) => {
    if (op !== 'usage' || !account) return;
    const suggestion = usageSuggestion(account, customQty);
    if (!edited.value.qty) form.value.qty = suggestion?.qty ?? '';
    if (!edited.value.amount) form.value.amount = suggestion?.amount ?? '';
  },
);
function open(op, row = {}) {
  action.value = op;
  target.value = row;
  error.value = '';
  form.value = { note: '' };
  edited.value = { qty: false, amount: false };
  if (op === 'contract') Object.assign(form.value, { student: '', subject: '', unit: '課時' });
  if (['receipt', 'request'].includes(op)) form.value.account = row.id;
  if (['reverse', 'approve', 'reject', 'refund'].includes(op)) form.value.id = row.id;
  if (['usage', 'pay'].includes(op)) form.value.lesson_id = row.lesson_id;
  if (op === 'usage')
    Object.assign(form.value, {
      student: row.student,
      account: matching.value.length === 1 ? matching.value[0].id : '',
    });
  if (op === 'settle') Object.assign(form.value, { month: month.value, teacher: row.teacher, ids: row.ids });
}
function close() {
  if (!saving.value) action.value = '';
}
async function submit() {
  if (saving.value) return;
  saving.value = true;
  error.value = '';
  try {
    const result = await props.api('finance/' + action.value, 'POST', form.value);
    props.toast(actions[action.value] + '已完成 · #' + result.id);
    saving.value = false;
    close();
    await load();
  } catch (e) {
    error.value = e.message;
  } finally {
    saving.value = false;
  }
}

const columns = {
  accounts:
    'id code student subject unit qty amount credited received used consumed held reserved returned refunded remaining available note operator created',
  usage:
    'lesson_id actual_start minutes class_name subject teacher student status id code unit qty amount note',
  pay: 'lesson_id actual_start minutes class_name subject teacher id qty amount batch_id note',
  summary: 'teacher count missing total settled qty amount',
  batches: 'id teacher count qty amount created note',
  ledger:
    'id created kind person code lesson_id actual_start unit qty amount proof operator refund_id reversal_of reversed_by batch_id note',
  refunds:
    'id created code student unit qty amount note status operator reviewer reviewed_at decision entry_id',
};
const names = {
  id: '編號',
  code: '合同號',
  student: '學生',
  subject: '科目',
  unit: '單位',
  qty: '數量',
  amount: '金額（元）',
  credited: '已入數量',
  received: '已收',
  used: '消課數量',
  consumed: '消課金額',
  held: '預留數量',
  reserved: '預留金額',
  returned: '已退數量',
  refunded: '退款金額',
  remaining: '可用數量',
  available: '可用餘額',
  note: '備註',
  operator: '經辦',
  created: '登記時間',
  lesson_id: '課次編號',
  actual_start: '實授時間',
  minutes: '分鐘',
  class_name: '班級',
  teacher: '教師',
  status: '狀態',
  batch_id: '批次',
  count: '課次數',
  missing: '待核定',
  total: '應付',
  settled: '已結金額',
  kind: '類別',
  person: '姓名',
  proof: '憑證',
  reversal_of: '沖銷原單',
  reversed_by: '沖銷流水',
  refund_id: '退費申請',
  reviewer: '審核人',
  reviewed_at: '審核時間',
  decision: '審核意見',
  entry_id: '退款流水',
};
function download() {
  const keys = columns[page.value].split(' ');
  const data = rows.value.map((r) =>
    keys.map((k) => {
      if (k === 'status') return states[r[k]];
      if (k === 'kind') return kinds[r[k]];
      if (['created', 'reviewed_at', 'actual_start'].includes(k)) return time(r[k]);
      return r[k];
    }),
  );
  const titles = keys.map((k) => {
    if (page.value === 'summary' && ['qty', 'amount'].includes(k))
      return k === 'qty' ? '待結課時' : '待結金額';
    return names[k];
  });
  downloadCsv([titles, ...data], pages[page.value] + (allDates.value ? '' : '-' + month.value) + '.csv');
}
</script>

<template>
  <div class="finance">
    <div class="finrow">
      <div class="tabs">
        <button
          v-for="key in tabs"
          :key="key"
          :class="{ chosen: page === key }"
          :aria-pressed="page === key"
          @click="switchPage(key)"
        >
          {{ pages[key] }}
        </button>
      </div>
      <div class="spacer"></div>
      <button
        v-if="contracts && page === 'accounts'"
        class="btn primary"
        :disabled="loading"
        @click="open('contract')"
      >
        <Plus />新增合同
      </button>
    </div>
    <div class="finrow info">
      <label v-if="!allDates"
        >{{ page === 'ledger' ? '入賬月份' : '實授月份' }}
        <input type="month" :value="month" min="1900-01" max="2099-12" @change="changeMonth" />
      </label>
      <span>{{ explanations[page] }}</span>
    </div>
    <div v-if="loadError" class="notice">
      {{ loadError }} <button class="text" @click="load">重新載入</button>
    </div>
    <div v-else-if="loading" class="board empty" role="status">正在核對賬目…</div>
    <template v-else>
      <div class="board metrics">
        <div v-for="(number, label) in metrics" :key="label">
          <small>{{ label }}</small
          ><b>{{ number }}</b>
        </div>
      </div>
      <div class="board">
        <div class="finrow tools">
          <label class="find"
            ><Search /><input
              v-model="filter"
              type="search"
              aria-label="搜尋財務記錄"
              placeholder="姓名、編號或關鍵字"
          /></label>
          <label v-if="['usage', 'pay', 'refunds'].includes(page)">
            <input v-model="pending" type="checkbox" />只看待處理
          </label>
          <button v-if="batchFilter || teacherFilter" class="text" @click="switchPage(page)">
            {{ teacherFilter || '批次 #' + batchFilter }} <X />
          </button>
          <small>{{ rows.length }} 筆</small>
          <div class="spacer"></div>
          <button class="btn" aria-label="重新整理" @click="load"><RefreshCw /></button>
          <button class="btn" :disabled="!rows.length || filter !== debouncedFilter" @click="download">
            <Download />匯出 CSV
          </button>
        </div>
        <div v-if="!rows.length" class="empty">
          <WalletCards />
          <p v-if="filter || pending || batchFilter || teacherFilter">沒有符合條件的記錄</p>
          <p v-else-if="page === 'accounts'">尚無購課賬戶。建立合同並登記收款後即可消課。</p>
          <p v-else-if="['usage', 'pay', 'summary'].includes(page)">
            本月暫無已覆核實授，請核對月份或前往考勤完成覆核。
          </p>
          <p v-else>暫無{{ pages[page] }}記錄</p>
        </div>
        <div v-else class="sheet">
          <table v-if="page === 'accounts'" class="records">
            <thead>
              <tr>
                <th>學生 · 合同號</th>
                <th>科目 · 合同總額</th>
                <th>已收 / 已消課</th>
                <th>退費預留 / 已退</th>
                <th>可用數量 · 餘額</th>
                <th v-if="contracts">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in rows" :key="r.id">
                <td>
                  <strong>{{ r.student }}</strong
                  ><small>{{ r.code }}</small> <small v-if="r.note" class="memo">{{ r.note }}</small>
                </td>
                <td>
                  {{ r.subject }} · {{ qty(r.qty) }} {{ r.unit }}<small>¥ {{ money(r.amount) }}</small>
                </td>
                <td>
                  {{ money(r.received) }} / {{ money(r.consumed) }}
                  <small>{{ qty(r.credited) }} / {{ qty(r.used) }} {{ r.unit }}</small>
                </td>
                <td>
                  {{ money(r.reserved) }} / {{ money(r.refunded) }}
                  <small>{{ qty(r.held) }} / {{ qty(r.returned) }} {{ r.unit }}</small>
                </td>
                <td>
                  <strong class="good">{{ qty(r.remaining) }} {{ r.unit }}</strong>
                  <small>¥ {{ money(r.available) }}</small>
                </td>
                <td v-if="contracts">
                  <button v-if="cashier" class="text" @click="open('receipt', r)">收款</button>
                  <button class="text" :disabled="!Number(r.available)" @click="open('request', r)">
                    申請退費
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
          <table v-if="page === 'usage' || page === 'pay'" class="records">
            <thead>
              <tr>
                <th>實授 · 課次</th>
                <th>科目 · 教師</th>
                <th v-if="page === 'usage'">學生 · 考勤</th>
                <th>{{ page === 'usage' ? '合同 · 數量' : '課時 · 批次' }}</th>
                <th>核定金額</th>
                <th>狀態</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in rows" :key="r.lesson_id + ':' + r.student">
                <td>
                  {{ time(r.actual_start) }}<small>#{{ r.lesson_id }} · {{ r.minutes }} 分鐘</small>
                </td>
                <td>
                  {{ r.subject }} · {{ r.teacher }}<small>{{ r.class_name || r.kind }}</small>
                </td>
                <td v-if="page === 'usage'">
                  {{ r.student
                  }}<small :class="{ warn: r.status !== 'present' }">{{ states[r.status] }}</small>
                </td>
                <td>
                  {{ qty(r.qty) }} {{ r.id ? r.unit || '課時' : '' }}
                  <small>{{ r.code || (r.batch_id ? '批次 #' + r.batch_id : '') }}</small>
                </td>
                <td>
                  {{ money(r.amount) }}<small v-if="r.note" class="memo">{{ r.note }}</small>
                </td>
                <td>
                  <template v-if="r.id"
                    ><span class="good">{{ r.batch_id ? '已結算' : '已核定' }}</span>
                    <button v-if="cashier && !r.batch_id" class="text" @click="open('reverse', r)">
                      沖銷
                    </button>
                  </template>
                  <button v-else-if="cashier" class="text" @click="open(page, r)">{{ actions[page] }}</button>
                  <span v-else class="warn">待核定</span>
                </td>
              </tr>
            </tbody>
          </table>
          <table v-if="page === 'refunds'" class="records">
            <thead>
              <tr>
                <th>申請 · 經辦</th>
                <th>學生 · 合同</th>
                <th>退費金額</th>
                <th>原因 / 審核意見</th>
                <th>進度</th>
                <th v-if="reviewer || cashier">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in rows" :key="r.id">
                <td>
                  #{{ r.id }} · {{ r.operator }}<small>{{ time(r.created) }}</small>
                </td>
                <td>
                  {{ r.student }}<small>{{ r.code }}</small>
                </td>
                <td>
                  {{ money(r.amount) }}<small>{{ qty(r.qty) }} {{ r.unit }}</small>
                </td>
                <td>
                  <div class="memo">
                    {{ r.note }}<small v-if="r.decision">{{ r.reviewer }} · {{ r.decision }}</small>
                  </div>
                </td>
                <td>
                  <span :class="waiting(r) ? 'warn' : 'good'">{{ states[r.status] }}</span>
                  <small v-if="r.entry_id">流水 #{{ r.entry_id }}</small>
                </td>
                <td v-if="reviewer || cashier">
                  <template v-if="r.status === 'pending' && reviewer && r.applicant !== user.id">
                    <button class="text" @click="open('approve', r)">批准</button>
                    <button class="text" @click="open('reject', r)">駁回</button>
                  </template>
                  <button
                    v-else-if="r.status === 'approved' && cashier"
                    class="text"
                    @click="open('refund', r)"
                  >
                    登記退款
                  </button>
                  <small v-else-if="r.status === 'pending'">待他人覆核</small>
                </td>
              </tr>
            </tbody>
          </table>
          <table v-if="page === 'summary'" class="records">
            <thead>
              <tr>
                <th>教師 · 實授</th>
                <th>待核定</th>
                <th>已核定總額</th>
                <th>已結金額</th>
                <th>待結金額 · 課時</th>
                <th v-if="cashier">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in rows" :key="r.teacher">
                <td>
                  <button class="text" @click="switchPage('pay', null, r.teacher)">{{ r.teacher }}</button>
                  <small>{{ r.count }} 課次</small>
                </td>
                <td :class="{ warn: r.missing }">{{ r.missing }}</td>
                <td>{{ money(r.total) }}</td>
                <td>{{ money(r.settled) }}</td>
                <td>
                  <strong>{{ money(r.amount) }}</strong
                  ><small>{{ qty(r.qty) }} 課時</small>
                </td>
                <td v-if="cashier">
                  <button class="text" :disabled="!!r.missing || !r.ids.length" @click="open('settle', r)">
                    結算 {{ r.ids.length }} 筆
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
          <table v-if="page === 'batches'" class="records">
            <thead>
              <tr>
                <th>批次 · 登記時間</th>
                <th>教師</th>
                <th>課次</th>
                <th>課時</th>
                <th>結算金額</th>
                <th v-if="role !== 'teacher'">結算憑據</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in rows" :key="r.id">
                <td>
                  <button class="text" @click="switchPage('pay', r.id)">批次 #{{ r.id }}</button>
                  <small>{{ time(r.created) }}</small>
                </td>
                <td>{{ r.teacher }}</td>
                <td>{{ r.count }}</td>
                <td>{{ qty(r.qty) }}</td>
                <td>{{ money(r.amount) }}</td>
                <td v-if="role !== 'teacher'">
                  <div class="memo">{{ r.note }}</div>
                </td>
              </tr>
            </tbody>
          </table>
          <table v-if="page === 'ledger'" class="records">
            <thead>
              <tr>
                <th>流水 · 入賬時間</th>
                <th>類別 · 經辦</th>
                <th>姓名 · 合同</th>
                <th>金額 · 數量</th>
                <th>憑證及備註</th>
                <th>狀態</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in rows" :key="r.id">
                <td>
                  #{{ r.id }}<small>{{ time(r.created) }}</small>
                </td>
                <td>
                  {{ kinds[r.kind] }}{{ r.reversal_of ? '沖銷' : '' }}<small>{{ r.operator }}</small>
                </td>
                <td>
                  {{ r.person }}<small>{{ r.code || '實授 #' + r.lesson_id }}</small>
                </td>
                <td :class="{ warn: r.reversal_of }">
                  {{ money(r.amount) }}<small>{{ qty(r.qty) }} {{ r.unit || '課時' }}</small>
                </td>
                <td>
                  <div class="memo">
                    {{ r.proof }}<small>{{ r.note }}</small>
                  </div>
                </td>
                <td>
                  <span v-if="r.batch_id">結算 #{{ r.batch_id }}</span>
                  <span v-else-if="r.reversal_of">沖銷 #{{ r.reversal_of }}</span>
                  <span v-else-if="r.reversed_by">已沖銷 #{{ r.reversed_by }}</span>
                  <button v-else-if="cashier" class="text" @click="open('reverse', r)">沖銷</button>
                  <span v-else>已入賬</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>
    <BaseDialog v-if="action" :busy="saving" :title="actions[action]" @close="close" @submit="submit">
      <template v-if="action === 'contract'">
        <label>合同編號<input v-model.trim="form.code" required maxlength="120" autocomplete="off" /></label>
        <label
          >學生
          <select v-model="form.student" required>
            <option disabled value="">請選擇已有學生</option>
            <option v-for="n in db.resources.student" :key="n">{{ n }}</option>
          </select>
        </label>
        <div class="pair">
          <label
            >適用科目
            <select v-model="form.subject" required>
              <option value="" disabled>請選擇</option>
              <option v-for="n in new Set(['全科', ...(db.resources.subject || [])])" :key="n">
                {{ n }}
              </option>
            </select>
          </label>
          <label
            >計費單位<select v-model="form.unit">
              <option v-for="u in ['課時', '小時', '次', '期']" :key="u">{{ u }}</option>
            </select></label
          >
        </div>
      </template>
      <div v-else-if="['usage', 'pay'].includes(action)" class="context">
        <strong>{{
          action === 'usage' ? target.student + ' · ' + states[target.status] : target.teacher
        }}</strong>
        <small>{{ time(target.actual_start) }} · {{ target.subject }} · {{ target.minutes }} 分鐘</small>
      </div>
      <div v-else-if="action === 'settle'" class="context">
        <strong>{{ month }} · {{ target.teacher }} · {{ target.ids.length }} 筆</strong>
        <p>{{ qty(target.qty) }} 課時，合計 ¥ {{ money(target.amount) }}。確認後鎖定，無法沖銷。</p>
      </div>
      <div v-else-if="action === 'reverse'" class="context">
        <strong>流水 #{{ target.id }} · {{ target.person || target.student || target.teacher }}</strong>
        <p>
          沖銷 ¥ {{ money(target.amount) }} 和 {{ qty(target.qty) }}
          {{ target.unit || '課時' }}，保留原始流水。
        </p>
      </div>
      <div v-else-if="['approve', 'reject', 'refund'].includes(action)" class="context">
        <strong>{{ target.student }} · {{ target.code }} · 申請 #{{ target.id }}</strong>
        <p>退回 ¥ {{ money(target.amount) }}，扣減 {{ qty(target.qty) }} {{ target.unit }}。</p>
        <small>{{ target.note }}</small>
      </div>
      <template v-if="action === 'usage'">
        <label v-if="matching.length"
          >購課賬戶
          <select v-model="form.account" required>
            <option disabled value="">請選擇</option>
            <option v-for="a in matching" :value="a.id" :key="a.id">
              {{ a.code }} · {{ a.subject }} · 餘 {{ qty(a.remaining) }} {{ a.unit }}
            </option>
          </select>
        </label>
        <div v-else class="notice">該學生尚無適用合同。請先到購課賬戶新增合同並登記收款。</div>
      </template>
      <div v-if="selected" class="context">
        <strong>{{ selected.student }} · {{ selected.code }} · {{ selected.subject }}</strong>
        <small v-if="action === 'receipt'"
          >合同 ¥ {{ money(selected.amount) }}，累計已收 ¥ {{ money(selected.received) }}。 已入
          {{ qty(selected.credited) }} / {{ qty(selected.qty) }} {{ selected.unit }}</small
        >
        <small v-else
          >可用 {{ qty(selected.remaining) }} {{ selected.unit }}，餘額 ¥
          {{ money(selected.available) }}</small
        >
      </div>
      <div v-if="['contract', 'receipt', 'usage', 'pay', 'request'].includes(action)" class="pair">
        <label
          >{{
            { contract: '購買', receipt: '本次入賬', usage: '消課', pay: '核定', request: '扣減' }[action]
          }}數量（{{ form.unit || selected?.unit || '課時' }}）
          <input
            v-model.trim="form.qty"
            @input="edited.qty = true"
            inputmode="decimal"
            required
            placeholder="最多三位小數"
            maxlength="13"
          />
        </label>
        <label
          >{{
            {
              contract: '合同總額',
              receipt: '本次實收',
              usage: '消課金額',
              pay: '應付課酬',
              request: '退費金額',
            }[action]
          }}（元）
          <input
            v-model.trim="form.amount"
            @input="edited.amount = true"
            inputmode="decimal"
            required
            placeholder="0.00"
            maxlength="15"
          />
        </label>
      </div>
      <small v-if="action === 'usage' && selected">
        金額依合同單價及消課數量試算，預填金額以可用餘額為限。可自行修改，填 0 時請註明原因。
      </small>
      <template v-if="['receipt', 'refund'].includes(action)">
        <label
          >{{ action === 'receipt' ? '收款' : '退款' }}憑證號
          <input v-model.trim="form.proof" required maxlength="120" placeholder="填寫唯一的交易或收據編號" />
        </label>
        <small>請確認已在線下完成收付款。本系統僅登記，不會發起轉賬。</small>
      </template>
      <label
        >{{
          {
            approve: '審核意見',
            reject: '駁回原因',
            settle: '結算憑據',
            reverse: '沖銷原因',
            request: '退費原因',
          }[action] || '備註'
        }}
        <textarea
          v-model.trim="form.note"
          rows="2"
          maxlength="500"
          :placeholder="['pay', 'usage'].includes(action) ? '若數量或金額為零，請寫明原因' : ''"
          :required="['approve', 'reject', 'settle', 'reverse', 'request'].includes(action)"
        ></textarea>
      </label>
      <div v-if="error" class="notice" role="alert">{{ error }}</div>
      <template #footer>
        <button class="btn" type="button" :disabled="saving" @click="close">取消</button>
        <button type="submit" class="btn primary" :disabled="saving || (action === 'usage' && !selected)">
          {{ saving ? '處理中…' : actions[action] }}
        </button>
      </template>
    </BaseDialog>
  </div>
</template>

<style scoped>
.finance {
  font-variant-numeric: tabular-nums;
  min-width: 0;
}
.finrow,
.finrow label {
  display: flex;
  align-items: center;
  gap: 10px;
}
.finrow {
  flex-wrap: wrap;
}
.finrow label {
  white-space: nowrap;
  gap: 6px;
  font-size: 13px;
}
.info {
  margin: 14px 0;
  color: var(--text-muted);
  font-size: 13px;
}
.info span {
  flex: 1 0 min(290px, 100%);
}
.finance input[type='month'],
.find {
  border: 1px solid var(--border-strong);
  background: var(--bg-surface);
  border-radius: var(--radius-md);
  padding: 8px 11px;
}
.find {
  color: var(--text-muted);
}
.find input {
  width: 155px;
  border: 0;
  background: transparent;
  padding: 0;
}
.tools {
  padding: 14px 16px;
  border-bottom: 1px solid var(--border-subtle);
}
.metrics {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  margin-bottom: 15px;
}
.metrics > div {
  padding: 16px 19px;
  border-right: 1px solid var(--border-subtle);
  min-width: 0;
}
.metrics > div:last-child {
  border: 0;
  color: var(--brand);
}
.metrics b {
  font-size: clamp(17px, 1.6vw, 23px);
  display: block;
  margin-top: 4px;
  overflow-wrap: anywhere;
}
.finance small {
  display: block;
  font-size: 12.5px;
  color: var(--text-muted);
}
.sheet {
  overflow: auto;
  max-height: min(68vh, 820px);
}
.records {
  width: 100%;
  border-collapse: separate;
  border-spacing: 0;
}
.records td,
.records th {
  white-space: nowrap;
  padding: 12px 16px;
  vertical-align: middle;
}
.records th {
  position: sticky;
  top: 0;
  z-index: 1;
}
.records .memo {
  white-space: pre-wrap;
  min-width: 118px;
  max-width: 250px;
  overflow-wrap: anywhere;
}
.good {
  color: var(--success);
  font-weight: 650;
}
.finance .warn {
  color: var(--warning);
}
.notice {
  background: var(--warning-bg);
  border-radius: var(--radius-md);
  padding: 12px;
  color: var(--warning);
}
.finance .context {
  border-radius: var(--radius-md);
  background: var(--brand-bg);
  padding: 12px;
  overflow-wrap: anywhere;
}
.context p,
.context small {
  margin: 5px 0 0;
}
@media (max-width: 760px) {
  .metrics {
    grid-template-columns: 1fr 1fr;
  }
  .metrics > div {
    padding: 10px 14px;
  }
  .tools {
    padding: 12px;
  }
  .find {
    max-width: 100%;
  }
  .records td,
  .records th {
    padding: 10px 12px;
  }
  .finance .pair {
    gap: 8px;
    grid-template-columns: 1fr 1fr;
  }
  .finance .pair label {
    min-width: 0;
  }
}
</style>
