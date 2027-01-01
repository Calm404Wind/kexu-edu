import { mon } from '../../utils/date.js';
import { contactSearch } from '../../utils/contactSearch.js';

export const stages = {
  new: '新諮詢', following: '跟進中', booked: '已預約',
  visited: '已到訪', signed: '待入學', enrolled: '已入學', closed: '已結案',
};
export const events = {
  web:'官網留言',
  create:'首次諮詢', edit:'更新資料', follow:'跟進', book:'預約到訪', visit:'實際到訪',
  sign:'登記簽約', enrol:'入學分班', close:'結案', reopen:'重新跟進',
};
export const active = row => !['closed','signed','enrolled'].includes(row.stage);
export const numberOf = row => 'ZS' + String(row.id).padStart(5,'0');
export const timeLabel = v => v ? v.slice(0,16).replace('T',' ') : '';
export const due = (r, day) => active(r) && !!r.next_day && r.next_day <= day;
export const visiting = (r, day) => r.stage === 'booked' && !!r.appointment && r.appointment.slice(0,10) <= day;

export function filterCases(rows, {tab, query, track, owner, year}, today) {
  const matches = contactSearch(query);
  return rows.filter(r =>
    (!track || track === r.track) && (!owner || r.owner === owner) &&
    (!year || String(r.exam_year) === String(year)) &&
    (tab === 'all' || tab === 'report' || r.stage === tab || (tab === 'due' && due(r,today)) ||
      (tab === 'visits' && visiting(r,today))) &&
    matches(r.phone, [numberOf(r),r.name,r.guardian,r.phone,r.program,r.source,r.student,r.class_name]));
}

// One row per resolved case. An extra contract or another visit is not a second student.
export function groupReport(rows, by) {
  const groups = new Map();
  for (const r of rows) {
    const label = by === 'week' ? mon(r.first_day) : r[by] || '未知';
    if (!groups.has(label)) groups.set(label,{label,total:0,visited:0,signed:0,direct:0,enrolled:0,closed:0});
    const s = groups.get(label);
    s.total++;
    if (r.visit_day) s.visited++;
    if (r.signed_day) {
      s.signed++;
      if (!r.visit_day) s.direct++;
    }
    if (r.stage === 'enrolled') s.enrolled++;
    if (r.stage === 'closed') s.closed++;
  }
  return [...groups.values()].sort((a,b) => by==='week' ? b.label.localeCompare(a.label) : b.total-a.total);
}

export function proposedId(row, students) {
  const base = 'S' + row.exam_year + String(row.id).padStart(4,'0');
  const used = new Set(students.map(s => s.name));
  let id = base;
  for (let n = 2; used.has(id); n++) id = base + '-' + n;
  return id;
}
