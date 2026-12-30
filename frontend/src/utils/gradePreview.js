// Keep the optional letter, sign and arrow in sync with grades._parse.
const score = /^([0-9]{1,4}(?:\.[0-9]{1,2})?)(?:\s*[A-Ea-e][+-]?)?\s*[↑↓↗↘]?$/;

function scaled(value, places) {
  const [whole, fraction = ''] = String(value).split('.');
  return Number(whole + fraction.padEnd(places, '0'));
}

function parseMark(value, maximum) {
  const text = String(value ?? '').trim();
  if (!text || text === '缺考') return { missing: !text, points: null };
  const match = text.length <= 30 && score.exec(text);
  if (!match) return { points: null, error: '請填非負分數（最多兩位小數）或缺考' };
  const points = scaled(match[1], 2);
  if (points > maximum) return { points: null, error: '超過滿分 ' + maximum / 100 };
  return { points };
}

// The API allows 30 marks of up to 9999 × 100. Six-place integer products and
// their sum stay below 2^53. Round half up only once, after adding all items.
export function gradePreview(exam) {
  const result = { rows: [], missing: 0, invalid: 0, firstInvalid: null };
  if (!exam) return result;
  const rules = exam.items.map((item) => ({
    id: item.id,
    maximum: scaled(item.maximum, 2),
    factor: item.mode === 'scaled' ? 10000 : scaled(item.factor, 4),
    keys: exam.totals.map((t) => t.key).filter((key) => item[key]),
  }));
  for (const [rowIndex, row] of exam.rows.entries()) {
    const errors = {};
    const totals = {};
    for (const [columnIndex, rule] of rules.entries()) {
      const mark = parseMark(row.values[rule.id], rule.maximum);
      if (mark.missing) result.missing++;
      if (mark.error) {
        errors[rule.id] = mark.error;
        result.invalid++;
        result.firstInvalid ??= { rowIndex, columnIndex };
      }
      for (const key of rule.keys) {
        if (mark.points === null) totals[key] = null;
        else if (totals[key] !== null) totals[key] = (totals[key] ?? 0) + mark.points * rule.factor;
      }
    }
    for (const key of Object.keys(totals)) {
      if (totals[key] !== null) totals[key] = Math.floor((totals[key] + 5000) / 10000) / 100;
    }
    result.rows.push({ errors, totals });
  }
  return result;
}
