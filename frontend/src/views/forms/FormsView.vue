<script setup>
import { ref, computed, watch, onMounted, onBeforeUnmount, nextTick } from 'vue';
import {
  FileSpreadsheet,
  TableProperties,
  ScanLine,
  History,
  PanelsTopLeft,
  RefreshCw,
  Plus,
  Save,
  Download,
  ArrowLeft,
  CheckCheck,
  Send,
  CircleCheck,
  RotateCcw,
  ArchiveX,
  ArrowRight,
  Paperclip,
  Trash2,
  Printer,
} from 'lucide-vue-next';
import PageTemplate from '../../components/layout/PageTemplate.vue';
import PageTabs from '../../components/layout/PageTabs.vue';
import DataToolbar from '../../components/layout/DataToolbar.vue';
import DataTableCard from '../../components/layout/DataTableCard.vue';
import EmptyState from '../../components/layout/EmptyState.vue';
import BaseDialog from '../../components/layout/BaseDialog.vue';
import { today } from '../../utils/date.js';
import EntryRows from './EntryRows.vue';
import ExcelSource from './ExcelSource.vue';
import PaperSource from './PaperSource.vue';
import BlankSheet from './BlankSheet.vue';
import { blank, columnName, readFile } from './sheet.js';

const p = defineProps(['api', 'user', 'db', 'toast', 'week', 'routeTab', 'paperSeed']);
const emit = defineEmits(['go', 'tab']);
const tab = computed(() => p.routeTab || 'excel');
const supervisor = ['admin', 'director'].includes(p.user.role);
const preview = import.meta.env.VITE_FORMS_PREVIEW === '1' || import.meta.env.VITE_PORTAL_PREVIEW === '1';
function paperExample() {
  run(async () => {
    const response = await fetch('/example.png');
    if (!response.ok) throw new Error('無法載入範例，請改用拍照或選圖。');
    attach(await readFile(await response.blob()), '紙本補錄範例.png');
    if (!editor.value.serial) editor.value.serial = 'DEMO-' + editor.value.month.replace('-', '') + '-02';
  });
}
const canImport = ['admin', 'finance'].includes(p.user.role);
const campus = new Intl.DateTimeFormat('sv-SE', {
  timeZone: 'Asia/Shanghai',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
});
const when = (value) => (value ? campus.format(new Date(value)) : '');
const stages = {
  draft: '草稿',
  review: '待覆核',
  returned: '已退回',
  approved: '已核准',
  imported: '已轉入工資',
  void: '已作廢',
};
const sources = { excel: 'Excel', paper: '紙本補錄', manual: '批量錄入' };
const descriptions = {
  excel: '選擇工作表，核對欄位及資料後存為草稿。每次匯入一張工作表。',
  paper: '以紙本編號追蹤來源，可附上照片，逐筆對照原表補錄。',
  manual: '按欄位順序輸入資料，或從試算表複製多列貼上。',
  history: '查看已儲存的批次、附件及覆核結果。工資表核准後可轉入當月草稿。',
  templates: '保存常用 Excel 的表頭位置及欄位順序。相同版式下次可直接套用。',
};
const meta = ref({ kinds: [], templates: [], teachers: [] }),
  items = ref([]);
const busy = ref(false),
  error = ref(''),
  dirty = ref(false),
  selected = ref(false),
  dialog = ref(null);
const editor = ref(null),
  grid = ref(null),
  alerts = ref(null),
  checkResult = ref(null);
const q = ref(''),
  status = ref(''),
  filter = ref(''),
  filterMonth = ref(''),
  renderKey = ref(0);
const tabs = computed(() => [
  { key: 'excel', label: 'Excel 匯入', icon: FileSpreadsheet },
  { key: 'manual', label: '批量錄入', icon: TableProperties },
  { key: 'paper', label: '紙本補錄', icon: ScanLine },
  {
    key: 'history',
    label: '批次與覆核',
    icon: History,
    count: items.value.filter((t) => t.status === 'review').length || undefined,
  },
  { key: 'templates', label: '欄位模板', icon: PanelsTopLeft },
]);
const current = computed(() => meta.value.kinds.find((k) => k.key === editor.value?.kind));
const kindName = (key) => meta.value.kinds.find((k) => k.key === key)?.title || key;
const readOnly = computed(() => !['draft', 'returned'].includes(editor.value?.status));
const isSalary = computed(() => editor.value?.kind === 'salary');
const isPaper = computed(() => editor.value?.source === 'paper');
const printing = ref(false);
const duplicatePaper = computed(() => {
  const serial = editor.value?.serial?.trim().toLowerCase();
  if (!serial || !isPaper.value) return null;
  return items.value.find(
    (b) =>
      b.id !== editor.value.id &&
      b.status !== 'void' &&
      b.source === 'paper' &&
      b.serial?.trim().toLowerCase() === serial,
  );
});
function numberPaper() {
  const token = crypto.getRandomValues(new Uint32Array(1))[0].toString(16).toUpperCase().padStart(8, '0');
  edit('serial', 'ZB-' + (editor.value.month || today().slice(0, 7)).replace('-', '') + '-' + token);
}
function printSheet() {
  if (!editor.value.month) return setError('請先選擇表格月份。');
  if (!editor.value.serial.trim()) numberPaper();
  if (!duplicatePaper.value) printing.value = true;
}
function showDuplicate() {
  if (dirty.value && !canLeave()) return;
  open(duplicatePaper.value.id);
}
const showRows = computed(() => editor.value?.source !== 'excel' || editor.value?.id || editor.value?.file);
const hasRows = computed(() => !!editor.value?.rows.some((row) => !blank(row)));
const defaultTitle = computed(() => editor.value?.month + ' ' + current.value?.title);
const issues = computed(() => [...(checkResult.value?.errors || []), ...(checkResult.value?.warnings || [])]);
const visible = computed(() =>
  items.value.filter(
    (b) =>
      (!status.value || b.status === status.value) &&
      (!filter.value || b.kind === filter.value) &&
      (!filterMonth.value || b.month === filterMonth.value) &&
      [b.id, b.title, b.serial, b.filename, b.operator]
        .join(' ')
        .toLowerCase()
        .includes(q.value.trim().toLowerCase()),
  ),
);
const canLeave = () =>
  !(dirty.value || selected.value) || window.confirm('這個批次尚有未儲存的內容，確定放棄變更？');
function changedView() {
  return !busy.value && !dialog.value && !printing.value && canLeave();
}
defineExpose({ changedView });
function unload(e) {
  if (dirty.value || selected.value) {
    e.preventDefault();
    e.returnValue = '';
  }
}
function setError(msg) {
  error.value = msg;
  if (msg) nextTick(() => alerts.value?.scrollIntoView({ block: 'nearest' }));
}
function clearCheck() {
  dirty.value = true;
  checkResult.value = null;
  error.value = '';
}
function edit(field, value) {
  editor.value[field] = value;
  clearCheck();
}
function place(batch = null) {
  editor.value = batch;
  checkResult.value = batch?.id ? batch : null;
  dirty.value = selected.value = false;
  error.value = '';
  renderKey.value++;
}
function fresh(key = editor.value?.kind, month = today().slice(0, 7)) {
  const kind = key || meta.value.kinds[0]?.key;
  if (!kind || !sources[tab.value]) return place();
  place({
    kind,
    month,
    title: '',
    source: tab.value,
    serial: '',
    filename: '',
    file: '',
    note: '',
    rows: Array.from({ length: tab.value === 'manual' ? 5 : 1 }, () => ({})),
    sheet: 0,
    header: 1,
    mapping: {},
    status: 'draft',
  });
}
function changeKind(e) {
  const key = e.target.value;
  e.target.value = editor.value.kind;
  if (canLeave()) fresh(key, editor.value.month);
}
function newBatch() {
  if (!canLeave()) return;
  const kind = editor.value.kind;
  if (tab.value === 'history') place();
  else fresh(kind);
}
async function run(fn) {
  if (busy.value) return;
  busy.value = true;
  error.value = '';
  try {
    await fn();
  } catch (e) {
    if (dialog.value) dialog.value.error = e.message;
    else setError(e.message || '操作失敗，請再試一次。');
  } finally {
    busy.value = false;
  }
}
async function load() {
  const [m, h] = await Promise.all([p.api('forms/meta'), p.api('forms/history')]);
  meta.value = m;
  items.value = h.items;
  if (!editor.value) initial();
}
function initial() {
  const seed = p.paperSeed;
  if (tab.value !== 'paper' || !seed?.serial || !meta.value.kinds.length) return fresh();
  if (!meta.value.kinds.some((k) => k.key === seed.kind)) {
    place();
    setError('此帳號無權補錄指定表格，請聯絡負責人或改用其他分頁。');
    return;
  }
  fresh(seed.kind, seed.month);
  editor.value.serial = seed.serial;
}
async function reloadMeta() {
  try {
    meta.value = await p.api('forms/meta');
  } catch (e) {
    setError(e.message);
  }
}
function updateItem(batch) {
  place(batch);
  items.value = [
    { ...batch, attachment: null, rows: null },
    ...items.value.filter((item) => item.id !== batch.id),
  ];
}
function mapped(data) {
  Object.assign(editor.value, data);
  if (!editor.value.title.trim()) editor.value.title = data.filename.replace(/\.xlsx$/i, '').slice(0, 100);
  clearCheck();
  p.toast('已對應 ' + data.rows.length + ' 筆。請先剔除小計、合計，再檢查資料。');
}
function attach(data, name) {
  editor.value.file = data;
  edit('filename', name);
}
function payload() {
  const {
    id,
    version,
    title,
    kind,
    month,
    source,
    serial,
    note,
    filename,
    file,
    rows,
    sheet,
    header,
    mapping,
  } = editor.value;
  if (!month) throw new Error('請選擇所屬月份。');
  if (source === 'paper' && !serial.trim()) throw new Error('請填寫紙本編號，方便日後查閱及防止重複補錄。');
  if (!hasRows.value) throw new Error('請先填寫至少一筆資料。');
  return {
    id,
    version,
    title: title.trim() || defaultTitle.value,
    kind,
    month,
    source,
    serial: serial || '',
    note: note || '',
    filename: filename || '',
    file: file || '',
    rows: rows.filter((row) => !blank(row)),
    sheet,
    header,
    mapping,
  };
}
function check(save = false) {
  run(async () => {
    const data = payload();
    const result = await p.api(save ? 'forms/save' : 'forms/preview', 'POST', data);
    if (save) {
      updateItem(result);
      p.toast('草稿已儲存，可到「批次與覆核」繼續。');
    } else {
      editor.value.rows = data.rows;
      checkResult.value = result;
    }
    nextTick(() => alerts.value?.scrollIntoView({ block: 'nearest' }));
  });
}
function open(id) {
  run(async () => {
    place(await p.api('forms/batch/' + id));
    window.scrollTo(0, 0);
  });
}
const commands = {
  submit: ['提交覆核', '提交後暫停編輯，請確認原表和明細一致。'],
  approve: ['核准批次', '請確認已核對明細及警示。核准後會鎖定這一批資料。'],
  return: ['退回修正', '請說明需要修正的資料，錄入人員可再編輯。'],
  import: ['轉入工資草稿', '將整批明細送到工資管理，請先核對所屬月份。這一步不會發薪。'],
  void: ['作廢批次', '作廢後將保留原始記錄，不再接受編輯或匯入。'],
  remove: ['刪除模板', '只會移除欄位設定，已儲存的批次不受影響。'],
};
function ask(action, t) {
  dialog.value = {
    action,
    template: t,
    note: '',
    error: '',
    title: commands[action][0],
    msg: commands[action][1],
  };
}
function confirmAction() {
  run(async () => {
    const { action, template, note, title } = dialog.value;
    if (['return', 'void'].includes(action) && !note.trim()) throw new Error('請填寫原因。');
    if (action === 'remove') {
      await p.api('forms/template/delete', 'POST', { id: template.id });
      meta.value.templates = meta.value.templates.filter((t) => t.id !== template.id);
    } else {
      const { id, version } = editor.value;
      updateItem(await p.api('forms/action', 'POST', { id, version, action, note }));
    }
    dialog.value = null;
    p.toast(title + '完成');
  });
}
function gotoPayroll() {
  sessionStorage.setItem('edu-payroll-month', editor.value.month);
  emit('go', 'payroll');
}
function original() {
  run(async () => {
    const { id } = editor.value;
    const response = await fetch('/api/forms/original/' + id);
    if (!response.ok) {
      const message = (await response.json().catch(() => null))?.message;
      throw new Error(message || '回填失敗，請檢查原版內容。');
    }
    const link = document.createElement('a');
    link.href = URL.createObjectURL(await response.blob());
    link.download = '課序-原版回填-' + id + '.xlsx';
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 3000);
  });
}
watch([tab, () => p.paperSeed?.serial, () => p.paperSeed?.kind, () => p.paperSeed?.month], () => {
  place();
  initial();
  if (tab.value === 'history' || tab.value === 'templates') run(load);
});
onMounted(() => {
  run(load);
  window.addEventListener('beforeunload', unload);
});
onBeforeUnmount(() => window.removeEventListener('beforeunload', unload));
</script>

<template>
  <PageTemplate title="表格中心" :description="descriptions[tab]">
    <template #actions>
      <button
        v-if="isPaper && !editor.id"
        class="btn"
        :disabled="busy || !!duplicatePaper"
        @click="printSheet"
      >
        <Printer />列印空白表
      </button>
      <button v-if="!editor" class="btn" :disabled="busy" @click="run(load)"><RefreshCw />重新整理</button>
      <button v-else-if="tab === 'history'" class="btn" :disabled="busy" @click="newBatch">
        <ArrowLeft />返回批次
      </button>
      <button v-else-if="editor.id || dirty || selected" class="btn" :disabled="busy" @click="newBatch">
        <Plus />另開批次
      </button>
    </template>
    <template #subtabs>
      <PageTabs
        :items="tabs"
        :model-value="tab"
        :disabled="busy"
        @update:model-value="(v) => v !== tab && emit('tab', v)"
      />
    </template>
    <template v-if="editor && current">
      <div :inert="busy" :key="renderKey" class="workspace" :aria-busy="busy">
        <section class="board">
          <div v-if="editor.id" class="card-heading">
            <strong>批次 #{{ editor.id }}</strong>
            <span class="state" :class="editor.status">{{ stages[editor.status] }}</span>
            <span class="small"
              >{{ sources[editor.source] }} · {{ editor.operator }} · {{ when(editor.updated) }}</span
            >
            <span class="spacer" />
            <a class="text" v-if="editor.filename" :href="'/api/forms/file/' + editor.id" download
              ><Paperclip />下載附件</a
            >
            <a class="text" :href="'/api/forms/export/' + editor.id" download><Download />匯出已存明細</a>
            <button
              v-if="editor.source === 'excel' && editor.filename && Object.keys(editor.mapping || {}).length"
              class="text"
              :disabled="dirty"
              @click="original"
            >
              <FileSpreadsheet />回填原版
            </button>
          </div>
          <div class="meta">
            <label
              >表格類型
              <select :value="editor.kind" :disabled="!!editor.id" @change="changeKind">
                <option v-for="k in meta.kinds" :key="k.key" :value="k.key">{{ k.title }}</option>
              </select>
            </label>
            <label
              >所屬月份<input
                type="month"
                :value="editor.month"
                :disabled="readOnly"
                @input="edit('month', $event.target.value)"
            /></label>
            <label v-if="isPaper">
              <span
                >紙本編號 *
                <button v-if="!editor.id" type="button" class="text issue-id" @click.prevent="numberPaper">
                  產生編號
                </button></span
              >
              <input
                :value="editor.serial"
                maxlength="64"
                placeholder="如 ZB-202612-01"
                :readonly="readOnly"
                @input="edit('serial', $event.target.value)"
              />
            </label>
            <label
              >批次標題<input
                :value="editor.title"
                :placeholder="defaultTitle"
                maxlength="100"
                :readonly="readOnly"
                @input="edit('title', $event.target.value)"
            /></label>
            <label
              >備註<input
                :value="editor.note"
                maxlength="500"
                placeholder="選填"
                :readonly="readOnly"
                @input="edit('note', $event.target.value)"
            /></label>
          </div>
          <div class="note" v-if="editor.review_note">處理說明　{{ editor.review_note }}</div>
          <div class="note" v-if="editor.source === 'excel' && editor.filename">
            <FileSpreadsheet /> {{ editor.filename }}　工作表 {{ editor.sheet + 1 }} · 第
            {{ editor.header }} 行表頭
            <button class="text" v-if="!editor.id" @click="newBatch">重新選檔</button>
          </div>
        </section>
        <div v-if="duplicatePaper" class="info">
          這張紙本已登記於批次 #{{ duplicatePaper.id }}，請核對原記錄。
          <button class="text" @click="showDuplicate">開啟已存批次 <ArrowRight /></button>
        </div>
        <div class="info" v-if="preview && isSalary && isPaper && !editor.id && !editor.file">
          <button class="text" @click="paperExample"><ScanLine />載入紙本範例</button>
          對照範例填寫欄位，試算周老師的工資。
        </div>
        <BlankSheet
          v-if="printing"
          :kind="current"
          :api="api"
          :month="editor.month"
          :serial="editor.serial.trim()"
          @close="printing = false"
        />
        <ExcelSource
          v-if="editor.source === 'excel' && !showRows"
          :kind="current"
          :api="api"
          :busy="busy"
          :toast="toast"
          :templates="meta.templates.filter((t) => t.kind === editor.kind)"
          :has-rows="hasRows"
          @busy="busy = $event"
          @error="setError"
          @mapped="mapped"
          @selected="selected = $event"
          @reload="reloadMeta"
        />
        <template v-if="showRows">
          <div class="policy">
            <span v-if="isSalary"
              >試算實發＝底薪＋課酬＋獎金＋補貼－扣款。課時和金額空白按 0
              試算，原表實發可留空。請以教師代號核對。</span
            >
            <span v-else>覆核後作為歷史表格歸檔，可下載明細，不會自動改動教務記錄或財務流水。</span>
          </div>
          <div :class="isPaper ? 'side-by-side' : 'list'">
            <PaperSource
              v-if="isPaper"
              :api="api"
              :src="editor.file || editor.attachment"
              :name="editor.filename"
              :readonly="readOnly"
              :saved="!!editor.attachment"
              :toast="toast"
              @photo="attach"
              @busy="busy = $event"
              @error="setError"
            />
            <EntryRows
              ref="grid"
              :paper="isPaper"
              :fields="current.fields"
              :rows="editor.rows"
              :readonly="readOnly"
              :toast="toast"
              :teachers="meta.teachers"
              :issues="issues"
              @update:rows="edit('rows', $event)"
              @error="setError"
            />
          </div>
          <section v-if="checkResult" class="board">
            <div class="card-heading">
              <strong>{{ checkResult.count ?? editor.rows.length }} 筆</strong>
              <span :class="checkResult.errors?.length ? 'red' : 'good'"
                >{{ checkResult.errors?.length || 0 }} 項錯誤</span
              >
              <span class="amber">{{ checkResult.warnings?.length || 0 }} 項提醒</span>
              <span class="spacer" />
              <span
                v-if="
                  (isSalary || editor.kind === 'receipt') &&
                  checkResult.total != null &&
                  !checkResult.errors?.length
                "
                >{{ isSalary ? '試算實發' : '憑證金額' }}合計　<strong
                  >¥ {{ checkResult.total }}</strong
                ></span
              >
            </div>
            <div v-if="issues.length" class="issues">
              <button
                v-for="(issue, i) in issues"
                :key="i"
                :class="i < (checkResult.errors?.length || 0) ? 'red' : 'amber'"
                @click="issue.row && grid?.focusRow(issue.row - 1)"
              >
                <b>{{ issue.row ? '第 ' + issue.row + ' 筆' : '整批' }}</b
                >{{ issue.message }}
              </button>
            </div>
          </section>
          <div class="rack actions">
            <span class="small" v-if="dirty">尚未儲存</span>
            <span class="small" v-else-if="editor.status === 'review' && !supervisor"
              >等待校長或管理員覆核</span
            >
            <button
              v-if="
                editor.id &&
                !dirty &&
                !['void', 'imported'].includes(editor.status) &&
                (!['review', 'approved'].includes(editor.status) || supervisor)
              "
              class="text red"
              @click="ask('void')"
            >
              <ArchiveX />作廢
            </button>
            <span class="spacer" />
            <template v-if="!readOnly">
              <button class="btn" :disabled="!hasRows" @click="check(false)"><CheckCheck />檢查資料</button>
              <button
                v-if="dirty || !editor.id"
                class="btn primary"
                :disabled="!hasRows || !!duplicatePaper"
                @click="check(true)"
              >
                <Save />儲存草稿
              </button>
              <button
                v-else
                class="btn primary"
                :disabled="!!checkResult?.errors?.length"
                @click="ask('submit')"
              >
                <Send />提交覆核
              </button>
            </template>
            <template v-if="editor.status === 'review' && supervisor">
              <button class="btn" @click="ask('return')"><RotateCcw />退回修正</button>
              <button class="btn primary" @click="ask('approve')"><CircleCheck />核准批次</button>
            </template>
            <button
              class="btn primary"
              v-if="editor.status === 'approved' && isSalary && canImport"
              @click="ask('import')"
            >
              轉入工資草稿<ArrowRight />
            </button>
            <span class="small" v-if="editor.status === 'approved' && isSalary && !canImport"
              >請由財務或管理員轉入工資草稿</span
            >
            <button class="btn primary" v-if="editor.status === 'imported'" @click="gotoPayroll">
              查看當月工資<ArrowRight />
            </button>
          </div>
          <details v-if="editor.events?.length" class="board trail">
            <summary>處理歷程（{{ editor.events.length }}）</summary>
            <div class="scroll">
              <table class="records">
                <thead>
                  <tr>
                    <th>時間</th>
                    <th>操作</th>
                    <th>經辦人</th>
                    <th>說明</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="event in editor.events" :key="event.version">
                    <td>{{ when(event.created) }}</td>
                    <td>{{ event.action }}</td>
                    <td>{{ event.operator }}</td>
                    <td>{{ event.note || '—' }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </details>
        </template>
      </div>
    </template>
    <template v-else-if="tab === 'history'">
      <DataToolbar
        v-model:search="q"
        placeholder="搜尋標題、編號或經辦人"
        :count="visible.length"
        :disabled="busy"
      >
        <select v-model="status" aria-label="篩選狀態">
          <option value="">全部狀態</option>
          <option v-for="(value, key) in stages" :key="key" :value="key">{{ value }}</option>
        </select>
        <select v-model="filter" aria-label="篩選表格">
          <option value="">所有表格</option>
          <option v-for="k in meta.kinds" :key="k.key" :value="k.key">{{ k.title }}</option>
        </select>
        <input type="month" v-model="filterMonth" aria-label="篩選月份" />
      </DataToolbar>
      <DataTableCard :empty="!visible.length">
        <template #empty
          ><EmptyState
            :icon="History"
            :title="busy ? '正在讀取批次' : items.length ? '沒有符合條件的批次' : '暫無批次'"
            :description="
              items.length ? '請調整搜尋或篩選條件。' : '從 Excel、批量錄入或紙本補錄儲存第一份草稿。'
            "
        /></template>
        <table class="records batches">
          <thead>
            <tr>
              <th>批次 / 標題</th>
              <th>月份</th>
              <th>表格 / 來源</th>
              <th>筆數</th>
              <th>狀態</th>
              <th>經辦人 / 更新</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="b in visible" :key="b.id">
              <td>
                <button class="text title" :disabled="busy" @click="open(b.id)">
                  #{{ b.id }}　{{ b.title }}</button
                ><small v-if="b.serial">紙本 {{ b.serial }}</small>
              </td>
              <td>{{ b.month }}</td>
              <td>
                {{ kindName(b.kind) }}<small>{{ sources[b.source] }}</small>
              </td>
              <td>{{ b.count }}</td>
              <td>
                <span class="state" :class="b.status">{{ stages[b.status] }}</span>
              </td>
              <td>
                {{ b.operator }}<small>{{ when(b.updated) }}</small>
              </td>
              <td>
                <button class="text" :disabled="busy" @click="open(b.id)">
                  {{
                    ['draft', 'returned'].includes(b.status)
                      ? '繼續編輯'
                      : b.status === 'review' && supervisor
                        ? '覆核'
                        : '查看'
                  }}
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </DataTableCard>
    </template>
    <template v-else-if="tab === 'templates'">
      <DataTableCard :empty="!meta.templates.length">
        <template #empty>
          <EmptyState
            :icon="PanelsTopLeft"
            title="尚未建立欄位模板"
            description="在 Excel 匯入時對應欄位，填寫模板名稱後儲存。"
          >
            <button class="btn" @click="emit('tab', 'excel')"><FileSpreadsheet />前往 Excel 匯入</button>
          </EmptyState>
        </template>
        <table class="records">
          <thead>
            <tr>
              <th>模板名稱</th>
              <th>表格類型</th>
              <th>工作表 / 表頭</th>
              <th>原欄 → 系統欄位</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="t in meta.templates" :key="t.id">
              <td>{{ t.title }}</td>
              <td>{{ kindName(t.kind) }}</td>
              <td>第 {{ t.sheet + 1 }} 張 · 第 {{ t.header }} 行</td>
              <td>
                <span class="mapping" v-for="(col, key) in t.mapping" :key="key"
                  >{{ columnName(col) }} →
                  {{
                    meta.kinds.find((k) => k.key === t.kind)?.fields.find((f) => f.key === key)?.title || key
                  }}</span
                >
              </td>
              <td>
                <button class="bare" :aria-label="'刪除模板 ' + t.title" @click="ask('remove', t)">
                  <Trash2 />
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </DataTableCard>
    </template>
    <span v-else-if="busy" class="muted">正在載入表格…</span>
    <div ref="alerts" v-if="error" class="error" role="alert">{{ error }}</div>
    <div ref="alerts" v-else></div>
    <BaseDialog
      v-if="dialog"
      :title="dialog.title"
      :busy="busy"
      :error="dialog.error"
      @close="dialog = null"
      @submit="confirmAction"
    >
      <strong>{{ dialog.template?.title || editor?.title }}</strong>
      <p>{{ dialog.msg }}</p>
      <label v-if="['return', 'void', 'approve'].includes(dialog.action)"
        >{{ dialog.action === 'approve' ? '覆核說明（選填）' : '原因（必填）' }}
        <textarea v-model="dialog.note" maxlength="500" rows="3"></textarea>
      </label>
      <template #footer>
        <button class="btn" type="button" @click="dialog = null">取消</button>
        <button
          class="btn primary"
          :class="{ redbtn: ['remove', 'void'].includes(dialog.action) }"
          type="submit"
        >
          確認{{ dialog.title }}
        </button>
      </template>
    </BaseDialog>
  </PageTemplate>
</template>

<style scoped>
.workspace {
  display: grid;
  gap: 14px;
  grid-template-columns: minmax(0, 1fr);
}
.workspace > * {
  min-width: 0;
}
.workspace a {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  text-decoration: none;
}
.meta {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(165px, 100%), 1fr));
  gap: 12px;
  padding: 14px 18px;
}
.meta label {
  display: grid;
  gap: 5px;
  color: var(--text-secondary);
  font-size: 13px;
  font-weight: 600;
}
.issue-id {
  font-size: 12px;
  padding: 0 4px;
}
.meta input,
.meta select {
  height: 37px;
  width: 100%;
  min-width: 0;
  padding: 0 10px;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
}
.meta input[readonly],
.meta :disabled {
  background: var(--bg-subtle);
  opacity: 1;
  color: var(--text-muted);
}
.side-by-side {
  display: grid;
  grid-template-columns: minmax(0, 1.08fr) minmax(340px, 1fr);
  gap: 14px;
  align-items: start;
}
.small,
.note,
.policy,
small {
  color: var(--text-muted);
  font-size: 13px;
}
.note {
  padding: 0 18px 12px;
  overflow-wrap: anywhere;
}
.policy {
  color: var(--info);
  line-height: 1.65;
}
.mapping,
.state {
  display: inline-flex;
  font-size: 12px;
  padding: 3px 8px;
  border-radius: var(--radius-sm);
  background: var(--bg-muted);
  color: var(--text-secondary);
  white-space: nowrap;
}
.mapping {
  margin: 2px;
}
.state.draft {
  background: var(--draft-bg);
  color: var(--draft);
}
.state.returned {
  background: var(--danger-bg);
  color: var(--danger);
}
.state.review {
  background: var(--warning-bg);
  color: var(--warning);
}
.state.approved,
.state.imported {
  background: var(--success-bg);
  color: var(--success);
}
.actions {
  gap: 9px;
}
.trail summary {
  padding: 11px 16px;
  font-size: 13px;
  color: var(--text-secondary);
  cursor: pointer;
}
.batches {
  min-width: 855px;
}
.batches small {
  display: block;
}
.title {
  white-space: normal;
  text-align: left;
  overflow-wrap: anywhere;
}
.issues {
  display: grid;
  max-height: 200px;
  overflow: auto;
  padding: 8px 15px;
  gap: 4px;
}
.issues button {
  white-space: normal;
  text-align: left;
  justify-content: flex-start;
  font-size: 13px;
  gap: 10px;
  overflow-wrap: anywhere;
  padding: 3px;
}
.issues b {
  flex: none;
}
.red {
  color: var(--danger);
}
.good {
  color: var(--success);
}
.amber {
  color: var(--warning);
}
@media (max-width: 900px) {
  .side-by-side {
    grid-template-columns: minmax(0, 1fr);
  }
}
@media (max-width: 570px) {
  .meta {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    padding: 13px;
    gap: 10px;
  }
  .meta label {
    min-width: 0;
  }
  .actions .spacer {
    display: none;
  }
}
</style>
