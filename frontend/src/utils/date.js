const campusClock = new Intl.DateTimeFormat('sv-SE', {
  timeZone: 'Asia/Shanghai',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
});
export const now = () => campusClock.format(new Date()).replace(' ', 'T');
export const today = () => now().slice(0, 10);
export const weekday = '一二三四五六日';
export const dayNames = [...weekday].map((n) => '週' + n);
export const time = ({ start, end }) => start + '–' + end;

const stamp = (s) => Date.parse(s + 'T00:00:00Z');
export function validDay(s) {
  return (
    typeof s === 'string' &&
    /^\d{4}-\d{2}-\d{2}$/.test(s) &&
    s >= '2001-01-01' &&
    s <= '2098-12-31' &&
    Number.isFinite(stamp(s)) &&
    new Date(stamp(s)).toISOString().slice(0, 10) === s
  );
}
export const add = (s, n) => new Date(stamp(s) + n * 86400000).toISOString().slice(0, 10);
const index = (s) => (new Date(stamp(s)).getUTCDay() + 6) % 7;
export const mon = (s) => add(s, -index(s));
export const dateName = (s) => weekday[index(s)];
export const weekDays = (s) => Array.from({ length: 7 }, (_, n) => add(s, n));
export function weekTitle(s) {
  const end = add(s, 6);
  const year = (d) => d.slice(0, 4) + ' 年 ';
  const month = (d) => Number(d.slice(5, 7)) + ' 月 ';
  const day = (d) => Number(d.slice(8)) + ' 日';
  return (
    year(s) +
    month(s) +
    day(s) +
    ' — ' +
    (s.slice(0, 4) === end.slice(0, 4) ? '' : year(end)) +
    (s.slice(5, 7) === end.slice(5, 7) ? '' : month(end)) +
    day(end)
  );
}
export function minutesBetween(start, end) {
  const minutes = (t) => Number(t.slice(0, 2)) * 60 + Number(t.slice(3, 5));
  return start && end ? minutes(end) - minutes(start) : 0;
}
