<script setup>
import { computed, ref, watch } from 'vue';
import {
  BookOpenCheck,
  Clock3,
  Coins,
  Download,
  Plus,
  ReceiptText,
  RefreshCw,
  Undo2,
  UsersRound,
  WalletCards,
} from 'lucide-vue-next';
import { financeTabs, financeTitle } from '../../config/navigation.js';
import PageTemplate from '../../components/layout/PageTemplate.vue';
import PageTabs from '../../components/layout/PageTabs.vue';
import MonthPicker from '../../components/ui/MonthPicker.vue';
import KpiStrip from '../../components/layout/KpiStrip.vue';
import DataToolbar from '../../components/layout/DataToolbar.vue';
import DataTableCard from '../../components/layout/DataTableCard.vue';
import EmptyState from '../../components/layout/EmptyState.vue';
import BaseDialog from '../../components/layout/BaseDialog.vue';
import { today } from '../../utils/date.js';
import { downloadCsv } from '../../utils/export.js';
import { sum, usageSuggestion } from '../../utils/financeMath.js';
import { useVisibleRefresh } from '../../utils/useVisibleRefresh.js';

const props = defineProps({
  api: Function,
  user: Object,
  db: Object,
  toast: Function,
  week: String,
  section: {
    type: String,
    required: true,
    validator: (value) => ['tuition', 'payroll', 'ledger'].includes(value),
  },
  routeTab: String,
  ledgerMonth: String,
  linkedStudent: String,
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
const tabs = computed(() => financeTabs(props.section, role));
const tabItems = computed(() => tabs.value.map((key) => ({ key, label: pages[key] })));
const page = computed(() => (tabs.value.includes(props.routeTab) ? props.routeTab : tabs.value[0]));
const explanations = {
  accounts: '每份合同獨立核算。可用餘額已扣除消課、退款和退費預留。金額以元計。',
  usage: '按實授月份列出已覆核課次。依合同逐人核定數量和金額，缺席、請假及試聽也須明確核定。',
  refunds: '提交後預留金額及數量，由另一位主管審核。財務完成線下退款後再登記憑證。',
  pay: '按實授月份核定課酬，課時和應付金額依實際約定填寫。已結算的流水鎖定。',
  summary: '點選教師核對實授明細，點選已結金額查看結算批次。',
  batches: '依實授月份列出已結算批次。點選批次編號可查看課次明細。',
  ledger: '收支流水按入賬月份加總，沖銷記在操作當月，原流水保留原額。',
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
const lessonMonth = ref(props.week?.slice(0, 7) || currentMonth);
const postedMonth = ref(props.ledgerMonth || currentMonth);
watch(() => props.ledgerMonth, value => { if (value) postedMonth.value = value; });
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
  filter = ref(props.linkedStudent || '');
const pending = ref(false);
const drilldown = ref(null);
const activeFilters = computed(() => {
  const context = drilldown.value;
  if (!context || context.page !== page.value) return [];
  return [
    {
      label: context.teacher || '批次 #' + context.batch,
      clear: () => {
        drilldown.value = null;
      },
    },
  ];
});
const action = ref(''),
  target = ref({}),
  form = ref({}),
  edited = ref({ qty: false, amount: false });
const saving = ref(false),
  error = ref('');
// 校驗訊息屬於剛提交的那組值。修改後保留表單，下一次提交仍由服務端核對。
watch(form, () => { error.value = ''; }, { deep: true });
defineExpose({ changedView: () => !saving.value });
const syncFailed = ref(false);
let revision = 0;
async function load(background = false) {
  if (!page.value || (background && (loading.value || saving.value || action.value))) return;
  const current = ++revision;
  if (!background) {
    loading.value = true;
    loadError.value = '';
    syncFailed.value = false;
  }
  try {
    const data = await props.api('finance/board?month=' + month.value);
    // 查詢發出後可能已開啟收款或消課表單，不能替換其參照的合同或餘額。
    if (current !== revision || (background && (action.value || saving.value))) return;
    model.value = data;
    loadError.value = '';
    syncFailed.value = false;
  } catch (e) {
    if (current !== revision) return;
    if (background) syncFailed.value = !loadError.value;
    else loadError.value = e.message;
  } finally {
    if (current === revision) loading.value = false;
  }
}
// 同一份月度資料同時包含合同、審批及總帳。跨職務交接期間加快同步。
useVisibleRefresh(
  () => load(true),
  () =>
    allDates.value && model.value.refunds?.some((r) => ['pending', 'approved'].includes(r.status))
      ? 6000
      : 20000,
);
// 由網址決定當前分頁。月結明細跳轉時才保留對應的教師或批次篩選。
function switchPage(key, context = null) {
  if (!tabs.value.includes(key) || saving.value) return;
  drilldown.value = context ? { page: key, ...context } : null;
  if (key !== page.value) emit('tab', key);
}
watch(page, (next) => {
  close();
  filter.value = '';
  pending.value = false;
  if (drilldown.value?.page !== next) drilldown.value = null;
});
watch(
  () => props.week,
  (week) => {
    if (week) lessonMonth.value = week.slice(0, 7);
  },
);
// 三個業務頁共用同一份當月資料。入賬月與實授月分開記憶。
watch(
  month,
  () => {
    close();
    if (drilldown.value?.batch) drilldown.value = null;
    if (page.value) load();
  },
  { immediate: true },
);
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
      hasBatches: lessons.some((x) => x.batch_id),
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
  const q = filter.value.trim().toLowerCase();
  const { batch, teacher } = drilldown.value?.page === page.value ? drilldown.value : {};
  return all.value.filter(
    (row) =>
      (!batch || row.batch_id === batch) &&
      (!teacher || row.teacher === teacher) &&
      (!pending.value || waiting(row)) &&
      (!q ||
        [...Object.values(row), states[row.status], kinds[row.kind]].join(' ').toLowerCase().includes(q)),
  );
});
function indicator(label, value, icon, tone = 'brand') {
  return { label, value: loading.value || loadError.value ? '—' : value, icon, tone };
}
const indicators = computed(() => {
  const v = all.value;
  if (page.value === 'ledger') {
    const total = model.value.total || {};
    return [
      indicator('收款', money(total.received), WalletCards, 'success'),
      indicator('退款', money(total.refunded), Undo2, 'warning'),
      indicator('消課金額', money(total.consumed), ReceiptText),
      indicator('核定課酬', money(total.remuneration), Coins, 'draft'),
    ];
  }
  if (page.value === 'accounts')
    return [
      indicator('合同份數', v.length, ReceiptText),
      indicator('累計收款', money(sum(v, 'received')), Coins, 'success'),
      indicator('退費預留', money(sum(v, 'reserved')), Undo2, 'warning'),
      indicator('可用餘額', money(sum(v, 'available')), WalletCards, 'draft'),
    ];
  if (page.value === 'refunds')
    return [
      indicator('待審核', v.filter((x) => x.status === 'pending').length, Clock3, 'warning'),
      indicator('待退款', v.filter((x) => x.status === 'approved').length, Undo2),
      indicator(
        '已退款',
        money(
          sum(
            v.filter((x) => x.status === 'paid'),
            'amount',
          ),
        ),
        Coins,
        'success',
      ),
    ];
  if (page.value === 'usage')
    return [
      indicator('應核定人次', v.length, UsersRound),
      indicator('待核定', v.filter(waiting).length, Clock3, 'warning'),
      indicator('已消課金額', money(sum(v, 'amount')), Coins, 'success'),
    ];
  if (page.value === 'batches')
    return [
      indicator('批次', v.length, ReceiptText),
      indicator('已結課時', qty(sum(v, 'qty', 3)), Clock3, 'draft'),
      indicator('已結課酬', money(sum(v, 'amount')), Coins, 'success'),
    ];
  const s = summary.value;
  return [
    indicator('實授課次', model.value.pay?.length || 0, BookOpenCheck),
    indicator(
      '待核定',
      s.reduce((n, x) => n + x.missing, 0),
      Clock3,
      'warning',
    ),
    indicator('待結課酬', money(sum(s, 'amount')), WalletCards, 'draft'),
    indicator('已結課酬', money(sum(s, 'settled')), Coins, 'success'),
  ];
});
const emptyState = computed(() => {
  if (loading.value) return { title: '正在核對賬目…' };
  if (filter.value || pending.value || activeFilters.value.length)
    return { title: '沒有符合條件的記錄', description: '請調整搜尋關鍵字或清除篩選條件。' };
  if (page.value === 'accounts')
    return { title: '尚無購課賬戶', description: '建立合同並登記收款後即可消課。' };
  if (['usage', 'pay', 'summary'].includes(page.value))
    return { title: '本月尚無已覆核實授', description: '請核對月份或確認實授覆核進度。' };
  return { title: '尚無' + pages[page.value] + '記錄' };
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
  if (saving.value || !action.value) return;
  saving.value = true;
  error.value = '';
  try {
    const result = await props.api('finance/' + action.value, 'POST', form.value);
    props.toast(actions[action.value] + '已完成 · #' + result.id);
  } catch (e) {
    if (!e.conflicts?.some((conflict) => conflict.kind === 'finance_stale')) {
      error.value = e.message;
      return;
    }
    props.toast(e.message + '本次未儲存，正在更新清單。');
  } finally {
    saving.value = false;
  }
  close();
  await load();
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
  <PageTemplate v-if="page" :title="financeTitle(section, role)" :description="explanations[page]">
    <template v-if="!allDates" #context>
      <MonthPicker v-model="month" :label="page === 'ledger' ? '入賬月份' : '實授月份'" />
    </template>
    <template v-if="contracts && page === 'accounts'" #actions>
      <button class="btn primary" :disabled="loading || !!loadError" @click="open('contract')">
        <Plus />新增合同
      </button>
    </template>
    <template v-if="tabs.length > 1" #subtabs>
      <PageTabs :items="tabItems" :model-value="page" @update:model-value="switchPage" />
    </template>
    <template #kpis>
      <KpiStrip :items="indicators" />
    </template>
    <p v-if="syncFailed" class="error" role="status">
      自動更新未成功，目前顯示上次資料。系統會重試，辦理前請先重新整理。
    </p>
    <DataTableCard
      :key="page"
      :empty="loading || !!loadError || !rows.length"
      :aria-busy="loading"
      sticky-first-col
    >
      <template #header>
        <DataToolbar
          v-model:search="filter"
          placeholder="姓名、編號或關鍵字"
          :filters="activeFilters"
          :count="loading || loadError ? undefined : rows.length"
          :disabled="loading || !!loadError"
        >
          <label v-if="['usage', 'pay', 'refunds'].includes(page)" class="check">
            <input v-model="pending" type="checkbox" :disabled="loading" />只看待處理
          </label>
          <template #actions="{ searching }">
            <button class="btn icon" aria-label="重新整理" title="重新整理" :disabled="loading" @click="load()">
              <RefreshCw />
            </button>
            <button
              class="btn"
              :disabled="loading || !!loadError || !rows.length || searching"
              @click="download"
            >
              <Download />匯出 CSV
            </button>
          </template>
        </DataToolbar>
      </template>
      <template #empty>
        <div v-if="loadError" class="error" role="alert">
          {{ loadError }} <button class="text" @click="load()">重新載入</button>
        </div>
        <EmptyState v-else :icon="WalletCards" v-bind="emptyState" />
      </template>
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
              {{ r.student }}<small :class="{ warn: r.status !== 'present' }">{{ states[r.status] }}</small>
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
                <button v-if="cashier && !r.batch_id" class="text" @click="open('reverse', r)">沖銷</button>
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
              <button v-else-if="r.status === 'approved' && cashier" class="text" @click="open('refund', r)">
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
              <button class="text" @click="switchPage('pay', { teacher: r.teacher })">{{ r.teacher }}</button>
              <small>{{ r.count }} 課次</small>
            </td>
            <td :class="{ warn: r.missing }">{{ r.missing }}</td>
            <td>{{ money(r.total) }}</td>
            <td>
              <button
                v-if="r.hasBatches"
                class="text"
                :title="'查看' + r.teacher + '的結算批次'"
                @click="switchPage('batches', { teacher: r.teacher })"
              >
                {{ money(r.settled) }}
              </button>
              <span v-else>{{ money(r.settled) }}</span>
            </td>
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
              <button class="text" @click="switchPage('pay', { batch: r.id })">批次 #{{ r.id }}</button>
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
    </DataTableCard>
    <BaseDialog
      v-if="action"
      :busy="saving"
      :error="error"
      :title="actions[action]"
      @close="close"
      @submit="submit"
    >
      <template v-if="action === 'contract'">
        <label>合同編號<input v-model.trim="form.code" required maxlength="120" autocomplete="off" /></label>
        <label
          >學生
          <select v-model="form.student" required>
            <option disabled value="">請選擇已有學生</option>
            <option v-for="n in db.resources.student" :key="n">{{ n }}</option>
          </select>
        </label>
        <div class="form-grid-2">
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
        <div v-else class="context warning">該學生尚無適用合同。請先到購課賬戶新增合同並登記收款。</div>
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
      <div v-if="['contract', 'receipt', 'usage', 'pay', 'request'].includes(action)" class="form-grid-2">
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
      <template #footer>
        <button class="btn" type="button" :disabled="saving" @click="close">取消</button>
        <button type="submit" class="btn primary" :disabled="saving || (action === 'usage' && !selected)">
          {{ saving ? '處理中…' : actions[action] }}
        </button>
      </template>
    </BaseDialog>
  </PageTemplate>
</template>

<style scoped>
.records td {
  white-space: nowrap;
}
.records td:first-child {
  white-space: normal;
  min-width: 124px;
  max-width: 200px;
  overflow-wrap: anywhere;
}
.records .memo {
  white-space: pre-wrap;
  min-width: 118px;
  max-width: 250px;
  overflow-wrap: anywhere;
}
.records small,
.context small {
  display: block;
  color: var(--text-muted);
}
.good {
  color: var(--success);
  font-weight: 650;
}
.records .warn {
  color: var(--warning);
}
.context {
  border-radius: var(--radius-md);
  background: var(--brand-bg);
  padding: 12px;
  overflow-wrap: anywhere;
}
.context.warning {
  background: var(--warning-bg);
  color: var(--warning);
}
.context p,
.context small {
  margin: 5px 0 0;
}
</style>
