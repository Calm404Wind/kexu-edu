import { add, mon, validDay } from '../../utils/date.js';

const number = new Intl.NumberFormat('zh-Hant', { maximumFractionDigits:2 });
export const money = cents => number.format(cents/100);
export const yuan = cents => (cents/100).toFixed(2);
export const percent = (count,total) => total ? (count*100/total).toFixed(1)+'%' : '—';
export const kindNames = {book:'教材',exam:'試卷',material:'教學資料',device:'設備'};
export const span = (start,end) => start===end ? start : start+' 至 '+end;
export function presets(today) {
  const week = mon(today);
  return [
    ['今日',today,today], ['本週',week,today], ['上週',add(week,-7),add(week,-1)],
    ['近14天',add(today,-13),today], ['近30天',add(today,-29),today], ['本月',today.slice(0,8)+'01',today],
  ];
}
export function dateError(start,end,today) {
  if (!validDay(start) || !validDay(end)) return '請選擇完整的起止日期。';
  if (start>end) return '結束日期不能早於開始日期。';
  if (end>today) return '只能查閱截至校區今天的記錄。';
  return '';
}

export function trendRows(report) {
  const {period,admissions,finance} = report;
  const by = period.days<=31?'日':period.days<=150?'週':period.days<=1096?'月':'年';
  const grouped = new Map();
  const fields=['count','signed','enrolled','received','refunded','net'];
  for (const [i,row] of admissions.daily.entries()) {
    const day=row.day;
    const key=by==='日'?day:by==='週'?mon(day):day.slice(0,by==='月'?7:4);
    if (!grouped.has(key)) grouped.set(key,{start:day});
    const total=grouped.get(key);
    total.end=day;
    for(const k of fields) total[k]=(total[k]||0)+(row[k]??finance.daily[i][k]);
    total.label=by==='年'||by==='月'?key:total.start.slice(5).replace('-','/');
  }
  return {by,rows:[...grouped.values()]};
}

export const ledgerLines = [
  ['received','實收學費'],['refunded','實退學費'],['net','學費淨收'],
  ['consumed','消課金額'],['remuneration','核定課酬'],['payroll','已發工資'],
];
export const funnel = [
  ['count','首次諮詢'],['followed','跟進'],['visited','到訪'],['signed','簽約'],['enrolled','入學'],
];
export function sheet(report) {
  const {period:p,school,admissions:a,education:e,warehouse:w,finance:f,outreach:o}=report;
  const cohortLine = r => [r.count,r.followed,r.visited,r.signed,r.direct,r.enrolled,r.withdrawn,r.retained,
    percent(r.signed,r.count),percent(r.enrolled,r.count),yuan(r.net)];
  const cohortHeaders=['首詢','跟進','到訪','簽約','其中直簽','入學','退出','淨簽約人數（含待入學）','簽約率','入學率','該批累計淨收（元）'];
  return [
    [school.name,'校長經營看板',p.start,p.end,'更新時間',p.updated],
    ['按發生日',span(p.start,p.end),span(p.previous_start,p.previous_end)],
    ...[['count','首詢人數'],['signed','首次簽約人數'],['contracts','新簽及追加合同份數'],['enrolled','完成入學人數']]
      .map(([key,title])=>[title,a.current[key],a.previous[key]]),
    ['招生簽約額（元）',yuan(a.current.amount),yuan(a.previous.amount)],
    ...ledgerLines.map(([key,title])=>[title+'（元）',yuan(f[key]),yuan(f.previous[key])]),
    [],['按首詢日期歸屬，進度截至查詢日',...cohortHeaders],
    ['全部首詢',...cohortLine(a.cohort)],['其中官網首詢',...cohortLine(o.cohort)],
    ['渠道','官網提交','再詢','待核對',...cohortHeaders],
    ...o.channels.map(r=>[r.source,r.submitted,r.repeat,r.pending,...cohortLine(r)]),
    ['合計',o.submitted,o.repeat,o.pending,...cohortLine(a.cohort)],
    ['淨簽約人數按簽約減退出計算，含待入學。該批淨收僅計已轉財務的招生合同。'],
    ['跨屆報讀缺少轉入紀錄，退出待核實（筆）',a.cohort.unverified],
    [],['期間教務','排課','已發佈','已核准實授','實授分鐘','出席人次','已點名','應到','出席率','待審實授','已下課未交'],
    ['全校',e.scheduled,e.published,e.approved,e.minutes,e.attended,e.marked,e.expected,percent(e.attended,e.marked),e.submitted,e.due],
    ['班級','目前在讀','班額','期間排課','已核准實授','出席人次','已點名','出席率','目前應發','目前待發'],
    ...e.groups.map(g=>[g.name,g.students,g.capacity||'未設定',g.scheduled,g.approved,g.attended,g.marked,percent(g.attended,g.marked),g.need,g.pending]),
    ['在讀去重人數',e.students,'登記班級',e.classes,'滿班數',e.full],
    [],['期間班級發放',w.issued,'期間退回',w.returned],
    ['目前物資','在用檔案','低庫存'],
    ...w.kinds.map(k=>[kindNames[k.kind],k.items,k.low]),
    ['全校去重應發',w.unique_need,'去重待發',w.remaining,'庫存缺口',w.shortage,'已借設備',w.loans],
    ['按班應發合計',w.need,'按班待發合計',w.pending],
    ['目前合同未收（元）',yuan(f.outstanding),'退費預留（元）',yuan(f.reserved),'可用餘額（元）',yuan(f.available)],
    ['官網待處理',a.todo.unread,'其中待核對',a.todo.review,'到期跟進',a.todo.due,'待到訪',a.todo.visits,'已簽待入學',a.todo.signed],
    [],['日期','首詢','首次簽約','入學','新簽及追加合同（元）','實收學費（元）','實退學費（元）','淨收學費（元）'],
    ...a.daily.map((r,i)=>[r.day,r.count,r.signed,r.enrolled,yuan(r.amount),...['received','refunded','net'].map(k=>yuan(f.daily[i][k]))]),
  ];
}
