<script setup>
import { computed, reactive, ref, watch } from 'vue';
import { ChartNoAxesCombined, Link2, Download, RefreshCw, ChartBar, Mail, ArrowUpRight,
  MessagesSquare, PhoneCall, MapPin, FileSignature, GraduationCap, Inbox } from 'lucide-vue-next';
import PageTemplate from '../../components/layout/PageTemplate.vue';
import PageTabs from '../../components/layout/PageTabs.vue';
import CampaignLinks from './CampaignLinks.vue';
import { dimensions, groupNames, rate, reportSheet } from './campaign.js';
import { downloadCsv } from '../../utils/export.js';
import { today } from '../../utils/date.js';
import { useVisibleRefresh } from '../../utils/useVisibleRefresh.js';

const p = defineProps({api:Function,user:Object,toast:Function,tab:String,start:String,end:String,scope:String});
const emit = defineEmits(['change']);
const tabs = [{key:'report',label:'渠道報表',icon:ChartNoAxesCombined},{key:'links',label:'宣傳連結',icon:Link2}];
const steps = [
  ['count','首次諮詢',MessagesSquare],['followed','已跟進',PhoneCall],['visited','已到訪',MapPin],
  ['signed','已簽約',FileSignature],['enrolled','已入學',GraduationCap],
];
const measures = {enrolled:'入學率',signed:'簽約率',visited:'到訪率'};
const defaults = {scope:'web',start:'',end:'',track:'',program_id:'',source:'',by:'source'};
const filters = reactive({...defaults});
watch(() => [p.start,p.end,p.scope], ([start,end,scope])=>{
  Object.assign(filters,{start:start||'',end:end||'',scope:scope||'web'});
},{immediate:true});
const data = ref(null), loading = ref(false), error = ref(''), measure = ref('enrolled');
const expanded = ref(false);
const programs = computed(()=>(data.value?.programs||[]).filter(c=>!filters.track || c.track===filters.track));
const invalid = computed(()=>!!(filters.start && filters.end && filters.start>filters.end));
const dirty = computed(()=>Object.keys(defaults).some(k=>filters[k]!==defaults[k]));
const total = computed(()=>data.value?.total);
const heading = computed(()=>groupNames[filters.by]);
const rankings = computed(()=>{
  const key=measure.value;
  const share=r=>r.count ? r[key]/r.count : 0;
  const rows=[...(data.value?.rows||[])];
  if(filters.by!=='week') rows.sort((a,b)=>share(b)-share(a)||b.count-a.count);
  else rows.sort((a,b)=>b.label.localeCompare(a.label));
  return rows.slice(0,6);
});
const query = computed(()=>new URLSearchParams(Object.entries(filters).filter(([,v])=>v)).toString());
const scopeName = computed(()=>filters.scope==='web'?'官網首詢':'全部首詢');
const stale=ref(false);
let serial=0;
async function load(quiet=false) {
  const request=++serial;
  error.value='';
  loading.value=!quiet && !invalid.value;
  if(invalid.value) return;
  try {
    const response=await p.api('outreach/report?'+query.value);
    if(request===serial) {
      stale.value=false;
      data.value=response;
    }
  } catch(e) {
    if(request===serial) {
      if (quiet) stale.value=true;
      else error.value=e.message;
    }
  } finally {
    if(request===serial) loading.value=false;
  }
}
function setTrack(e) {
  filters.track=e.target.value;
  if (!programs.value.some(o=>o.id===filters.program_id)) filters.program_id='';
}
function reset() { Object.assign(filters,defaults); }
function exportData() {
  const report = reportSheet(data.value.rows,filters.by,total.value);
  downloadCsv(report,'渠道轉化-'+scopeName.value+'-'+heading.value+'-'+today()+'.csv');
}
watch([query,()=>p.tab],()=>load(),{immediate:true});
useVisibleRefresh(() => {
  if (p.tab==='report' && data.value && !loading.value && !invalid.value && !error.value) return load(true);
});
</script>

<template>
  <PageTemplate title="渠道轉化" description="按首次諮詢來源追蹤跟進、到訪、簽約與入學。">
    <template #actions>
      <button type="button" class="btn icon" aria-label="更新渠道報表" :disabled="loading || invalid" @click="load()"><RefreshCw :class="{spin:loading}"/></button>
      <button v-if="tab==='report'" type="button" class="btn primary" :disabled="loading || invalid || stale || !!error || !data?.rows.length" @click="exportData"><Download/>匯出 CSV</button>
    </template>
    <template #subtabs>
      <PageTabs :items="tabs" :model-value="tab" @update:model-value="t=>emit('change',t)"/>
    </template>
    <div v-if="error" class="error" role="alert">{{error}} <button class="btn" @click="load()">重試</button></div>
    <div v-if="!data && loading" class="wait" role="status">正在載入渠道報表…</div>
    <template v-if="data">
      <KeepAlive><CampaignLinks v-if="tab==='links'" :channels="data.channels" :programs="data.programs"
        :available="data.available" :toast="toast"/></KeepAlive>
      <div class="report" v-if="tab==='report'" :aria-busy="loading">
        <section class="paper filters" aria-label="報表篩選">
          <label>統計範圍
            <select v-model="filters.scope">
              <option value="web">官網首詢</option><option value="all">全部首詢</option>
            </select>
          </label>
          <label>開始日期<input type="date" v-model="filters.start" :max="filters.end||undefined"/></label>
          <label>結束日期<input type="date" v-model="filters.end" :min="filters.start||undefined"/></label>
          <label>渠道
            <select v-model="filters.source">
              <option value="">全部渠道</option><option v-for="s in data.channels" :key="s.key" :value="s.key">{{s.label}}</option>
            </select>
          </label>
          <label>考試類別
            <select :value="filters.track" @change="setTrack"><option value="">中考與高考</option><option>中考</option><option>高考</option></select>
          </label>
          <label>班型
            <select v-model="filters.program_id">
              <option value="">全部班型</option><option v-for="s in programs" :key="s.id" :value="s.id">{{s.name}}</option>
            </select>
          </label>
          <button class="text" :disabled="!dirty" @click="reset">重設</button>
        </section>
        <p v-if="invalid" class="error" role="alert">結束日期不能早於開始日期。</p>
        <p v-else-if="loading" class="wait" role="status">正在更新報表…</p>
        <template v-else-if="!error">
          <p v-if="stale" class="error" role="status">自動更新失敗，正顯示上次資料，稍後重試。</p>
          <section class="received" aria-label="官網收件統計">
            <span><Mail/>官網提交 <b>{{data.inbox.submitted}}</b> 筆</span>
            <span>再詢 <b>{{data.inbox.repeat}}</b> 筆</span>
            <span :class="{warn:data.inbox.pending}">待核對 <b>{{data.inbox.pending}}</b> 筆</span>
            <small>按提交日計算，含重複來詢</small>
            <button v-if="data.received?.length" type="button" :aria-expanded="expanded" @click="expanded=!expanded">
              {{expanded?'收起明細':'查看各渠道收件'}}
            </button>
            <div class="table-wrap messages" v-if="expanded && data.received?.length" tabindex="0" role="region" aria-label="提交渠道明細">
              <table>
                <thead><tr><th>本次提交渠道</th><th>提交</th><th>新建檔</th><th>再次諮詢</th><th>待核對</th></tr></thead>
                <tbody>
                  <tr v-for="r in [...data.received,data.inbox]" :key="r.source || 'total'">
                    <th scope="row">{{r.source || '合計'}}</th>
                    <td>{{r.submitted}}</td><td>{{r.submitted-r.repeat-r.pending}}</td><td>{{r.repeat}}</td><td>{{r.pending}}</td>
                  </tr>
                </tbody>
              </table>
              <p>再詢按這次提交的渠道列出。下方的簽約和入學只歸入首次建檔的渠道。</p>
            </div>
          </section>
          <div class="stats" v-if="total.count">
            <article class="paper step" v-for="[key,label,icon] in steps" :key="key" :class="key">
              <div><component :is="icon"/>{{label}}</div>
              <strong>{{total[key]}}</strong>
              <span v-if="key==='count'">個案</span>
              <span v-else>{{rate(total[key],total.count)}}</span>
            </article>
          </div>
          <div v-else class="paper empty">
            <Inbox/>
            <h2>暫無符合條件的首次諮詢</h2>
            <p v-if="dirty">可重設條件，或將統計範圍切換至「全部首詢」查看各渠道。</p>
            <p v-else-if="data.available">建立一條本機連結，使用虛構資料提交諮詢，回來更新報表即可查看渠道成效。</p>
            <p v-else>本機官網尚未啟用。可切換至「全部首詢」查閱已有招生資料。</p>
            <div class="actions">
              <button v-if="dirty" class="btn" @click="reset">重設篩選</button>
              <button v-else class="btn" @click="filters.scope='all'">查看全部首詢</button>
              <button class="btn primary" v-if="data.available" @click="emit('change','links')"><Link2/>建立宣傳連結</button>
            </div>
          </div>
          <section class="paper breakdown" v-if="data.rows.length">
            <header>
              <h2><ChartBar/>{{heading}}比較 · {{scopeName}}</h2>
              <div class="actions">
                <select v-model="filters.by" aria-label="統計分組">
                  <option v-for="(name,key) in groupNames" :value="key" :key="key">按{{name}}</option>
                </select>
                <select v-model="measure" aria-label="比較指標">
                  <option v-for="(name,key) in measures" :value="key" :key="key">{{name}}</option>
                </select>
              </div>
            </header>
            <div class="bars">
              <div class="bar" v-for="(r,index) in rankings" :key="index">
                <div>{{dimensions(r,filters.by).join(' · ')}}</div>
                <div class="track"><span :style="{width:rate(r[measure],r.count)}"></span></div>
                <div class="pair"><span>{{r[measure]}} / {{r.count}}</span><b>{{rate(r[measure],r.count)}}</b></div>
              </div>
            </div>
            <p class="hint">{{filters.scope==='web'?'只計官網首次建檔。核對校長全渠道數據時，請選「全部首詢」和相同日期。':'含官網和人工建檔，與校長看板全渠道採用相同口徑。'}}{{measures[measure]}}按{{measures[measure].slice(0,2)}}人數除以首次諮詢數計算。{{data.rows.length>6?(filters.by==='week'?'圖示最近六週。':'圖示比率最高的六組。'):''}}</p>
            <div class="table-wrap" tabindex="0" role="region" aria-label="轉化明細">
              <table>
                <thead><tr>
                  <th scope="col">{{heading}}</th>
                  <th scope="col" v-for="label in ['首詢','跟進','到訪','簽約','其中直簽','入學','結案','到訪率','簽約率','入學率']" :key="label">{{label}}</th>
                </tr></thead>
                <tbody><tr v-for="(r,i) in [...data.rows,total]" :key="i">
                  <th scope="row">{{i===data.rows.length?'合計':dimensions(r,filters.by).join(' · ')}}</th>
                  <td>{{r.count}}</td><td>{{r.followed}}</td><td>{{r.visited}}</td><td>{{r.signed}}</td><td>{{r.direct}}</td>
                  <td>{{r.enrolled}}</td><td>{{r.closed}}</td>
                  <td v-for="key in ['visited','signed','enrolled']" :key="key" :class="{chosen:measure===key}">{{rate(r[key],r.count)}}</td>
                </tr></tbody>
              </table>
            </div>
          </section>
          <div class="hint note">
            <p>官網首詢優先按宣傳連結的渠道統計。直接進入官網且未帶標記時，採用家長自述來源，未填則歸為官網。{{filters.scope==='all'?'全部首詢包含職員手動登記。':''}}</p>
            <p>個案按首次諮詢日期統計，進度更新至今天。多次來詢、到訪或簽多份合同只計一次。直接簽約列入簽約人數，未到校不計到訪。已入學表示曾完成分班，未扣除退班。</p>
          </div>
        </template>
      </div>
    </template>
  </PageTemplate>
</template>
<style scoped>
.report {display:grid;grid-template-columns:minmax(0,1fr);gap:14px;font-variant-numeric:tabular-nums}
.filters {display:grid;grid-template-columns:1fr 1.25fr 1.25fr 1fr 1fr 1.25fr auto;align-items:end;gap:12px;padding:15px 18px}
.filters label {display:grid;gap:6px;min-width:0;font-size:13px;font-weight:600;color:var(--text-secondary)}
select,input {max-width:100%;min-width:0;padding:7px 8px;border:1px solid var(--border-strong);border-radius:8px;font-size:13px;background:white;height:37px}
.filters .text {height:37px}
.received,.received span,header,.actions,h2,.step div {display:flex;align-items:center;gap:8px}
.received {flex-wrap:wrap;padding:10px 16px;gap:7px 20px;border-radius:10px;background:var(--brand-bg);color:var(--info);font-size:13px}
.received b {font-size:16px}
.received small {margin-left:auto;font-size:12px;color:var(--text-muted)}
.received button {font-weight:600;color:var(--brand);font-size:13px}
.messages {flex-basis:100%;min-width:0;border-radius:8px;background:white;color:var(--text-secondary)}
.messages table {width:100%}
.messages p {font-size:13px;margin:12px 18px}
.stats {display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px}
.step {padding:16px 18px;--color:var(--brand)}
.step.visited {--color:var(--draft)}
.step.signed {--color:var(--warning)}
.step.enrolled {--color:var(--success)}
.step.followed {--color:#1871a4}
.step div {font-size:13px;font-weight:600;color:var(--text-secondary)}
.step svg,.step span {color:var(--color)}
.step strong {display:inline-block;line-height:1.2;font-size:26px;margin:10px 8px 0 0}
.step span {font-size:13px;font-weight:600}
.step.count span {color:var(--text-muted);font-weight:400}
.breakdown {padding:0;overflow:hidden}
header {justify-content:space-between;padding:17px 20px;flex-wrap:wrap}
h2 {font-size:17px}
h2 svg {color:var(--brand);width:19px;height:19px}
.actions {flex-wrap:wrap}
.bars {display:grid;gap:12px;padding:3px 20px 13px}
.bar {display:grid;grid-template-columns:minmax(90px,24%) minmax(0,1fr) 136px;gap:16px;align-items:center;overflow-wrap:anywhere;font-size:13px}
.track {height:11px;background:var(--bg-track);border-radius:5px;overflow:hidden}
.track span {display:block;background:var(--accent);border-radius:inherit;height:100%}
.pair {display:flex;align-items:center;gap:12px;justify-content:space-between}
.pair span {color:var(--text-muted)}
.pair b,.chosen {color:var(--brand);font-weight:650}
.hint {font-size:12.5px;color:var(--text-muted);line-height:1.75}
.breakdown .hint {padding:0 20px 17px}
.note {max-width:100ch;padding:0 3px}
.table-wrap {overflow:auto;outline-offset:-2px}
table {font-size:13px}
th,td {text-align:right;padding:12px 10px;border-top:1px solid var(--border-subtle);white-space:nowrap}
th:first-child {position:sticky;left:0;background:white;text-align:left;min-width:100px;max-width:260px;overflow-wrap:anywhere;white-space:normal;padding-left:20px}
tr>*:last-child {padding-right:20px}
thead th,thead th:first-child {background:var(--bg-subtle);color:var(--text-secondary)}
tbody tr:last-child :is(th,td) {font-weight:650;background:var(--brand-bg)}
.wait,.empty {padding:40px 16px;display:grid;gap:12px;justify-items:center;text-align:center;color:var(--text-muted)}
.empty>svg {width:36px;height:36px;color:var(--brand)}
.empty h2 {color:var(--text-primary)}
.empty p {font-size:13.5px;max-width:48ch}
.empty .actions {margin-top:8px;justify-content:center}
@media(max-width:1310px){.filters{grid-template-columns:repeat(3,minmax(0,1fr)) auto}.filters label:nth-child(4){grid-column:1}.filters button{grid-row:2;grid-column:4}.step{padding:14px}.step strong{font-size:23px}}
@media(max-width:980px){.stats{gap:7px}.step{padding:12px 9px}.step strong{font-size:21px}.step div{gap:5px}.step span{font-size:12px}}
@media(max-width:690px){
 .filters{grid-template-columns:repeat(2,minmax(0,1fr));gap:9px;padding:13px}
 .filters label:nth-child(4),.filters button{grid-row:auto;grid-column:auto}
 .filters button{grid-column:1/-1;height:28px}
 .stats{grid-template-columns:repeat(2,minmax(0,1fr))}
 .step.count{grid-column:1/-1;display:flex;align-items:center;gap:9px}
 .step.count strong{margin:0 0 0 auto}
 .step{padding:12px 14px}
 .step strong{margin-top:5px}
 .received{padding:10px 12px;gap:5px 11px}
 .received span{gap:5px}.received small{flex-basis:100%}
 header,.bars{padding:14px}
 .breakdown .hint{padding:0 14px 13px}
 .bar{grid-template-columns:minmax(0,1fr) auto;gap:6px 15px}
 .track{grid-row:2;grid-column:1/-1;height:8px}
 .pair{min-width:105px}
 th:first-child{min-width:89px;max-width:123px;padding-left:13px}
}
</style>
