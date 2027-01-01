// 工作表以字串傳遞金額。計算時保留整分、千分之一課時，避免浮點誤差。
export function units(value, precision = 2) {
  const match = /^(-?)(\d+)(?:\.(\d+))?$/.exec(String(value ?? '').trim());
  if (!match) return null;
  const [, sign, whole, frac = ''] = match;
  if (frac.length > precision) return null;
  return BigInt(sign + whole + frac.padEnd(precision, '0'));
}

function decimal(value) {
  if (value == null) return '';
  const digits = (value < 0n ? -value : value).toString().padStart(3, '0');
  return (value < 0n ? '-' : '') + digits.slice(0, -2) + '.' + digits.slice(-2);
}

export function money(value) {
  const text = decimal(units(value));
  return text ? text.replace(/\B(?=(\d{3})+\.)/g, ',') : '—';
}

export function qty(value) {
  return String(value ?? '—').replace(/(\.\d*?[1-9])0+$|\.0+$/, '$1');
}

export function suggestedPay(hours, rate) {
  const q = units(hours, 3), cents = units(rate);
  if (q == null || cents == null || q < 0n || cents < 0n) return '';
  return decimal((q * cents + 500n) / 1000n);
}

export function net(row) {
  const fields = ['base', 'pay', 'bonus', 'allowance', 'adjustment', 'deduction'];
  let cents = 0n;
  for (const field of fields) {
    const value = units(row[field] ?? '0');
    if (value === null || (field !== 'adjustment' && value < 0n)) return '';
    cents += field === 'deduction' ? -value : value;
  }
  return decimal(cents);
}

export function differences(row, source = {}) {
  const messages = [];
  const expected = units(row.expected), calculated = units(net(row));
  if (source.pending > 0) messages.push(source.pending + ' 節課酬待核定');
  if (units(row.qty, 3) !== units(source.qty ?? 0, 3)) messages.push('課時不符');
  if (units(row.pay) !== units(source.pay ?? 0)) messages.push('課酬不符');
  if (expected != null && calculated != null && expected !== calculated) {
    const delta = calculated - expected;
    messages.push('實發差額 ' + (delta > 0n ? '+' : '') + money(decimal(delta)));
  }
  return messages;
}

export const statuses = { draft: '草稿', review: '待覆核', approved: '待發薪', paid: '已發薪' };
export const fixed = { base: '底薪', bonus: '獎金', allowance: '補貼', deduction: '扣減' };
export const payItems = { ...fixed, pay: '課酬', adjustment: '跨月調整' };
