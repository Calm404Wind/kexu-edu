import {
  LayoutDashboard,
  CalendarDays,
  CalendarClock,
  Layers3,
  FileSpreadsheet,
  BookOpen,
  ContactRound,
  ClipboardCheck,
  GraduationCap,
  Wallet,
  ReceiptText,
  Coins,
  BookOpenCheck,
  ShieldCheck,
  History,
  UsersRound,
} from 'lucide-vue-next';
import { validDay, mon, today } from '../utils/date.js';
import { base, views, registryTabs, sourceKeys, types } from '../utils/schedule.js';

export const roles = {
  admin: '系統管理員',
  director: '校長',
  academic: '教務',
  mentor: '班主任',
  teacher: '任課教師',
  finance: '財務',
};
const staff = ['admin', 'director', 'academic', 'mentor', 'teacher'];
const planners = ['admin', 'academic'];
export const canSchedule = (role) => planners.includes(role);
const financeAreas = [
  {
    section: 'tuition',
    title: '學費與合同',
    icon: ReceiptText,
    roles: ['admin', 'director', 'academic', 'finance'],
    tabs: ['accounts', 'usage', 'refunds'],
  },
  {
    section: 'payroll',
    title: '課酬與月結',
    icon: Coins,
    roles: ['admin', 'director', 'finance', 'teacher'],
    tabs: ['pay', 'summary', 'batches'],
  },
  {
    section: 'ledger',
    title: '收支總帳',
    icon: BookOpenCheck,
    roles: ['admin', 'director', 'finance'],
    tabs: ['ledger'],
  },
];
export function financeTitle(section, role) {
  return section === 'payroll' && role === 'teacher'
    ? '我的課酬'
    : financeAreas.find((a) => a.section === section)?.title;
}
export function financeTabs(section, role) {
  const area = financeAreas.find((a) => a.section === section);
  if (!area?.roles.includes(role)) return [];
  return area.tabs.filter((key) => !(role === 'academic' && key === 'usage'));
}
export function financePage(tab, role) {
  const area = financeAreas.find((a) => financeTabs(a.section, role).includes(tab));
  return area && 'finance-' + area.section;
}
const home = { key: 'home', title: '教務工作台', icon: LayoutDashboard, roles: staff, path: 'home' };
const tree = [
  {
    key: 'schedule',
    title: '排課與課表',
    icon: CalendarDays,
    children: [
      { key: 'week', title: '每週課表', icon: CalendarDays, roles: staff },
      { key: 'rest', title: '教師禁排', icon: CalendarClock, roles: planners },
      { key: 'data', title: '基礎資料', icon: Layers3, roles: planners },
      { key: 'source', title: '匯入核對', icon: FileSpreadsheet, roles: planners, trialOnly: true },
    ],
  },
  {
    key: 'teaching',
    title: '教學與學籍',
    icon: BookOpen,
    children: [
      {
        key: 'registry',
        title: '學籍與報讀',
        icon: ContactRound,
        roles: ['admin', 'director', 'academic', 'mentor'],
      },
      { key: 'attendance', title: '考勤與實授', icon: ClipboardCheck, roles: staff },
      { key: 'grades', title: '考試與成績', icon: GraduationCap, roles: staff },
    ],
  },
  {
    key: 'finance',
    title: '財務與課酬',
    icon: Wallet,
    children: financeAreas.map((a) => ({ ...a, key: 'finance-' + a.section })),
  },
  {
    key: 'system',
    title: '系統與稽核',
    icon: ShieldCheck,
    children: [
      { key: 'history', title: '操作紀錄', icon: History, roles: ['admin', 'director'] },
      { key: 'admin', title: '帳號與備份', icon: UsersRound, roles: ['admin'] },
    ],
  },
];
const pages = [
  home,
  ...tree.flatMap((group) =>
    group.children.map((child) => ({
      ...child,
      group: group.key,
      domain: group.title,
      path: group.key + '/' + (child.section || child.key),
    })),
  ),
];
export function navigation(role, official, pending = 0) {
  const visible = pages
    .filter((p) => p.roles.includes(role) && !(official && p.trialOnly))
    .map((p) => ({
      ...p,
      title: p.section ? financeTitle(p.section, role) : p.title,
      badge: p.key === 'source' ? pending : 0,
    }));
  const groups = tree
    .map(({ key, title, icon }) => {
      const children = visible.filter((p) => p.group === key);
      return { key, title, icon, children, badge: children.reduce((n, p) => n + p.badge, 0) };
    })
    .filter((g) => g.children.length);
  return { pages: visible, groups, home: visible.find((p) => p.key === 'home') };
}

function tabsFor(page, role) {
  switch (page) {
    case 'week':
      return role === 'teacher' ? ['teacher', 'group', 'student', 'room'] : views;
    case 'data':
      return Object.keys(types);
    case 'source':
      return Object.keys(sourceKeys);
    case 'registry':
      return registryTabs.slice(0, role === 'mentor' ? 1 : role === 'director' ? 4 : 5);
    case 'attendance':
      return role === 'teacher' ? ['roll', 'follow'] : ['roll', 'follow', 'leave', 'campus'];
    case 'grades':
      return ['entry', 'history'];

    default:
      return page.startsWith('finance-') ? financeTabs(page.slice(8), role) : [];
  }
}
export function normalizeRoute(raw, { role, official, lan, menus }) {
  // Accept both the original bookmarks and the new grouped paths. Never trust a URL for access.
  const legacy = raw.page === 'finance';
  const key = legacy ? financePage(raw.tab, role) : raw.page;
  const selected =
    menus.find((p) => p.key === key || p.path === key) ||
    (legacy && menus.find((p) => p.section)) ||
    menus[0];
  const page = selected.key;
  const tabs = tabsFor(page, role);
  const tab = tabs.includes(raw.tab) ? raw.tab : tabs[0] || '';
  const week = validDay(raw.week)
    ? mon(raw.week)
    : official || lan || role === 'finance'
      ? mon(today())
      : base;
  const lesson = Number(raw.lesson);
  return {
    page,
    tab,
    week,
    resource: page === 'week' && typeof raw.resource === 'string' ? raw.resource.slice(0, 120) : '',
    list: page === 'week' && (raw.list === true || raw.list === '1'),
    lesson:
      page === 'attendance' && tab === 'roll' && Number.isSafeInteger(lesson) && lesson > 0 ? lesson : null,
  };
}

export function readHash(context) {
  const [path, params] = window.location.hash.slice(1).split('?', 2);
  const q = Object.fromEntries(new URLSearchParams(params));
  return normalizeRoute({ ...q, page: path.replace(/^\//, ''), week: q.w || q.week }, context);
}
export function routeHash(route) {
  const params = new URLSearchParams();
  if (route.tab) params.set('tab', route.tab);
  params.set('w', route.week);
  if (route.resource) params.set('resource', route.resource);
  if (route.list) params.set('list', '1');
  if (route.lesson) params.set('lesson', String(route.lesson));
  const path = pages.find((p) => p.key === route.page)?.path || 'home';
  return '#/' + path + '?' + params.toString();
}
export function writeHash(route, replace = false) {
  const hash = routeHash(route);
  if (window.location.hash === hash) return;
  if (replace) window.location.replace(hash);
  else window.location.hash = hash;
}
