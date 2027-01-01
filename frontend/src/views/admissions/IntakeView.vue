<script setup>
import { ref, computed, watch, onMounted } from 'vue';
import { Plus, RefreshCw, Search, ChevronLeft, CalendarClock, PhoneCall,
  ArrowUpRight, ClipboardList, MessageSquare, CalendarCheck, MapPin, FileSignature, GraduationCap,
  ChartNoAxesCombined, Inbox } from 'lucide-vue-next';
import PageTemplate from '../../components/layout/PageTemplate.vue';
import { today } from '../../utils/date.js';
import { stages, filterCases, due, timeLabel, visiting, groupReport } from './model.js';
import CaseDetail from './CaseDetail.vue';
import IntakeDialog from './IntakeDialog.vue';
import WebInbox from './WebInbox.vue';

const p = defineProps({ api:Function,user:Object,toast:Function,tab:String,caseId:Number,webTodo:Object });
const inbox = computed(() => p.tab === 'inbox');
const webBox = ref(null);
const emit = defineEmits(['go','change','refresh','focus','link','dispatch']);
const db = ref({items:[],owners:[],classes:[],students:[],subjects:[]});
const loading = ref(false), error = ref(''), action = ref(''), detail = ref(null), reading = ref(false);
const detailError = ref(''), todayKey = ref(today()), draftCase = ref(null);
const query = ref(''), track = ref(''), owner = ref(''), year = ref(''), groupBy = ref('week');
const narrow = window.matchMedia('(max-width: 860px)');
const report = computed(() => p.tab === 'report');
const editable = p.user.role !== 'director';
const stageIcons = {new: MessageSquare, following:PhoneCall, booked:CalendarClock, visited:MapPin,
  signed:FileSignature, enrolled:GraduationCap};
const stageKeys = Object.keys(stageIcons);
const options = {all:'全部記錄',due:'到期待跟進',visits:'今日及逾期預約',closed:'已結案'};
const years = computed(() => [...new Set(db.value.items.map(r => r.exam_year))].sort((a,b)=>b-a));
const baseRows = computed(() => filterCases(db.value.items,{
  query:query.value,track:track.value,owner:owner.value,year:year.value,tab:'all'},todayKey.value));
const totals = computed(() => {
  const counts = {all:baseRows.value.length,due:0,visits:0};
  for (const row of baseRows.value) {
    counts[row.stage] = (counts[row.stage] || 0) + 1;
    if (due(row,todayKey.value)) counts.due++;
    if (visiting(row,todayKey.value)) counts.visits++;
  }
  return counts;
});
const rows = computed(() => {
  const list = filterCases(baseRows.value,{tab:p.tab,query:''},todayKey.value);
  if (p.tab === 'due') list.sort((a,b)=>a.next_day.localeCompare(b.next_day));
  if (p.tab === 'visits') list.sort((a,b)=>a.appointment.localeCompare(b.appointment));
  return list;
});
const grouped = computed(() => groupReport(baseRows.value, groupBy.value));
const selected = computed(() => {
  if (report.value || inbox.value) return null;
  if (p.caseId) return rows.value.find(x => x.id === p.caseId) || null;
  return rows.value[0] || null;
});
watch([query, track, owner, year], () => {
  if (!action.value && p.caseId && !selected.value) emit('change',p.tab,null);
});
const contact = key => db.value.owners.find(x=>x.username === key)?.display_name || key;
function filtersOff() { query.value = track.value = year.value = owner.value = ''; }
function reset() { filtersOff(); emit('change','all',null); }
function selectTab(tab) { emit('change',tab,null); }
function selectRow(id) { emit('change',p.tab,id); if(narrow.matches) window.scrollTo(0,0); }
function open(name) {
  draftCase.value = name === 'create' ? null : detail.value;
  action.value = name;
}
let seq = 0;
async function readDetail(id) {
  const turn = ++seq;
  detailError.value = '';
  detail.value = null;
  reading.value = !!id;
  if (!id) return;
  try {
    const data = await p.api('admissions/'+id);
    if (turn === seq) detail.value = data;
  } catch (e) { if (turn === seq) detailError.value = e.message; }
  finally { if (turn === seq) reading.value = false; }
}
watch(() => selected.value?.id, id => {
  if (id !== detail.value?.item.id || reading.value) readDetail(id);
});
async function load(fresh = true) {
  if (loading.value) return;
  error.value = '';
  loading.value = true;
  todayKey.value = today();
  try {
    const data = await p.api('admissions');
    const old = selected.value?.id;
    db.value = data;
    if (fresh && old && old === selected.value?.id) await readDetail(old);
  } catch (e) { error.value = e.message; }
  finally { loading.value = false; }
}
function saved(result, message) {
  action.value = '';
  ++seq;
  detail.value = result;
  reading.value = false;
  detailError.value = '';
  const item = result.item;
  filtersOff();
  db.value.items = [item, ...db.value.items.filter(x=>x.id !== item.id)];
  emit('change','all',item.id);
  emit('refresh');
  p.toast(message);
  load(false);
}
function original(id) {
  action.value = '';
  filtersOff();
  emit('change','all',id);
  load();
}
const detailMode = computed(() => !!p.caseId && !!selected.value);
const free = () => !action.value && webBox.value?.changedView() !== false;
defineExpose({changedView:free});
function refreshAll() {
  load();
  webBox.value?.load();
  emit('refresh');
}
watch(() => p.webTodo?.unread, () => {
  if (free()) {
    load();
    webBox.value?.load();
  }
});
onMounted(load);
</script>

<template>
  <PageTemplate title="招生接待" description="按考生與考試屆別建檔，從家長諮詢跟進至正式入學。">
    <template #actions>
      <button class="btn icon" aria-label="重新整理招生記錄" :disabled="loading" @click="refreshAll"><RefreshCw :class="{spin:loading}"/></button>
      <button v-if="editable" class="btn primary" :disabled="loading" @click="open('create')"><Plus/>新增諮詢</button>
    </template>
    <template #context>
      <div class="switch">
        <button :aria-pressed="!report && !inbox" @click="selectTab('all')"><ClipboardList/>接待清單</button>
        <button :aria-pressed="inbox" @click="selectTab('inbox')"><Inbox/>官網收件<b v-if="webTodo?.unread">{{webTodo.unread}}</b></button>
        <button :aria-pressed="report" @click="selectTab('report')"><ChartNoAxesCombined/>招生統計</button>
      </div>
    </template>
    <div v-if="error" role="alert" class="error">{{ error }} <button class="btn" @click="load()">重試</button></div>
    <div class="intake" :class="{focused:detailMode}">
      <WebInbox v-if="inbox" ref="webBox" :db="db" :api="api" :user="user" :toast="toast"
        @view="original" @refresh="emit('refresh')" @report="emit('go','campaign','report')"/>
      <template v-else>
      <section aria-label="按階段篩選" class="stages">
        <button v-for="key in stageKeys" :key="key" :class="key" :aria-pressed="tab === key" @click="selectTab(tab===key?'all':key)">
          <span class="phase"><component :is="stageIcons[key]" />{{ stages[key] }}</span>
          <strong>{{ totals[key] || 0 }}</strong>
        </button>
      </section>
      <div class="filters">
        <label class="lookup"><Search/><input v-model="query" type="search" aria-label="搜尋招生記錄" placeholder="考生、家長、電話、班型或編號" /></label>
        <select v-model="year" aria-label="考試屆別篩選"><option value="">全部屆別</option><option v-for="y in years" :key="y" :value="y">{{ y }} 屆</option></select>
        <select v-model="track" aria-label="考試類別篩選"><option value="">中考與高考</option><option>中考</option><option>高考</option></select>
        <select v-model="owner" aria-label="負責人篩選"><option value="">全部負責人</option><option v-for="u in db.owners" :key="u.username" :value="u.username">{{u.display_name}}</option></select>
        <button v-if="query || owner || year || track" class="action" @click="filtersOff">清除篩選</button>
        <div class="spacer"></div>
        <button class="action" @click="emit('go','campaign','report')">渠道轉化<ArrowUpRight/></button>
        <button class="action" @click="emit('go','admissions')">招生工具<ArrowUpRight/></button>
      </div>
      <section v-if="report" class="paper metrics">
        <div class="report-top">
          <div><h2>從諮詢到入學</h2><p>共 {{ baseRows.length }} 筆報讀記錄。每人每屆按一筆記錄統計，多次到訪或多份合同只計一次。</p></div>
          <select aria-label="統計分組" v-model="groupBy"><option value="week">首次諮詢週</option><option value="source">諮詢來源</option><option value="owner">負責人</option><option value="program">意向班型</option></select>
        </div>
        <div class="report-scroll">
          <table>
        <thead><tr><th>{{ {week:'首次諮詢週（週一）',source:'諮詢來源',owner:'負責人',program:'意向班型'}[groupBy] }}</th>
              <th>諮詢</th><th>到訪</th><th>簽約</th><th>其中直接簽約</th><th>已入學</th><th>已結案</th><th>入學率</th></tr></thead>
            <tbody><tr v-for="line in grouped" :key="line.label">
              <th>{{groupBy==='owner'?contact(line.label):line.label}}</th>
              <td>{{line.total}}</td><td>{{line.visited}}</td><td>{{line.signed}}</td><td>{{line.direct}}</td>
              <td>{{line.enrolled}}</td><td>{{line.closed}}</td><td>{{(100*line.enrolled/line.total).toFixed(1)}}%</td>
            </tr></tbody>
          </table>
        </div>
        <p>{{grouped.length ? '入學率按已辦入學人數除以諮詢人數計算。簽約含未到訪直接簽約，已入學不扣後續退班。' : '沒有符合篩選條件的記錄。'}}</p>
      </section>
      <div v-else class="split">
        <section class="panel leads">
          <div class="queue">
            <div class="queue-top">
              <b>{{ stages[tab] || options[tab] }} <span>{{ rows.length }}</span></b>
              <button class="action" v-if="tab !== 'all'" @click="selectTab('all')">全部記錄</button>
            </div>
            <div class="scope">
              <button v-for="key in ['due','visits','closed']" :key="key" :aria-pressed="key===tab" @click="selectTab(tab===key?'all':key)">
                {{ {due:'待跟進',visits:'待到訪',closed:'已結案'}[key] }} {{ totals[key] || 0 }}
              </button>
            </div>
          </div>
          <div class="list">
            <button v-for="item in rows" :key="item.id" class="record" :aria-pressed="selected?.id === item.id" @click="selectRow(item.id)">
              <span class="line"><strong>{{ item.name }}</strong><small :class="item.stage">{{ stages[item.stage] }}</small></span>
              <span class="meta">{{ item.exam_year }} 屆{{ item.track }} · {{ item.program || '班型待定' }}</span>
              <span class="line bottom"><span>{{ contact(item.owner) }}</span>
                <span v-if="item.appointment" :class="{urgent:visiting(item,todayKey)}">預約 {{ timeLabel(item.appointment).slice(5) }}</span>
                <span v-else-if="item.next_day" :class="{urgent:due(item,todayKey)}">{{ item.next_day.slice(5) }} 跟進</span>
                <span v-else>{{ item.first_day.slice(5) }} 首詢</span>
              </span>
            </button>
            <div v-if="!rows.length" class="blank"><Inbox/><p>{{loading?'正在讀取…':'暫無符合的記錄'}}</p>
              <button v-if="db.items.length" class="action" @click="reset">查看全部</button>
            </div>
          </div>
        </section>
        <section class="panel customer">
          <button v-if="detailMode" class="back action" @click="selectTab(tab)"><ChevronLeft/>返回清單</button>
          <div v-if="reading" class="blank">正在讀取報讀檔案…</div>
          <div v-else-if="detailError" class="error">{{ detailError }} <button class="btn" @click="load()">重試</button></div>
          <CaseDetail v-else-if="detail && selected?.id===detail.item.id" :key="detail.item.id" :detail="detail"
             :user="user" :contact="contact" :busy="loading" @open="open" @link="(...args)=>emit('link',...args)"
             @dispatch="name=>emit('dispatch',name)" @focus="(...args)=>emit('focus',...args)"/>
          <div v-else class="blank"><MessageSquare/><h3>{{loading?'讀取中…':caseId?'這筆諮詢已不在目前清單中':'選擇一筆諮詢以查看詳情'}}</h3>
            <button v-if="caseId && !loading" class="btn" @click="reset">查看全部</button>
            <button v-else-if="editable && !loading" class="btn" @click="open('create')"><Plus/>新增諮詢</button></div>
        </section>
      </div>
      </template>
      <IntakeDialog v-if="action" :action="action" :detail="draftCase" :db="db" :api="api" :user="user"
        @close="action=''" @saved="saved" @original="original"/>
    </div>
  </PageTemplate>
</template>

<style scoped>
.intake {--gap:16px;display:grid;gap:var(--gap);min-width:0;grid-template-columns:minmax(0,1fr)}
.switch,.phase,.filters,.queue-top,.line,.report-top,.scope,.lookup {display:flex;align-items:center}
.switch {padding:4px;background:var(--bg-track);gap:3px;border-radius:10px}
.switch button {font-size:13px;border-radius:7px;min-height:32px;padding:0 12px;color:var(--text-secondary)}
.switch button[aria-pressed=true] {color:var(--brand);background:white;font-weight:650;box-shadow:var(--shadow-card)}
.switch b {background:var(--brand);color:white;border-radius:15px;padding:1px 6px;font-size:11px}
@media(max-width:550px){.switch button {padding:0 6px;gap:3px}.switch svg {display:none}}
.stages {display:grid;grid-template-columns:repeat(6,minmax(0,1fr));background:white;border:1px solid var(--border-subtle);border-radius:14px;padding:8px}
.new {--accent:#3468c8;--pale:#eaf1ff}
.following {--accent:#8e590a;--pale:#fff4dc}
.booked {--accent:#7353b5;--pale:#f1ecff}
.visited {--accent:#166e8b;--pale:#e4f4fa}
.signed {--accent:#b45231;--pale:#ffede5}
.enrolled {--accent:#08765d;--pale:#def6ef}
.closed {--accent:#60718a;--pale:#eef1f5}
.stages button {justify-content:space-between;padding:17px clamp(9px,1.4vw,25px);border-radius:10px;border:1px solid transparent}
.stages button:hover,.stages button[aria-pressed=true] {background:var(--pale)}
.stages button[aria-pressed=true] {border-color:var(--accent)}
.phase {gap:8px;font-size:14px;font-weight:600}
.phase svg {color:var(--accent);width:19px;height:19px}
.stages strong {font-size:23px;line-height:1.2;font-variant-numeric:tabular-nums}
.filters {gap:10px;flex-wrap:wrap}
.lookup,select {border:1px solid var(--border-strong);border-radius:9px;min-height:38px;padding:0 11px;background:white;font-size:13px}
.lookup {gap:8px;width:min(310px,100%);color:var(--text-muted)}
.lookup:focus-within {outline:2px solid var(--focus-ring)}
.lookup input {border:none;width:100%;outline:none;font-size:13px;min-width:0}
.action {color:var(--brand);font-size:13px;gap:4px;min-height:32px}
.action:hover {text-decoration:underline}
.action svg {width:15px;height:15px}
.split {display:grid;grid-template-columns:minmax(306px,31%) minmax(0,1fr);gap:var(--gap);align-items:start}
.panel {border-radius:15px;background:white;border:1px solid var(--border-subtle);box-shadow:var(--shadow-card);min-width:0;overflow:hidden}
.customer {padding:clamp(18px,1.8vw,30px)}
.queue {padding:15px 17px 14px;border-bottom:1px solid var(--border-subtle)}
.queue-top,.line,.report-top {justify-content:space-between;gap:8px}
.queue-top {min-height:32px;margin-bottom:10px}
.queue-top b {font-size:16px}
.queue-top b span {font-size:13px;color:var(--text-muted);padding-left:5px}
.scope {gap:6px;flex-wrap:wrap}
.scope button {background:var(--bg-subtle);border-radius:7px;padding:5px 9px;color:var(--text-secondary);font-size:12px}
.scope button:hover,.scope [aria-pressed=true] {background:var(--brand-bg);color:var(--brand)}
.list {max-height:max(430px,calc(100dvh - 455px));overflow:auto;scrollbar-width:thin}
.record {width:100%;display:grid;grid-template-columns:minmax(0,1fr);gap:6px;text-align:left;white-space:normal;padding:15px 18px;border-bottom:1px solid var(--border-subtle)}
.record:last-child {border-bottom:0}
.record:hover {background:var(--bg-subtle)}
.record[aria-pressed=true] {background:#f0f5ff;box-shadow:inset 3px 0 var(--brand)}
.record strong {font-size:16px;overflow-wrap:anywhere}
.record small {font-size:12px;color:var(--accent);background:var(--pale);padding:2px 9px;border-radius:6px;flex:none}
.meta,.bottom {overflow-wrap:anywhere;font-size:13px;color:var(--text-secondary)}
.bottom {font-size:12px;color:var(--text-muted);flex-wrap:wrap}
.urgent {color:var(--warning);font-weight:600}
.blank {min-height:210px;display:grid;place-content:center;justify-items:center;gap:12px;color:var(--text-muted);text-align:center}
.blank svg {width:27px;height:27px}
.blank .btn svg {width:16px;height:16px}
.back {display:none}
.metrics {padding:24px}
.metrics p {color:var(--text-muted);font-size:13px;margin-top:7px}
.report-scroll {overflow:auto;margin:20px 0}
.report-scroll table {width:100%;text-align:right;border-collapse:collapse;min-width:690px}
.report-scroll :is(th,td) {padding:12px 14px;border-bottom:1px solid var(--border-subtle);white-space:nowrap;text-align:right}
.report-scroll th:first-child {text-align:left}
.report-scroll thead th {background:var(--bg-subtle);font-size:13px}
@media(max-width:1230px){.stages button{padding:13px 9px}.phase{font-size:13px;gap:5px}.phase svg{width:16px}.stages strong{font-size:21px}}
@media(max-width:860px){
  .intake {--gap:12px}
  .split {display:block}
  .intake:not(.focused) .customer,.focused .leads,.focused .filters,.focused .stages {display:none}
  .back {display:inline-flex;margin-bottom:10px}
  .list {max-height:none}
  .record[aria-pressed=true] {box-shadow:none;background:white}
  .stages {grid-template-columns:repeat(3,1fr);padding:5px}
  .lookup {width:100%}
  .filters {gap:7px}
  .filters select {flex:1 1 90px;min-width:0;padding:0 6px}
  .report-top {align-items:start;flex-direction:column}
  .metrics {padding:16px}
}
@media(max-width:440px){.phase svg {display:none}.stages button {padding:11px 7px}.stages strong {font-size:19px}}
</style>
