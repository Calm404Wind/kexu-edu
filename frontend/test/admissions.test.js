import test from 'node:test';
import assert from 'node:assert/strict';
import {
  active, due, filterCases, groupReport, numberOf, proposedId, stages, timeLabel, visiting,
} from '../src/views/admissions/model.js';
import { navigation, normalizeRoute, readHash, routeHash, roles } from '../src/config/navigation.js';

const today = '2027-01-04';
const lead = {
  id: 17, name: '陳同學', guardian: '李女士', phone: '13000000001',
  stage: 'new', first_day: today, consent: true, next_day: today,
  owner: 'office', exam_year: 2027, track: '中考', program: '全科', source: '官網',
};
const select = (rows, filters) => filterCases(rows, { tab: 'all', query: '', ...filters }, today);

test('follow-up reminders include overdue and same-day contacts only while the case is active', () => {
  const rows = [
    lead,
    { ...lead, id: 18, stage: 'following', next_day: '2027-01-03' },
    { ...lead, id: 19, stage: 'visited', next_day: '2027-01-05' },
    { ...lead, id: 20, consent: false, next_day: null },
  ];
  assert.deepEqual(select(rows, { tab: 'due' }).map(r => r.id), [17, 18]);
  for (const stage of ['signed', 'enrolled', 'closed']) {
    const row = { ...lead, stage };
    assert.equal(active(row), false);
    assert.equal(due(row, today), false);
  }
});

test('visit reminders cover the whole appointment day and stop after arrival', () => {
  const booked = { ...lead, stage: 'booked', appointment: today + 'T23:59:00' };
  const rows = [
    booked,
    { ...booked, id: 18, appointment: '2027-01-03T20:00:00' },
    { ...booked, id: 19, appointment: '2027-01-05T00:00:00' },
    { ...booked, id: 20, stage: 'visited' },
  ];
  assert.deepEqual(select(rows, { tab: 'visits' }).map(r => r.id), [17, 18]);
  assert.equal(visiting({ ...booked, appointment: null }, today), false);
  assert.equal(timeLabel(booked.appointment), '2027-01-04 23:59');
  assert.equal(timeLabel(null), '');
});

test('search covers contact, intake and school records and combines all selected filters', () => {
  const enrolled = { ...lead, stage: 'enrolled', class_name: 'A班', student: 'S-099' };
  assert.equal(numberOf(enrolled), 'ZS00017');
  for (const query of [' zs00017 ', '陳', '李女士', '1300000', '全科', '官網', 's-099', 'a班']) {
    assert.deepEqual(select([enrolled], { query }), [enrolled], query);
  }
  const rows = [
    enrolled, { ...lead, id: 18, track: '高考' }, { ...lead, id: 19, owner: 'desk' },
    { ...lead, id: 20, exam_year: 2028 }, { ...lead, id: 21, source: '轉介' },
  ];
  const filters = { tab: 'report', year: '2027', track: '中考', owner: 'office', query: '官網' };
  assert.deepEqual(select(rows, filters), [enrolled]);
  assert.deepEqual(select(rows, { ...filters, tab: 'new' }), []);
  assert.deepEqual(select([lead], { query: 'S-099' }), []);
});

test('reports count one row per case and group by first enquiry week across the year boundary', () => {
  const rows = [
    { ...lead, stage: 'enrolled', first_day: '2026-12-31', visit_day: today, signed_day: today,
      contracts: [{ code: 'A' }, { code: 'B' }] },
    { ...lead, id: 18, stage: 'signed', first_day: '2027-01-03', signed_day: today },
    { ...lead, id: 19, stage: 'closed', visit_day: today, source: '' },
  ];
  const previous = { total: 2, visited: 1, signed: 2, direct: 1, enrolled: 1, closed: 0 };
  const current = { total: 1, visited: 1, signed: 0, direct: 0, enrolled: 0, closed: 1 };
  assert.deepEqual(groupReport(rows, 'week'), [
    { label: today, ...current }, { label: '2026-12-28', ...previous },
  ]);
  assert.deepEqual(groupReport(rows, 'source'), [
    { label: '官網', ...previous }, { label: '未知', ...current },
  ]);
  assert.deepEqual(groupReport(rows, 'owner'), [
    { label: 'office', total: 3, visited: 2, signed: 2, direct: 1, enrolled: 1, closed: 1 },
  ]);
  assert.deepEqual(groupReport([], 'program'), []);
});

test('new student codes use the exam year and first unused suffix without truncating long IDs', () => {
  const code = proposedId(lead, []);
  assert.equal(code, 'S20270017');
  const students = [code, code + '-2', code + '-4'].map(name => ({ name }));
  assert.equal(proposedId(lead, students), code + '-3');
  assert.equal(proposedId({ ...lead, id: 12345 }, []), 'S202712345');
});

function context(role, official = false) {
  return { role, official, menus: navigation(role, official).pages };
}

test('only authorised roles can reach intake by menu or saved link in either environment', () => {
  for (const role of Object.keys(roles)) {
    const allowed = ['admin', 'academic', 'director', 'reception'].includes(role);
    for (const official of [true, false]) {
      const ctx = context(role, official);
      assert.equal(ctx.menus.some(p => p.key === 'intake'), allowed, role);
      const route = normalizeRoute({ page: 'outreach/intake', tab: 'signed', caseId: '17' }, ctx);
      assert.equal(route.page, allowed ? 'intake' : 'home', role);
      assert.equal(route.caseId, allowed ? 17 : null, role);
    }
  }
  const editor = context('editor');
  assert.equal(normalizeRoute({ page: 'outreach/admissions' }, editor).page, 'admissions');
});

test('intake bookmarks preserve every tab and valid case ID, dropping unrelated route data', t => {
  const ctx = context('academic');
  globalThis.window = { location: { hash: '' } };
  t.after(() => { delete globalThis.window; });
  for (const tab of ['all', ...Object.keys(stages), 'due', 'visits', 'report']) {
    const route = normalizeRoute({ page: 'intake', tab, caseId: 17, week: today, lesson: 99 }, ctx);
    assert.equal(route.tab, tab);
    assert.equal(route.lesson, null);
    window.location.hash = routeHash(route);
    assert.match(window.location.hash, /^#\/outreach\/intake\?/);
    assert.deepEqual(readHash(ctx), route);
  }
  for (const caseId of ['0', '-1', '1.5', 'abc', '9007199254740992']) {
    const route = normalizeRoute({ page: 'intake', tab: 'missing', caseId }, ctx);
    assert.equal(route.tab, 'all');
    assert.equal(route.caseId, null);
  }
  assert.equal(normalizeRoute({ page: 'registry', caseId: 17 }, ctx).caseId, null);
});
