<script setup>
import { computed, ref, watch, nextTick } from 'vue';
import {
  BadgeCheck, ClipboardList, Clock3, Download, FileSpreadsheet, FileText,
  ListChecks, Plus, Printer, RefreshCw, UsersRound, WalletCards,
} from 'lucide-vue-next';
import PageTemplate from '../../components/layout/PageTemplate.vue';
import PageTabs from '../../components/layout/PageTabs.vue';
import KpiStrip from '../../components/layout/KpiStrip.vue';
import DataTableCard from '../../components/layout/DataTableCard.vue';
import DataToolbar from '../../components/layout/DataToolbar.vue';
import EmptyState from '../../components/layout/EmptyState.vue';
import MonthPicker from '../../components/ui/MonthPicker.vue';
import { today } from '../../utils/date.js';
import { sum } from '../../utils/financeMath.js';
import { useVisibleRefresh } from '../../utils/useVisibleRefresh.js';
import { money, qty, statuses, payItems, differences } from './payrollMath.js';
import PayrollDialog from './PayrollDialog.vue';

const props = defineProps({ api: Function, user: Object, db: Object, toast: Function, week: String, routeTab: String });
const emit = defineEmits(['tab', 'go']);
const mine = props.user.role === 'teacher';
const editor = ['admin', 'finance'].includes(props.user.role);
const reviewer = ['admin', 'director'].includes(props.user.role);
const labels = {
  monthly: '月度工資', profiles: '薪資檔案', review: '覆核與發薪', slips: '工資條',
};
const descriptions = {
  monthly: '按實授月份核對課酬。匯入舊表或建立草稿後，逐人核對差異再送審。',
  profiles: '管理教師的固定工資和試算單價。變更檔案不會覆寫已建立的月度工資。',
  review: '由另一位主管覆核並鎖定工資，線下發薪後再登記憑證。',
  slips: mine ? '可查閱和列印自己已核准的工資條。' : '顯示已鎖定及已發薪的工資。可單獨列印每位教師的工資條。',
};
const page = computed(() => mine ? 'slips' : (Object.hasOwn(labels, props.routeTab) ? props.routeTab : 'monthly'));
const transferred = sessionStorage.getItem('edu-payroll-month');
sessionStorage.removeItem('edu-payroll-month');
const month = ref(/^(?:19|20)\d{2}-(0[1-9]|1[012])$/.test(transferred) ? transferred : today().slice(0, 7));
const board = ref({}), loading = ref(false), error = ref('');
const query = ref(''), selected = ref(''), onlyDiff = ref(false), dialog = ref(null), printing = ref(null);
const paused = computed(() => dialog.value !== null || printing.value !== null);
const syncFailed = ref(false);
const rows = computed(() => board.value.rows || []);
const teacherList = computed(() => board.value.teachers || []);
const profiles = computed(() => new Map((board.value.profiles || []).map((x) => [x.teacher, x])));
const sources = computed(() => new Map((board.value.sources || []).map((x) => [x.teacher, x])));
const slips = computed(() => rows.value.filter((x) => ['approved', 'paid'].includes(x.status)));
const review = computed(() => rows.value.filter((x) => x.status !== 'draft'));
const tabs = computed(() => Object.entries(labels).map(([key, label]) => ({
  key, label, count: key === 'review' ? review.value.filter((x) => x.status !== 'paid').length : undefined,
})));
const indexed = computed(() => new Set(rows.value.map((x) => x.teacher)));
const addable = computed(() => teacherList.value.filter((t) => !indexed.value.has(t)));
const generatable = computed(() => addable.value.filter((t) => profiles.value.has(t) || sources.value.has(t)));
const issues = computed(() => new Map(rows.value.map((r) => [r.id, differences(r, sources.value.get(r.teacher))])));
const all = computed(() => {
  if (page.value === 'profiles') return teacherList.value.map((teacher) => profiles.value.get(teacher) || { teacher });
  if (page.value === 'review') return review.value;
  if (page.value === 'slips') return slips.value;
  return rows.value;
});
const filtered = computed(() => {
  const term = query.value.toLowerCase().trim();
  return all.value.filter((r) =>
    (!term || r.teacher.toLowerCase().includes(term)) &&
    (!selected.value || r.status === selected.value) &&
    (!onlyDiff.value || issues.value.get(r.id)?.length));
});
const hasFilter = computed(() => !!(selected.value || onlyDiff.value || query.value));
const busy = computed(() => loading.value || !!error.value);
const indicators = computed(() => {
  const item = (label, value, icon, tone = 'brand') => ({ label, value: busy.value ? '—' : value, icon, tone });
  if (page.value === 'profiles') return [
    item('教師人數', teacherList.value.length, UsersRound),
    item('已建檔', profiles.value.size, BadgeCheck, 'success'),
    item('待建檔', teacherList.value.length - profiles.value.size, Clock3, 'warning'),
    item('每月底薪合計（元）', money(sum(all.value, 'base')), WalletCards, 'draft'),
  ];
  if (page.value === 'review') return [
    item('待覆核', review.value.filter((r) => r.status === 'review').length, ClipboardList),
    item('待發薪（元）', money(sum(review.value.filter((r) => r.status === 'approved'), 'total')), Clock3, 'warning'),
    item('已發薪人數', rows.value.filter((r) => r.status === 'paid').length, UsersRound, 'success'),
    item('已發薪（元）', money(sum(rows.value.filter((r) => r.status === 'paid'), 'total')), WalletCards, 'success'),
  ];
  return [
    item('本月工資單', rows.value.length, UsersRound),
    item('草稿', rows.value.filter((r) => r.status === 'draft').length, ClipboardList, 'draft'),
    item('草稿有差異', rows.value.filter((r) => r.status === 'draft' && issues.value.get(r.id).length).length, Clock3, 'warning'),
    item('實發合計（含草稿，元）', money(sum(rows.value, 'total')), WalletCards, 'success'),
  ];
});
const empty = computed(() => {
  if (loading.value) return { title: '正在讀取工資資料…' };
  if (hasFilter.value) return { title: '沒有符合條件的記錄', description: '可以輸入其他教師名稱或清除篩選。' };
  if (page.value === 'profiles') return { title: '尚無教師', description: '請先在「基礎資料」新增教師。' };
  if (page.value === 'slips') return { title: '本月尚無已核准的工資條', description: '可切換月份查閱歷史工資。' };
  if (page.value === 'review') return { title: '尚無送審的工資單', description: '月度工資提交後會出現在這裡。' };
  return { title: month.value + ' 尚無工資單', description: editor
    ? '先設定薪資檔案，再生成草稿。已有 Excel 或紙本記錄也可從表格中心轉入。'
    : '財務建立草稿後即可查閱。' };
});

let revision = 0;
async function load(background = false) {
  if (paused.value || (background && loading.value)) return;
  const token = ++revision;
  if (!background) {
    error.value = '';
    syncFailed.value = false;
    loading.value = true;
  }
  try {
    const data = await props.api('payroll/board?month=' + month.value);
    // 等待回應期間可能已換月、開啟工資單或開始列印。
    if (token !== revision || paused.value) return;
    board.value = data;
    syncFailed.value = false;
    error.value = '';
  } catch (e) {
    if (token !== revision || paused.value) return;
    if (background) syncFailed.value = !error.value;
    else {
      error.value = e.message;
      board.value = {};
    }
  } finally {
    if (token === revision) loading.value = false;
  }
}
useVisibleRefresh(() => load(true), () => page.value === 'profiles' ? 20000 : 6000);
function clearFilters() {
  query.value = selected.value = '';
  onlyDiff.value = false;
}
watch(page, clearFilters);
watch(month, () => load(), { immediate: true });
// 跨角色交接時，切換分頁、關閉對話框或結束列印後立即補讀。
watch([page, paused], () => load(true));
function closeDialog(stale) {
  dialog.value = null;
  // Block immediate re-opening of a superseded row while fetching its replacement.
  if (stale) load();
}
function open(action, row = {}) {
  if (!busy.value && !paused.value) dialog.value = { action, row };
}
function saved(message) {
  dialog.value = null;
  props.toast(message);
  clearFilters();
  load();
}
async function print(id) {
  if (busy.value || paused.value) return;
  printing.value = id;
  await nextTick();
  try { window.print(); } finally { printing.value = null; }
}
defineExpose({ changedView: () => dialog.value === null });
</script>

<template>
  <PageTemplate class="wages" :title="mine ? '我的工資條' : '工資管理'" :description="descriptions[page]">
    <template v-if="page !== 'profiles'" #context>
      <MonthPicker label="工資月份" v-model="month" :disabled="paused" />
    </template>
    <template v-if="editor && page === 'monthly'" #actions>
      <button class="btn primary" :disabled="busy" @click="open('generate')"><ListChecks />生成草稿</button>
    </template>
    <template v-if="!mine" #subtabs>
      <PageTabs :items="tabs" :model-value="page" @update:model-value="emit('tab', $event)" />
    </template>
    <template v-if="page !== 'slips'" #kpis><KpiStrip :items="indicators" /></template>
    <p v-if="syncFailed" class="error" role="status">
      工資資料更新失敗，暫時顯示上次資料。系統會自動重試，辦理前請先重新整理。
    </p>
    <DataTableCard :key="page" :empty="busy || !filtered.length" :aria-busy="loading" sticky-first-col>
      <template #header>
        <DataToolbar v-model:search="query" placeholder="搜尋教師" :count="busy ? undefined : filtered.length" :disabled="busy">
          <template v-if="['monthly', 'review'].includes(page)">
            <select v-model="selected" aria-label="工資狀態">
              <option value="">全部狀態</option>
              <template v-for="(name, status) in statuses" :key="status">
                <option v-if="page !== 'review' || status !== 'draft'" :value="status">{{ name }}</option>
              </template>
            </select>
            <label class="check"><input type="checkbox" v-model="onlyDiff" />只看差異</label>
          </template>
          <template #actions>
            <button class="btn icon" title="重新整理" aria-label="重新整理" :disabled="loading || paused" @click="load()"><RefreshCw /></button>
            <template v-if="editor && page === 'monthly'">
              <button class="btn" @click="emit('go', 'forms', 'excel')"><FileSpreadsheet />表格匯入</button>
              <button class="btn" :disabled="busy || !addable.length" @click="open('save')"><Plus />新增工資</button>
            </template>
            <a v-if="!busy && (page === 'monthly' || mine) && rows.length" class="btn export-pay"
              :href="'/api/payroll/export?month=' + month" download><Download />{{ mine ? '匯出本人工資條' : '匯出整月 Excel' }}</a>
          </template>
        </DataToolbar>
      </template>
      <template #empty>
        <div v-if="error" role="alert" class="error">{{ error }} <button class="text" @click="load()">重試</button></div>
        <EmptyState v-else :icon="WalletCards" v-bind="empty">
          <button v-if="hasFilter" class="text" @click="clearFilters">清除篩選</button>
          <template v-else-if="!loading && editor && page === 'monthly'">
            <button class="btn" @click="emit('tab','profiles')"><UsersRound />設定薪資檔案</button>
            <button class="btn" @click="emit('go','forms','paper')"><FileText />紙本補錄</button>
          </template>
          <button v-else-if="!loading && page === 'review'" class="text" @click="emit('tab','monthly')">查看月度工資</button>
        </EmptyState>
      </template>
      <table v-if="page === 'profiles'" class="records">
        <thead><tr><th>教師</th><th>底薪</th><th>獎金</th><th>補貼</th><th>扣減</th><th>單價／課時</th><th>備註</th><th v-if="editor">操作</th></tr></thead>
        <tbody>
          <tr v-for="r in filtered" :key="r.teacher">
            <td><strong>{{ r.teacher }}</strong><small v-if="!r.version">待建檔</small></td>
            <td v-for="k in ['base','bonus','allowance','deduction','rate']" :key="k">{{ money(r[k]) }}</td>
            <td class="wrap">{{ r.note || '—' }}</td>
            <td v-if="editor"><button class="text" @click="open('profile', r)">{{ r.version ? '編輯' : '建立檔案' }}</button></td>
          </tr>
        </tbody>
      </table>
      <div v-else-if="page === 'slips'" class="slips">
        <article v-for="r in filtered" :key="r.id" v-show="printing === null || printing === r.id">
          <div class="slip-head">
            <FileText /><strong>{{ r.teacher }} · {{ month }} 工資條</strong>
            <span :class="['state',r.status]">{{ statuses[r.status] }}</span>
            <button class="text" @click="print(r.id)"><Printer />列印</button>
          </div>
          <div class="slip-grid">
            <div v-for="(name,k) in payItems" :key="k">
              <small>{{ name }}{{ k === 'pay' ? ' · ' + qty(r.qty) + ' 課時' : '' }}</small>
              {{ k === 'deduction' && Number(r[k]) ? '−' : '' }}{{ money(r[k]) }}
            </div>
          </div>
          <div class="slip-total">實發合計 <strong>¥ {{ money(r.total) }}</strong></div>
        </article>
      </div>
      <table v-else class="records">
        <thead><tr>
          <th>教師 · 狀態</th><th>底薪 / 課酬</th><th>獎金 / 補貼</th><th>扣減 / 調整</th>
          <th>實發（元）</th><th>課時 · 核對</th><th>操作</th>
        </tr></thead>
        <tbody>
          <tr v-for="r in filtered" :key="r.id">
            <td><button class="text person" @click="open('view', r)">{{ r.teacher }}</button>
              <small><span :class="['state',r.status]">{{ statuses[r.status] }}</span></small>
            </td>
            <td>{{ money(r.base) }}<small>{{ money(r.pay) }}</small></td>
            <td>{{ money(r.bonus) }}<small>{{ money(r.allowance) }}</small></td>
            <td>{{ money(r.deduction) }}<small>{{ money(r.adjustment) }}</small></td>
            <td><strong>{{ money(r.total) }}</strong><small>{{ r.source }}{{ r.source_id ? ' #' + r.source_id : '' }}</small></td>
            <td>{{ qty(r.qty) }} 課時
              <small :class="{warn: issues.get(r.id).length}">{{ issues.get(r.id).join(' · ') || '相符' }}</small>
            </td>
            <td>
              <button class="text" @click="open('view', r)">明細</button>
              <template v-if="editor && r.status === 'draft'">
                <button class="text" @click="open('save', r)">編輯</button>
                <button class="text" @click="open('submit', r)">送審</button>
              </template>
              <template v-if="reviewer && r.status === 'review'">
                <button v-if="user.username !== r.submitted_by" class="text" @click="open('approve', r)">核准</button>
                <button class="text danger" @click="open('reject', r)">退回</button>
                <small v-if="user.username === r.submitted_by">待另一位主管覆核</small>
              </template>
              <button v-if="editor && r.status === 'approved'" class="text" @click="open('paid', r)">登記發薪</button>
              <button v-if="editor && ['approved','paid'].includes(r.status)" class="text" @click="open('adjust', r)">調整</button>
              <small v-if="r.status === 'draft' && r.decision" class="warn">已退回 · {{ r.decision }}</small>
            </td>
          </tr>
        </tbody>
      </table>
    </DataTableCard>
    <PayrollDialog v-if="dialog" v-bind="dialog" :api="api" :month="month" :addable="addable" :generatable="generatable"
      :profiles="profiles" :sources="sources" :adjustments="board.adjustments || []" @close="closeDialog" @saved="saved" />
  </PageTemplate>
</template>

<style scoped>
.wages { font-variant-numeric: tabular-nums; }
.export-pay { display: inline-flex; align-items: center; gap: 7px; white-space: nowrap; text-decoration: none; }
.records td { white-space: nowrap; }
.records td:first-child, .records .wrap, .person, .records small {
  max-width: 185px; white-space: normal; overflow-wrap: anywhere;
}
.person { padding: 0; font-size: 14px; font-weight: 650; text-align: left; }
.records td:first-child { min-width: 108px; }
.records small, .slips small { display: block; color: var(--text-muted); margin-top: 3px; font-size: 12.5px; }
.records .warn { color: var(--warning); }
.state { padding: 2px 8px; border-radius: var(--radius-pill); font-size: 12px; white-space: nowrap; }
.draft { color: var(--draft); background: var(--draft-bg); }
.review { color: var(--warning); background: var(--warning-bg); }
.approved { color: var(--brand); background: var(--brand-bg); }
.paid { color: var(--success); background: var(--success-bg); }
.slips { padding: 16px; display: grid; gap: 16px; }
.slips article { border: 1px solid var(--border-subtle); border-radius: var(--radius-md); overflow: hidden; break-inside: avoid; }
.slip-head, .slip-total { padding: 12px 16px; display: flex; align-items: center; gap: 10px; }
.slip-head { background: var(--bg-subtle); flex-wrap: wrap; }
.slip-head strong { overflow-wrap: anywhere; }
.slip-head button { margin-left: auto; }
.slip-head > svg { color: var(--brand); }
.slip-grid { padding: 12px 16px; display: grid; grid-template-columns: repeat(6, minmax(0,1fr)); gap: 10px; overflow-wrap: anywhere; }
.slip-total { border-top: 1px solid var(--border-subtle); justify-content: flex-end; }
.slip-total strong { color: var(--brand); font-size: 18px; }
@media (max-width: 1080px) { .slip-grid { grid-template-columns: repeat(3,minmax(0,1fr)); } }
@media (max-width: 580px) {
  .slips { padding: 8px; }
  .slip-grid { grid-template-columns: repeat(2,minmax(0,1fr)); }
  .slip-head, .slip-total, .slip-grid { padding: 10px; }
}
@media print {
  .wages:has(.slips) :deep(.page-header), .wages:has(.slips) :deep(.card-heading), .slip-head button { display: none !important; }
  .slips { display: block; padding: 0; }
  .slips article { margin-bottom: 20px; }
  .records td:last-child, .records th:last-child { display: none; }
}
</style>
