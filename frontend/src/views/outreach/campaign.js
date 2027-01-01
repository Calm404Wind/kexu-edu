export const groupNames = {
  source:'首次渠道', campaign:'活動', content:'稿件', program:'意向班型', week:'首次諮詢週',
};
export const rate = (value, count) => count > 0 ? (value * 100 / count).toFixed(1) + '%' : '—';

export function dimensions(row, by) {
  const label = row.label || '未標記';
  if (by==='campaign') return [row.source || '未知', row.campaign || label];
  if (by==='content') return [row.source || '未知', row.campaign || '未標記', row.content || label];
  return [label];
}
export function reportSheet(rows, by, total) {
  const headings = by==='content' ? ['首次渠道','活動','稿件'] :
    by==='campaign' ? ['首次渠道','活動'] : [groupNames[by]];
  const values = r => [
    r.count, r.followed, r.visited, r.signed, r.direct, r.enrolled, r.closed,
    rate(r.visited,r.count),rate(r.signed,r.count),rate(r.enrolled,r.count),
  ];
  return [
    [...headings,'首次諮詢','已跟進','已到訪','已簽約','其中直接簽約','已入學','已結案','到訪率','簽約率','入學率'],
    ...rows.map(r=>[...dimensions(r,by), ...values(r)]),
    ['合計',...Array(headings.length-1).fill(''), ...values(total)],
  ];
}
// Keep these checks in step with outreach_config.tag so a preview can always be submitted.
function validTag(text) {
  return text.length<=64 && !/[^\u3400-\u9fffA-Za-z0-9 ._-]/u.test(text)
    && !/(?:[0-9][ ._-]*){10}/.test(text)
    && !/(?:^www\.|\.(?:com|cn|net|org|hk|edu)(?:\.|$))/i.test(text);
}
export function taggedLink(origin, { landing, program, source, campaign, content }) {
  const fields = [campaign.trim(),content.trim()];
  if (!source || !program || !['home','consult'].includes(landing)) return null;
  if (!fields.every(validTag)) return null;
  const params = new URLSearchParams({class:program,utm_source:source});
  if (fields[0]) params.set('utm_campaign',fields[0]);
  if (fields[1]) params.set('utm_content',fields[1]);
  const url = origin + '/family/' + (landing==='home' ? '' : 'consult.html') + '?' + params;
  params.set('landing',landing);
  return {url, qr:'/api/outreach/qr?'+params};
}
