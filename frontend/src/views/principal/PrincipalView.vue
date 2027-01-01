<script setup>
import { computed, ref, watch } from 'vue';
import { ArrowUpRight, BookOpen, Boxes, CalendarDays, ChartPie, CheckCheck, ChevronRight,
  ContactRound, Download, FileSignature, GraduationCap, Inbox, LayoutGrid, RefreshCw, UsersRound, Wallet } from 'lucide-vue-next';
import PageTemplate from '../../components/layout/PageTemplate.vue';
import PageTabs from '../../components/layout/PageTabs.vue';
import { today, mon } from '../../utils/date.js';
import { downloadCsv } from '../../utils/export.js';
import { useVisibleRefresh } from '../../utils/useVisibleRefresh.js';
import { dateError, money, percent, presets, sheet, span } from './report.js';
import TrendPanel from './TrendPanel.vue';
import DetailPanels from './DetailPanels.vue';

const props=defineProps({ api:Function, toast:Function, start:String, end:String, tab:String });
const emit=defineEmits(['change','range','open']);
const tabs=[
  {key:'summary',label:'經營概覽',icon:LayoutGrid},
  {key:'growth',label:'招生與宣傳',icon:ChartPie},
  {key:'operations',label:'教務與倉庫',icon:BookOpen},
  {key:'cash',label:'財務收支',icon:Wallet},
];
const report=ref(null), loading=ref(false), error=ref('');
const from=ref(''), to=ref(''), currentDay=ref(today());
const periods=computed(()=>presets(currentDay.value));
const preferred=ref('');
const chosen=computed(()=>{
  const choices=periods.value.filter(([,s,e])=>s===from.value && e===to.value);
  return choices.some(([label])=>label===preferred.value)?preferred.value:choices[0]?.[0];
});
const invalid=computed(()=>dateError(from.value,to.value,currentDay.value));
const changed=computed(()=>from.value!==report.value?.period.start || to.value!==report.value?.period.end);
const p=computed(()=>report.value?.period);
const school=computed(()=>report.value?.school?.name || '全校');
const a=computed(()=>report.value?.admissions);
const o=computed(()=>report.value?.outreach);
const e=computed(()=>report.value?.education);
const w=computed(()=>report.value?.warehouse);
const f=computed(()=>report.value?.finance);
let sequence=0;
const stale=ref(false);
async function load(quiet=false) {
  const id=++sequence;
  error.value='';
  loading.value=!quiet;
  const params=props.start && props.end ? '?'+new URLSearchParams({start:props.start,end:props.end}) : '';
  try {
    const data=await props.api('principal/overview'+params);
    if (id!==sequence) return;
    stale.value=false;
    // A date edit may have begun while this background request was in flight.
    const editing=quiet && changed.value;
    report.value=data;
    currentDay.value=data.period.today;
    if (!editing) {
      from.value=data.period.start;
      to.value=data.period.end;
    }
  } catch (exc) {
    if(id===sequence) {
      if (quiet) stale.value=true;
      else error.value=exc.message;
    }
  } finally { if(id===sequence) loading.value=false; }
}
useVisibleRefresh(() => {
  if (report.value && !loading.value && !error.value && !changed.value) return load(true);
});
watch(()=>[props.start,props.end],()=>{
  const [,start,end]=presets(today())[3];
  from.value=props.start||start;
  to.value=props.end||end;
  load();
},{immediate:true});
function apply(start,end,label='') {
  if (dateError(start,end,currentDay.value)) return;
  preferred.value=label;
  if (start===props.start && end===props.end) load();
  else emit('range',start,end);
}
function open(page,tab,options={}) {
  emit('open',page,tab,options);
}
function change(tab) {
  emit('change',tab);
  window.scrollTo(0,0);
}
function exportData() {
  const period=p.value;
  downloadCsv(sheet(report.value),'校長經營看板-'+period.start+'-'+period.end+'.csv');
  props.toast('已匯出四個分頁的彙總與每日數據');
}
const kpis=computed(()=>{
  const { current:now,previous:prev }=a.value;
  return [
    {title:'新增首詢',icon:ContactRound,tone:'blue',value:now.count,delta:now.count-prev.count,
      meta:'官網建檔 '+o.value.cohort.count+' 人',target:'growth'},
    {title:'首次簽約',icon:FileSignature,tone:'purple',value:now.signed,delta:now.signed-prev.signed,
      meta:'新簽及追加 '+money(now.amount)+' 元',target:'growth'},
    {title:'完成入學',icon:GraduationCap,tone:'green',value:now.enrolled,delta:now.enrolled-prev.enrolled,
      meta:'目前在讀 '+e.value.students+' 人',target:'operations'},
    {title:'學費淨收',icon:Wallet,tone:'orange',value:money(f.value.net),delta:f.value.net-f.value.previous.net,
      meta:'實退 '+money(f.value.refunded)+' 元',target:'cash',cash:true},
  ];
});
const snapshot=computed(()=>[
  ['官網提交',o.value.submitted+' 筆','首詢建檔 '+o.value.cohort.count+' 人',Inbox,'growth'],
  ['已點名出席率',percent(e.value.attended,e.value.marked),'已點 '+e.value.marked+' / 應到 '+e.value.expected+' 人次',UsersRound,'operations'],
  ['已核准實授',e.value.approved+' 節','已發佈 '+e.value.published+' 節',BookOpen,'operations'],
  ['班級待發',w.value.remaining+' 份','庫存缺口 '+w.value.shortage+' 份',Boxes,'operations'],
  ['合同未收',money(f.value.outstanding)+' 元',f.value.outstanding_contracts+' 份合同',Wallet,'cash'],
]);
const attention=computed(()=>{
  const todo=a.value.todo;
  return [
    ['官網待處理',todo.unread,'筆','intake','inbox',todo.review?'含待核對 '+todo.review+' 筆':''],
    ['到期待跟進',todo.due,'人','intake','due'],
    ['今日及逾期到訪',todo.visits,'人','intake','visits'],
    ['已簽待入學',todo.signed,'人','intake','signed'],
    ['退費待審',f.value.pending_refunds,'筆','finance-tuition','refunds'],
    ['已批待退款',f.value.approved_refunds,'筆','finance-tuition','refunds'],
    ['低庫存',w.value.low,'種','warehouse','low'],
    ['班級待發',w.value.remaining,'份','warehouse','dispatch'],
  ].filter(r=>r[1]>0);
});
const teachingTasks=computed(()=>[
  ['已下課未交實授',e.value.due,'節','attendance','roll'],
  ['待覆核實授',e.value.submitted,'節','attendance','roll'],
  ['缺勤未跟進',e.value.missing,'人次','attendance','follow'],
].filter(r=>r[1]>0));
</script>

<template>
  <PageTemplate title="校長經營看板" class="principal">
    <template #header>
      <h1>校長經營看板</h1>
      <p v-if="p" class="page-desc">{{school}} · {{span(p.start,p.end)}} · <span class="stamp">{{p.updated.slice(0,16).replace('T',' ')}} 更新</span></p>
    </template>
    <template #actions>
      <button class="btn icon" aria-label="更新經營看板" title="更新經營看板" :disabled="loading" @click="load()"><RefreshCw :class="{spin:loading}"/></button>
      <button class="btn primary" :disabled="loading || changed || stale || !!error || !report" @click="exportData"><Download/>匯出 CSV</button>
    </template>
    <template #context>
      <div class="preset">
        <button v-for="[label,start,end] in periods" :key="label" :aria-pressed="chosen===label" @click="apply(start,end,label)">{{label}}</button>
      </div>
    </template>
    <template #subtabs>
      <PageTabs :items="tabs" :model-value="tab" @update:model-value="change"/>
    </template>
    <div class="report-body">
      <div class="dates">
        <form @submit.prevent="apply(from,to)">
          <CalendarDays/>
          <input v-model="from" type="date" min="2001-01-01" :max="currentDay" aria-label="開始日期" required/>
          <span>至</span>
          <input v-model="to" type="date" min="2001-01-01" :max="currentDay" aria-label="結束日期" required/>
          <button class="btn" type="submit" :disabled="!!invalid || loading || (!changed && !error)">套用</button>
        </form>
        <small v-if="invalid" role="alert" class="warning">{{invalid}}</small>
        <small v-else-if="!loading && changed && !error" class="warning">日期尚未套用</small>
        <small v-else-if="stale && !error" role="status" class="warning">自動更新失敗，正顯示上次資料，稍後重試。</small>
        <small v-else-if="p && !loading && !error">對比上期　{{span(p.previous_start,p.previous_end)}}</small>
      </div>
      <div v-if="loading" class="loading" role="status"><RefreshCw class="spin"/> 正在讀取經營數據…</div>
      <div v-else-if="error" class="error" role="alert">{{error}} <button class="btn" @click="load()">重試</button></div>
      <template v-else-if="report">
        <template v-if="tab==='summary'">
          <section class="measures" aria-label="本期經營指標">
            <button v-for="k in kpis" :key="k.title" class="paper metric" :class="k.tone" @click="change(k.target)">
              <div class="metric-name"><span class="badge-icon"><component :is="k.icon"/></span>{{k.title}}<ChevronRight/></div>
              <div class="numeric"><strong>{{k.value}}</strong>{{k.cash?'元':'人'}}</div>
              <div class="foot">
                <small>{{k.meta}}</small>
                <span class="delta" :class="{fall:k.delta<0,rise:k.delta>0}">{{k.delta===0?'持平':(k.delta>0?'+':'')+(k.cash?money(k.delta):k.delta)}}</span>
              </div>
            </button>
          </section>
          <div class="pair">
            <TrendPanel :report="report"/>
            <section class="paper snapshot">
              <div class="title"><h2>校務速覽</h2><small>按下指標查看明細</small></div>
              <button v-for="([key,value,context,icon,target],index) in snapshot" :key="key" @click="change(target)">
                <component :is="icon"/>
                <span><b>{{key}}</b><small>{{index>=3?'目前':'本期'}} · {{context}}</small></span>
                <strong>{{value}}</strong><ChevronRight/>
              </button>
            </section>
          </div>
          <section class="paper tasks">
            <div class="title"><h2>目前待辦</h2><small>按下項目回查原始記錄</small></div>
            <div v-if="attention.length" class="task-grid">
              <button v-for="[label,n,unit,page,dest,note] in attention" :key="label" @click="open(page,dest)">
                <span>{{label}}<small v-if="note">{{note}}</small></span><b>{{n}} {{unit}}</b><ArrowUpRight/>
              </button>
            </div>
            <p v-else class="note"><CheckCheck/>目前沒有待處理項目。</p>
            <template v-if="teachingTasks.length">
              <h3>本期課務待辦</h3>
              <div class="task-grid">
                <button v-for="[label,n,unit,page,dest] in teachingTasks" :key="label" @click="open(page,dest,{week:mon(p.end)})">
                  <span>{{label}}</span><b>{{n}} {{unit}}</b><ArrowUpRight/>
                </button>
              </div>
              <p class="note">考勤頁會打開結束日所在週，跨週記錄可切換週次查看。</p>
            </template>
          </section>
          <p class="note">首詢、簽約及入學各按實際發生日計人數。增減值對比前一段相同天數。收退費按過帳日計算，金額以元計。</p>
        </template>
        <DetailPanels v-else :report="report" :tab="tab" @open="open"/>
      </template>
    </div>
  </PageTemplate>
</template>
<style src="./principal.css"></style>
