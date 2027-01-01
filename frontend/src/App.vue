<script setup>
import { ref, shallowRef, reactive, computed, onMounted, onUnmounted, defineAsyncComponent } from 'vue';
import Access from './Access.vue';
import ViewLoadError from './components/layout/ViewLoadError.vue';
import AppShell from './components/layout/AppShell.vue';
import { mon, validDay, weekDays } from './utils/date.js';
import { base, views, types } from './utils/schedule.js';
import { useVisibleRefresh } from './utils/useVisibleRefresh.js';
import {
  roles,
  canSchedule,
  navigation,
  normalizeRoute,
  readHash,
  routeHash,
  writeHash,
  financePage,
  portalOnly,
} from './config/navigation.js';
const portalPreview = import.meta.env.VITE_PORTAL_PREVIEW === '1';
const isWorkspace = (page) => ['home','admissions','publicity','research','rooms','school'].includes(page);
const lazyView = (loader) => defineAsyncComponent({ loader, errorComponent: ViewLoadError });
const modules = {
  principal: lazyView(() => import('./views/principal/PrincipalView.vue')),
  warehouse: lazyView(() => import('./views/warehouse/WarehouseView.vue')),
  library: lazyView(() => import('./views/warehouse/ResourceFiles.vue')),
  intake: lazyView(() => import('./views/admissions/IntakeView.vue')),
  campaign: lazyView(() => import('./views/outreach/CampaignView.vue')),
  workspace: lazyView(() => import('./views/portal/Workspace.vue')),
  overview: lazyView(() => import('./views/DashboardView.vue')),
  week: lazyView(() => import('./views/schedule/WeekBoardView.vue')),
  data: lazyView(() => import('./views/schedule/BaseResourcesView.vue')),
  rest: lazyView(() => import('./views/schedule/TeacherRestView.vue')),
  source: lazyView(() => import('./views/schedule/SourceAuditView.vue')),
  registry: lazyView(() => import('./views/teaching/RegistryView.vue')),
  attendance: lazyView(() => import('./views/teaching/AttendanceView.vue')),
  grades: lazyView(() => import('./views/teaching/GradesView.vue')),
  finance: lazyView(() => import('./views/finance/FinanceView.vue')),
  forms: lazyView(() => import('./views/forms/FormsView.vue')),
  payroll: lazyView(() => import('./views/payroll/PayrollView.vue')),
  history: lazyView(() => import('./views/system/HistoryLogView.vue')),
  admin: lazyView(() => import('./views/system/AdminView.vue')),
};
const ScheduleDialogs = lazyView(() => import('./views/schedule/ScheduleDialogs.vue'));
const StudentSign = lazyView(() => import('./components/registration/StudentSign.vue'));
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
const workspace = ref({ school: {}, tools: [], tasks: [], favorites: null });
const admissionsTodo = ref({});
const webTodo = ref({});
const warehouseTodo = ref({});
const missingSummaries = ref([]);
const linkedStudent = ref('');
const logs = shallowRef([]),
  src = shallowRef({ sheets: [], issues: [], details: [], pending: [], changes: [], lessons: [] });
const dialog = shallowRef(null);
const filters = reactive({
  group: '初三復讀班',
  teacher: '',
  student: '',
  room: '',
});
const route = shallowRef({ page: 'home', week: base });
const page = computed(() => route.value.page),
  week = computed(() => route.value.week);

const loadedWeek = ref(base);
const nav = computed(() => navigation(user.value?.role, official.value || portalPreview, db.value.pending));
const menus = computed(() => nav.value.pages);
const section = computed(() => menus.value.find((p) => p.key === page.value)?.section);
const viewKey = computed(() => isWorkspace(page.value) ? 'workspace' : section.value ? 'finance' : page.value);
const context = computed(() => ({
  role: user.value?.role,
  official: official.value,
  lan: lan.value || portalPreview,
  menus: menus.value,
}));
const tasks = computed(() => {
  const { lessons, pending, stats = {} } = db.value;
  const drafts = lessons.filter((l) => !l.published).length;
  const intake = admissionsTodo.value;
  return [
    { page: 'intake', tab: 'inbox', label: '官網待處理諮詢', count: webTodo.value.unread || undefined },
    { page: 'intake', tab: 'due', label: '到期待跟進', count: intake.due || undefined },
    { page: 'intake', tab: 'visits', label: '今日及逾期預約', count: intake.visits || undefined },
    { page: 'intake', tab: 'signed', label: '已簽約待入學', count: intake.signed || undefined },
    { page: 'warehouse', tab: 'dispatch', label: '班級待發份數', count: warehouseTodo.value.pending || undefined },
    { page: 'warehouse', tab: 'low', label: '低於安全庫存的品項', count: warehouseTodo.value.low || undefined },
    { page: 'warehouse', tab: 'loans', label: '設備借出未還', count: warehouseTodo.value.loans || undefined },
    { page: 'source', tab: 'pending', label: '待處理的排課衝突', count: pending },
    { page: 'attendance', label: '待覆核的實授', count: canPlan.value ? stats.submitted : undefined },
    { page: 'week', label: '尚未發布的課次', count: drafts || undefined },
    { page: 'attendance', label: '已下課未提交實授', count: stats.due },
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
    official: official.value || portalPreview,
    canPlan: canPlan.value,
  };
  const shared = { api, user: user.value, db: db.value, toast, week: r.week, routeTab: r.tab };
  switch (viewKey.value) {
    case 'principal':
      return { api, toast, start:r.start, end:r.end, tab:r.tab };
    case 'warehouse':
      return {api,user:user.value,toast,tab:r.tab,itemId:r.itemId,className:r.className,room:r.room};
    case 'library':
      return {api,user:user.value,toast};
    case 'campaign':
      return { api, user: user.value, toast, tab:r.tab, start:r.start, end:r.end, scope:r.scope };
    case 'intake':
      return { api, user: user.value, toast, tab: r.tab, caseId: r.caseId, webTodo:webTodo.value };
    case 'workspace':
      return { ...shared, page: page.value, navigation: nav.value, workspace: workspace.value,
        tasks: tasks.value, busy: busy.value };
    case 'overview':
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
      return { api, user: user.value, db: db.value, toast, routeTab: r.tab, linkedStudent: linkedStudent.value };
    case 'finance':
      return { ...shared, section: section.value, linkedStudent: linkedStudent.value, ledgerMonth:r.ledgerMonth };
    case 'forms':
      return { ...shared, paperSeed: r.paperSeed };
    default:
      return shared;
  }
});
const viewEvents = computed(() => {
  const dispatch = (className) => update({page:'warehouse',tab:'dispatch',className,week:week.value});
  switch (viewKey.value) {
    case 'principal':
      return { change:setTab, range: (start,end) => patch({start,end}),
        open: (target,tab,params) => update({page:target,tab,week:week.value,...params}) };
    case 'warehouse':
      return { go, refresh:load, change:(tab,params) => update({ page:'warehouse', week:week.value, tab, ...params }) };
    case 'campaign':
      return { change:setTab };
    case 'intake':
      return { go, focus, dispatch, refresh: load,
        change: (tab, caseId) => patch({tab, caseId}),
        link: (target, student) => { linkedStudent.value = student; go(target); },
      };
    case 'workspace':
      return { go, refresh: load, devices:room=>update({page:'warehouse',tab:'devices',room,week:week.value}),
        detail: (x) => show('detail', x), changed: (fields) => Object.assign(workspace.value, fields) };
    case 'overview':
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
      return { refresh: load, focus, dispatch, tab: setTab };
    case 'attendance':
      return { refresh: load, tab: setTab, week: jump, lesson: attend, signing: startSigning };
    case 'payroll':
    case 'forms':
      return { tab: setTab, go };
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
let loggingOut = false;
async function api(path, method = 'GET', data) {
  inFlight.value++;
  try {
    return await request(path, method, data);
  } finally {
    inFlight.value--;
  }
}
async function request(path, method, data) {
  const options = {
    method,
    headers: { 'Content-Type': 'application/json', 'X-Edu': 'local' },
    body: data ? JSON.stringify(data) : undefined,
  };
  const read = portalPreview && method === 'GET';
  const current = user.value;
  const wasSigning = signing.value;
  let r, value;
  for (let attempt = 0; ; attempt++) {
    if (loggingOut && path !== 'auth/logout') throw new Error('正在登出，已停止讀取。');
    try {
      r = await fetch('/api/' + path, options);
      value = await r.json();
      if (!read || attempt || r.status !== 503) break;
    } catch (error) {
      if (!(error instanceof TypeError)) {
        if (error instanceof SyntaxError) throw new Error('伺服器回應異常，請重新整理。');
        throw error;
      }
      if (!read || attempt) {
        throw Object.assign(new Error(method === 'GET'
          ? '讀取時連線中斷，請重試。'
          : '連線中斷，請先核對是否已儲存，再決定是否重送。'), { offline: true });
      }
    }
    // Only retry a transient preview read, never replay a mutation.
    await new Promise(resolve => setTimeout(resolve, 250 + Math.random() * 250));
    if (current !== user.value || wasSigning !== signing.value) throw new Error('登入已變更，請重新整理。');
  }
  if (
    r.status === 401 && !loggingOut &&
    (user.value || signing.value) &&
    !['auth/login', 'registration/unlock'].includes(path)
  )
    window.location.reload();
  if (r.status === 403 && value.signing && !signing.value) window.location.reload();
  if (!r.ok)
    throw Object.assign(new Error(value.message || '資料格式有誤，請重新核對。'), {
      conflicts: value.conflicts || [],
      status: r.status,
    });
  return value;
}
async function load() {
  const n = ++loadNo,
    requested = week.value;
  busy.value = true;
  topError.value = '';
  const unavailableSummaries = [];
  const summary = async (path, label) => {
    try {
      return await api(path);
    } catch (error) {
      if (!portalPreview || (!error.offline && !(error.status >= 500))) throw error;
      unavailableSummaries.push(label);
      return {};
    }
  };
  try {
    const [b, s, h, w, a, stock, inbox] = await Promise.all([
      portalOnly(user.value.role) ? db.value : api('board?monday=' + week.value),
      page.value === 'source' ? api('source') : null,
      page.value === 'history' ? api('history') : null,
      isWorkspace(page.value) ? api('portal') : null,
      menus.value.some(p => p.key === 'intake') ? summary('admissions/summary/today', '招生') : null,
      menus.value.some(p => p.key === 'warehouse') ? summary('warehouse/summary', '倉庫') : null,
      menus.value.some(p => p.key === 'intake') ? summary('admissions/web/summary', '官網諮詢') : null,
    ]);
    if (n !== loadNo) return;
    missingSummaries.value = unavailableSummaries;
    db.value = b;
    loadedWeek.value = requested;
    views.forEach((t) => {
      const options = b.resources[t] || [];
      if (!options.includes(filters[t])) filters[t] = options[0] || '';
    });
    if (w) workspace.value = w;
    if (a) admissionsTodo.value = a;
    if (stock) warehouseTodo.value = stock;
    webTodo.value = inbox || {};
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
function signedIn(me) {
  activity?.postMessage('session');
  enter(me);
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
  if (changed && prev.page !== 'intake') linkedStudent.value = '';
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
    loggingOut ||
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
  if (loggingOut || (!signing.value && !canLeave())) return;
  loggingOut = true;
  try {
    await api('auth/logout', 'POST', {});
    activity?.postMessage('logout');
    // Clear the route without triggering a hash change on the signed-out page.
    window.history.replaceState(null, '', window.location.pathname + window.location.search);
    window.location.reload();
  } catch {
    loggingOut = false;
    window.alert('未能完成登出，請確認連線後再試。');
  }
}
function changePass() {
  if (canLeave()) {
    changing.value = true;
  }
}

async function pollInbox() {
  if (loggingOut || !portalPreview || document.hidden || !user.value || !ready.value || busy.value ||
      signing.value || inFlight.value || !menus.value.some(p => p.key === 'intake')) return;
  const n = loadNo;
  const current = user.value;
  try {
    const info = await request('admissions/web/summary', 'GET');
    if (current === user.value && n === loadNo) webTodo.value = info;
  } catch { /* Keep the current view during a temporary disconnect. */ }
}
// Serialize background reads without delaying explicit page loads or mutations.
if (portalPreview) useVisibleRefresh(pollInbox);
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
  <div v-if="checking" class="startup">正在連接校務管理平台…</div>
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
    @enter="signedIn"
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
        <div v-if="ready && missingSummaries.length && !topError" class="error" role="status">
          {{ missingSummaries.join('、') }}待辦摘要暫時無法更新，待辦數量可能不完整。
          <button class="btn" :disabled="busy" @click="load">重試</button>
        </div>
        <component
          v-if="ready"
          :is="modules[viewKey]"
          :key="viewKey === 'workspace' ? page : viewKey"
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
