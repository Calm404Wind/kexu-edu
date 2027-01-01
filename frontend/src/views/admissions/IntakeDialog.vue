<script setup>
import { computed, reactive, ref, watch } from 'vue';
import BaseDialog from '../../components/layout/BaseDialog.vue';
import { roles } from '../../config/navigation.js';
import { today, add } from '../../utils/date.js';
import { numberOf, stages, proposedId } from './model.js';
import { phoneKey } from '../../utils/contactSearch.js';

const p = defineProps({action:String, detail:Object, db:Object, api:Function, user:Object});
const emit = defineEmits(['close','saved','original']);
const a = p.action;
const r = p.detail?.item || {};
const isProfile = ['create','edit'].includes(a);
const isPlan = isProfile || a==='follow';
const day = today();
const firstYear = p.db.exam_year ?? (Number(day.slice(0,4)) + (Number(day.slice(5,7))>=9 ? 1 : 0));
const matches = a==='enrol' ? p.db.students.filter(x=>x.real_name.trim()===r.name) : [];
const grade = r.track==='高考' ? '高三' : '初三';
const person = reactive({
  name:r.name || '', track:r.track || '中考', exam_year:r.exam_year || firstYear, program:r.program || '',
  guardian:r.guardian || '', relation:r.relation || '', phone:r.phone || '', source:r.source || '',
});
const plan = reactive({
  consent:!!r.consent, owner:r.owner || p.user.username,
  next_day:a==='follow'?'':r.next_day || '',
});
const f = reactive({
  first_day: r.first_day || day, day, note:isProfile ? r.note || '' : '',
  appointment:r.appointment?.slice(0,16) || add(day,1)+'T15:00',
  code:r.id ? numberOf(r)+'-'+String(p.detail.contracts.length+1).padStart(2,'0') : '',
  subject:'全科',qty:'1',amount:'',unit:'期',
  mode:matches.length?'existing':'new', student:a==='enrol'?proposedId(r,p.db.students):'',
  existing:'',grade,class_name:'',sync:false,confirm_new:false,confirm_year:false,
});
watch(()=>f.class_name,()=>{f.confirm_year=false; error.value='';});
const chosenClass = computed(()=>p.db.classes.find(c=>c.class_name===f.class_name));
const differentCourse = computed(()=>chosenClass.value?.course && r.program && chosenClass.value.course!==r.program);
const expectedYear = r.exam_year ? (r.exam_year-1)+'–'+r.exam_year : '';
function mismatch(c) {
  if (c.exam_year && c.exam_year !== r.exam_year) return c.exam_year+' 屆，學年不符';
  if (c.track && c.track !== r.track) return '考試類別不符';
  return '';
}
const hasClass = computed(()=>p.db.classes.some(c=>!mismatch(c) && !full(c)));
const sharedPhone = computed(()=>{
  const phone = phoneKey(person.phone);
  return phone.length>=7 && p.db.items.some(x=>x.id!==r.id && phoneKey(x.phone)===phone);
});
const full = c => c.capacity>0 && c.count>=c.capacity;
const slots = c => c.capacity ? (full(c)?'已滿':'餘 '+(c.capacity-c.count)+' 位') : '不限人數';
const programs = [...new Set(['中考全科班','高考綜合班','夏考精講小班',...p.db.items.map(i=>i.program).filter(Boolean)])];
const subjects = [...new Set(['全科',...p.db.subjects])];
const signAfter = r.signed_day || r.visit_day || r.first_day;
const saved = {
  create:'已新增諮詢',edit:'已更新資料',book:'已保存預約',follow:'已記錄跟進',visit:'已記錄到訪',
  close:'已結案',reopen:'已重開諮詢',sign:'已登記簽約，待辦入學',enrol:'已完成入學分班，合同已轉入財務',
};
const title = {
  create:'新增諮詢',edit:'編輯資料',book:r.appointment?'更改預約':'預約到訪',follow:'新增跟進',
  visit:r.visit_day?'再次到訪':'確認到訪',close:'結案',reopen:'重新跟進',sign:r.signed_day?'追加合同':'登記簽約',enrol:'辦理入學',
}[a];
const noteLabel = {create:'諮詢備註',edit:'諮詢備註',follow:'跟進內容',visit:'到訪情況',book:'預約備註',sign:'合同備註',close:'結案原因',reopen:'重開說明'};
const error = ref(''), saving = ref(false), duplicateReason = ref(''), duplicates = ref([]);
watch(()=>plan.consent, yes=>{if(!yes) plan.next_day='';});
watch(()=>[person.name,person.track,person.exam_year],()=>{
  duplicateReason.value=''; duplicates.value=[]; error.value='';
});
function fields() {
  if (isProfile) return {...person,...plan,note:f.note,duplicate_reason:duplicateReason.value,
    ...(a==='create'?{first_day:f.first_day}:{})};
  if (a==='follow') return {...plan,day:f.day,note:f.note};
  if (a==='visit') return {day:f.day,note:f.note,owner:plan.owner};
  if (a==='book') return {appointment:f.appointment,note:f.note};
  if (a==='sign') return {day:f.day,code:f.code,subject:f.subject,unit:f.unit,qty:f.qty,amount:f.amount,note:f.note};
  if (a==='enrol') return {mode:f.mode,student:f.mode==='new'?f.student:f.existing,grade:f.grade,
    class_name:f.class_name,sync:f.sync,confirm_new:f.confirm_new,confirm_year:f.confirm_year};
  return {note:f.note};
}
async function submit() {
  if (saving.value) return;
  saving.value = true;
  error.value = '';
  try {
    const path = a==='create' ? 'admissions' : 'admissions/'+r.id+'/'+a;
    const data = await p.api(path,'POST',{version:r.version,...fields()});
    emit('saved',data,saved[a]);
  } catch(e) {
    error.value = e.message;
    if (isProfile && e.conflicts?.[0]?.exam_year) duplicates.value=e.conflicts;
  } finally {saving.value=false;}
}
</script>

<template>
  <BaseDialog :title="title" :saving="saving" :error="error" :style="{width:'min(650px,calc(100vw - 24px))'}"
    @close="emit('close')" @submit="submit">
    <div v-if="!isProfile" class="summary"><strong>{{r.name}}</strong>　{{r.exam_year}} 屆{{r.track}} · {{r.program || '班型待定'}} · {{numberOf(r)}}</div>
    <div v-if="isProfile" class="fields">
      <label>考生姓名<input v-model="person.name" required maxlength="120" autocomplete="off" placeholder="按學生姓名查重" /></label>
      <label>首次諮詢日期<input v-model="f.first_day" required type="date" :max="day" :disabled="a==='edit'"/></label>
      <label>考試屆別<input v-model="person.exam_year" required type="number" min="2000" max="2099" /></label>
      <label>考試類別<select v-model="person.track"><option>中考</option><option>高考</option></select></label>
      <label>意向班型<input v-model="person.program" list="program-options" maxlength="120" placeholder="選擇或填寫班型"/></label>
      <datalist id="program-options"><option v-for="s in programs" :key="s">{{s}}</option></datalist>
      <label>諮詢來源<input v-model="person.source" :readonly="detail?.web?.some(w=>w.first_case)" list="source-options" maxlength="120" placeholder="可留空或填寫渠道"/></label>
      <datalist id="source-options"><option v-for="s in ['官網','抖音','小紅書','微信視頻號','朋友介紹','到校諮詢','電話','其他']" :key="s">{{s}}</option></datalist>
      <label>家長或聯絡人<input v-model="person.guardian" maxlength="120" autocomplete="off" placeholder="可稍後補充"/></label>
      <label>與考生關係<input v-model="person.relation" maxlength="120" placeholder="如母親、父親、本人"/></label>
      <label>聯絡電話<input v-model="person.phone" type="tel" maxlength="120" autocomplete="off" placeholder="可稍後補充"/></label>
      <label>負責人<select v-model="plan.owner" required><option v-for="u in db.owners" :key="u.username" :value="u.username">{{u.display_name}} · {{roles[u.role]}}</option></select></label>
      <p v-if="sharedPhone" class="hint wide caution">其他記錄用過這個電話。請核對考生姓名和屆別，兄弟姊妹可共用電話。</p>
    </div>

    <div v-if="a==='follow'||a==='visit'" class="fields">
      <p v-if="a==='follow' && !r.consent" class="hint wide">未取得主動跟進同意。可記錄家長主動來詢，獲同意後再安排聯絡。</p>
      <label v-if="a==='follow'">跟進日期<input v-model="f.day" type="date" :max="day" :min="f.first_day" required/></label>
      <label v-else>實際到訪日期<input type="date" v-model="f.day" :min="r.visit_day || f.first_day" :max="day" required/></label>
      <label>{{a==='visit'?'到訪後負責人':'負責人'}}<select v-model="plan.owner" required><option v-for="u in db.owners" :key="u.username" :value="u.username">{{u.display_name}} · {{roles[u.role]}}</option></select></label>
    </div>
    <div v-if="isPlan" class="fields options">
      <label class="check"><input v-model="plan.consent" type="checkbox"/>家長已同意主動跟進</label>
      <label>下次跟進日期<input v-model="plan.next_day" type="date" :min="a==='follow'?f.day:f.first_day" :disabled="!plan.consent"/></label>
      <p class="hint wide" v-if="a==='follow' && r.next_day">原定 {{r.next_day}} 跟進。留空會結束這次提醒。</p>
    </div>
    <label v-if="a==='book'">預約到訪時間<input type="datetime-local" v-model="f.appointment" :min="f.first_day+'T00:00'" required/></label>
    <p v-if="a==='close'" class="hint">結案後取消預約和跟進提醒，保留歷史紀錄。家長再次聯絡時可重開。</p>

    <template v-if="a==='sign'">
      <p v-if="!hasClass" class="hint caution">目前沒有 {{expectedYear}} 學年可選的{{r.track}}班級。簽約前請先核對屆別和開班安排。</p>
      <p class="hint">{{r.visit_day || r.signed_day ? '' : '尚無到訪紀錄，將計為直接簽約。'}}請核對線下合同。儲存後會鎖定考生資料和合同，入學時轉入財務，收款另行登記。</p>
      <div class="fields">
        <label>合同編號<input v-model="f.code" maxlength="120" required/></label>
        <label>簽約日期<input v-model="f.day" type="date" :min="signAfter" :max="day" required/></label>
        <label>科目<select v-model="f.subject"><option v-for="s in subjects" :key="s">{{s}}</option></select></label>
        <label>合同金額（元）<input v-model="f.amount" inputmode="decimal" required placeholder="例如 6800.00" maxlength="15"/></label>
        <label>購買數量<input v-model="f.qty" inputmode="decimal" required maxlength="13"/></label>
        <label>計費單位<select v-model="f.unit"><option v-for="u in ['期','次','小時','課時']" :key="u">{{u}}</option></select></label>
      </div>
    </template>
    <label v-if="a!=='enrol'">{{noteLabel[a]}}<textarea v-model="f.note" :required="a==='follow'||a==='close'" :maxlength="a==='sign'?500:1000"
      :rows="isProfile ? 2 : 3" :placeholder="a==='follow'?'家長回覆、報讀意向與下一步':'請勿填寫證件號或付款資料'"/></label>
    <label class="check" v-if="a==='sign'"><input type="checkbox" required/>已核對考生和合同內容，確認雙方已簽約</label>

    <template v-if="a==='enrol'">
      <div class="fields">
        <label class="wide">學籍處理
          <select v-model="f.mode">
            <option value="new">建立新學籍</option>
            <option value="existing" :disabled="!matches.length">綁定已有學籍（{{matches.length}} 筆同名）</option>
          </select>
        </label>
        <template v-if="f.mode==='new'">
          <label>學生代號<input v-model="f.student" required maxlength="120"/></label>
          <label>年級<input v-model="f.grade" required maxlength="120"/></label>
          <p class="wide hint">將帶入{{r.guardian ? '聯絡人 '+r.guardian+' '+r.phone : '已登記的聯絡資料'}}。{{matches.length?'':'未找到同名學籍，舊生請先核對姓名及代號。'}}</p>
          <label class="check wide" v-if="matches.length"><input type="checkbox" v-model="f.confirm_new" required/>已核對同名學籍 {{matches.map(s=>s.name).join('、')}}，確定是不同學生</label>
        </template>
        <template v-else>
          <label class="wide">選擇已有學籍
            <select v-model="f.existing" required>
              <option value="">請核對代號後選擇</option>
              <option v-for="s in matches" :key="s.name" :value="s.name">{{s.name}} · {{s.real_name}} {{s.grade}} {{s.year}} {{s.groups.join('、')}}</option>
            </select>
          </label>
          <p class="wide hint">只新增報讀關係，保留原學籍、聯絡資料和其他班級。</p>
        </template>
        <label class="wide">入讀班級
          <select v-model="f.class_name" required>
            <option value="">請選擇班級</option>
            <option v-for="c in db.classes" :key="c.class_name" :value="c.class_name" :disabled="full(c) || !!mismatch(c)">{{c.class_name}} · {{c.year || '學年待核對'}} · {{mismatch(c) || slots(c)}}</option>
          </select>
        </label>
        <p v-if="!hasClass" class="wide hint caution">目前沒有 {{expectedYear}} 學年可選的{{r.track}}班級，請先到「學籍與報讀」設定班級或名額。</p>
        <p v-else-if="chosenClass" class="wide hint">
          {{chosenClass.course}} · 已報 {{chosenClass.count}} 人 · {{slots(chosenClass)}}。請核對班型與考試屆別。
        </p>
        <p v-else class="wide hint">{{r.exam_year}} 屆{{r.track}}對應 {{expectedYear}} 學年。不同屆別或考試類別的班級不可選。</p>
        <label v-if="chosenClass && !chosenClass.exam_year" class="check wide caution"><input v-model="f.confirm_year" type="checkbox" required/>班級學年格式未能識別，已核對此班適用於 {{r.exam_year}} 屆{{r.track}}</label>
        <label v-if="differentCourse" :key="f.class_name" class="check wide caution"><input type="checkbox" required/>班級與原意向可能不符，已確認改讀此班</label>
        <label class="check wide"><input v-model="f.sync" type="checkbox"/>同時加入該班未開始的集體課</label>
        <p class="wide hint">個別課與過往名單保持不變。如遇滿班或排課衝突，會保留簽約狀態，整筆入學可重新辦理。</p>
      </div>
      <p class="summary">確認後立即分班，將 {{detail.contracts.length}} 份合同轉入「學費與合同」。實收款項需另行登記。</p>
    </template>
    <template #error>
      <div v-if="duplicates.length" class="duplicates">
        <button v-for="d in duplicates" type="button" class="btn" :key="d.id" @click="emit('original',d.id)">查看 {{numberOf(d)}} · {{d.name}} · {{stages[d.stage]}}</button>
        <label>同名不同人核對說明<input v-model="duplicateReason" required maxlength="300" placeholder="確為不同人時才另建記錄"/></label>
      </div>
    </template>
    <template #footer>
      <button type="button" class="btn" @click="emit('close')">取消</button>
      <button type="submit" class="btn primary" :class="{redbtn:a==='close'}" :disabled="saving || (a==='enrol' && (!chosenClass || full(chosenClass) || !!mismatch(chosenClass)))">
        {{saving?'正在儲存…':a==='enrol'?'確認入學分班':a==='close'?'確認結案':a==='sign'?'確認登記':'儲存'}}
      </button>
    </template>
  </BaseDialog>
</template>

<style scoped>
.fields {display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:13px 16px}
.fields label {min-width:0}
.fields select {text-overflow:ellipsis}
.wide {grid-column:1/-1}
.options {background:var(--bg-subtle);padding:12px 14px;border-radius:10px}
.hint,.summary {font-size:13px;line-height:1.65;margin:0;color:var(--text-secondary);overflow-wrap:anywhere}
.summary {color:var(--info);background:var(--brand-bg);padding:11px 14px;border-radius:9px}
.caution {color:var(--warning);background:var(--warning-bg);padding:10px;border-radius:8px}
.check input {flex:none;accent-color:var(--brand)}
.duplicates {display:grid;gap:10px;margin-top:10px}
.duplicates .btn {overflow-wrap:anywhere;white-space:normal}
@media(max-width:520px){.fields{grid-template-columns:minmax(0,1fr);gap:10px}.options{padding:10px}}
</style>
