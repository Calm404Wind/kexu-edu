<script setup>
import { computed, ref, watch } from 'vue';
import { Download, Search, CornerUpLeft } from 'lucide-vue-next';
import { labels } from './stock.js';
import { downloadCsv } from '../../utils/export.js';
import { today } from '../../utils/date.js';

const p = defineProps({ db:Object, itemId:Number, loans:Boolean, writable:Boolean, busy:Boolean });
const emit = defineEmits(['restore','item']);
const term = ref(''), kind = ref(''), classroom = ref(''),limit=ref(40);
const items = computed(()=>new Map(p.db.items.map(item=>[item.id,item])));
const batch = computed(()=>new Map(p.db.moves.map(m=>[m.id,m.batch])));
const rows = computed(()=>{
  const q = term.value.trim().toLowerCase();
  return p.db.moves.filter(m=>{
    if (p.itemId && m.item_id!==p.itemId) return false;
    if (p.loans && (m.kind!=='loan'||!m.remaining)) return false;
    if (kind.value && m.kind!==kind.value || classroom.value && classroom.value!==m.class_name) return false;
    const item = items.value.get(m.item_id);
    return !q || [m.day,m.operator,m.recipient,m.student,m.class_name,m.batch,batch.value.get(m.ref_id),
      item.title,item.code,m.note,...Object.entries(m.extra||{}).flat()].some(s=>s!=null && String(s).toLowerCase().includes(q));
  });
});
watch([term,kind,classroom],()=>limit.value=40);
function exportRows() {
  const keys=[...new Set(rows.value.flatMap(m=>Object.keys(m.extra||{})))];
  downloadCsv([
    ['明細號','單號','日期','類別','物品編號','名稱','版次','單位','數量變動','結存','領用人','學生代號','班級','可退數量','原單號','原明細號','經辦人','備註',...keys.map(k=>'自訂·'+k)],
    ...rows.value.map(m=>{
      const i=items.value.get(m.item_id);
      return [m.id,m.batch,m.day,labels[m.kind],i.code,i.title,i.edition,i.unit,m.delta,m.balance,m.recipient,m.student,
        m.class_name,m.remaining,batch.value.get(m.ref_id),m.ref_id,m.operator,m.note,...keys.map(k=>m.extra?.[k]??'')];
    }),
  ],(p.loans?'設備借出':'收發流水')+'-'+today()+'.csv');
}
</script>
<template>
  <section class="wh-ledger paper">
    <div class="lbar">
      <h2>{{loans?'借出未還':'收發流水'}}<small>{{rows.length}} 筆</small></h2>
      <button class="btn" :disabled="!rows.length" @click="exportRows"><Download/>匯出 CSV</button>
    </div>
    <div class="lfilters">
      <label><Search/><input v-model="term" type="search" aria-label="搜尋流水" placeholder="單號、物品、日期或領用人"/></label>
      <select v-if="!loans" v-model="kind" aria-label="流水類型">
        <option value="">全部類型</option><option v-for="(label,k) in labels" :key="k" :value="k">{{label}}</option>
      </select>
      <select v-if="!loans" v-model="classroom" aria-label="發放班級篩選">
        <option value="">全部班級</option><option v-for="g in db.classes" :key="g.class_name">{{g.class_name}}</option>
      </select>
      <button v-if="term||kind||classroom" class="text" @click="term=kind=classroom=''">清除</button>
    </div>
    <div class="sheet" v-if="rows.length">
      <table>
        <thead><tr><th>日期 · 單號</th><th v-if="!itemId">物品</th><th>類型</th><th>變動 / 結存</th><th>對象 · 班級</th><th>經辦人 · 備註</th><th>狀態</th></tr></thead>
        <tbody><tr v-for="m in rows.slice(0,limit)" :key="m.id">
          <td>{{m.day}}<small>{{m.batch}}</small><small v-if="m.ref_id">原單 {{batch.get(m.ref_id)}}</small></td>
          <td v-if="!itemId"><button class="text" @click="emit('item',m.item_id)">{{items.get(m.item_id).title}}</button><small>{{items.get(m.item_id).code}}</small></td>
          <td class="type">{{labels[m.kind]}}</td>
          <td class="qty"><b :class="{gain:m.delta>0,loss:m.delta<0}">{{m.delta>0?'+':''}}{{m.delta}}</b> / {{m.balance}} {{items.get(m.item_id).unit}}</td>
          <td class="to">{{m.recipient || '—'}}<small v-if="m.student && m.recipient!==m.student">{{m.student}}</small><small v-if="m.class_name">{{m.class_name}}</small></td>
          <td class="by">{{m.operator}}<small v-if="m.note" class="note">{{m.note}}</small>
            <small class="note" v-for="(v,k) in m.extra" :key="k">{{k}} · {{v}}</small>
          </td>
          <td class="state">
            <template v-if="m.remaining>0">
              <button class="btn" v-if="writable && !items.get(m.item_id).archived" :disabled="busy" @click="emit('restore',m)">
                <CornerUpLeft/>{{m.kind==='loan'?'歸還':'退回'}}
              </button>
              <small>{{m.kind==='loan'?'借出中':'可退 '+m.remaining+' '+items.get(m.item_id).unit}}</small>
            </template>
            <span v-else-if="['issue','out','loan'].includes(m.kind)" class="muted">已收回</span>
            <span v-else class="muted">已記帳</span>
          </td>
        </tr></tbody>
      </table>
      <button v-if="rows.length>limit" class="btn more" @click="limit+=40">再看 40 筆</button>
    </div>
    <div v-else class="nothing">{{loans?'沒有相符的未還設備':'尚無符合條件的收發紀錄'}}</div>
  </section>
</template>
<style scoped>
.wh-ledger {min-width:0;padding:20px}
.lbar,.lfilters,.lfilters label {display:flex;align-items:center;gap:9px;flex-wrap:wrap}
.lbar {justify-content:space-between}
h2 {font-size:17px}
h2 small {display:inline;margin-left:10px}
.lfilters {margin:16px 0}
.lfilters label,select {height:37px;border:1px solid var(--border-strong);padding:0 10px;border-radius:9px;background:white;font-size:13px;min-width:0;max-width:100%}
.lfilters label {width:280px;color:var(--text-muted)}
.lfilters label:focus-within {outline:2px solid var(--focus-ring)}
input {min-width:0;flex:1;outline:0;border:0}
.sheet {overflow:auto}
table {width:100%;border-collapse:collapse;font-size:13px}
td,th {text-align:left;white-space:nowrap;padding:13px 12px;border-bottom:1px solid var(--border-subtle)}
th {background:var(--bg-subtle);color:var(--text-secondary)}
small {display:block;font-size:12px;color:var(--text-muted);margin-top:4px;font-weight:400}
.note,.text {white-space:normal;overflow-wrap:anywhere;text-align:left;max-width:230px;min-width:96px}
.text {color:var(--brand)}
.btn {font-size:13px;min-height:32px}
.gain {color:var(--success)}
.loss {color:var(--warning)}
.nothing,.muted {color:var(--text-muted)}
.nothing {padding:35px 0;text-align:center;font-size:14px}
.more {margin-top:15px}
@media(max-width:720px){
  .wh-ledger{padding:14px}.lfilters label{width:100%}.lfilters select{flex:1 1 95px}
  table,tbody{display:block}thead{display:none}
  tr{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:9px 6px;padding:16px 0;border-top:1px solid var(--border-subtle)}
  td{white-space:normal;overflow-wrap:anywhere;padding:0;border:0;grid-column:1}
  .type,.qty,.state{grid-column:2;text-align:right}
  .type{grid-row:1;font-weight:650}.qty{grid-row:2}.state{grid-row:3}
  .by::before{content:"經辦人 ";color:var(--text-muted)}
  .qty::before{content:"變動 / 結存";display:block;font-size:11px;color:var(--text-muted)}
  td.by{grid-column:1/-1}.note{max-width:100%}
}
</style>
