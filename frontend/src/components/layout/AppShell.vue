<script setup>
import { computed, ref, watch, onMounted, onBeforeUnmount, nextTick } from 'vue';
import {
  PanelLeftClose,
  PanelLeftOpen,
  ChevronDown,
  ChevronRight,
  ChevronsUpDown,
  Menu,
  X,
  KeyRound,
  LogOut,
  CircleCheck,
  Bell,
  ArrowUpRight,
  Search,
  Repeat2,
} from 'lucide-vue-next';
import { roles } from '../../config/navigation.js';
import BaseDialog from './BaseDialog.vue';
const props = defineProps({
  navigation: Object,
  page: String,
  user: Object,
  official: Boolean,
  ready: Boolean,
  busy: Boolean,
  error: String,
  message: String,
  tasks: Array,
});
const preview = import.meta.env.VITE_FORMS_PREVIEW === '1';
const portalPreview = import.meta.env.VITE_PORTAL_PREVIEW === '1';
const finder = ref(false);
const searchText = ref('');
const results = computed(() => props.navigation.pages.filter(p =>
  [p.title, p.domain, p.key].join(' ').toLowerCase().includes(searchText.value.trim().toLowerCase())));
function findPage() {
  if (document.querySelector('dialog[open]') || !document.getElementById('staff-nav')) return;
  reset();
  searchText.value = '';
  finder.value = true;
}
const emit = defineEmits(['go', 'password', 'logout', 'refresh']);
const current = computed(() => props.navigation.pages.find((p) => p.key === props.page));
const total = computed(() => props.tasks.reduce((n, t) => n + t.count, 0));
const storageKey = 'kexu.sidebar.compact';
const query = window.matchMedia('(max-width: 1060px)');
const mobile = ref(query.matches),
  drawer = ref(false),
  compact = ref(false),
  panel = ref(''),
  expanded = ref(''),
  flyout = ref(''),
  flyoutY = ref(0);
const opener = ref(null),
  closeDrawer = ref(null),
  card = ref(null),
  bell = ref(null),
  trigger = ref(null);
try {
  compact.value = localStorage.getItem(storageKey) === '1';
} catch {
  /* Storage can be disabled on shared terminals. */
}
const narrow = computed(() => compact.value && !mobile.value);
function toggleWidth() {
  compact.value = !compact.value;
  try {
    localStorage.setItem(storageKey, compact.value ? '1' : '0');
  } catch {}
  reset();
}
function reset() {
  drawer.value = false;
  panel.value = flyout.value = '';
  expanded.value = current.value?.group || '';
}
function changedSize() {
  mobile.value = query.matches;
  reset();
}
function isOpen(key) {
  return (narrow.value ? flyout.value : expanded.value) === key;
}
function toggle(group, e) {
  panel.value = '';
  if (!narrow.value) {
    expanded.value = isOpen(group.key) ? '' : group.key;
    return;
  }
  trigger.value = e.currentTarget;
  flyoutY.value = Math.max(
    10,
    Math.min(
      e.currentTarget.getBoundingClientRect().top,
      window.innerHeight - (group.children.length * 44 + 68),
    ),
  );
  flyout.value = isOpen(group.key) ? '' : group.key;
}
function menu(name) {
  flyout.value = '';
  panel.value = panel.value === name ? '' : name;
}
function go(page, tab) {
  finder.value = false;
  panel.value = flyout.value = '';
  drawer.value = false;
  emit('go', page, tab);
}
function outside(e) {
  const container = e.target.closest?.('[data-popover]');
  if (panel.value !== container?.dataset.popover) panel.value = '';
  if (!e.target.closest?.('.nav-section')) flyout.value = '';
}
function keydown(e) {
  if (!e.isComposing && (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k' &&
      document.getElementById('staff-nav') && !document.querySelector('dialog[open]')) {
    e.preventDefault();
    findPage();
    return;
  }
  if (e.key !== 'Escape' || e.isComposing || e.defaultPrevented || document.querySelector('dialog[open]'))
    return;
  if (panel.value) {
    const el = panel.value === 'account' ? card : bell;
    panel.value = '';
    el.value?.focus();
  } else if (flyout.value) {
    flyout.value = '';
    trigger.value?.focus();
  } else if (drawer.value) drawer.value = false;
}
watch(drawer, async (value) => {
  if (!value) panel.value = '';
  await nextTick();
  if (mobile.value) (value ? closeDrawer : opener).value?.focus({ preventScroll: true });
});
watch(() => props.page, reset, { immediate: true });
onMounted(() => {
  query.addEventListener('change', changedSize);
  document.addEventListener('keydown', keydown);
  document.addEventListener('pointerdown', outside);
});
onBeforeUnmount(() => {
  query.removeEventListener('change', changedSize);
  document.removeEventListener('keydown', keydown);
  document.removeEventListener('pointerdown', outside);
});
</script>
<template>
  <div class="app-shell" :class="{ narrow, opened: drawer }">
    <Transition name="scrim"><div v-if="drawer" class="scrim" @click="drawer = false"></div></Transition>
    <aside id="staff-nav" aria-label="系統側欄" :inert="mobile && !drawer">
      <div class="brand">
        <span class="mark" aria-hidden="true"><i /><i /><i /></span>
        <template v-if="!narrow"><span>課序</span><small>校務平台 V2.0</small></template>
        <button
          v-if="mobile"
          type="button"
          class="bare"
          ref="closeDrawer"
          aria-label="關閉功能選單"
          @click="drawer = false"
        >
          <X />
        </button>
      </div>
      <nav aria-label="主要功能" @scroll="flyout = ''">
        <button
          v-if="navigation.home"
          class="nav-row"
          data-page="home"
          :aria-label="navigation.home.title"
          :aria-current="page === 'home' ? 'page' : null"
          :title="navigation.home.title"
          @click="go('home')"
        >
          <component :is="navigation.home.icon" /><span v-if="!narrow">{{ navigation.home.title }}</span>
        </button>
        <div v-for="g in navigation.groups" class="nav-section" :key="g.key">
          <template v-if="g.children.length === 1">
            <button
              v-for="child in g.children"
              :key="child.key"
              class="nav-row"
              :data-page="child.key"
              :title="child.title"
              :aria-label="child.title"
              :aria-current="child.key === page ? 'page' : null"
              @click="go(child.key)"
            >
              <component :is="child.icon" /><span v-if="!narrow">{{ child.title }}</span>
            </button>
          </template>
          <template v-else>
            <button
              class="nav-row domain"
              :data-group="g.key"
              :title="g.title"
              :aria-label="g.title"
              :class="{ current: current?.group === g.key }"
              :aria-expanded="isOpen(g.key)"
              :aria-controls="'nav-' + g.key"
              @click="toggle(g, $event)"
            >
              <component :is="g.icon" /><span v-if="!narrow">{{ g.title }}</span>
              <em v-if="g.badge">{{ g.badge }}</em
              ><ChevronDown class="arrow" v-if="!narrow" />
            </button>
            <div
              :id="'nav-' + g.key"
              v-show="isOpen(g.key)"
              class="nav-children"
              :class="{ flyout: narrow }"
              :style="narrow ? { top: flyoutY + 'px' } : null"
            >
              <strong v-if="narrow">{{ g.title }}</strong>
              <button
                v-for="child in g.children"
                :key="child.key"
                :data-page="child.key"
                :aria-label="child.title"
                :aria-current="page === child.key ? 'page' : null"
                @click="go(child.key)"
              >
                <component :is="child.icon" />{{ child.title }}<em v-if="child.badge">{{ child.badge }}</em>
              </button>
            </div>
          </template>
        </div>
      </nav>
      <div class="profile" data-popover="account">
        <button
          ref="card"
          class="staff-card"
          :aria-expanded="panel === 'account'"
          aria-label="職員帳號選單"
          :title="user.display_name"
          @click="menu('account')"
        >
          <span class="avatar"
            >{{ (user.display_name || user.username).slice(0, 1)
            }}<i class="signal" :class="{ failed: error, waiting: !ready }"
          /></span>
          <template v-if="!narrow"
            ><span class="staff-name"
              ><strong>{{ user.display_name }}</strong
              ><small>{{ roles[user.role] }}</small></span
            ><ChevronsUpDown
          /></template>
        </button>
        <div class="account-menu popup" v-if="panel === 'account'">
          <strong>{{ user.display_name }}</strong
          ><small
            >{{ roles[user.role] }} <i class="signal" :class="{ failed: error, waiting: !ready }" />{{
              error ? '連線中斷' : ready ? '資料庫已連線' : '連線中'
            }}</small
          >
          <button
            @click="
              reset();
              emit('password');
            "
          >
            <KeyRound />修改密碼
          </button>
          <button
            @click="
              reset();
              emit('logout');
            "
          >
            <LogOut />登出
          </button>
        </div>
      </div>
    </aside>
    <main :inert="drawer">
      <header class="app-header">
        <div v-if="busy" class="loading-progress" role="progressbar" aria-label="載入中"></div>
        <button
          v-if="mobile"
          ref="opener"
          class="bare"
          aria-label="開啟功能選單"
          aria-controls="staff-nav"
          :aria-expanded="drawer"
          @click="drawer = true"
        >
          <Menu />
        </button>
        <button
          v-else
          class="bare width-toggle"
          :aria-pressed="narrow"
          :title="narrow ? '展開側邊欄' : '收合側邊欄'"
          :aria-label="narrow ? '展開側邊欄' : '收合側邊欄'"
          @click="toggleWidth"
        >
          <PanelLeftOpen v-if="narrow" /><PanelLeftClose v-else />
        </button>
        <div class="breadcrumbs" aria-label="目前位置">
          <span>{{ portalPreview ? '本機測試庫' : preview ? '表格與工資測試庫' : official ? '正式校務庫' : '試排資料庫' }}</span>
          <template v-if="current?.domain"
            ><ChevronRight /><span>{{ current.domain }}</span></template
          >
          <ChevronRight /><strong>{{ (portalPreview || preview) && mobile ? '測試 · ' : '' }}{{ current?.title }}</strong>
        </div>
        <div class="spacer"></div>
        <button type="button" class="open-search" aria-label="搜尋功能" title="搜尋功能 (Ctrl+K)" @click="findPage">
          <Search /><span>搜尋功能</span><kbd>Ctrl K</kbd>
        </button>
        <button v-if="portalPreview && page === 'home'" class="swap" title="登出並切換試用職務"
          aria-label="切換試用職務" @click="emit('logout')"><Repeat2/><span>切換職務</span></button>
        <div class="tasks-control" data-popover="tasks">
          <button
            ref="bell"
            class="task-pill"
            :aria-expanded="panel === 'tasks'"
            :aria-label="'待辦事項 ' + total + ' 筆'"
            @click="menu('tasks')"
          >
            <Bell /><span>待辦</span><b v-if="total">{{ total }}</b>
          </button>
          <div v-if="panel === 'tasks'" class="popup task-list">
            <strong>待辦事項</strong>
            <button v-for="t in tasks.filter((t) => t.count)" :key="t.label" @click="go(t.page, t.tab)">
              {{ t.label }}<b>{{ t.count }}</b
              ><ArrowUpRight />
            </button>
            <p v-if="!total">目前沒有待辦事項</p>
          </div>
        </div>
        <div id="page-actions"></div>
      </header>
      <div class="content">
        <div class="error" role="alert" v-if="error">
          {{ error }} <button class="btn" @click="emit('refresh')">重試</button>
        </div>
        <slot />
      </div>
    </main>
    <div v-if="message" class="toast" role="status"><CircleCheck />{{ message }}</div>
    <BaseDialog v-if="finder" title="搜尋功能" @close="finder = false" @submit="results.length && go(results[0].key)">
      <div class="schoolform">
        <input autofocus type="search" v-model="searchText" aria-label="搜尋功能名稱" placeholder="輸入功能名稱，按 Enter 開啟第一項" />
      </div>
      <div class="search-results">
        <button v-for="p in results" :key="p.key" type="button" @click="go(p.key)">
          <component :is="p.icon"/>{{ p.title }}<small>{{ p.domain }}</small><ChevronRight/>
        </button>
        <p v-if="!results.length">沒有符合的功能。</p>
      </div>
    </BaseDialog>
  </div>
</template>
<style scoped>
.open-search,.swap {height:34px;font-size:13px;color:var(--text-muted);border-radius:8px;padding:0 10px}
.open-search {background:var(--bg-subtle);border:1px solid var(--border-subtle)}
.open-search kbd {font:12px system-ui;color:var(--text-muted);margin-left:12px}
.open-search:hover,.swap:hover {color:var(--brand);background:var(--brand-bg)}
.search-results {display:grid;gap:4px;margin-top:12px}
.search-results button {min-height:42px;padding:0 8px;border-radius:8px;justify-content:flex-start;gap:10px}
.search-results button:hover,.search-results button:focus-visible {background:var(--brand-bg);color:var(--brand)}
.search-results small {margin-left:auto;color:var(--text-muted)}
@media(max-width:1210px) {
  .open-search span,.open-search kbd,.swap span {display:none}
  .open-search,.swap {padding:0;width:32px;flex:none}
}
@media print { .open-search,.swap {display:none} }
</style>
