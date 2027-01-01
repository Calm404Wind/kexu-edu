<script setup>
import { ref, computed, watch, onMounted } from 'vue';
import { BookOpen, Files, FileText, Monitor, Plus, RefreshCw, Search, Download, ArrowUpRight,
  ChevronLeft, ChevronRight, Package, UsersRound, ArrowLeftRight, Archive, Pencil, TriangleAlert,
  PackageOpen, ClipboardList, FolderOpen } from 'lucide-vue-next';
import PageTemplate from '../../components/layout/PageTemplate.vue';
import PageTabs from '../../components/layout/PageTabs.vue';
import BaseDialog from '../../components/layout/BaseDialog.vue';
import { downloadCsv } from '../../utils/export.js';
import { today } from '../../utils/date.js';
import { kinds, isLow, stockStatus, inCatalog, itemSheet } from './stock.js';
import ClassDispatch from './ClassDispatch.vue';
import StockLedger from './StockLedger.vue';
import ItemDialog from './ItemDialog.vue';
import StockDialog from './StockDialog.vue';
import ResourceFiles from './ResourceFiles.vue';

const p = defineProps({api:Function,user:Object,toast:Function,tab:String,className:String,itemId:Number,room:String});
const emit = defineEmits(['change','refresh','go']);
const db = ref(null), loading = ref(false), error = ref(''), dispatch = ref(null), files = ref(null);
const canEdit = computed(() => ['admin','academic','store'].includes(p.user.role));
const canMoveStock = computed(() => db.value?.can_move_stock === true);
const search=ref(''), kind=ref(''), location=ref(''), archived=ref(false), limit=ref(40);
const modal=ref(''), draft=ref(null), original=ref(null), saving=ref(false), archiveError=ref('');
const icons = {book:BookOpen,exam:FileText,material:Files,device:Monitor};
const tabs = [
  {key:'catalog',label:'物品台帳',icon:Package},
  {key:'dispatch',label:'班級發放',icon:UsersRound},
  {key:'devices',label:'設備借還',icon:Monitor},
  {key:'ledger',label:'收發流水',icon:ArrowLeftRight},
];
const activeTab = computed(()=>p.tab==='low'?'catalog':p.tab==='loans'?'devices':p.tab);
const detailMode = computed(()=>!!p.itemId && ['catalog','low','devices'].includes(p.tab));
const item = computed(()=>detailMode.value && db.value?.items.find(i=>i.id===p.itemId));
const plans = computed(()=>db.value?.plans.filter(x=>x.item_id===p.itemId)||[]);
const live = computed(()=>db.value?.items.filter(i=>!i.archived)||[]);
const lowCount = computed(()=>live.value.filter(isLow).length);
const pending = computed(()=>db.value?.plans.reduce((n,x)=>n+x.pending,0)||0);
const borrowed = computed(()=>live.value.filter(i=>i.loaned).length);
const locations = computed(()=>[...new Set(db.value.items.map(i=>i.location).filter(Boolean))]);
const list = computed(()=>inCatalog(db.value.items,{tab:p.tab,kind:kind.value,room:p.room,
  search:search.value,archived:archived.value,location:location.value}));
const metrics = computed(()=>[
  ['catalog','在用物品',live.value.length,'項',Package,'blue'],
  ['dispatch','班級待發',pending.value,'份',ClipboardList,'green'],
  ['low','低於安全庫存',lowCount.value,'項',TriangleAlert,'amber'],
  ['loans','借出未還',borrowed.value,'台',Monitor,'purple'],
]);
const currentLoan = i => db.value.moves.find(m=>m.kind==='loan' && m.item_id===i.id && m.remaining>0);
const openItem = id => emit('change',p.tab==='devices'||p.tab==='low'?p.tab:'catalog',{itemId:id,room:p.room});
const openDispatch = (className,itemId)=>emit('change','dispatch',{className,itemId});
function reset() {
  search.value=kind.value=location.value='';
  archived.value=false;
  limit.value=40;
}
watch(()=>[p.tab,p.room],reset);
watch([search,kind,location,archived],()=>limit.value=40);
watch(()=>[p.tab,p.itemId],()=>window.scrollTo(0,0));
function change(tab) {reset();emit('change',tab,{});}
function open(action,row=null,move=null) {
  draft.value=row;
  original.value=move;
  archiveError.value='';
  modal.value=action;
}
function restore(m) {open(m.kind==='loan'?'back':'return',db.value.items.find(i=>i.id===m.item_id),m);}
async function load(refresh=true) {
  if(loading.value) return;
  loading.value=true;
  error.value='';
  try { db.value=await p.api('warehouse'); }
  catch(e) { error.value=e.message; }
  finally { loading.value=false; }
  if(refresh) emit('refresh');
}
async function saved(message,id=null) {
  modal.value='';
  p.toast(message);
  if (id) {
    reset();
    emit('change','catalog',{itemId:id});
  }
  await load();
}
async function archive() {
  if (saving.value) return;
  saving.value=true;
  archiveError.value='';
  const {id,version,archived}=draft.value;
  try {
    await p.api('warehouse/items','POST',{id,version,archived:!archived});
    await saved(archived?'已重新啟用':'已停用，仍可查閱檔案與流水');
  } catch(e) {archiveError.value=e.message;}
  finally {saving.value=false;}
}
function exportItems() { downloadCsv(itemSheet(list.value),'倉庫台帳-'+today()+'.csv'); }
defineExpose({changedView:()=>!modal.value && dispatch.value?.changedView?.()!==false && files.value?.changedView?.()!==false});
onMounted(()=>load(false));
</script>

<template>
  <PageTemplate title="倉庫管理" :description="user.role === 'academic'
    ? '教務可管理物品資料、附件和班級備書計畫。實物收發、盤點及設備借還請交倉管辦理。'
    : '管理教材、試卷、教學資料與設備。班級發放依教務在讀名冊計算。'">
    <template #actions>
      <button class="btn icon" aria-label="更新倉庫" :disabled="loading" @click="load()"><RefreshCw :class="{spin:loading}"/></button>
      <button v-if="canEdit && db && !detailMode" class="btn primary" :disabled="loading" @click="open('new')"><Plus/>新增物品</button>
    </template>
    <template #context>
      <button class="btn" @click="emit('go','library')"><FolderOpen/>教學資源<ArrowUpRight/></button>
    </template>
    <template #subtabs>
      <PageTabs :items="tabs" :model-value="activeTab" @update:model-value="change"/>
    </template>
    <div class="error" role="alert" v-if="error">{{error}} <button class="btn" @click="load()">重試</button></div>
    <div class="waiting" v-if="!db && !error">正在讀取庫存…</div>
    <template v-if="db">
      <ClassDispatch ref="dispatch" v-if="tab==='dispatch'" :db="db" :user="user" :api="api" :toast="toast"
        :class-name="className" :item-id="itemId" :busy="loading" @refresh="load()" @select="openDispatch" @item="openItem"/>
      <StockLedger v-else-if="tab==='ledger'||tab==='loans'" :key="tab" :db="db" :loans="tab==='loans'"
        :writable="canMoveStock" :busy="loading" @restore="restore" @item="openItem"/>
      <template v-else-if="detailMode">
        <div class="wh-row">
          <button class="wh-link" @click="emit('change',tab,{room})"><ChevronLeft/>返回清單</button>
          <div class="spacer"></div>
          <template v-if="item && canEdit">
            <button v-if="!item.archived" class="wh-link" :disabled="loading" @click="open('edit',item)"><Pencil/>編輯資料</button>
            <button class="wh-link dull" :disabled="loading" @click="open('archive',item)"><Archive/>{{item.archived?'重新啟用':'停用'}}</button>
          </template>
        </div>
        <template v-if="item">
          <section class="wh-info paper">
            <div class="wh-row title">
              <div :class="['wh-icon',item.kind]"><component :is="icons[item.kind]"/></div>
              <div class="wh-name"><h2>{{item.title}}</h2><p>{{kinds[item.kind]}} · {{item.code}} {{item.edition?' · '+item.edition:''}}</p></div>
              <div class="total"><span>可用庫存</span><strong>{{item.quantity}}</strong> {{item.unit}}</div>
            </div>
            <dl>
              <div><dt>狀態</dt><dd>{{stockStatus(item)}}</dd></div>
              <div><dt>庫位</dt><dd>{{item.location || '未指定'}}</dd></div>
              <div><dt>{{item.kind==='device'?'關聯教室':'科目'}}</dt><dd>{{item.room || item.subject || '未指定'}}</dd></div>
              <div><dt>安全庫存</dt><dd>{{item.minimum?item.minimum+' '+item.unit:'未設定'}}</dd></div>
              <div v-for="(v,k) in item.extra" :key="k"><dt>{{k}}</dt><dd>{{v}}</dd></div>
              <div v-if="item.note" class="wide"><dt>內部備註</dt><dd>{{item.note}}</dd></div>
            </dl>
            <div class="wh-row" v-if="canMoveStock && !item.archived">
              <button v-if="item.kind!=='device'||(!item.quantity && !item.loaned)" class="btn primary" :disabled="loading" @click="open('in',item)">入庫</button>
              <template v-if="item.kind!=='device'">
                <button class="btn" :disabled="loading||!item.quantity" @click="open('out',item)">領用出庫</button>
                <button class="btn" @click="openDispatch('',item.id)"><UsersRound/>班級發放</button>
              </template>
              <button v-else-if="item.loaned" class="btn primary" :disabled="loading" @click="restore(currentLoan(item))">歸還</button>
              <button v-else-if="item.quantity" class="btn primary" :disabled="loading" @click="open('loan',item)">借出</button>
              <button class="btn" :disabled="loading||!!item.loaned" @click="open('count',item)">盤點</button>
            </div>
            <button v-else-if="canEdit && !item.archived && item.kind!=='device'" class="btn" @click="openDispatch('',item.id)">
              <UsersRound/>班級備書
            </button>
            <div v-if="plans.length" class="assigned">
              <button v-for="plan in plans" :key="plan.id" @click="openDispatch(plan.class_name,item.id)">
                {{plan.class_name}} · 待發 {{plan.pending}} {{item.unit}} <ChevronRight/>
              </button>
            </div>
          </section>
          <ResourceFiles :key="item.id" ref="files" :item="item" :user="user" :api="api" :toast="toast"/>
          <StockLedger :key="'log'+item.id" :db="db" :item-id="item.id" :busy="loading" :writable="canMoveStock" @restore="restore"/>
        </template>
        <p v-else class="waiting">{{loading?'載入中…':'找不到這份物品檔案，請返回清單核對。'}}</p>
      </template>
      <template v-else>
        <section class="metrics" aria-label="倉庫概況">
          <button v-for="[target,label,n,unit,icon,color] in metrics" :key="target" :class="['paper',color]"
            :aria-pressed="target===tab" @click="change(target)">
            <div class="wh-icon"><component :is="icon"/></div>
            <div><span>{{label}}</span><strong>{{n}}</strong> {{unit}}</div>
            <ChevronRight class="chev"/>
          </button>
        </section>
        <section class="wh-table paper">
          <div class="wh-row filters">
            <template v-if="tab==='catalog'">
              <button v-for="(title,k) in {'':'全部',...kinds}" :key="k" class="segment" :aria-pressed="kind===k" @click="kind=k">
                {{title}}
              </button>
            </template>
            <template v-else>
              <h2>{{tab==='devices'?(room||'全部教室')+' · 設備':'低於安全庫存'}}</h2>
              <button class="wh-link" @click="change('catalog')">查看全部</button>
            </template>
            <div class="spacer"></div>
            <button v-if="tab==='devices'" class="wh-link" @click="emit('go','rooms')">教室設定<ArrowUpRight/></button>
            <button class="wh-link" :disabled="!list.length" @click="exportItems"><Download/>匯出 CSV</button>
          </div>
          <div class="wh-row filters second">
            <label class="lookup"><Search/><input v-model="search" type="search" aria-label="搜尋物品" placeholder="名稱、編號、版次或自訂欄位"/></label>
            <select v-if="tab==='devices'" :value="room" aria-label="設備教室" @change="emit('change','devices',{room:$event.target.value})">
              <option value="">全部教室</option><option v-for="r in db.rooms" :key="r">{{r}}</option>
            </select>
            <select v-model="location" aria-label="庫位篩選"><option value="">全部庫位</option><option v-for="loc in locations" :key="loc">{{loc}}</option></select>
            <select v-model="archived" v-if="tab!=='low'" aria-label="檔案狀態"><option :value="false">使用中</option><option :value="true">已停用</option></select>
            <div class="spacer"></div><span>共 {{list.length}} 項</span>
          </div>
          <div class="wh-scroll" v-if="list.length">
            <table>
              <thead><tr><th>物品名稱 · 編號</th><th>類別 · 版次</th><th>庫位 · 教室</th><th>可用庫存</th><th>狀態</th><th>{{canEdit?'快速操作':'檔案'}}</th></tr></thead>
              <tbody>
                <tr v-for="i in list.slice(0,limit)" :key="i.id">
                  <td><button class="row-name" @click="openItem(i.id)">
                    <span :class="['wh-icon',i.kind]"><component :is="icons[i.kind]"/></span>
                    <span><b>{{i.title}}</b><small>{{i.code}}{{i.subject?' · '+i.subject:''}}</small></span>
                  </button></td>
                  <td>{{kinds[i.kind]}}<small>{{i.edition}}</small></td>
                  <td>{{i.location||'—'}}<small>{{i.room}}</small></td>
                  <td><b>{{i.quantity}}</b> {{i.unit}}<small v-if="i.minimum">安全量 {{i.minimum}}</small></td>
                  <td><span :class="['badge',{low:isLow(i),loan:!!i.loaned,idle:i.archived||(!i.quantity&&!i.minimum&&!i.loaned)}]">{{stockStatus(i)}}</span>
                    <small v-if="i.loaned">{{currentLoan(i)?.recipient}}</small>
                  </td>
                  <td><div class="quick">
                    <template v-if="canMoveStock && !i.archived">
                      <button v-if="i.loaned" class="wh-link" :disabled="loading" @click="restore(currentLoan(i))">歸還</button>
                      <button v-else-if="i.kind==='device' && i.quantity" class="wh-link" :disabled="loading" @click="open('loan',i)">借出</button>
                      <button v-else class="wh-link" :disabled="loading" @click="open('in',i)">入庫</button>
                    </template>
                    <button v-if="canEdit && !i.archived && i.kind!=='device'" class="wh-link" @click="openDispatch('',i.id)">{{canMoveStock?'發放':'備書'}}</button>
                    <button class="wh-link" @click="openItem(i.id)">詳情<ChevronRight/></button>
                  </div></td>
                </tr>
              </tbody>
            </table>
            <button v-if="list.length>limit" class="btn more" @click="limit+=40">再看 40 項</button>
          </div>
          <div class="waiting" v-else><PackageOpen/>{{tab==='low'?'沒有符合條件的低庫存物品':'沒有符合條件的物品'}}
            <button class="wh-link" @click="change('catalog')">全部物品</button>
          </div>
        </section>
      </template>
      <ItemDialog v-if="modal==='new'||modal==='edit'" :item="draft" :db="db" :api="api"
        :kind="['devices','loans'].includes(tab)?'device':kind" :room="room" @close="modal=''" @saved="(id,msg)=>saved(msg,id)"/>
      <BaseDialog v-else-if="modal==='archive'" :title="draft.archived?'重新啟用':'停用物品'" :error="archiveError"
        :saving="saving" @close="modal=''" @submit="archive">
        <b>{{draft.title}} · {{draft.code}}</b>
        <p>{{draft.archived?'恢復後可繼續管理庫存，先前已分享的附件會再次開放。':'停用後隱藏教師分享，保留檔案、附件和全部流水。請先收回設備、清空庫存並取消備書計畫。'}}</p>
        <template #footer>
          <button class="btn" type="button" @click="modal=''">取消</button>
          <button class="btn primary">{{draft.archived?'確認啟用':'確認停用'}}</button>
        </template>
      </BaseDialog>
      <StockDialog v-else-if="modal && canMoveStock" :api="api" :item="draft" :moves="db.moves" :original="original" :kind="modal" @close="modal=''" @saved="saved"/>
    </template>
  </PageTemplate>
</template>
<style scoped>
.wh-row,.wh-link,.quick,.lookup,.assigned,.assigned button,.row-name,.metrics button {display:flex;align-items:center}
.wh-row,.assigned {gap:10px;flex-wrap:wrap}
.wh-link {gap:4px;min-height:32px;font-size:13px;color:var(--brand);font-weight:600}
.wh-link svg,.assigned svg {width:15px;height:15px}
.wh-link:hover,.row-name:hover b {text-decoration:underline;color:var(--brand)}
.wh-link.dull {color:var(--text-muted)}
.metrics {display:grid;gap:14px;grid-template-columns:repeat(4,minmax(0,1fr))}
.blue,.book {--tone:#345dcc;--pale:#eaf0ff}
.green,.material {--tone:#0a7867;--pale:#dff7f0}
.amber,.exam {--tone:#aa610e;--pale:#fff1d9}
.purple,.device {--tone:#754ab9;--pale:#f0eaff}
.wh-icon {display:grid;place-items:center;flex:none;height:38px;width:38px;border-radius:11px;color:var(--tone);background:var(--pale)}
.wh-icon svg {width:20px;height:20px}
.metrics button {justify-content:flex-start;gap:14px;padding:19px;text-align:left;min-width:0;white-space:normal;font-size:13px;color:var(--text-muted)}
.metrics button[aria-pressed=true],.metrics button:hover {border-color:var(--tone)}
.metrics span {display:block;color:var(--text-secondary);font-weight:550}
.metrics strong {display:inline-block;font-size:25px;margin:3px 3px 0 0;color:var(--text-primary);line-height:1.2}
.metrics .wh-icon,.title .wh-icon {width:45px;height:45px;border-radius:13px}
.metrics .wh-icon svg,.title .wh-icon svg{width:23px;height:23px}
.chev {margin-left:auto;color:var(--icon-muted)}
.wh-table,.wh-info {min-width:0;overflow:hidden}
.filters {padding:16px 20px 0;gap:7px}
.segment {font-weight:600;color:var(--text-secondary);padding:8px 14px;border-radius:8px;font-size:14px}
.segment[aria-pressed=true],.segment:hover {background:var(--brand-bg);color:var(--brand)}
.second {padding-bottom:16px;gap:10px}
.second span {font-size:13px;color:var(--text-muted)}
.lookup,select {gap:8px;border:1px solid var(--border-strong);border-radius:9px;min-height:37px;background:white;padding:0 10px;font-size:13px;max-width:100%;min-width:0}
.lookup {width:310px;color:var(--text-muted)}
.lookup:focus-within {outline:2px solid var(--focus-ring)}
.lookup input {border:0;outline:0;flex:1;min-width:0}
.wh-scroll {overflow:auto;scrollbar-width:thin}
table {border-collapse:collapse;font-size:13.5px;width:100%}
td,th {padding:13px 16px;text-align:left;border-top:1px solid var(--border-subtle);white-space:normal;overflow-wrap:anywhere;min-width:95px}
th {background:var(--bg-subtle);font-size:13px;color:var(--text-secondary);padding-block:11px}
td:first-child,th:first-child {padding-left:23px;min-width:235px}
td:last-child,th:last-child {padding-right:22px;text-align:right}
tr:hover td {background:#f9fbff}
.row-name {gap:12px;text-align:left;white-space:normal;overflow-wrap:anywhere}
td b {font-size:15px;font-weight:650}
td small {display:block;margin-top:4px;font-size:12px;color:var(--text-muted);font-weight:400}
td small:empty {display:none}
.quick {gap:13px;justify-content:flex-end}
.badge {font-size:12px;display:inline-block;border-radius:7px;padding:4px 9px;background:var(--success-bg);color:var(--success);white-space:nowrap}
.badge.low {background:var(--warning-bg);color:var(--warning)}
.badge.loan {color:#734eb2;background:#f1ebff}
.badge.idle {color:var(--text-muted);background:var(--bg-muted)}
.wh-info {padding:22px;overflow-wrap:anywhere}
.title {gap:14px}
.wh-name {flex:1 1 240px;min-width:0}
h2 {font-size:18px;line-height:1.4}
.title p,dt,.total span {font-size:13px;color:var(--text-muted);margin:4px 0 0}
.total {font-size:13px;color:var(--text-secondary)}
.total strong {font-size:24px;color:var(--brand);margin-left:12px}
dl {display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px 16px;padding:17px 0;border-top:1px solid var(--border-subtle);margin:20px 0 0}
dd {font-size:14px;margin:6px 0 0;white-space:pre-line}
.wide {grid-column:1/-1}
.assigned {margin-top:15px}
.assigned button {background:var(--brand-bg);color:var(--brand);padding:8px 11px;font-size:13px;gap:5px;border-radius:8px;white-space:normal}
.more {margin:14px 20px}
.waiting {min-height:160px;display:grid;justify-items:center;align-content:center;gap:10px;font-size:14px;color:var(--text-muted)}
.waiting svg {width:28px;height:28px}
@media(max-width:1200px){.metrics{gap:9px}.metrics button{padding:14px;gap:10px}.metrics .chev{display:none}td,th{padding:12px 9px}}
@media(max-width:960px){.metrics{grid-template-columns:repeat(2,minmax(0,1fr))}dl{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:720px){
 .metrics button {padding:12px;gap:9px}.metrics strong{font-size:20px}.metrics .wh-icon{width:33px;height:33px;border-radius:9px}.metrics .wh-icon svg {width:17px;height:17px}
 .filters {padding:12px 12px 0;gap:5px}.segment{font-size:13px;padding:7px 8px}.second{padding-bottom:12px;gap:7px}.lookup{width:100%}.filters select{flex:1 1 90px}
 .wh-info{padding:16px}.title{gap:9px}.wh-name{flex-basis:160px}.total{flex-basis:100%}
 table,tbody{display:block}thead{display:none}
 tr{display:grid;grid-template-columns:1fr auto;align-items:center;gap:8px;border-top:1px solid var(--border-subtle);padding:15px}
 td,td:first-child,td:last-child{padding:0;border:0;min-width:0}
 td:first-child{grid-column:1/-1}.row-name{gap:10px;width:100%;justify-content:flex-start}
 td:nth-child(2){grid-column:1;grid-row:2;color:var(--text-muted)}
 td:nth-child(3){grid-column:1;grid-row:3;color:var(--text-muted)}
 td:nth-child(4),td:nth-child(5){text-align:right}
 td:nth-child(2) small,td:nth-child(3) small{display:inline;margin-left:7px}
 td:last-child{grid-column:1/-1}.quick{gap:19px}.quick .wh-link{min-height:26px}
}
</style>
