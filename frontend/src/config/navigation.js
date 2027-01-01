import {
  LayoutDashboard,
  ChartPie,
  ChartNoAxesCombined,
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
  TableProperties,
  Banknote,
  LayoutGrid,
  Contact,
  Megaphone,
  LibraryBig,
  MonitorCheck,
  Building2,
  PanelsTopLeft,
  MessagesSquare,
  Warehouse,
  FolderOpen,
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
  reception: '招生接待',
  store: '倉管',
  editor: '宣傳',
};
export const portalOnly = (role) => ['reception', 'store', 'editor'].includes(role);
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
const home = { key: 'home', title: '我的工作台', icon: LayoutGrid, roles: Object.keys(roles), path: 'home' };
const tree = [
  {
    key: 'management',
    title: '經營分析',
    icon: ChartPie,
    children: [
      { key: 'principal', title: '校長經營看板', icon: ChartPie, roles: ['admin','director'] },
    ],
  },
  {
    key: 'outreach',
    title: '招生與宣傳',
    icon: PanelsTopLeft,
    children: [
      { key: 'intake', title: '招生接待', icon: MessagesSquare, roles: ['admin','director','academic','reception'] },
      { key: 'campaign', title: '渠道轉化', icon: ChartNoAxesCombined, roles: ['admin','director','academic','reception','editor'] },
      { key: 'admissions', title: '招生工具', icon: Contact, roles: ['admin','director','academic','reception','editor'] },
      { key: 'publicity', title: '官網與社區', icon: Megaphone, roles: ['admin','director','academic','reception','editor'] },
    ],
  },
  {
    key: 'schedule',
    title: '排課與課表',
    icon: CalendarDays,
    children: [
      { key: 'overview', title: '教務總覽', icon: LayoutDashboard, roles: staff },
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
    key: 'resources',
    title: '倉庫與教研',
    icon: LibraryBig,
    children: [
      { key: 'warehouse', title: '倉庫管理', icon: Warehouse, roles: ['admin','director','academic','store'] },
      { key: 'library', title: '教學資源', icon: FolderOpen, roles: [...staff,'store'] },
      { key: 'research', title: '教研工具', icon: LibraryBig, roles: ['admin','director','academic','teacher'] },
      { key: 'rooms', title: '教室設備', icon: MonitorCheck, roles: ['admin','director','academic','store'] },
    ],
  },
  {
    key: 'finance',
    title: '財務與課酬',
    icon: Wallet,
    children: financeAreas.map((a) => ({ ...a, key: 'finance-' + a.section })),
  },
  {
    key: 'documents',
    title: '文件與歸檔',
    icon: TableProperties,
    children: [
      { key: 'forms', title: '表格中心', icon: TableProperties, roles: ['admin','finance','director','academic'] },
    ],
  },
  {
    key: 'salary',
    title: '人事薪資',
    icon: Banknote,
    children: [
      { key: 'payroll', title: '工資管理', icon: Banknote, roles: ['admin','finance','director','teacher'] },
    ],
  },
  {
    key: 'system',
    title: '系統與稽核',
    icon: ShieldCheck,
    children: [
      { key: 'school', title: '機構設定', icon: Building2, roles: ['admin'] },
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
      domain: group.children.length === 1 ? '' : group.title,
      path: group.key + '/' + (child.section || child.key),
    })),
  ),
];
export function navigation(role, official, pending = 0) {
  const visible = pages
    .filter((p) => p.roles.includes(role) && !(official && p.trialOnly))
    .map((p) => ({
      ...p,
      title: p.section ? financeTitle(p.section, role) : p.key === 'payroll' && role === 'teacher' ? '我的工資條' : p.title,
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
    case 'principal':
      return ['summary','growth','operations','cash'];
    case 'warehouse':
      return ['catalog','dispatch','ledger','loans','low','devices'];
    case 'intake':
      return ['all','new','following','booked','visited','signed','enrolled','closed','due','visits','report','inbox'];
    case 'campaign':
      return ['report','links'];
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
    case 'forms':
      return ['excel', 'manual', 'paper', 'history', 'templates'];
    case 'payroll':
      return role === 'teacher' ? ['slips'] : ['monthly','profiles','review','slips'];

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
  const caseId = Number(raw.caseId);
  const itemId = Number(raw.itemId);
  const dated = ['principal','campaign'].includes(page) && validDay(raw.start) && validDay(raw.end);
  return {
    page,
    ...(dated ? {start:raw.start,end:raw.end} : {}),
    ...(page==='campaign' && raw.scope==='all' ? {scope:'all'} : {}),
    ...(page==='finance-ledger' && validDay(raw.ledgerMonth+'-01') ? {ledgerMonth:raw.ledgerMonth} : {}),
    itemId: page === 'warehouse' && Number.isSafeInteger(itemId) && itemId > 0 ? itemId : null,
    className: page === 'warehouse' && tab === 'dispatch' && typeof raw.className==='string' ? raw.className.slice(0,120) : '',
    room: page === 'warehouse' && tab === 'devices' && typeof raw.room==='string' ? raw.room.slice(0,120) : '',
    caseId: page === 'intake' && Number.isSafeInteger(caseId) && caseId > 0 ? caseId : null,
    tab,
    week,
    paperSeed: page === 'forms' && tab === 'paper' && (raw.serial || raw.paperSeed?.serial)
      ? { serial: String(raw.serial || raw.paperSeed.serial).slice(0, 64),
          kind: String(raw.kind || raw.paperSeed?.kind || ''), month: String(raw.month || raw.paperSeed?.month || '') }
      : null,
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
  if (route.start && route.end) {
    params.set('start',route.start);
    params.set('end',route.end);
  }
  if (route.scope) params.set('scope',route.scope);
  if (route.ledgerMonth) params.set('ledgerMonth',route.ledgerMonth);
  if (route.paperSeed)
    for (const [key, value] of Object.entries(route.paperSeed)) params.set(key, value);
  params.set('w', route.week);
  if (route.resource) params.set('resource', route.resource);
  if (route.list) params.set('list', '1');
  if (route.lesson) params.set('lesson', String(route.lesson));
  if (route.caseId) params.set('caseId', String(route.caseId));
  if (route.itemId) params.set('itemId', String(route.itemId));
  if (route.className) params.set('className', route.className);
  if (route.room) params.set('room', route.room);
  const path = pages.find((p) => p.key === route.page)?.path || 'home';
  return '#/' + path + '?' + params.toString();
}
export function writeHash(route, replace = false) {
  const hash = routeHash(route);
  if (window.location.hash === hash) return;
  if (replace) window.location.replace(hash);
  else window.location.hash = hash;
}
