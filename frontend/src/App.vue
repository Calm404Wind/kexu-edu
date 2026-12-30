<script setup>
import { ref, shallowRef, reactive, computed, onMounted, onUnmounted, defineAsyncComponent } from 'vue';
import {
  CalendarDays,
  CalendarClock,
  GraduationCap,
  Layers3,
  ChevronLeft,
  ChevronRight,
  ArrowRight,
  Plus,
  FileSpreadsheet,
  History,
  CircleCheck,
  CircleAlert,
  Menu,
  RefreshCw,
  Monitor,
  LogOut,
  LayoutDashboard,
  ContactRound,
  ClipboardCheck,
  Wallet,
  ShieldCheck,
  KeyRound,
} from 'lucide-vue-next';
import Access from './Access.vue';
import { add, mon, today, validDay, weekDays, weekTitle } from './utils/date.js';
import { base, views, types } from './utils/schedule.js';
import { normalizeRoute, readHash, routeHash, writeHash } from './utils/hashRoute.js';
const roles = {
  admin: '系統管理員',
  director: '校長',
  academic: '教務',
  mentor: '班主任',
  teacher: '任課教師',
  finance: '財務',
};
const modules = {
  registry: defineAsyncComponent(() => import('./Registry.vue')),
  attendance: defineAsyncComponent(() => import('./Attendance.vue')),
  finance: defineAsyncComponent(() => import('./Finance.vue')),
  grades: defineAsyncComponent(() => import('./Grades.vue')),
  admin: defineAsyncComponent(() => import('./Admin.vue')),
  week: defineAsyncComponent(() => import('./views/WeekBoard.vue')),
  data: defineAsyncComponent(() => import('./views/BaseResources.vue')),
  rest: defineAsyncComponent(() => import('./views/TeacherRest.vue')),
  source: defineAsyncComponent(() => import('./views/SourceAudit.vue')),
  history: defineAsyncComponent(() => import('./views/HistoryLog.vue')),
};
const ScheduleDialogs = defineAsyncComponent(() => import('./components/ScheduleDialogs.vue'));
const Dashboard = defineAsyncComponent(() => import('./Dashboard.vue'));
const official = ref(false);
const user = ref(null),
  setup = ref(false),
  lan = ref(false),
  checking = ref(true),
  unavailable = ref(false),
  changing = ref(false),
  dialogRef = ref(null),
  child = ref(null);
const canPlan = computed(() => ['admin', 'academic'].includes(user.value?.role));
const menus = computed(() => {
  const r = user.value?.role;
  const school = r !== 'finance';
  return [
    ['home', '教務工作台', LayoutDashboard, school],
    ['week', '每週課表', CalendarDays, school],
    ['registry', '學籍與報讀', ContactRound, school && r !== 'teacher'],
    ['attendance', '考勤與實授', ClipboardCheck, school],
    ['grades', '考試與成績', GraduationCap, school],
    [
      'finance',
      r === 'teacher' ? '我的課酬' : r === 'academic' ? '合同與退費' : '收費與課酬',
      Wallet,
      r !== 'mentor',
    ],
    ['data', '基礎資料', Layers3, canPlan.value],
    ['rest', '教師禁排', CalendarClock, canPlan.value],
    ['source', '匯入核對', FileSpreadsheet, canPlan.value && !official.value],
    ['history', '操作紀錄', History, ['admin', 'director'].includes(r)],
    ['admin', '帳號與備份', ShieldCheck, r === 'admin'],
  ].filter((row) => row[3]);
});
const opened = ref(false),
  ready = ref(false),
  busy = ref(false),
  message = ref(''),
  topError = ref('');
const db = shallowRef({ lessons: [], rests: [], resources: {}, rosters: {}, pending: 0 });
const logs = shallowRef([]),
  src = shallowRef({ sheets: [], issues: [], details: [], pending: [], changes: [], lessons: [] });
const dialog = shallowRef(null);
const filters = reactive({
  group: '初三復讀班',
  teacher: '示例·陳老師',
  student: '學員 01',
  room: '示例·301 教室',
});
const route = shallowRef({ page: 'home', week: base });
const page = computed(() => route.value.page),
  week = computed(() => route.value.week);
const loadedWeek = ref(base),
  weekLabel = computed(() => weekTitle(week.value));
const days = computed(() => weekDays(loadedWeek.value));
const context = computed(() => ({
  role: user.value?.role,
  official: official.value,
  lan: lan.value,
  menus: menus.value,
}));
const viewProps = computed(() => {
  const r = route.value;
  const shared = { api, user: user.value, db: db.value, toast, week: r.week };
  switch (r.page) {
    case 'week':
      return {
        db: db.value,
        tab: r.tab,
        current: filters[r.tab],
        list: r.list,
        week: loadedWeek.value,
        canPlan: canPlan.value,
        official: official.value,
        busy: busy.value || loadedWeek.value !== r.week,
      };
    case 'data':
      return { db: db.value, week: loadedWeek.value, which: r.tab };
    case 'rest':
      return { db: db.value, week: loadedWeek.value };
    case 'source':
      return { src: src.value, tab: r.tab };
    case 'history':
      return { logs: logs.value };
    case 'admin':
      return { api, user: user.value, db: db.value, toast, roles, official: official.value };
    case 'attendance':
      return { ...shared, routeTab: r.tab, lessonId: r.lesson };
    case 'registry':
      return { api, user: user.value, db: db.value, toast, routeTab: r.tab };
    default:
      return { ...shared, routeTab: r.tab };
  }
});
const viewEvents = computed(() => {
  switch (page.value) {
    case 'week':
      return {
        tab: setTab,
        week: jump,
        dialog: show,
        resource: (resource) => patch({ resource }),
        list: (list) => patch({ list }),
      };
    case 'data':
      return { focus, dialog: show, tab: setTab };
    case 'source':
      return { dialog: show, tab: setTab };
    case 'rest':
      return { dialog: show, week: jump };
    case 'registry':
      return { refresh: load, focus, tab: setTab };
    case 'attendance':
      return { refresh: load, tab: setTab, week: jump, lesson: attend };
    case 'finance':
    case 'grades':
      return { tab: setTab };
    default:
      return {};
  }
});
let timer,
  loadNo = 0;
function toast(t) {
  message.value = t;
  clearTimeout(timer);
  timer = setTimeout(() => (message.value = ''), 3400);
}
async function api(path, method = 'GET', data) {
  const r = await fetch('/api/' + path, {
    method,
    headers: { 'Content-Type': 'application/json', 'X-Edu': 'local' },
    body: data ? JSON.stringify(data) : undefined,
  });
  const value = await r.json().catch(() => ({ message: '伺服器回應異常，請重新整理。' }));
  if (r.status === 401 && user.value && path !== 'auth/login') window.location.reload();
  if (!r.ok)
    throw Object.assign(new Error(value.message || '資料格式有誤，請重新核對。'), {
      conflicts: value.conflicts || [],
    });
  return value;
}
async function load() {
  const n = ++loadNo,
    requested = week.value;
  busy.value = true;
  topError.value = '';
  try {
    const [b, s, h] = await Promise.all([
      api('board?monday=' + week.value),
      page.value === 'source' ? api('source') : null,
      page.value === 'history' ? api('history') : null,
    ]);
    if (n !== loadNo) return;
    db.value = b;
    loadedWeek.value = requested;
    views.forEach((t) => {
      if (!b.resources[t].includes(filters[t])) filters[t] = b.resources[t][0] || '';
    });
    if (s) src.value = s;
    if (h) logs.value = h;
    ready.value = true;
    if (page.value === 'week') syncResource();
  } catch (e) {
    if (n === loadNo) topError.value = e.message || '讀取失敗，請稍後重試。';
  } finally {
    if (n === loadNo) busy.value = false;
  }
}
async function check() {
  checking.value = true;
  unavailable.value = false;
  try {
    const info = await api('auth/me');
    official.value = info.school === true;
    setup.value = info.setup;
    lan.value = info.lan;
    if (info.user) enter(info.user);
  } catch {
    unavailable.value = true;
  } finally {
    checking.value = false;
  }
}
function enter(me) {
  user.value = me;
  setup.value = false;
  changing.value = false;
  if (me.must_change) return;
  if (me.teacher) filters.teacher = me.teacher;
  if (me.group) filters.group = me.group;
  commit(readHash(context.value), { replace: true, refresh: true });
}
function canLeave() {
  return dialogRef.value?.changedView?.() !== false && child.value?.changedView?.() !== false;
}
function syncResource() {
  const r = route.value;
  const available = db.value.resources[r.tab] || [];
  if (available.includes(r.resource)) filters[r.tab] = r.resource;
  if (r.resource !== filters[r.tab]) {
    route.value = { ...r, resource: filters[r.tab] };
    writeHash(route.value, true);
  }
}
function commit(next, { replace = false, refresh = false } = {}) {
  const prev = route.value;
  const changed = prev.page !== next.page;
  const reload = refresh || changed || prev.week !== next.week;
  opened.value = false;
  dialog.value = null;
  route.value = next;
  writeHash(next, replace);
  if (next.page === 'week' && ready.value && !reload) syncResource();
  if (changed) window.scrollTo(0, 0);
  if (reload) load();
}
function update(patch, { external = false, refresh = false } = {}) {
  const next = normalizeRoute(patch, context.value);
  if (!refresh && routeHash(next) === routeHash(route.value)) {
    opened.value = false;
    writeHash(route.value, true);
    return;
  }
  if (!canLeave()) {
    if (external) writeHash(route.value);
    return;
  }
  commit(next, { replace: external, refresh });
}
function onHash() {
  if (
    !user.value ||
    user.value.must_change ||
    changing.value ||
    routeHash(route.value) === window.location.hash
  )
    return;
  update(readHash(context.value), { external: true });
}
function go(target) {
  if (!menus.value.some(([key]) => key === target)) return;
  if (target === page.value) {
    opened.value = false;
    return;
  }
  update({ page: target, week: week.value });
}
function patch(values) {
  update({ ...route.value, ...values });
}
function setTab(tab) {
  patch({ tab, lesson: null, resource: page.value === 'week' ? filters[tab] : '' });
}
function jump(date) {
  if (validDay(date)) patch({ week: mon(date), lesson: null });
}
function focus(tab, resource) {
  update({ page: 'week', tab, resource, week: week.value });
}
function attend(lesson) {
  update({ page: 'attendance', week: week.value, tab: 'roll', lesson });
}
function show(kind, data) {
  if (kind === 'detail' && data?.isRest) {
    if (!canPlan.value) return toast(data.reason || '教師禁排');
    kind = 'unrest';
  }
  if (kind !== 'detail' && !canPlan.value) return;
  dialog.value = { kind, data };
}
function saved(values, msg) {
  commit(normalizeRoute({ ...route.value, ...values }, context.value), { refresh: true });
  toast(msg);
}
async function logout() {
  if (!canLeave()) return;
  try {
    await api('auth/logout', 'POST', {});
    window.location.replace('#');
    window.location.reload();
  } catch {
    window.alert('未能完成登出，請確認連線後再試。');
  }
}
function changePass() {
  if (canLeave()) {
    changing.value = true;
    opened.value = false;
  }
}
function keydown(e) {
  if (e.key === 'Escape' && !e.isComposing) opened.value = false;
}
onMounted(() => {
  check();
  window.addEventListener('hashchange', onHash);
  window.addEventListener('keydown', keydown);
});
onUnmounted(() => {
  clearTimeout(timer);
  window.removeEventListener('hashchange', onHash);
  window.removeEventListener('keydown', keydown);
});
</script>
<template>
  <div v-if="checking" class="startup">正在連接教務系統…</div>
  <div v-else-if="unavailable" class="startup">
    伺服器尚未就緒。<button class="btn" @click="check">重新連線</button>
  </div>
  <Access
    v-else-if="!user || user.must_change || changing"
    :api="api"
    :user="user"
    :setup="setup"
    :official="official"
    :lan="lan"
    @back="
      changing = false;
      onHash();
    "
    @enter="enter"
    @logout="logout"
  />
  <template v-else>
    <div class="frame" :class="{ opened }">
      <Transition name="scrim"><div class="scrim" v-if="opened" @click="opened = false"></div></Transition>
      <aside id="staff-nav">
        <div class="brand">
          <span class="mark"><i></i><i></i><i></i></span>課序 <small>教務系統</small>
        </div>
        <div class="navTitle">{{ roles[user.role] }} · {{ official ? '正式庫' : '試排庫' }}</div>
        <nav>
          <button
            v-for="[id, name, icon] in menus"
            :key="id"
            :class="{ active: id === page }"
            @click="go(id)"
          >
            <component :is="icon" />{{ name }}<em v-if="id === 'source' && db.pending">{{ db.pending }}</em>
          </button>
        </nav>
        <div class="shortcuts">
          <button @click="changePass"><KeyRound />修改密碼</button>
          <button @click="logout"><LogOut />登出</button>
        </div>
        <div class="profile">
          <div class="avatar"><Monitor /></div>
          <div>
            <strong>{{ user.display_name }}</strong
            ><small
              ><i :class="['signal', { failed: topError }]"></i
              >{{ topError ? '連線中斷' : ready ? '資料庫已連線' : '連線中' }}</small
            >
          </div>
        </div>
      </aside>
      <main>
        <header>
          <div v-if="busy" class="loading-progress" role="progressbar" aria-label="載入中"></div>
          <button
            class="mobile bare"
            aria-label="開啟功能選單"
            aria-controls="staff-nav"
            :aria-expanded="opened"
            @click="opened = true"
          >
            <Menu />
          </button>
          <div class="path">
            <span>{{ official ? (lan ? '校內教務' : '正式校務庫') : '試排資料庫' }}</span
            ><ChevronRight />{{ menus.find((m) => m[0] === page)?.[1] }}
          </div>
          <div class="spacer"></div>
          <button
            v-if="['home', 'week', 'source', 'data', 'rest', 'history'].includes(page)"
            class="refresh bare"
            @click="load"
            title="重新載入"
          >
            <RefreshCw :class="{ spin: busy }" />
          </button>
          <button
            class="notice"
            v-if="db.pending && canPlan && !official"
            @click="update({ page: 'source', week, tab: 'pending' })"
          >
            <CircleAlert />{{ db.pending }} 筆待排
          </button>
          <button
            class="btn primary"
            :disabled="busy || !ready"
            v-if="canPlan && page === 'week'"
            @click="show('create')"
          >
            <Plus />新增課次
          </button>
          <button
            class="btn primary"
            v-if="page === 'data'"
            :disabled="busy || !ready"
            @click="show('resource')"
          >
            <Plus />新增{{ types[route.tab] }}
          </button>
          <button class="btn primary" v-if="page === 'rest'" :disabled="busy || !ready" @click="show('rest')">
            <Plus />新增禁排
          </button>
        </header>
        <div class="content">
          <div class="error" v-if="topError">{{ topError }} <button @click="load">重試</button></div>
          <div class="mainhead" v-if="page === 'week' || page === 'home'">
            <h1>{{ page === 'home' ? '教務工作台' : '每週課表' }}</h1>
            <span
              v-if="!official && week === base"
              class="demo"
              title="初三復讀班的教師、名單和教室為示例。可點擊課次核對來源。"
              >Excel 試排週</span
            >
            <div class="spacer"></div>
            <div class="datebar">
              <button class="btn weekjump" @click="jump(official || week === base ? today() : base)">
                {{ official || week === base ? '本週' : '試排週' }}</button
              ><button class="bare" title="上一週" @click="jump(add(week, -7))"><ChevronLeft /></button>
              <label class="datepicker"
                ><CalendarDays />{{ weekLabel
                }}<input
                  type="date"
                  :value="week"
                  min="2001-01-01"
                  max="2098-12-31"
                  aria-label="跳到日期"
                  @change="jump($event.target.value)"
              /></label>
              <button class="bare" title="下一週" @click="jump(add(week, 7))"><ChevronRight /></button>
            </div>
          </div>
          <div v-else class="heading">
            <h1>{{ menus.find((m) => m[0] === page)?.[1] }}</h1>
            <p v-if="page === 'source'">
              從三份原檔讀取 {{ src.sheets.length }} 張工作表。{{ src.placed }} 節基礎課已試排，另有
              {{ src.changes.length }} 項個人調課。原檔保持不變。
            </p>
            <p v-if="page === 'rest'">休息、會議及請假時段會阻止同一位教師被安排課程。</p>
            <p v-if="page === 'data'">
              編輯班級的預設名單只影響之後新增的課次。班級及人員名稱請使用唯一代號。
            </p>
            <p v-if="page === 'history'">最近 250 筆操作，按本地時間由新至舊排列。</p>
          </div>
          <template v-if="ready">
            <div
              v-if="page === 'home' && official && canPlan && !db.lessons.length"
              class="roster-panel onboarding"
            >
              <h3>{{ db.resources.student?.length ? '這一週尚未排課' : '開始設定正式校務庫' }}</h3>
              <p>請先登記教師、科目及教室，再匯入學生名冊並完成編班。建立課次後，教師就能在課表進入點名。</p>
              <div class="rack">
                <button class="btn" @click="go('data')">基礎資料</button
                ><button class="btn" @click="go('registry')">學籍與報讀</button
                ><button class="btn primary" @click="go('week')">前往排課 <ArrowRight /></button>
              </div>
            </div>
            <Dashboard
              v-if="page === 'home'"
              :db="db"
              :user="user"
              :days="days"
              :week="loadedWeek"
              :menus="menus"
              @go="go"
              @detail="show('detail', $event)"
            />
            <component
              v-else
              :is="modules[page]"
              :key="page"
              ref="child"
              v-bind="viewProps"
              v-on="viewEvents"
            />
          </template>
        </div>
      </main>
    </div>
    <ScheduleDialogs
      v-if="dialog"
      ref="dialogRef"
      :request="dialog"
      :db="db"
      :api="api"
      :canPlan="canPlan"
      :route="route"
      :filters="filters"
      :official="official"
      @saved="saved"
      @focus="focus"
      @attend="attend"
      @close="dialog = null"
    />
    <datalist v-for="(v, k) in types" :id="k + 's'">
      <option v-for="n in db.resources[k]" :value="n"></option>
    </datalist>
    <div v-if="message" class="toast" role="status"><CircleCheck />{{ message }}</div>
  </template>
</template>
