<script setup>
import { ref, computed } from 'vue';
import { ArrowUpRight, ChevronRight, Check, CalendarDays, SlidersHorizontal, RefreshCw, Bell, Plus, Trash2, ListChecks } from 'lucide-vue-next';
import { dateName, now, today, mon, add } from '../../utils/date.js';
import { roles } from '../../config/navigation.js';
import CampusScene from '../../components/layout/CampusScene.vue';
import BaseDialog from '../../components/layout/BaseDialog.vue';
import { shortcuts } from './shortcuts.js';

const p = defineProps(['workspace','navigation','api','user','db','toast','week','tasks','tools','busy','page','routeTab']);
const emit = defineEmits(['go','refresh','detail','changed']);
const clock = now();
const greeting = Number(clock.slice(11,13)) < 12 ? '上午好' : Number(clock.slice(11,13)) < 18 ? '下午好' : '晚上好';
const date = today();
const dayTitle = date.replace(/^(\d+)-0?(\d+)-0?(\d+)$/, '$1 年 $2 月 $3 日') + '　星期' + dateName(date);
const profile = computed(() => p.workspace.school);
const catalog = computed(() => [...p.navigation.pages.filter(x => x.key !== 'home'), ...p.tools]);
const quick = computed(() => shortcuts(p.user.role,p.workspace.favorites,catalog.value));
const editing = ref(null), saving = ref(false), error = ref('');
const openTasks = computed(() => p.tasks.filter(t => t.count));
const todo = ref(''), showDone = ref(false), taskBusy = ref(false), taskError = ref('');
const personal = computed(() => p.workspace.tasks.filter(t => t.done === showDone.value));
const hasAgenda = computed(() => p.navigation.pages.some(x => x.key === 'week'));
const inWeek = computed(() => mon(date) === p.week);
const agenda = computed(() => p.db.lessons.filter(l => l.published && (!inWeek.value || l.date === date))
  .sort((a,b) => (a.date+a.start).localeCompare(b.date+b.start)));
const scope = computed(() => inWeek.value ? '今日課程' : p.week.slice(5).replace('-','/') + ' – ' + add(p.week,6).slice(5).replace('-','/'));
const color = group => ({outreach:'amber',teaching:'teal',resources:'violet',finance:'green',salary:'green',
  documents:'peach',system:'slate',admissions:'amber',publicity:'peach',research:'violet'}[group] || 'blue');
function toggle(key) {
  const list = editing.value;
  if (list.includes(key)) editing.value = list.filter(k => k !== key);
  else if (list.length < 6) editing.value = [...list,key];
}
async function save(pages) {
  if (saving.value) return;
  saving.value = true;
  error.value = '';
  try {
    const result = await p.api('portal/favorites','PUT',{pages});
    emit('changed',result);
    editing.value = null;
    p.toast('已更新常用功能');
  } catch(e) { error.value = e.message; }
  finally { saving.value = false; }
}
async function task(data) {
  if (taskBusy.value) return;
  taskBusy.value = true;
  taskError.value = '';
  try {
    const row = await p.api('portal/tasks','POST',data);
    const rest = p.workspace.tasks.filter(t => t.id !== row.id);
    if (!data.remove) rest.unshift(row);
    emit('changed',{tasks:rest});
    if (!data.id) { todo.value = ''; showDone.value = false; }
  } catch(e) { taskError.value = e.message; }
  finally { taskBusy.value = false; }
}
</script>
<template>
  <div class="portal">
    <section class="intro">
      <div class="intro-text">
        <div class="context-line"><strong>{{ profile.name }}</strong><span v-if="profile.school_year">{{ profile.school_year }}</span>{{ profile.term }}</div>
        <h1>{{ greeting }}，{{ user.display_name }}</h1>
        <div class="today"><CalendarDays/>{{ dayTitle }}<i></i>{{ roles[user.role] }}</div>
      </div>
      <CampusScene class="illustration"/>
    </section>
    <div v-if="profile.notice" class="news"><Bell/><b>校內公告</b><span>{{ profile.notice }}</span></div>
    <div class="columns">
      <div class="column">
        <section class="paper">
          <div class="section-title"><h2>常用功能</h2>
            <button class="action" :disabled="busy" @click="error = ''; editing = quick.map(q=>q.key)"><SlidersHorizontal/>自訂</button>
          </div>
          <div class="shortcuts" v-if="quick.length">
            <component :is="item.href ? 'a' : 'button'" v-for="item in quick" :key="item.key"
              :href="item.href" :target="item.href ? '_blank' : null" rel="noopener noreferrer"
              @click="!item.href && emit('go',item.key)">
              <span class="symbol" :class="color(item.group)"><component :is="item.icon"/></span>
              <span>{{ item.title }}<ArrowUpRight v-if="item.href" class="external"/></span>
            </component>
          </div>
          <p v-else class="sub">點選「自訂」加入常用功能。</p>
        </section>
        <section class="paper directory">
          <div class="section-title"><h2>全部功能</h2>
            <button class="action" :disabled="busy" @click="emit('refresh')"><RefreshCw :class="{spin:busy}"/>更新</button>
          </div>
          <div v-for="group in navigation.groups" :key="group.key" class="department">
            <h3 :class="color(group.key)"><component :is="group.icon"/>{{ group.title }}</h3>
            <div class="entries">
              <button v-for="entry in group.children" :key="entry.key" @click="emit('go',entry.key)">
                {{ entry.title }}<ChevronRight/>
              </button>
            </div>
          </div>
        </section>
      </div>
      <div class="column">
        <section v-if="openTasks.length" class="paper reminders">
          <div class="section-title"><h2>業務提醒</h2><span class="sub">{{ openTasks.length }} 類待辦</span></div>
          <button v-for="t in openTasks" :key="t.label" @click="emit('go',t.page,t.tab)">
            <span class="point"></span>{{ t.label }}<b>{{ t.count }}</b><ChevronRight/>
          </button>
        </section>
        <section v-if="hasAgenda" class="paper day-list">
          <div class="section-title">
            <h2>{{ scope }}</h2>
            <button class="action" @click="emit('go','week')">查看課表<ChevronRight/></button>
          </div>
          <p class="sub" v-if="!agenda.length">這段時間沒有已發佈的課程。</p>
          <button class="lesson-row" v-for="l in agenda.slice(0,4)" :key="l.id" @click="emit('detail',l)">
            <span class="lesson-time"><strong>{{ l.start }}</strong><small>{{ inWeek ? l.end : '週' + dateName(l.date) }}</small></span>
            <span class="lesson-info"><strong>{{ l.subject }}　{{ l.group || l.kind }}</strong>
              <small>{{ [l.teacher,l.room].filter(Boolean).join(' · ') || '未安排教師或教室' }}</small></span>
            <ChevronRight/>
          </button>
          <button class="action more" v-if="agenda.length>4" @click="emit('go','week')">查看全部 {{ agenda.length }} 節課</button>
        </section>
        <section class="paper personal">
          <div class="section-title">
            <h2>個人待辦</h2>
            <button class="action" @click="showDone = !showDone">{{ showDone ? '返回待辦' : '已完成' }}
              {{ workspace.tasks.filter(t => t.done !== showDone).length }}</button>
          </div>
          <form v-if="!showDone" @submit.prevent="todo.trim() && task({body:todo.trim()})">
            <input v-model="todo" :disabled="taskBusy" aria-label="新增個人待辦" placeholder="新增待辦，僅自己可見" maxlength="100" />
            <button :disabled="!todo.trim() || taskBusy" aria-label="加入待辦"><Plus/></button>
          </form>
          <div v-if="taskError" role="alert" class="error">{{ taskError }}</div>
          <p v-if="!personal.length" class="quiet"><ListChecks/>{{ showDone ? '暫無已完成事項' : '目前沒有個人待辦' }}</p>
          <div class="task-item" v-for="item in personal" :key="item.id">
            <label><input type="checkbox" :checked="item.done" :disabled="taskBusy"
              @change.prevent="task({id:item.id,done:!item.done})" />{{ item.body }}</label>
            <button v-if="item.done" class="bare" :disabled="taskBusy" aria-label="刪除已完成待辦"
              @click="task({id:item.id,remove:true})"><Trash2/></button>
          </div>
        </section>
      </div>
    </div>
    <BaseDialog v-if="editing" title="自訂常用功能" :saving="saving" :error="error" @close="editing=null" @submit="save(editing)">
      <p class="sub">按選取順序顯示，可選 {{ editing.length }} / 6 項。</p>
      <div class="picklist">
        <button type="button" v-for="entry in catalog.filter(it=>it.available!==false)" :key="entry.key"
          :aria-pressed="editing.includes(entry.key)" :disabled="editing.length>=6 && !editing.includes(entry.key)" @click="toggle(entry.key)">
          <component :is="entry.icon"/><span>{{ entry.title }}</span><b v-if="editing.includes(entry.key)">{{ editing.indexOf(entry.key)+1 }}</b>
        </button>
      </div>
      <template #footer>
        <button type="button" class="text" @click="save(null)">恢復預設</button>
        <button type="button" class="btn" @click="editing=null">取消</button>
        <button class="btn primary"><Check/>儲存</button>
      </template>
    </BaseDialog>
  </div>
</template>
<style scoped>
.portal,.column {display:flex;flex-direction:column;gap:18px;min-width:0}
.portal {max-width:1510px;margin:auto}
.intro {display:flex;align-items:center;position:relative;isolation:isolate;overflow:hidden;background:linear-gradient(105deg,#e5edff 4%,#e1efff 53%,#c7e3ff);border-radius:17px;min-height:166px}
.intro-text {position:relative;padding:24px 30px;max-width:72%;color:#34598a;overflow-wrap:anywhere}
.intro h1 {font-size:clamp(23px,2.2vw,32px);margin:9px 0;color:#172f56}
.context-line,.today,.news,.section-title,.department h3,.task-item,.quiet {display:flex;align-items:center;gap:9px}
.context-line,.today {font-size:13px;flex-wrap:wrap;gap:7px}
.context-line strong {font-weight:700;font-size:14px;letter-spacing:.04em}
.context-line span,.today i {border-left:1px solid #aac2dd;margin-left:6px;padding-left:13px}
.today i {height:13px;padding-left:6px}
.intro .illustration {position:absolute;z-index:-1;bottom:-12px;right:-4px;width:clamp(280px,32%,334px);mask-image:linear-gradient(90deg,transparent,#000 20%)}
.news {margin-top:-3px;font-size:13px;color:var(--text-secondary);padding:0 8px;line-height:1.6;align-items:flex-start}
.news b,.news svg {color:var(--info);flex:none}
.news svg {margin-top:2px}
.news span {white-space:pre-line;overflow-wrap:anywhere}
.columns {display:grid;grid-template-columns:minmax(0,1.8fr) minmax(320px,1fr);gap:18px}
.paper {background:white;border:1px solid var(--border-subtle);border-radius:15px;padding:20px 23px;box-shadow:var(--shadow-card)}
.section-title {justify-content:space-between;min-height:30px;margin-bottom:14px}
.section-title h2 {font-size:17px}
.action {font-size:13px;color:var(--text-muted);gap:5px;min-height:30px}
.action:hover,.action:focus-visible,.entries button:hover,.reminders button:hover,.lesson-row:hover {color:var(--brand)}
.action svg,.entries svg,.reminders button svg,.lesson-row>svg {width:15px;height:15px}
.sub {color:var(--text-muted);font-size:12.5px}
.shortcuts {display:grid;grid-template-columns:repeat(auto-fit,minmax(76px,1fr));gap:5px}
.shortcuts a,.shortcuts button {display:flex;flex-direction:column;align-items:center;justify-content:flex-start;gap:9px;border-radius:11px;padding:7px 2px 6px;font-size:13px;font-weight:600;text-decoration:none;text-align:center;color:var(--text-primary);white-space:normal}
.shortcuts a:hover,.shortcuts button:hover,.entries button:hover {background:var(--bg-subtle);color:var(--brand)}
.shortcuts .external {width:13px;height:13px}
.blue {--tone:#345ece;--wash:#edf2ff}
.teal {--tone:#078574;--wash:#e1f6f2}
.amber {--tone:#af6812;--wash:#fff3db}
.green {--tone:#247950;--wash:#e4f5e9}
.violet {--tone:#714abc;--wash:#f1ebfc}
.peach {--tone:#b45345;--wash:#ffede8}
.slate {--tone:#4c6289;--wash:#ebeff8}
.symbol {display:grid;place-items:center;color:var(--tone);background:var(--wash);width:48px;height:48px;border-radius:14px}
.symbol svg {width:24px;height:24px;stroke-width:1.8}
.directory .section-title {margin-bottom:6px}
.department {display:grid;grid-template-columns:138px 1fr;gap:4px;align-items:baseline;padding:11px 0;border-bottom:1px solid var(--border-subtle)}
.department:last-child {border:0;padding-bottom:1px}
.department h3 {font-size:14px;line-height:34px;white-space:nowrap}
.department h3 svg {color:var(--tone);width:18px;height:18px}
.entries {display:grid;grid-template-columns:repeat(auto-fit,minmax(122px,1fr));gap:0 5px;align-self:center}
.entries button {justify-self:start;justify-content:flex-start;font-size:13.5px;gap:4px;min-height:34px;padding:0 7px;color:var(--text-secondary);border-radius:6px}
.entries svg {color:var(--icon-muted);width:13px}
.reminders button,.lesson-row {width:100%;min-height:37px;justify-content:flex-start;gap:10px;font-size:13.5px}
.reminders .section-title {margin-bottom:6px}
.point {width:7px;height:7px;border-radius:50%;background:#eaa84d}
.reminders button b {margin-left:auto;color:var(--warning);font-size:14px}
.reminders button svg,.lesson-row>svg {color:var(--icon-muted)}
.lesson-row {text-align:left;padding:9px 0;white-space:normal}
.lesson-row+.lesson-row {border-top:1px solid var(--border-subtle)}
.day-list .section-title {margin-bottom:5px}
.lesson-row .lesson-time,.lesson-info {display:grid;gap:1px}
.lesson-row .lesson-time {min-width:54px;font-variant-numeric:tabular-nums}
.lesson-info {flex:1;border-left:3px solid #78a3ed;padding-left:14px;overflow-wrap:anywhere;min-width:0}
.lesson-row:nth-child(odd) .lesson-info {border-color:#66bbaa}
.lesson-row small {font-size:12px;color:var(--text-muted)}
.more {color:var(--brand);margin-top:6px}
.personal form {display:flex;align-items:center;gap:6px;border-radius:9px;border:1px solid var(--border-subtle);background:var(--bg-subtle);padding:3px 5px 3px 12px}
.personal form input {border:0;background:transparent;min-width:0;flex:1;font-size:13px}
.personal form button {background:var(--brand);color:white;border-radius:7px;width:30px;height:30px}
.quiet {font-size:13px;color:var(--text-muted);padding:16px 0 0}
.task-item {margin-top:12px;justify-content:space-between;overflow-wrap:anywhere}
.task-item label {display:flex;gap:8px;align-items:center;cursor:pointer}
.task-item input {height:16px;width:16px;accent-color:var(--brand);flex:none}
.picklist {display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:7px;margin-top:14px}
.picklist button {border:1px solid var(--border-subtle);border-radius:9px;min-height:44px;justify-content:flex-start;font-size:13px;padding:7px 10px;white-space:normal;text-align:left}
.picklist button[aria-pressed=true] {background:var(--brand-bg);color:var(--brand);border-color:var(--brand-border)}
.picklist b {margin-left:auto}
@media(max-width:1190px) {
  .department {grid-template-columns:124px 1fr}
  .entries {grid-template-columns:repeat(auto-fit,minmax(112px,1fr))}
  .paper {padding:18px}
}
@media(max-width:935px) {
  .columns {grid-template-columns:1fr}
  .portal,.column,.columns {gap:14px}
}
@media(max-width:665px) {
  .intro-text {max-width:100%;padding:20px}
  .intro {min-height:149px}
  .intro .illustration {width:174px;right:-36px;bottom:-7px;opacity:.45;mask-image:linear-gradient(90deg,transparent 3%,#000 60%)}
  .intro h1 {font-size:22px}
  .today,.context-line {font-size:12px;gap:5px}
  .today i {margin-left:2px;padding-left:2px}
  .shortcuts {grid-template-columns:repeat(3,minmax(0,1fr))}
  .department {grid-template-columns:1fr;padding:9px 0}
  .entries {grid-template-columns:repeat(auto-fit,minmax(106px,1fr))}
  .entries button {padding:0;min-height:39px}
  .paper {padding:15px 16px}
  .news {font-size:12px;gap:6px;padding:0 2px}
  .picklist button {font-size:12px;padding:7px}
  .reminders .sub {font-size:12px}
}
</style>
