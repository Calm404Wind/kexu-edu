// API 金額精確至分，數量精確至千分之一。從十進位字串直接換算，避免浮點誤差。
function scaled(value, places) {
  const parts = /^(-?)(\d+)(?:\.(\d+))?$/.exec(String(value));
  if (!parts) return null;
  const [, sign, whole, fraction = ''] = parts;
  if (fraction.length > places) return null;
  return BigInt(sign + whole + fraction.padEnd(places, '0'));
}

function decimal(n, places) {
  const digits = String(n < 0n ? -n : n).padStart(places + 1, '0');
  return (n < 0n ? '-' : '') + digits.slice(0, -places) + '.' + digits.slice(-places);
}

export function sum(list, field, places = 2) {
  const total = list.reduce((n, row) => n + (scaled(row[field], places) ?? 0n), 0n);
  return decimal(total, places);
}

export function usageSuggestion(account, customQty) {
  if (!account) return null;
  const total = scaled(account.qty, 3);
  const remaining = scaled(account.remaining, 3);
  const price = scaled(account.amount, 2);
  const available = scaled(account.available, 2);
  if (total === null || total <= 0n || [remaining, price, available].some((v) => v === null || v < 0n))
    return null;
  const initial = remaining < 1000n ? remaining : 1000n;
  const units = customQty === undefined ? initial : scaled(customQty, 3);
  if (units === null || units < 0n) return null;
  // 先按比例計算，再四捨五入到分，最後套用可用餘額上限。
  const cost = (price * units + total / 2n) / total;
  return {
    qty: decimal(initial, 3).replace(/\.?0+$/, ''),
    amount: decimal(cost < available ? cost : available, 2),
  };
}
