<script setup>
import { ref, shallowRef, reactive, computed, onMounted, onUnmounted, defineAsyncComponent } from 'vue';
import Access from './Access.vue';
import AppShell from './components/layout/AppShell.vue';
import { mon, validDay, weekDays } from './utils/date.js';
import { base, views, types } from './utils/schedule.js';
import {
  roles,
  canSchedule,
  navigation,
  normalizeRoute,
  readHash,
  routeHash,
  writeHash,
  financePage,
} from './config/navigation.js';
const modules = {
  home: defineAsyncComponent(() => import('./views/DashboardView.vue')),
  week: defineAsyncComponent(() => import('./views/schedule/WeekBoardView.vue')),
  data: defineAsyncComponent(() => import('./views/schedule/BaseResourcesView.vue')),
  rest: defineAsyncComponent(() => import('./views/schedule/TeacherRestView.vue')),
  source: defineAsyncComponent(() => import('./views/schedule/SourceAuditView.vue')),
  registry: defineAsyncComponent(() => import('./views/teaching/RegistryView.vue')),
  attendance: defineAsyncComponent(() => import('./views/teaching/AttendanceView.vue')),
  grades: defineAsyncComponent(() => import('./views/teaching/GradesView.vue')),
  finance: defineAsyncComponent(() => import('./views/finance/FinanceView.vue')),
  history: defineAsyncComponent(() => import('./views/system/HistoryLogView.vue')),
  admin: defineAsyncComponent(() => import('./views/system/AdminView.vue')),
};
const ScheduleDialogs = defineAsyncComponent(() => import('./views/schedule/ScheduleDialogs.vue'));
const StudentSign = defineAsyncComponent(() => import('./components/registration/StudentSign.vue'));
const signing = ref(false);
const activity = typeof BroadcastChannel === 'function' ? new BroadcastChannel('edu-session-mode') : null;
if (activity) activity.onmessage = () => window.location.reload();
const official = ref(false);
const user = ref(null),
  setup = ref(false),
  lan = ref(false),
  checking = ref(true),
  unavailable = ref(false),
  changing = ref(false),
  dialogRef = ref(null),
  child = ref(null);

const canPlan = computed(() => canSchedule(user.value?.role));
const ready = ref(false),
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

const loadedWeek = ref(base);
const nav = computed(() => navigation(user.value?.role, official.value, db.value.pending));
const menus = computed(() => nav.value.pages);
const section = computed(() => menus.value.find((p) => p.key === page.value)?.section);
const viewKey = computed(() => (section.value ? 'finance' : page.value));
const context = computed(() => ({
  role: user.value?.role,
  official: official.value,
  lan: lan.value,
  menus: menus.value,
}));
const tasks = computed(() => {
  const { lessons, pending, stats = {} } = db.value;
  const drafts = lessons.filter((l) => !l.published).length;
  const outstanding = Math.max(0, lessons.length - drafts - (stats.approved || 0) - (stats.submitted || 0));
  return [
    { page: 'source', tab: 'pending', label: '待處理的排課衝突', count: pending },
    { page: 'week', label: '尚未發布的課次', count: drafts || undefined },
    { page: 'attendance', label: '未完成的點名與實授', count: outstanding },
    { page: 'grades', label: '待審核的考試', count: stats.exams },
    { page: 'finance-tuition', tab: 'refunds', label: '待審核的退費', count: stats.refunds },
  ].filter((t) => t.count != null && menus.value.some((p) => p.key === t.page));
});
const viewProps = computed(() => {
  const r = route.value;
  const board = {
    db: db.value,
    week: loadedWeek.value,
    requestedWeek: r.week,
    busy: busy.value || loadedWeek.value !== r.week,
    official: official.value,
    canPlan: canPlan.value,
  };
  const shared = { api, user: user.value, db: db.value, toast, week: r.week, routeTab: r.tab };
  switch (viewKey.value) {
    case 'home':
      return { ...board, days: weekDays(loadedWeek.value), user: user.value, tasks: tasks.value };
    case 'week':
      return { ...board, tab: r.tab, current: filters[r.tab], list: r.list };
    case 'data':
      return { api, toast, db: db.value, week: loadedWeek.value, which: r.tab, busy: busy.value };
    case 'rest':
      return { db: db.value, week: loadedWeek.value, requestedWeek: r.week, busy: board.busy };
    case 'source':
      return { src: src.value, tab: r.tab, busy: busy.value };
    case 'history':
      return { logs: logs.value, busy: busy.value };
    case 'admin':
      return { api, user: user.value, db: db.value, toast, roles, official: official.value };
    case 'attendance':
      return { ...shared, lessonId: r.lesson };
    case 'registry':
      return { api, user: user.value, db: db.value, toast, routeTab: r.tab };
    case 'finance':
      return { ...shared, section: section.value };
    default:
      return shared;
  }
});
const viewEvents = computed(() => {
  switch (viewKey.value) {
    case 'home':
      return { go, week: jump, refresh: load, detail: (x) => show('detail', x) };
    case 'week':
      return {
        tab: setTab,
        week: jump,
        refresh: load,
        dialog: show,
        resource: (resource) => patch({ resource }),
        list: (list) => patch({ list }),
      };
    case 'data':
      return { focus, dialog: show, tab: setTab, refresh: load };
    case 'source':
      return { dialog: show, tab: setTab, refresh: load };
    case 'rest':
      return { dialog: show, week: jump, refresh: load };
    case 'history':
      return { refresh: load };
    case 'registry':
      return { refresh: load, focus, tab: setTab };
    case 'attendance':
      return { refresh: load, tab: setTab, week: jump, lesson: attend, signing: startSigning };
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
const inFlight = ref(0);
async function api(path, method = 'GET', data) {
  inFlight.value++;
  try {
    return await request(path, method, data);
  } finally {
    inFlight.value--;
  }
}
async function request(path, method, data) {
  const r = await fetch('/api/' + path, {
    method,
    headers: { 'Content-Type': 'application/json', 'X-Edu': 'local' },
    body: data ? JSON.stringify(data) : undefined,
  });
  const value = await r.json().catch(() => ({ message: '伺服器回應異常，請重新整理。' }));
  if (
    r.status === 401 &&
    (user.value || signing.value) &&
    !['auth/login', 'registration/unlock'].includes(path)
  )
    window.location.reload();
  if (r.status === 403 && value.signing && !signing.value) window.location.reload();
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
    signing.value = !!info.signing;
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
    signing.value ||
    !user.value ||
    user.value.must_change ||
    changing.value ||
    routeHash(route.value) === window.location.hash
  )
    return;
  update(readHash(context.value), { external: true });
}

function go(target, tab) {
  if (!menus.value.some((p) => p.key === target)) return;
  if (target === page.value && !tab) return;
  update({ page: target, tab, week: week.value });
}
function patch(values) {
  update({ ...route.value, ...values });
}
function setTab(tab) {
  if (section.value) {
    const target = financePage(tab, user.value.role);
    if (target) patch({ page: target, tab });
    return;
  }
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
function startSigning() {
  signing.value = true;
  activity?.postMessage('locked');
  window.scrollTo(0, 0);
}
function finishSigning() {
  activity?.postMessage('unlocked');
  if (!user.value) return window.location.reload();
  writeHash(route.value, true);
  signing.value = false;
  window.scrollTo(0, 0);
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
  if (!signing.value && !canLeave()) return;
  try {
    await api('auth/logout', 'POST', {});
    activity?.postMessage('logout');
    window.location.replace('#');
    window.location.reload();
  } catch {
    window.alert('未能完成登出，請確認連線後再試。');
  }
}
function changePass() {
  if (canLeave()) {
    changing.value = true;
  }
}

onMounted(() => {
  check();
  window.addEventListener('hashchange', onHash);
});
onUnmounted(() => {
  activity?.close();
  clearTimeout(timer);
  window.removeEventListener('hashchange', onHash);
});
</script>
<template>
  <div v-if="checking" class="startup">正在連接教務系統…</div>
  <div v-else-if="unavailable" class="startup">
    伺服器尚未就緒。<button class="btn" @click="check">重新連線</button>
  </div>
  <Access
    v-else-if="!signing && (!user || user.must_change || changing)"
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
    <StudentSign v-if="signing" :api="api" @unlock="finishSigning" @logout="logout" />
    <KeepAlive>
      <AppShell
        v-if="!signing"
        :user="user"
        :navigation="nav"
        :page="page"
        :tasks="tasks"
        :ready="ready"
        :official="official"
        :error="topError"
        :message="message"
        :busy="busy || inFlight > 0"
        @go="go"
        @refresh="load"
        @password="changePass"
        @logout="logout"
      >
        <component
          v-if="ready"
          :is="modules[viewKey]"
          :key="viewKey"
          ref="child"
          v-bind="viewProps"
          v-on="viewEvents"
        />
      </AppShell>
    </KeepAlive>
    <ScheduleDialogs
      v-if="dialog && !signing"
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
    <datalist v-for="(v, k) in signing ? {} : types" :id="k + 's'">
      <option v-for="n in db.resources[k]" :value="n"></option>
    </datalist>
  </template>
</template>
