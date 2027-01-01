<script setup>
import { computed, onMounted, ref } from 'vue';
import { ArrowUpRight, ChartNoAxesCombined, Inbox, Search } from 'lucide-vue-next';
import BaseDialog from '../../components/layout/BaseDialog.vue';
import { numberOf, stages, timeLabel } from './model.js';
import { contactSearch } from '../../utils/contactSearch.js';

const p = defineProps({ db:Object, api:Function, user:Object, toast:Function });
const emit = defineEmits(['view','refresh','report']);
const local = import.meta.env.VITE_PORTAL_PREVIEW === '1';
const writable = p.user.role !== 'director';
const box = ref({items:[],review:0,unread:0,channels:{}});
const mode = ref('all'), query = ref(''), error = ref(''), loading = ref(false);
const reviewing = ref(null), choice = ref(''), reason = ref(''), saving = ref(false);
const records = computed(() => new Map(p.db.items.map(item=>[item.id,item])));
const candidates = computed(() => reviewing.value?.case_ids.map(id=>records.value.get(id)).filter(Boolean) || []);
const tabs = computed(() => [
  ['all','全部',box.value.items.length],['open','待處理',box.value.unread],
  ['review','待核對',box.value.review],['done','已處理',box.value.items.length-box.value.unread]
]);
const rows = computed(() => {
  const matches = contactSearch(query.value);
  return box.value.items.filter(r => {
    if (mode.value==='review' && r.status!=='review') return false;
    if (mode.value==='open' && r.handled || mode.value==='done' && !r.handled) return false;
    return matches(r.phone, [r.name,r.guardian,r.phone,r.source,r.utm_campaign,r.utm_content,r.receipt,r.program]);
  });
});
const contact = key => p.db.owners.find(u=>u.username===key)?.display_name || key;
async function load() {
  if (loading.value || reviewing.value || saving.value) return;
  loading.value = true;
  error.value = '';
  try { box.value = await p.api('admissions/web/inbox'); }
  catch (e) { error.value = e.message; }
  finally { loading.value = false; }
}
function review(row) {
  error.value = '';
  choice.value = reason.value = '';
  reviewing.value = row;
}
async function resolve(row) {
  if (saving.value) return;
  const data = row.status!=='review' ? {action:'read'} : choice.value==='new' ?
    {action:'new',reason:reason.value} : {action:'link',case_id:choice.value};
  saving.value = true;
  error.value = '';
  try {
    const result = await p.api('admissions/web/'+row.id+'/resolve','POST',data);
    reviewing.value = null;
    saving.value = false;
    p.toast(data.action==='read'?'已標記處理，請在報讀檔案記錄跟進。':'已完成核對並保存留言。');
    emit('refresh');
    emit('view', result.case_id);
  } catch (e) { error.value = e.message; }
  finally { saving.value = false; }
}
defineExpose({load, changedView:()=>!reviewing.value && !saving.value});
onMounted(load);
</script>

<template>
  <div class="inbox">
    <div class="bar">
      <label class="find"><Search/><input type="search" v-model="query" aria-label="搜尋官網諮詢" placeholder="姓名、電話、渠道、活動或回執"/></label>
      <div class="links">
        <a v-if="local" href="/family/consult.html" target="_blank" rel="noopener noreferrer">家長諮詢單<ArrowUpRight/></a>
        <button class="btn" @click="emit('report')"><ChartNoAxesCombined/>渠道轉化</button>
      </div>
    </div>
    <div class="list">
      <div class="bar filters">
        <div class="tabs"><button v-for="[value,title,count] in tabs" :key="value" :aria-pressed="mode===value"
          @click="mode=value">{{title}} {{count}}</button></div>
        <small>同名、同屆、同類別且電話相符的留言會自動關聯舊檔。</small>
      </div>
      <div v-if="error && !reviewing" class="error" role="alert">{{error}} <button class="btn" @click="load">重新整理</button></div>
      <article v-for="r in rows" :key="r.id" :class="{unread:!r.handled}">
        <div>
          <div class="heading"><h3>{{r.name}}</h3><span class="tag" :class="r.status">{{ {new:'新建檔',repeat:'再次諮詢',review:'待核對'}[r.status] }}</span></div>
          <p>{{r.exam_year}} 屆{{r.track}} · {{r.program}}</p>
          <p>{{[r.guardian,r.relation,r.phone].filter(Boolean).join(' · ')}}</p>
          <small :class="{warn:!r.consent}">{{r.consent?'同意聯絡跟進':'未同意主動跟進'}}</small>
        </div>
        <div>
          <div class="source"><b>{{r.source}}</b><span v-if="r.utm_campaign">活動 {{r.utm_campaign}}</span><span v-if="r.utm_content">素材 {{r.utm_content}}</span></div>
          <small v-if="r.declared_source">家長自述來源 · {{box.channels?.[r.declared_source] || r.declared_source}}</small>
          <p v-if="r.subjects">選科 · {{r.subjects}}</p>
          <p v-if="r.questions.length">{{r.questions.join('、')}}</p>
          <p v-if="r.note" class="note">{{r.note}}</p>
          <small>{{timeLabel(r.created)}}　{{r.receipt}}</small>
        </div>
        <div class="operations">
          <small v-if="records.has(r.case_id)">{{numberOf(records.get(r.case_id))}} · {{contact(records.get(r.case_id).owner)}}</small>
          <small v-if="r.handled">已由 {{contact(r.handled_by)}} 處理</small>
          <template v-if="r.status==='review'">
            <small class="warn">同名記錄需核實身份</small>
            <button class="btn primary" v-if="writable" :disabled="saving" @click="review(r)">核對檔案</button>
          </template>
          <template v-else>
            <button v-if="!r.handled && writable" class="btn primary" :disabled="saving" @click="resolve(r)">標記處理並開啟</button>
            <button class="btn" @click="emit('view',r.case_id)">查看報讀<ArrowUpRight/></button>
          </template>
        </div>
      </article>
      <div v-if="!rows.length && !error" class="empty">
        <Inbox/><p>{{loading?'正在讀取官網留言…':box.items.length?'沒有符合條件的留言':'家長提交諮詢後，留言會出現在這裡。'}}</p>
      </div>
    </div>
    <BaseDialog v-if="reviewing" title="核對同名考生" :saving="saving" :error="error"
      @close="reviewing=null;error=''" @submit="resolve(reviewing)">
      <div class="match">
        <div><b>{{reviewing.name}} · {{reviewing.exam_year}} 屆{{reviewing.track}}</b>
          <p>本次留言　{{reviewing.guardian}}　{{reviewing.phone}} · {{reviewing.program}}</p></div>
        <p>請先核實身份。關聯後保留原檔的聯絡方式、跟進意願和首次渠道，另存本次留言。</p>
        <label v-for="item in candidates" :key="item.id">
          <input required type="radio" name="target" v-model="choice" :value="item.id"/>
          <span><b>關聯 {{numberOf(item)}} · {{stages[item.stage]}}</b><br/>{{item.guardian || '未留姓名'}}　{{item.phone || '未留電話'}} · {{contact(item.owner)}}<br/>{{item.program}} · {{item.first_day}} 首詢</span>
        </label>
        <label><input required name="target" type="radio" v-model="choice" value="new"/>不同考生，另建報讀檔案</label>
        <textarea v-if="choice==='new'" v-model.trim="reason" rows="2" required maxlength="300" aria-label="重名核對說明" placeholder="請填寫已確認為不同考生的依據"/>
      </div>
      <template #footer>
        <button type="button" class="btn" @click="reviewing=null;error=''">取消</button>
        <button class="btn primary" type="submit" :disabled="saving || !choice || choice==='new'&&!reason">{{choice==='new'?'確認另建':'確認關聯'}}</button>
      </template>
    </BaseDialog>
  </div>
</template>

<style scoped>
.inbox,.match {display:grid;gap:14px;min-width:0;grid-template-columns:minmax(0,1fr)}
.bar,.links,.heading,.source,.tabs,.find,.links a {display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.bar {justify-content:space-between}
.links a {font-size:13px;text-decoration:none;color:var(--brand);font-weight:600;gap:4px}
.links svg,.find svg {width:16px;height:16px}
.find {position:relative;flex:1 1 255px;max-width:410px}
.find input {width:100%;height:38px;border:1px solid var(--border-strong);border-radius:9px;padding:0 12px 0 36px;font-size:13px;background:white;outline:none}
.find input:focus {outline:2px solid var(--focus-ring)}
.find svg {position:absolute;left:12px;color:var(--text-muted);pointer-events:none}
.list {border:1px solid var(--border-subtle);border-radius:14px;background:white;box-shadow:var(--shadow-card);overflow:hidden}
.filters {padding:14px 18px}
.tabs {gap:5px}
.tabs button {border-radius:8px;padding:7px 10px;font-size:13px;color:var(--text-secondary)}
.tabs button[aria-pressed=true],.tag {background:var(--bg-track);color:var(--brand);font-weight:650}
article {display:grid;grid-template-columns:minmax(180px,1fr) minmax(240px,1.6fr) minmax(145px,auto);gap:24px;padding:21px 24px;border-top:1px solid var(--border-subtle);overflow-wrap:anywhere;font-size:14px;line-height:1.6}
.unread {box-shadow:inset 3px 0 var(--brand)}
h3 {margin:0;font-size:16px}
.tag {font-size:12px;border-radius:6px;padding:2px 7px}
.tag.new {color:#13724f;background:#e4f7ed}
.tag.review {color:#955311;background:#fff2dc}
.warn {color:#9b5613}
p {margin:4px 0;color:var(--text-secondary)}
small {font-size:12px;color:var(--text-muted)}
.note {white-space:pre-wrap}
.source {color:var(--brand);gap:5px 14px}
.source span {font-size:13px;color:var(--text-secondary)}
.operations {display:flex;gap:8px;align-items:flex-end;flex-direction:column;align-self:center}
.empty {padding:52px 18px;text-align:center;color:var(--text-muted)}
.match {line-height:1.6;font-size:14px;overflow-wrap:anywhere}
.match label {display:flex;flex-direction:row;gap:12px;padding:12px;border:1px solid var(--border-subtle);border-radius:10px;align-items:center;cursor:pointer}
.match input {width:17px;height:17px;flex:none}
@media(max-width:990px){article {grid-template-columns:1fr 1.25fr;gap:12px}.operations {grid-column:1/-1;flex-flow:row wrap;align-items:center}}
@media(max-width:660px){article {grid-template-columns:minmax(0,1fr);padding:16px}.tabs button {padding:6px 5px;font-size:12px}.filters {padding:12px}.find {max-width:none}}
</style>
