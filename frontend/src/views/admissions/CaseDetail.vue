<script setup>
import { computed } from 'vue';
import { CalendarDays, Phone, Check, CalendarClock, PhoneCall, FileSignature, UserPlus, Pencil, ArrowUpRight, MapPin } from 'lucide-vue-next';
import { active, events, numberOf, stages, timeLabel } from './model.js';

const p = defineProps({detail:Object,user:Object,contact:Function,busy:Boolean});
const emit = defineEmits(['open','link','focus','dispatch']);
const item = computed(() => p.detail.item);
const canWrite = p.user.role !== 'director';
const academic = ['admin','academic'].includes(p.user.role);
function eventNote(note) {
  return note.replace(/^(轉交負責人 |負責人 )([^\n·]+?)(?= · |$)/gm, (_, label, key) => label + p.contact(key));
}
const steps = computed(() => {
  const r = item.value;
  const followed = p.detail.events.findLast(e => e.kind === 'follow');
  return [['諮詢',r.first_day],['跟進',followed?.day],['到訪',r.visit_day],['簽約',r.signed_day],['入學',r.enrolled_day]];
});
const actions = computed(() => {
  const r = item.value;
  if (!canWrite || r.stage === 'enrolled') return [];
  if (r.stage === 'closed') return [['reopen','重新跟進',PhoneCall]];
  if (r.stage === 'signed') return academic ? [['enrol','辦理入學',UserPlus],['sign','追加合同',FileSignature]] : [];
  const follow = ['follow','新增跟進',PhoneCall];
  const visit = ['visit',r.visit_day?'再次到訪':'確認到訪',MapPin];
  const book = ['book',r.appointment?'更改預約':'預約到訪',CalendarClock];
  const sign = ['sign','登記簽約',FileSignature];
  if (r.visit_day) return academic ? [sign,follow,visit] : [follow,visit];
  const work = r.appointment ? [visit,follow,book] : r.stage==='following' ? [book,follow,visit] : [follow,book,visit];
  if (academic) work.push(sign);
  return work;
});
</script>

<template>
  <div class="dossier">
    <div class="namebar">
      <div>
        <h2>{{item.name}} <span class="status">{{stages[item.stage]}}</span></h2>
        <p>{{numberOf(item)}}　·　{{item.exam_year}} 屆{{item.track}}　·　{{item.program || '班型待定'}}</p>
      </div>
      <button v-if="active(item) && canWrite" class="minor" :disabled="busy" @click="emit('open','edit')"><Pencil/>編輯資料</button>
    </div>
    <div class="milestones" aria-label="已完成的里程碑">
      <div v-for="[name,date] in steps" :key="name" :class="{done:date}">
        <span><i><Check v-if="date"/></i>{{name}}</span>
        <small>{{date?.slice(5) || '—'}}</small>
      </div>
    </div>
    <dl>
      <div><dt>聯絡人</dt><dd>{{item.guardian || '未留姓名'}}{{item.relation?'（'+item.relation+'）':''}}</dd></div>
      <div><dt>聯絡電話</dt><dd>{{item.phone || '未提供'}}</dd></div>
      <div><dt>來源</dt><dd>{{item.source}}</dd></div>
      <div><dt>負責人</dt><dd>{{contact(item.owner)}}</dd></div>
      <div v-if="item.note" class="wide"><dt>諮詢備註</dt><dd>{{item.note}}</dd></div>
    </dl>
    <details v-if="detail.web?.length" class="web-history">
      <summary>官網留言 {{detail.web.length}} 筆 · 最近來自{{detail.web[0].source}} · {{detail.web[0].consent?'同意跟進':'未同意主動跟進'}}</summary>
      <div v-for="w in detail.web" :key="w.id">
        <b>{{timeLabel(w.created)}} · {{[w.source,w.utm_campaign,w.utm_content].filter(Boolean).join(' / ')}} {{w.first_case?'（首次）':''}}</b>
        <p>{{[w.program,w.subjects,w.consent?'同意跟進':'未同意主動跟進'].filter(Boolean).join(' · ')}}</p>
        <p v-if="w.questions.length">{{w.questions.join('、')}}</p>
        <p v-if="w.note">{{w.note}}</p>
        <small>回執 {{w.receipt}}</small>
      </div>
    </details>
    <div v-if="active(item)" class="next">
      <span v-if="item.appointment"><CalendarDays/>預約到訪 {{timeLabel(item.appointment)}}</span>
      <span><Phone/>{{ !item.consent ? '未同意主動跟進' : item.next_day ? '下次跟進 '+item.next_day : '已同意跟進，未排下次日期' }}</span>
    </div>
    <p v-if="user.role==='reception' && ['visited','signed'].includes(item.stage)" class="notice">
      {{item.signed_day?'已登記簽約，由教務辦理入學。':'家長決定報讀後，請交由教務登記簽約。'}}
    </p>
    <div v-if="item.student" class="success">
      <b>已入學 · {{item.student}}</b>
      <p>{{item.enrolled_day}} 編入 {{item.class_name}}，當時同步 {{item.synced}} 節課。</p>
      <div class="row">
        <button class="minor" @click="emit('link','registry',item.student)">學籍與報讀<ArrowUpRight/></button>
        <button class="minor" @click="emit('focus','group',item.class_name)">入學班級課表<ArrowUpRight/></button>
        <button class="minor" @click="emit('dispatch',item.class_name)">班級發放<ArrowUpRight/></button>
        <button class="minor" @click="emit('link','finance-tuition',item.student)">學費與合同<ArrowUpRight/></button>
      </div>
    </div>
    <div class="row actions" v-if="actions.length">
      <button v-for="([action,label,icon],index) in actions" :key="action"
        :class="['btn',{primary:!index}]" :disabled="busy" @click="emit('open',action)">
        <component :is="icon"/>{{label}}
      </button>
      <button v-if="active(item)" class="minor end" :disabled="busy" @click="emit('open','close')">結案</button>
    </div>
    <section v-if="detail.contracts.length" class="contracts">
      <h3>已簽合同 <small>{{item.student?'已轉入財務，收款以財務記錄為準':'入學後轉入財務，尚未收款入帳'}}</small></h3>
      <div v-for="c in detail.contracts" :key="c.code" class="contract">
        <div class="row"><b>{{c.code}}</b><span>{{c.day}} · {{c.subject}} {{Number(c.qty)}} {{c.unit}}</span><strong>¥ {{Number(c.amount).toFixed(2)}}</strong></div>
        <p v-if="c.note">{{c.note}}</p>
      </div>
    </section>
    <section class="history">
      <h3>接待紀錄 <small>{{detail.events.length}} 筆</small></h3>
      <ol>
        <li v-for="(entry,i) in detail.events" :key="i">
          <div class="row"><b>{{events[entry.kind]}}</b><time>{{entry.day}}</time><span>{{contact(entry.operator)}}</span></div>
          <p v-if="entry.note">{{eventNote(entry.note)}}</p>
        </li>
      </ol>
    </section>
  </div>
</template>

<style scoped>
.web-history {overflow-wrap:anywhere;background:var(--bg-track);padding:12px 16px;border-radius:10px;font-size:13px;line-height:1.7}
.web-history summary {cursor:pointer;color:var(--brand);font-weight:600}
.web-history div {border-top:1px solid var(--border-subtle);margin-top:10px;padding-top:10px}
.web-history p {margin:2px 0;white-space:pre-wrap}
.dossier {font-size:14px;overflow-wrap:anywhere}
.namebar,.row,.next,.next span,.milestones span,h2,h3 {display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.namebar {justify-content:space-between;align-items:flex-start}
.namebar>div {min-width:0;flex:1 1 240px}
h2 {font-size:23px;line-height:1.35;letter-spacing:0}
.status {border-radius:7px;background:var(--brand-bg);color:var(--brand);padding:4px 10px;font-size:13px;white-space:nowrap}
p {line-height:1.6;white-space:pre-line;margin:5px 0 0;color:var(--text-secondary);font-size:13px}
.minor {color:var(--brand);gap:5px;font-size:13px;min-height:30px}
.minor:hover {text-decoration:underline}
.minor svg,.next svg {width:15px;height:15px}
.milestones {display:grid;grid-template-columns:repeat(5,1fr);gap:4px;padding:13px 8px;border-radius:10px;margin:18px 0;background:var(--bg-subtle);color:var(--text-muted)}
.milestones>div {text-align:center}
.milestones>div+div {border-left:1px solid var(--border-subtle)}
.milestones span {font-size:13px;justify-content:center;gap:5px}
.milestones i {border-radius:50%;border:1px solid var(--border-strong);width:14px;height:14px;display:grid;place-items:center}
.milestones svg {width:11px;height:11px;stroke-width:3}
.milestones .done {color:var(--brand);font-weight:600}
.done i {background:var(--brand);border-color:var(--brand);color:white}
.milestones small {display:block;font-size:12px;margin-top:4px;font-variant-numeric:tabular-nums}
dl {display:grid;grid-template-columns:1fr 1fr;gap:12px 24px;margin:18px 0}
dl div {display:flex;gap:10px}
dt {min-width:60px;color:var(--text-muted);font-size:13px;line-height:1.65}
dd {margin:0;line-height:1.55;white-space:pre-line}
.wide {grid-column:1/-1}
.next {gap:10px 18px;color:var(--text-secondary);font-size:13px}
.next span {gap:6px}
.next svg {color:var(--brand)}
.actions {margin-top:20px;gap:8px}
.actions .btn {font-size:13px;padding:0 12px;min-height:36px}
.end {color:var(--text-secondary);padding:0 8px;margin-left:auto}
.success,.notice {background:#ebf8f4;color:#10644d;padding:14px 16px;border-radius:10px;margin-top:15px}
.success .row {margin-top:5px;gap:5px 16px}
.success .minor {color:#10644d;font-weight:600}
section {border-top:1px solid var(--border-subtle);margin-top:20px;padding-top:18px}
h3 {font-size:16px;margin:0 0 16px}
h3 small,.history .row,.contract .row {font-size:12px;font-weight:400;color:var(--text-muted)}
.contract {background:var(--bg-subtle);padding:12px;border-radius:8px;margin:8px 0}
.contract strong {font-size:15px;color:var(--text-primary);margin-left:auto}
ol {list-style:none;margin:0;padding:0}
li {position:relative;padding:0 0 19px 20px;border-left:1px solid var(--border-strong);margin-left:5px}
li:last-child {border-left-color:transparent;padding-bottom:0}
li::before {content:"";width:9px;height:9px;background:var(--border-strong);border-radius:50%;position:absolute;left:-5px;top:5px;box-shadow:0 0 0 3px white}
li:first-child::before {background:var(--brand)}
.row b {color:var(--text-primary);font-size:14px}
@media(max-width:1100px) and (min-width:861px),(max-width:610px){dl{grid-template-columns:1fr;gap:8px}.milestones{padding:12px 0}.actions .btn{padding:0 9px}.end{margin-left:0}}
@media(max-width:400px){.milestones i{display:none}.milestones .done span{text-decoration:underline;text-underline-offset:3px}}
</style>
