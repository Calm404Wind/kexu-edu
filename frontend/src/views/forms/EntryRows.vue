<script setup>
import { computed, ref, nextTick, watch } from 'vue';
import { Plus, Trash2, ChevronLeft, ChevronRight } from 'lucide-vue-next';
import { blank, parseClipboard } from './sheet.js';

const p = defineProps(['fields', 'rows', 'paper', 'readonly', 'issues', 'teachers', 'toast']);
const emit = defineEmits(['update:rows', 'error']);
const current = ref(0);
const root = ref(null);
const pageSize = computed(() => (p.paper ? 1 : 40));
const pageCount = computed(() => Math.max(1, Math.ceil(p.rows.length / pageSize.value)));
const offset = computed(() => current.value * pageSize.value);
const visible = computed(() => p.rows.slice(offset.value, offset.value + pageSize.value));
const count = computed(() => p.rows.filter((row) => !blank(row)).length);
const affected = computed(() => new Set(p.issues.map((e) => e.row)));
const maxRows = 500;
const money = computed(() => p.fields.some((f) => f.key === 'net'));
watch(pageCount, (n) => {
  if (current.value >= n) current.value = n - 1;
});
function focusRow(i, j = 0) {
  current.value = Math.floor(i / pageSize.value);
  nextTick(() => {
    const cell = root.value.querySelector('[data-cell="' + i + '-' + j + '"]');
    cell?.focus();
    cell?.select();
  });
}
function update(i, key, v) {
  const rows = p.rows.slice();
  rows[i] = { ...rows[i], [key]: v };
  emit('update:rows', rows);
}
function insert() {
  if (p.rows.length >= maxRows) return;
  emit('update:rows', [...p.rows, {}]);
  focusRow(p.rows.length);
}
function remove(i) {
  if (!blank(p.rows[i]) && !window.confirm('確定移除第 ' + (i + 1) + ' 筆？儲存後才會更新批次。')) return;
  emit('update:rows', p.rows.length > 1 ? p.rows.filter((_, n) => n !== i) : [{}]);
  focusRow(Math.max(0, Math.min(i, p.rows.length - 2)));
}
function enter(e, i, j) {
  if (e.isComposing || e.keyCode === 229 || p.readonly) return;
  e.preventDefault();
  if (p.paper && j < p.fields.length - 1) focusRow(i, j + 1);
  else if (i < p.rows.length - 1) focusRow(i + 1, p.paper ? 0 : j);
  else if (!blank(p.rows[i])) insert();
}
function paste(e, i, j) {
  if (p.readonly) return;
  const text = e.clipboardData.getData('text/plain');
  if (!/[\t\r\n]/.test(text)) return;
  e.preventDefault();
  if (text.length > 1_000_000) return emit('error', '貼上內容太多，請拆分批次。');
  let data;
  try {
    data = parseClipboard(text);
  } catch (err) {
    return emit('error', err.message);
  }
  if (data.length + i > maxRows || data.some((line) => line.length + j > p.fields.length))
    return emit('error', '貼上範圍超過 500 筆或現有欄位數。請檢查起始格，或改用 Excel 匯入對應欄位。');
  const rows = p.rows.slice();
  let overwriting = false;
  data.forEach((line, y) => {
    const row = { ...rows[i + y] };
    line.forEach((value, x) => {
      const field = p.fields[x + j].key;
      if (row[field] && String(row[field]) !== value) overwriting = true;
      row[field] = value;
    });
    rows[i + y] = row;
  });
  if (overwriting && !window.confirm('貼上會取代部分已有內容，確定繼續？')) return;
  emit('update:rows', rows);
  p.toast('已貼上 ' + data.length + ' 筆，請核對欄位順序。');
}
function trial(row) {
  const keys = ['base', 'pay', 'bonus', 'allowance', 'deduction'];
  if (!keys.some((k) => String(row[k] ?? '').trim())) return '';
  const v = keys.map((k) =>
    Number(
      String(row[k] ?? '')
        .replaceAll(',', '')
        .trim(),
    ),
  );
  if (!v.every(Number.isFinite)) return '待核對';
  const sum = v.reduce((s, x, i) => s + Math.round(x * 100) * (i === 4 ? -1 : 1), 0);
  return (sum / 100).toLocaleString('zh-TW', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}
defineExpose({ focusRow });
</script>
<template>
  <section ref="root" class="board entry">
    <datalist id="form-teachers"><option v-for="t in teachers" :key="t" :value="t"></option></datalist>
    <div class="card-heading">
      <strong>{{ readonly ? '批次明細' : '錄入明細' }}</strong>
      <span class="small">{{ count }} 筆</span>
      <span class="spacer"></span>
      <button v-if="paper && !readonly" class="bare" @click="remove(offset)" aria-label="移除本筆">
        <Trash2 />
      </button>
      <button v-if="!readonly" class="btn" @click="insert" :disabled="rows.length >= maxRows">
        <Plus />新增一筆
      </button>
    </div>
    <div v-if="!readonly && !paper" class="instructions">
      點選起始格可直接貼上 Excel 資料（不含表頭），按 Enter 向下移動。星號為必填，整行空白會略過。
    </div>
    <div :class="paper ? 'single' : 'scroll'">
      <table class="records" :class="{ ledger: !paper }">
        <thead v-if="!paper">
          <tr>
            <th>行</th>
            <th v-for="field in fields" :key="field.key">{{ field.title }}<b v-if="field.required">*</b></th>
            <th v-if="money">試算實發</th>
            <th v-if="!readonly">移除</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="(row, y) in visible"
            :key="y + offset"
            :class="{ flagged: affected.has(y + offset + 1) }"
          >
            <td v-if="!paper" class="idx">{{ y + offset + 1 }}</td>
            <td v-for="(field, j) in fields" :key="field.key" :class="{ long: field.key === 'note' }">
              <label>
                <span v-if="paper">{{ field.title }}<b v-if="field.required">*</b></span>
                <input
                  v-if="!readonly"
                  :aria-label="'第 ' + (y + offset + 1) + ' 筆' + field.title"
                  :data-cell="y + offset + '-' + j"
                  :inputmode="field.number ? 'decimal' : 'text'"
                  :list="field.key === 'teacher' ? 'form-teachers' : undefined"
                  :placeholder="field.key === 'teacher' ? '選擇或輸入代號' : ''"
                  autocomplete="off"
                  :value="row[field.key] ?? ''"
                  @input="update(y + offset, field.key, $event.target.value)"
                  @keydown.enter="enter($event, y + offset, j)"
                  @paste="paste($event, y + offset, j)"
                />
                <span class="cell" v-else>{{
                  row[field.key] === '' || row[field.key] == null ? '—' : row[field.key]
                }}</span>
              </label>
            </td>
            <td v-if="money" class="trial"><span v-if="paper">試算實發</span>{{ trial(row) || '—' }}</td>
            <td v-if="!paper && !readonly">
              <button
                class="bare"
                @click="remove(y + offset)"
                :aria-label="'移除第 ' + (y + offset + 1) + ' 筆'"
              >
                <Trash2 />
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="card-footer" v-if="paper || pageCount > 1">
      <span>{{ paper ? '逐筆補錄' : '每頁 ' + pageSize + ' 筆' }}</span>
      <span class="spacer"></span>
      <button class="btn icon" aria-label="上一頁" :disabled="current === 0" @click="current--">
        <ChevronLeft />
      </button>
      第 {{ current + 1 }} / {{ pageCount }} {{ paper ? '筆' : '頁' }}
      <button class="btn icon" aria-label="下一頁" :disabled="current + 1 >= pageCount" @click="current++">
        <ChevronRight />
      </button>
    </div>
  </section>
</template>
<style scoped>
.entry {
  min-width: 0;
}
.small,
.instructions,
.card-footer {
  font-size: 13px;
  color: var(--text-muted);
}
.instructions {
  padding: 10px 16px;
  border-bottom: 1px solid var(--border-subtle);
}
.ledger {
  min-width: 100%;
  width: max-content;
  max-width: none;
}
.ledger td,
.ledger th {
  padding: 0;
  border-right: 1px solid var(--border-subtle);
}
.ledger th {
  padding: 10px 12px;
}
.ledger input {
  border: 0;
  padding: 8px 12px;
  min-width: 110px;
  width: 100%;
  outline-offset: -2px;
  background: transparent;
}
.ledger td:has(input) {
  width: 118px;
}
.ledger td:has(input[list]),
.ledger td.long {
  width: 178px;
}
.ledger .idx,
.ledger th:first-child {
  position: sticky;
  left: 0;
  z-index: 1;
  background: var(--bg-subtle);
  min-width: 44px;
  text-align: center;
  color: var(--text-muted);
}
.ledger th:first-child {
  z-index: 2;
}
.flagged td,
.ledger .flagged .idx {
  background: var(--warning-bg);
  color: var(--warning);
}
.ledger .trial {
  padding: 8px 12px;
  background: var(--brand-bg);
  color: var(--info);
}
.ledger .cell {
  display: block;
  padding: 9px 12px;
  max-width: 260px;
}
.ledger td:last-child:has(button) {
  text-align: center;
}
.ledger .bare:hover {
  color: var(--danger);
}
.single .records,
.single tbody {
  display: block;
  min-width: 0;
}
.single tr {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px 14px;
  padding: 14px 18px;
}
.single .records td {
  min-width: 0;
  border: 0;
  padding: 0;
  background: transparent;
}
.single td.long,
.single td.trial {
  grid-column: 1 / -1;
}
.single label {
  display: grid;
  gap: 5px;
  color: var(--text-secondary);
}
.single input,
.single .cell {
  width: 100%;
  min-width: 0;
  border-radius: var(--radius-sm);
  padding: 8px 10px;
  border: 1px solid var(--border-strong);
}
.single .trial {
  display: flex;
  justify-content: space-between;
  color: var(--brand);
  font-weight: 600;
}
b {
  color: var(--danger);
  margin-left: 3px;
}
</style>
