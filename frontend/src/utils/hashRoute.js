import { validDay, mon, today } from './date.js';
import { base, views, registryTabs, sourceKeys, types } from './schedule.js';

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
    case 'finance':
      return role === 'teacher'
        ? ['pay', 'summary', 'batches']
        : role === 'academic'
          ? ['accounts', 'refunds']
          : ['accounts', 'usage', 'refunds', 'pay', 'summary', 'batches', 'ledger'];
    default:
      return [];
  }
}
export function normalizeRoute(raw, { role, official, lan, menus }) {
  const page = menus.some(([key]) => key === raw.page) ? raw.page : menus[0][0];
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
  const [page, params] = window.location.hash.slice(1).split('?', 2);
  return normalizeRoute({ ...Object.fromEntries(new URLSearchParams(params)), page }, context);
}
export function routeHash(route) {
  const params = new URLSearchParams({ week: route.week });
  if (route.tab) params.set('tab', route.tab);
  if (route.resource) params.set('resource', route.resource);
  if (route.list) params.set('list', '1');
  if (route.lesson) params.set('lesson', String(route.lesson));
  return '#' + route.page + '?' + params.toString();
}
// Replace only the fragment when normalising a bookmark or undoing a declined navigation.
export function writeHash(route, replace = false) {
  const hash = routeHash(route);
  if (window.location.hash === hash) return;
  if (replace) window.location.replace(hash);
  else window.location.hash = hash;
}
