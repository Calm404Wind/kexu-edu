<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { downloadXlsx } from '../../utils/export.js';
import { gradePreview } from '../../utils/gradePreview.js';
import PageTemplate from '../../components/layout/PageTemplate.vue';
import PageTabs from '../../components/layout/PageTabs.vue';
import DataToolbar from '../../components/layout/DataToolbar.vue';
import DataTableCard from '../../components/layout/DataTableCard.vue';
import EmptyState from '../../components/layout/EmptyState.vue';
import {
  ArrowLeft,
  ArrowRight,
  BookOpenCheck,
  Check,
  ClipboardPaste,
  Download,
  FileSpreadsheet,
  LineChart as ChartIcon,
  Plus,
  RefreshCw,
  Save,
  Settings2,
  Trash2,
  Upload,
  X,
} from 'lucide-vue-next';
import * as echarts from 'echarts/core';
import { LineChart } from 'echarts/charts';
import { GridComponent } from 'echarts/components';
import { SVGRenderer } from 'echarts/renderers';

echarts.use([LineChart, GridComponent, SVGRenderer]);
const props = defineProps({
  api: Function,
  user: Object,
  db: Object,
  toast: Function,
  week: String,
  routeTab: { type: String, default: 'entry' },
});
const emit = defineEmits(['tab']);
const mode = computed(() => (props.routeTab === 'history' ? 'history' : 'entry'));
const tabs = [
  { key: 'entry', label: '成績表', icon: BookOpenCheck },
  { key: 'history', label: '歷次學情', icon: ChartIcon },
];
const academic = computed(() => ['admin', 'academic'].includes(props.user.role));
const director = computed(() => ['admin', 'director'].includes(props.user.role));
const groups = computed(() => Object.keys(props.db.rosters || {}).filter((g) => props.db.rosters[g].length));
const subjects = computed(() => props.db.resources?.subject || []);
const states = { draft: '草稿', review: '待審核', published: '已發布' };
const ranks = { none: '不排名', competition: '並列跳號（1、1、3）', dense: '並列連號（1、1、2）' };
const labels = { submit: '送交審核', approve: '核准發布', return: '退回修正', reopen: '開啟修訂' };
const exams = ref([]),
  assigned = ref([]),
  exam = ref(null),
  form = ref(null);
const busy = ref(false),
  error = ref(''),
  dirty = ref(false);
const file = ref(null),
  paste = ref(''),
  showPaste = ref(false),
  pasteKey = ref('');
const selectedStudent = ref(''),
  history = ref([]),
  historyLoading = ref(false),
  seriesIndex = ref(0),
  canvas = ref(null);
const marks = ref(null);
const preview = computed(() => gradePreview(exam.value));
const missing = computed(() => preview.value.missing);
const initialized = ref(false);
const scoreCount = computed(() => (exam.value ? exam.value.rows.length * exam.value.items.length : 0));
const fieldLock = computed(
  () => form.value?.id && (exam.value.version > 1 || scoreCount.value > missing.value),
);
const reasonAction = ref(''),
  reason = ref('');
const firstError = ref(null);
const formDirty = ref(false);
const pending = computed(
  () => dirty.value || formDirty.value || !!paste.value.trim() || !!reason.value.trim(),
);
const description = computed(() => {
  if (form.value) return '設定考試分項、教師及折算方式，建立時固定當前的班級名單。';
  if (mode.value === 'history') return '按學生及分項查看本班歷次考試，每場只顯示最新的已發布版本。';
  if (props.user.role === 'teacher') return '只顯示指派給您的分項。點選學生可查看歷次學情。';
  return '點選學生查看歷次學情。正式成績以審核發布的版本為準。';
});

async function perform(fn) {
  if (busy.value) return;
  busy.value = true;
  error.value = '';
  try {
    await fn();
  } catch (err) {
    error.value = err.message;
    await nextTick();
    firstError.value?.scrollIntoView({ block: 'nearest' });
  } finally {
    busy.value = false;
  }
}
function changedView() {
  if (busy.value && pending.value) return false;
  return !pending.value || window.confirm('成績尚未儲存，確定放棄這些變更？');
}
function leaveForm() {
  if (!changedView()) return;
  form.value = null;
  formDirty.value = false;
  error.value = '';
}
let savedRows = [];
function editableRows() {
  return savedRows.map((row) => ({ ...row, values: { ...row.values } }));
}
function reset(detail) {
  savedRows = detail?.rows ?? [];
  exam.value = detail?.editable ? { ...detail, rows: editableRows() } : detail;
  dirty.value = showPaste.value = formDirty.value = false;
  paste.value = reason.value = reasonAction.value = pasteKey.value = '';
  selectedStudent.value = detail?.rows[0]?.student || '';
  form.value = null;
  disposeChart();
  if (detail) {
    const index = exams.value.findIndex((x) => x.id === detail.id);
    if (index !== -1 && !detail.historical)
      Object.assign(exams.value[index], { version: detail.version, state: detail.state });
  }
}
// The parent has already called changedView before committing the tab change.
watch(mode, (tab) => {
  if (tab !== 'history') return;
  if (dirty.value && exam.value) exam.value.rows = editableRows();
  dirty.value = showPaste.value = formDirty.value = false;
  paste.value = reason.value = reasonAction.value = pasteKey.value = '';
  form.value = null;
  error.value = '';
});
function load(id = exam.value?.id) {
  if (!changedView()) return;
  perform(async () => {
    const list = await props.api('grades');
    const chosen = list.exams.find((e) => e.id === id) || list.exams[0];
    const detail = chosen ? await props.api('grades/' + chosen.id) : null;
    exams.value = list.exams;
    assigned.value = list.assignments;
    reset(detail);
    initialized.value = true;
  });
}
function select(id, version) {
  if (!changedView()) return;
  perform(async () => reset(await props.api('grades/' + id + (version ? '?version=' + version : ''))));
}
function newItem() {
  return { subject: '', label: '', maximum: '', mode: 'raw', factor: '1', a: false, b: false, teacher: '' };
}
function configure(edit) {
  if (!changedView()) return;
  if (dirty.value) {
    // A reload is required before locking edited fields by persisted marks.
    return perform(async () => {
      reset(await props.api('grades/' + exam.value.id));
      configure(edit);
    });
  }
  error.value = '';
  paste.value = reason.value = reasonAction.value = pasteKey.value = '';
  showPaste.value = formDirty.value = false;
  form.value = edit
    ? { ...exam.value, items: exam.value.items.map((i) => ({ ...i })) }
    : { class_name: groups.value[0] || '', day: props.week, name: '', ranking: 'none', items: [newItem()] };
  if (mode.value !== 'entry') emit('tab', 'entry');
  disposeChart();
}
function teachers(item) {
  return assigned.value
    .filter(([g, s]) => g === form.value.class_name && s === item.subject.trim())
    .map((r) => r[2]);
}
function commitExam() {
  perform(async () => {
    const { name, class_name, day, revision, id, ranking, items } = form.value;
    if (id && fieldLock.value && !window.confirm('新規則會套用至已錄入的分數。確認更新並重新試算？')) return;
    const path = id ? 'grades/' + id + '/rules' : 'grades';
    const response = await props.api(path, 'POST', { name, class_name, day, revision, ranking, items });
    if (id) reset(response);
    else {
      exams.value.unshift(response);
      form.value = null;
      formDirty.value = false;
      reset(await props.api('grades/' + response.id));
    }
    props.toast(id ? '計分規則已更新' : '考試已建立，可開始錄入成績');
  });
}
function focusMark(rowIndex, columnIndex) {
  const target = marks.value?.querySelector(
    'input[data-row="' + rowIndex + '"][data-col="' + columnIndex + '"]',
  );
  if (!target) return;
  target.focus({ preventScroll: true });
  target.select();
  target.scrollIntoView({ block: 'nearest', inline: 'nearest' });
}
function moveMark(event, rowIndex, columnIndex) {
  if (event.isComposing || event.keyCode === 229 || event.altKey || event.ctrlKey || event.metaKey) return;
  if (!['Enter', 'ArrowDown', 'ArrowUp'].includes(event.key)) return;
  event.preventDefault();
  focusMark(rowIndex + (event.key === 'ArrowUp' ? -1 : 1), columnIndex);
}
function firstInvalid() {
  const cell = preview.value.firstInvalid;
  if (cell) focusMark(cell.rowIndex, cell.columnIndex);
}
function save() {
  if (preview.value.invalid) return firstInvalid();
  perform(async () => {
    const { id, revision, rows } = exam.value;
    const payload = rows.map(({ student, values }) => ({ student, values }));
    reset(await props.api('grades/' + id + '/save', 'POST', { revision, rows: payload }));
    props.toast('成績草稿已儲存');
  });
}
function action(key) {
  if (['return', 'reopen'].includes(key) && key !== reasonAction.value) {
    reasonAction.value = key;
    reason.value = '';
    return;
  }
  if (
    key === 'approve' &&
    !window.confirm('請核實分項、係數、A/B 計入方式及排名。確認發布至內網並保留此版本？')
  )
    return;
  perform(async () => {
    const { id, revision } = exam.value;
    reset(
      await props.api('grades/' + id + '/action', 'POST', { revision, action: key, reason: reason.value }),
    );
    props.toast('已完成「' + labels[key] + '」');
  });
}
function applyPaste() {
  perform(() => {
    const { rows, items } = exam.value;
    const columns = pasteKey.value ? items.filter((x) => x.id === pasteKey.value) : items;
    const lines = paste.value.split(/\r\n|\n|\r/).filter((x) => x.trim());
    const names = new Set();
    const changes = [];
    for (const line of lines) {
      const [student, ...scores] = line.split('\t').map((s) => s.trim());
      const row = rows.find((r) => r.student === student);
      if (!row || names.has(student)) throw new Error('名單中找不到「' + student + '」或有重複姓名。');
      if (scores.length !== columns.length)
        throw new Error('每列需有姓名及 ' + columns.length + ' 個分項，欄位之間請用 Tab 分隔。');
      names.add(student);
      scores.forEach((value, index) => {
        if (value) changes.push([row, columns[index].id, value]);
      });
    }
    if (!changes.length) throw new Error('請從試算表複製包含姓名及分數的資料列。');
    changes.forEach(([row, id, value]) => {
      row.values[id] = value;
    });
    dirty.value = true;
    showPaste.value = false;
    paste.value = '';
    props.toast('已貼上 ' + changes.length + ' 格，請核對後儲存');
  });
}
function download(template) {
  perform(async () => {
    const { id, historical, name, version, class_name } = exam.value;
    const query = '?template=' + template + (historical ? '&version=' + version : '');
    const data = await props.api('grades/' + id + '/export' + query);
    downloadXlsx(
      data.file,
      class_name + '-' + name + '-v' + version + (template ? '-模板' : '-成績') + '.xlsx',
    );
  });
}
function upload(event) {
  const entry = event.target.files[0];
  event.target.value = '';
  if (!entry) return;
  perform(async () => {
    if (entry.size > 3000000 || !/\.xlsx$/i.test(entry.name))
      throw new Error('請選擇小於 3 MB 的 .xlsx 檔案。');
    const content = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result.split(',')[1]);
      reader.onerror = () => reject(new Error('無法讀取檔案。'));
      reader.readAsDataURL(entry);
    });
    const { id, revision } = exam.value;
    const data = await props.api('grades/' + id + '/import', 'POST', { revision, file: content });
    const count = data.rows.reduce(
      (n, r, i) =>
        n + Object.keys(r.values).filter((k) => r.values[k] !== exam.value.rows[i].values[k]).length,
      0,
    );
    if (!count) return props.toast('檔案與已儲存成績相同');
    exam.value = data;
    dirty.value = true;
    showPaste.value = false;
    props.toast('已預覽 ' + count + ' 格變更，請核對後儲存');
  });
}

let chart, observer;
function disposeChart() {
  observer?.disconnect();
  chart?.dispose();
  chart = observer = null;
}
const series = computed(() => {
  const options = new Map();
  for (const e of history.value) {
    for (const f of e.fields ?? []) {
      const key = JSON.stringify([f.subject, f.label, f.mode, f.maximum, f.factor]);
      if (!options.has(key)) options.set(key, { ...f, points: [] });
      options.get(key).points.push({ ...e, ...f });
    }
  }
  return [...options.values()];
});
const line = computed(() => series.value[seriesIndex.value]);
function historyFor(student) {
  if (!exam.value?.rows.length || !student) return;
  selectedStudent.value = student;
  if (mode.value !== 'history') emit('tab', 'history');
}
watch([mode, exam, selectedStudent], async ([tab, current, student], _, onCleanup) => {
  disposeChart();
  history.value = [];
  historyLoading.value = false;
  seriesIndex.value = 0;
  if (tab !== 'history' || !current?.rows.length || !student) return;

  // Do not repaint a previous student's chart after a rapid selection or Back.
  let cancelled = false;
  onCleanup(() => {
    cancelled = true;
  });
  historyLoading.value = true;
  error.value = '';
  try {
    const q = new URLSearchParams({ class_name: current.class_name, student });
    const data = await props.api('grades/trend?' + q);
    if (cancelled) return;
    history.value = data.history ?? [];
    await drawChart();
  } catch (err) {
    if (!cancelled) error.value = err.message;
  } finally {
    if (!cancelled) historyLoading.value = false;
  }
});
async function drawChart() {
  disposeChart();
  await nextTick();
  if (mode.value !== 'history' || !canvas.value || !line.value?.points.length) return;
  const { points, maximum, factor } = line.value;
  const styles = getComputedStyle(canvas.value);
  const color = (key) => styles.getPropertyValue(key).trim();
  chart = echarts.init(canvas.value, null, { renderer: 'svg' });
  chart.setOption({
    animation: false,
    grid: { top: 30, left: 16, right: 28, bottom: 10, containLabel: true },
    xAxis: { type: 'category', data: points.map((p) => p.day.slice(5)), axisTick: { show: false } },
    yAxis: {
      type: 'value',
      max: Number((Number(maximum) * Number(factor || 1)).toFixed(2)),
      splitLine: { lineStyle: { color: color('--border-subtle') } },
    },
    series: [
      {
        type: 'line',
        data: points.map((p) => p.value),
        symbol: 'circle',
        symbolSize: 8,
        lineStyle: { width: 3 },
        color: color('--brand'),
        areaStyle: { opacity: 0.06 },
        label: { show: true, position: 'top', color: color('--text-secondary') },
      },
    ],
  });
  observer = new ResizeObserver(() => chart?.resize());
  observer.observe(canvas.value);
}
function unload(event) {
  if (pending.value) {
    event.preventDefault();
    event.returnValue = '';
  }
}
onMounted(() => {
  load();
  window.addEventListener('beforeunload', unload);
});
onBeforeUnmount(() => {
  disposeChart();
  window.removeEventListener('beforeunload', unload);
});
defineExpose({ changedView });
</script>

<template>
  <PageTemplate title="考試與成績" :description="description" class="grades">
    <template v-if="exam && !form" #context>
      <select
        aria-label="選擇考試"
        class="exam-picker"
        :disabled="busy"
        :value="exam.id"
        @change="
          select(Number($event.target.value));
          $event.target.value = exam.id;
        "
      >
        <option v-for="e in exams" :key="e.id" :value="e.id">
          {{ e.day }}　{{ e.class_name }} · {{ e.name }}（{{ states[e.state] }}）
        </option>
      </select>
    </template>
    <template #actions>
      <button
        v-if="form"
        class="btn primary"
        type="submit"
        form="grade-editor"
        :disabled="busy || !form.class_name"
      >
        <Check />{{ form.id ? '更新規則' : '建立考試' }}
      </button>
      <button
        v-else-if="mode === 'entry' && exam?.editable && dirty"
        class="btn primary"
        :disabled="busy || !!preview.invalid"
        @click="save"
      >
        <Save />儲存草稿
      </button>
      <button
        v-else-if="mode === 'entry' && director && exam?.state === 'review' && !exam.historical"
        class="btn primary"
        :disabled="busy || !!reasonAction"
        @click="action('approve')"
      >
        <Check />核准發布
      </button>
      <button v-else-if="academic" class="btn primary" :disabled="busy" @click="configure(false)">
        <Plus />建立考試
      </button>
    </template>
    <template v-if="exam && !form" #subtabs>
      <PageTabs
        :items="tabs"
        :model-value="mode"
        :disabled="busy"
        @update:model-value="mode !== $event && emit('tab', $event)"
      />
    </template>

    <div v-if="error" ref="firstError" class="error" role="alert">{{ error }}</div>
    <fieldset :disabled="busy">
      <form
        v-if="form"
        id="grade-editor"
        class="board"
        @submit.prevent="commitExam"
        @input="formDirty = true"
        @change="formDirty = true"
      >
        <div class="rack editor-title">
          <button type="button" class="text" @click="leaveForm"><ArrowLeft /> 返回</button>
          <h2>{{ form.id ? '調整計分規則' : '建立考試' }}</h2>
        </div>
        <div class="padded">
          <div class="rack">
            <label
              >考試名稱<input
                v-model.trim="form.name"
                required
                maxlength="60"
                placeholder="例：四月月考"
                :disabled="!!form.id"
            /></label>
            <label
              >班級<select
                v-model="form.class_name"
                required
                :disabled="!!form.id"
                @change="form.items.forEach((i) => (i.teacher = ''))"
              >
                <option v-if="form.id" :value="form.class_name">{{ form.class_name }}</option>
                <option v-else v-for="g in groups" :key="g" :value="g">
                  {{ g }}（{{ db.rosters[g].length }} 人）
                </option>
              </select></label
            >
            <label>考試日期<input v-model="form.day" type="date" required :disabled="!!form.id" /></label>
            <label
              >班級排名<select v-model="form.ranking">
                <option v-for="(text, key) in ranks" :key="key" :value="key">{{ text }}</option>
              </select></label
            >
          </div>
          <p v-if="!form.id && !groups.length" class="error">請先到基礎資料建立有學生名單的班級。</p>
          <p class="fine">
            {{
              fieldLock
                ? '已有成績或歷史版本，科目和分項名稱已鎖定。'
                : '建立時固定當前班級名單。筆試、聽力可分別建立分項。'
            }}僅可指派該班該科已發布課次的任課教師，留空由教務錄入。
          </p>
          <datalist id="grade-subjects"><option v-for="s in subjects" :key="s" :value="s" /></datalist>
          <div v-for="(item, index) in form.items" :key="index" class="rule">
            <label
              >科目<input
                list="grade-subjects"
                v-model="item.subject"
                :disabled="fieldLock"
                required
                @input="item.teacher = ''"
                @change="item.label ||= item.subject"
                placeholder="選擇或輸入"
            /></label>
            <label
              >分項名稱<input
                v-model.trim="item.label"
                required
                maxlength="40"
                :disabled="fieldLock"
                placeholder="例：英語聽力"
            /></label>
            <label
              >錄入教師<select v-model="item.teacher">
                <option value="">教務錄入</option>
                <option v-for="t in teachers(item)" :key="t">{{ t }}</option>
              </select></label
            >
            <label
              >錄入滿分<input v-model="item.maximum" required type="number" min="0.01" max="9999" step="0.01"
            /></label>
            <label
              >錄入分制<select v-model="item.mode" @change="item.factor = '1'">
                <option value="raw">原始分</option>
                <option value="scaled">已折算分</option>
              </select></label
            >
            <label
              >折算係數<input
                type="number"
                min="0.0001"
                max="100"
                step="0.0001"
                required
                v-model="item.factor"
                :disabled="item.mode === 'scaled'"
            /></label>
            <div class="checkline">
              <label><input type="checkbox" v-model="item.a" /> A</label>
              <label><input type="checkbox" v-model="item.b" /> B</label>
              <button
                type="button"
                class="text"
                :disabled="fieldLock || form.items.length === 1"
                aria-label="刪除分項"
                @click="
                  form.items.splice(index, 1);
                  formDirty = true;
                "
              >
                <Trash2 />
              </button>
            </div>
          </div>
          <button
            type="button"
            class="btn"
            v-if="!fieldLock && form.items.length < 30"
            @click="
              form.items.push(newItem());
              formDirty = true;
            "
          >
            <Plus />新增分項
          </button>
          <div class="info">
            只計入明確勾選的 A、B
            分項。每項原始分乘以係數後相加，總分四捨五入至小數點後兩位。已折算分的係數固定為
            1。未勾選時僅保存單項成績。
          </div>
        </div>
      </form>

      <template v-else>
        <DataToolbar :disabled="busy">
          <template v-if="exam && mode === 'history'">
            <select
              v-if="exam.rows.length"
              aria-label="學生"
              :value="selectedStudent"
              @change="historyFor($event.target.value)"
            >
              <option v-for="r in exam.rows" :key="r.student">{{ r.student }}</option>
            </select>
            <select v-if="line" v-model="seriesIndex" aria-label="歷次分項" @change="drawChart">
              <option v-for="(s, i) in series" :key="i" :value="i">
                {{ s.label }} · {{ s.subject }} · 滿分 {{ s.maximum
                }}{{ s.mode !== 'total' ? ' × ' + s.factor : '' }}
              </option>
            </select>
          </template>
          <template v-else-if="exam">
            <select
              v-if="exam.versions.length"
              aria-label="已發布版本"
              :value="exam.historical ? exam.version : ''"
              @change="
                select(exam.id, $event.target.value);
                $event.target.value = exam.historical ? exam.version : '';
              "
            >
              <option value="">當前版本</option>
              <option v-for="item in exam.versions" :key="item.version" :value="item.version">
                V{{ item.version }} · {{ item.at }} · {{ item.approver }}
              </option>
            </select>
            <template v-if="exam.editable">
              <button class="btn" @click="showPaste = !showPaste"><ClipboardPaste />批量貼上</button>
              <button class="btn" :disabled="dirty" @click="download(true)">
                <FileSpreadsheet />下載模板
              </button>
              <button class="btn" :disabled="dirty" @click="file.click()"><Upload />匯入 Excel</button>
              <input type="file" hidden ref="file" accept=".xlsx" @change="upload" />
            </template>
          </template>
          <template #actions>
            <button class="btn" @click="load()"><RefreshCw />重新載入</button>
            <button v-if="exam && mode === 'entry'" class="btn" :disabled="dirty" @click="download(false)">
              <Download />匯出成績
            </button>
            <button
              v-if="academic && mode === 'entry' && (dirty || (exam?.state === 'review' && director))"
              class="btn"
              @click="configure(false)"
            >
              <Plus />建立考試
            </button>
          </template>
        </DataToolbar>

        <DataTableCard v-if="!exam" empty>
          <template #empty>
            <EmptyState
              :icon="BookOpenCheck"
              :title="busy ? '正在載入考試' : initialized ? '暫無可查看的考試' : '無法載入考試'"
              :description="
                academic
                  ? '選定班級和日期後，可按科目指派授課教師，設定分項、折算及排名。'
                  : user.role === 'teacher'
                    ? '教務指派後，您可在此錄入授課班級的指定分項。'
                    : '此處會列出您有權查看的考試。'
              "
            />
          </template>
        </DataTableCard>
        <DataTableCard
          v-else-if="mode === 'history'"
          :aria-busy="historyLoading"
          :empty="!line"
          sticky-first-col
        >
          <template v-if="line" #header>
            <div
              ref="canvas"
              class="chart"
              role="img"
              :aria-label="selectedStudent + ' ' + line.label + ' 歷次折算成績'"
            ></div>
          </template>
          <template #empty>
            <EmptyState
              :icon="ChartIcon"
              :title="
                !exam.rows.length
                  ? '本場考試尚無學生名單'
                  : historyLoading
                    ? '正在載入歷次學情'
                    : error
                      ? '無法載入歷次學情'
                      : '該生尚無已發布成績'
              "
            />
          </template>
          <table class="records">
            <thead>
              <tr>
                <th>日期</th>
                <th>考試</th>
                <th>版本</th>
                <th>錄入值</th>
                <th>計分結果</th>
                <th>班排名</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="p in line.points" :key="p.id">
                <td>{{ p.day }}</td>
                <td>{{ p.name }}</td>
                <td>V{{ p.version }}</td>
                <td>{{ p.raw ?? '—' }}</td>
                <td>{{ p.value ?? '—' }}</td>
                <td>{{ p.rank ?? '—' }}</td>
              </tr>
            </tbody>
          </table>
        </DataTableCard>

        <DataTableCard v-else class="marks" :empty="!exam.rows.length" sticky-first-col>
          <template #header>
            <h2>{{ exam.name }}</h2>
            <span class="badge" :class="exam.state">
              {{ exam.historical ? '歷史版本' : states[exam.state] }} · V{{ exam.version }}
            </span>
            <span class="fine"
              >{{ exam.rows.length }} 人　已錄入 {{ scoreCount - missing }} / {{ scoreCount }} 格</span
            >
            <div class="spacer"></div>
            <button v-if="exam.editable && academic" class="btn" @click="configure(true)">
              <Settings2 />計分規則
            </button>
            <button
              v-if="!exam.historical && academic && exam.state === 'draft'"
              class="btn"
              :disabled="dirty || missing > 0 || !exam.rows.length"
              @click="action('submit')"
            >
              送交審核<ArrowRight />
            </button>
            <button
              v-if="!exam.historical && director && exam.state === 'review'"
              class="btn"
              :disabled="!!reasonAction"
              @click="action('return')"
            >
              退回修正
            </button>
            <button
              v-if="!exam.historical && academic && exam.state === 'published'"
              class="btn"
              :disabled="!!reasonAction"
              @click="action('reopen')"
            >
              開啟修訂
            </button>
            <div class="tools">
              <span class="warn" v-if="dirty">
                {{
                  exam.totals.length
                    ? '未儲存預覽，儲存後更新' + (exam.ranking === 'none' ? '總分' : '排名')
                    : '變更尚未儲存，請核對後儲存草稿'
                }}
              </span>
              <span v-else-if="exam.approved_by" class="fine">核准人　{{ exam.approved_by }}</span>
              <span class="fine" v-else-if="exam.editable">可填 0、98A+↑ 或「缺考」。空白為未錄入。</span>
              <div v-if="preview.invalid" class="error validation" role="status">
                {{ preview.invalid }} 格成績有誤，請修正後再儲存。
                <button class="text" @click="firstInvalid">前往第一個錯誤</button>
              </div>
              <p v-if="exam.editable && exam.rows.length" class="fine">
                按 Enter 或 ↓ 錄入下一位學生，按 ↑ 回到上一位。
              </p>
              <p class="fine" v-if="exam.totals.length">
                {{ exam.state === 'published' ? '正式成績' : '試算，未發布' }} · {{ ranks[exam.ranking] }}。
                計入項若有缺考或未錄入，該總分及名次留空。排名以本班總分為準。
              </p>
              <div class="info" v-if="exam.reason">修訂紀錄　{{ exam.reason }}</div>
              <form v-if="reasonAction" class="rack" @submit.prevent="action(reasonAction)">
                <input
                  class="reason"
                  required
                  v-model.trim="reason"
                  maxlength="200"
                  :placeholder="labels[reasonAction] + '原因'"
                />
                <button class="btn">確認{{ labels[reasonAction] }}</button>
                <button
                  class="btn"
                  type="button"
                  @click="
                    reasonAction = '';
                    reason = '';
                  "
                >
                  取消
                </button>
              </form>
              <div v-if="showPaste" class="paste">
                <div class="rack">
                  <select v-model="pasteKey" aria-label="貼上分項">
                    <option value="">按表頭順序貼上全部分項</option>
                    <option v-for="i in exam.items" :key="i.id" :value="i.id">{{ i.label }}</option>
                  </select>
                  <span class="fine"
                    >第一欄為學生姓名，後接分數，不含標題。貼上與 Excel 匯入均會跳過空白格。</span
                  >
                </div>
                <textarea v-model="paste" rows="4" placeholder="從 Excel 複製姓名及分數，貼在這裡"></textarea>
                <div class="rack">
                  <button class="btn" @click="applyPaste">套用至草稿</button>
                  <button
                    class="btn"
                    @click="
                      showPaste = false;
                      paste = '';
                    "
                  >
                    <X />取消
                  </button>
                </div>
              </div>
            </div>
          </template>
          <template #empty>
            <EmptyState :icon="BookOpenCheck" title="本場考試尚無學生名單" />
          </template>
          <table ref="marks" class="records">
            <thead>
              <tr>
                <th>學生</th>
                <th v-for="i in exam.items" :key="i.id">
                  {{ i.label }}
                  <small
                    >{{ i.mode === 'raw' ? '原始' : '已折算' }} {{ i.maximum }} × {{ i.factor }}
                    {{ i.a ? 'A' : '' }}{{ i.b ? 'B' : '' }}</small
                  >
                  <small>{{ i.subject }} · {{ i.teacher || '教務' }}</small>
                </th>
                <th v-for="t in exam.totals" :key="t.key">
                  {{ t.key.toUpperCase() }} 總分{{ exam.ranking !== 'none' ? ' ／ 班排名' : '' }}
                  <small>滿分 {{ t.maximum }}</small>
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(r, rowIndex) in exam.rows" :key="r.student">
                <td>
                  <button class="text" title="查看歷次學情" @click="historyFor(r.student)">
                    {{ r.student }}
                  </button>
                </td>
                <td v-for="(i, columnIndex) in exam.items" :key="i.id">
                  <input
                    v-if="exam.editable"
                    :aria-label="r.student + ' ' + i.label"
                    :data-row="rowIndex"
                    :data-col="columnIndex"
                    :aria-invalid="!!preview.rows[rowIndex].errors[i.id]"
                    :aria-describedby="
                      preview.rows[rowIndex].errors[i.id] ? 'mark-' + rowIndex + '-' + columnIndex : undefined
                    "
                    autocomplete="off"
                    v-model="r.values[i.id]"
                    maxlength="30"
                    @input="dirty = true"
                    @keydown="moveMark($event, rowIndex, columnIndex)"
                    placeholder="待錄入"
                  />
                  <span v-else>{{ r.values[i.id] || '—' }}</span>
                  <small
                    v-if="preview.rows[rowIndex].errors[i.id]"
                    :id="'mark-' + rowIndex + '-' + columnIndex"
                    class="mark-error"
                    >{{ preview.rows[rowIndex].errors[i.id] }}</small
                  >
                </td>
                <td v-for="t in exam.totals" :key="t.key">
                  <strong :class="{ estimated: dirty }">
                    {{ (dirty ? preview.rows[rowIndex].totals[t.key] : r[t.key]) ?? '—' }}
                  </strong>
                  <span class="fine" v-if="exam.ranking !== 'none' && !dirty">
                    ／ {{ r[t.key + '_rank'] ?? '—' }}
                  </span>
                </td>
              </tr>
            </tbody>
          </table>
        </DataTableCard>
      </template>
    </fieldset>
  </PageTemplate>
</template>

<style scoped>
fieldset {
  margin: 0;
  border: 0;
  padding: 0;
  min-inline-size: 0;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-4, 16px);
}
h2 {
  font-size: 17px;
  line-height: 1.45;
  margin: 0;
}
.editor-title {
  padding: 16px 20px;
  border-bottom: 1px solid var(--border-subtle);
}
.padded {
  padding: 18px 20px 22px;
}
.info {
  margin-top: 14px;
}
.checkline {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}
.fine,
small {
  font-size: 13px;
  font-weight: 400;
  color: var(--text-muted);
  line-height: 1.6;
}
small {
  display: block;
  font-size: 12px;
}
.warn {
  font-size: 13px;
  color: var(--warning);
}
input:not([type='checkbox']):not([hidden]),
textarea,
select {
  min-width: 0;
  max-width: 100%;
  width: auto;
  line-height: 1.45;
  height: 36px;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  padding: 6px 9px;
  color: var(--text-primary);
}
select {
  max-width: min(100%, 420px);
}
input:disabled,
select:disabled {
  opacity: 0.74;
}
textarea {
  display: block;
  resize: vertical;
  min-height: 104px;
  width: 100%;
  margin: 10px 0;
}
label {
  display: flex;
  flex-direction: column;
  font-weight: 600;
  color: var(--text-secondary);
  font-size: 13px;
  gap: 5px;
  min-width: 0;
}
.padded .rack > label {
  flex: 1 1 150px;
}
.rule {
  display: grid;
  grid-template-columns:
    minmax(90px, 1fr) minmax(110px, 1.25fr) minmax(114px, 1.1fr)
    minmax(78px, 0.7fr) minmax(100px, 0.85fr) minmax(90px, 0.75fr) 130px;
  gap: 10px;
  align-items: end;
  margin-bottom: 14px;
  border-top: 1px solid var(--border-subtle);
  padding-top: 14px;
}
.checkline {
  min-height: 36px;
  justify-content: space-between;
  gap: 5px;
}
.checkline label {
  align-items: center;
  flex-direction: row;
  cursor: pointer;
}
[type='checkbox'] {
  width: 16px;
  height: 16px;
  accent-color: var(--brand);
  margin: 0;
}
.badge {
  font-weight: 600;
  color: var(--draft);
  font-size: 12px;
  background: var(--draft-bg);
  padding: 4px 9px;
  border-radius: var(--radius-sm);
}
.badge.review {
  background: var(--warning-bg);
  color: var(--warning);
}
.badge.published {
  background: var(--success-bg);
  color: var(--success);
}
.tools {
  flex-basis: 100%;
  min-width: 0;
}
.tools p {
  margin: 6px 0 1px 3px;
}
.tools form {
  margin: 12px 0 6px;
}
.reason {
  flex: 1 1 230px;
}
.paste {
  margin: 12px 0;
}
.chart :deep(svg) {
  width: 100%;
  height: 100%;
  stroke-width: initial;
}
.chart {
  width: 100%;
  height: 255px;
}
.marks :deep(.scroll) {
  scroll-padding: 90px 12px 12px 130px;
}
.marks table {
  min-width: 100%;
  width: max-content;
}
.marks th,
.marks td {
  padding: 8px 16px;
  min-width: 136px;
}
.marks tr :is(td, th):first-child {
  min-width: 114px;
}
.marks td:first-child .text {
  max-width: min(210px, 35vw);
  white-space: normal;
  text-align: left;
}
.marks td input:not([hidden]):not([type='checkbox']) {
  width: 116px;
}
.marks input::placeholder {
  color: var(--text-muted);
}
.marks td input[aria-invalid='true'] {
  border-color: var(--danger);
  outline-color: var(--danger);
  background: var(--danger-bg);
}
.mark-error {
  width: 116px;
  margin-top: 4px;
  color: var(--danger);
  line-height: 1.4;
  white-space: normal;
}
.validation {
  margin-top: 8px;
}
.validation button {
  color: inherit;
  text-decoration: underline;
}
.estimated {
  color: var(--text-muted);
  font-weight: 500;
}
@media (max-width: 1140px) {
  .rule {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}
@media (max-width: 680px) {
  .editor-title,
  .padded {
    padding: 12px;
  }
  .rule {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .rule .checkline {
    grid-column: span 2;
    justify-content: flex-start;
    gap: 16px;
  }
  .exam-picker {
    width: 100%;
  }
  .marks td,
  .marks th {
    padding: 8px 11px;
    min-width: 120px;
  }
  .marks tr :is(td, th):first-child {
    min-width: 88px;
  }
  .marks td input:not([hidden]):not([type='checkbox']) {
    width: 96px;
  }
  .marks :deep(.scroll) {
    scroll-padding-left: 100px;
  }
  .mark-error {
    width: 96px;
  }
  input,
  select,
  textarea {
    font-size: 16px;
  }
}
</style>
