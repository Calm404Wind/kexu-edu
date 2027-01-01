export const kinds = { book:'教材', exam:'試卷', material:'教學資料', device:'設備' };
export const units = { book:'本', exam:'份', material:'份', device:'台' };
export const labels = {
  in:'入庫',out:'領用出庫',count:'盤點',issue:'班級發放',return:'退回',loan:'借出',back:'歸還',
};
export const isLow = item => !item.archived && item.minimum > 0 && item.quantity < item.minimum;
export function stockStatus(item) {
  if (item.archived) return '已停用';
  if (item.loaned) return '借出中';
  if (isLow(item)) return '低於安全庫存';
  if (item.kind==='device') return item.quantity ? '在庫' : '未在庫';
  return item.quantity ? '在庫' : '零庫存';
}
export function inCatalog(items, {tab,kind,room,search,archived,location}) {
  const q = search.trim().toLowerCase();
  return items.filter(item => Boolean(item.archived)===archived &&
    (tab!=='low' || isLow(item)) && (tab!=='devices' || item.kind==='device') &&
    (!room || item.room===room) && (!kind || item.kind===kind) &&
    (!location || item.location===location) &&
    (!q || [item.code,item.title,item.edition,item.subject,item.location,item.room,item.note,
      ...Object.entries(item.extra||{}).flat()].some(v=>String(v).toLowerCase().includes(q))));
}
export function customValues(pairs) {
  const fields = Object.create(null);
  for (const pair of pairs) {
    const key = pair.key.trim();
    if (!key && !String(pair.value).trim()) continue;
    if (!key) throw Error('請為自訂欄位填寫名稱。');
    if (Object.hasOwn(fields,key)) throw Error('欄位「'+key+'」出現兩次，請改用不同名稱。');
    fields[key] = typeof pair.value === 'string' ? pair.value.trim() : pair.value;
  }
  return fields;
}
export function itemSheet(items) {
  const keys = [...new Set(items.flatMap(item => Object.keys(item.extra||{})))];
  return [
    ['物品編號','類別','名稱','版次或型號','科目','單位','可用庫存','安全庫存','借出數','庫位','教室','狀態','備註',...keys.map(k=>'自訂·'+k)],
    ...items.map(i=>[i.code,kinds[i.kind],i.title,i.edition,i.subject,i.unit,i.quantity,i.minimum,
      i.loaned,i.location,i.room,stockStatus(i),i.note,...keys.map(k=>i.extra?.[k]??'')]),
  ];
}
