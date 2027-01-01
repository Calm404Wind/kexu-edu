<script setup>
import { ref, computed } from 'vue';
import { FileSpreadsheet, Upload, Check, Download, Save, X } from 'lucide-vue-next';
import { blank, columnName, guess, guessHeader, readFile } from './sheet.js';

const p = defineProps(['kind', 'api', 'templates', 'toast', 'busy', 'hasRows']);
const emit = defineEmits(['mapped', 'reload', 'error', 'busy', 'selected']);
const book = ref(null),
  file = ref(null),
  header = ref(1),
  mapping = ref({}),
  name = ref(''),
  template = ref('');
const picker = ref(null);
const preview = import.meta.env.VITE_FORMS_PREVIEW === '1' || import.meta.env.VITE_PORTAL_PREVIEW === '1';
async function tryExample() {
  try {
    const response = await fetch('/example.xlsx');
    if (!response.ok) throw new Error('範例尚未準備完成，請改用選擇檔案。');
    await read(new File([await response.blob()], '薪資匯入範例.xlsx'));
  } catch (e) {
    emit('error', e.message);
  }
}
const table = computed(() => book.value?.rows || []);
const cols = computed(() =>
  Array.from({ length: Math.max(0, ...table.value.map((row) => row.length)) }, (_, i) => i),
);
const canMap = computed(
  () =>
    Object.keys(mapping.value).length &&
    p.kind.fields.every((f) => !f.required || mapping.value[f.key] != null),
);
function remap(n) {
  header.value = Math.min(table.value.length || 1, Math.max(1, Math.trunc(Number(n) || 1)));
  mapping.value = guess(table.value[header.value - 1] || [], p.kind.fields);
}
function choose(key, value) {
  if (value === '') delete mapping.value[key];
  else mapping.value[key] = Number(value);
  template.value = '';
}
function reset() {
  book.value = file.value = null;
  template.value = name.value = '';
  emit('selected', false);
}
async function read(input, sheet = 0, preset = null) {
  emit('busy', true);
  emit('error', '');
  try {
    if (input.size > 5_000_000 || !/\.xlsx$/i.test(input.name))
      throw new Error('請選擇 5 MB 以內的 .xlsx。舊 .xls 檔請先另存為 .xlsx。');
    const data = input === file.value ? input : { name: input.name, data: await readFile(input) };
    const result = await p.api('forms/parse', 'POST', { file: data.data, sheet });
    book.value = result;
    file.value = data;
    emit('selected', true);
    remap(guessHeader(table.value, p.kind.fields));
    template.value = '';
    if (preset) applyPreset(preset);
  } catch (e) {
    emit('error', e.message);
  } finally {
    emit('busy', false);
  }
}
function applyPreset(t) {
  if (t.header > table.value.length || Object.values(t.mapping).some((n) => !cols.value.includes(n))) {
    emit('error', '這一頁的行列數與模板不符，請重新選擇。');
    return;
  }
  mapping.value = { ...t.mapping };
  header.value = t.header;
  template.value = t.id;
}
function selectTemplate(id) {
  const t = p.templates.find((x) => String(x.id) === id);
  emit('error', '');
  if (!t) {
    template.value = '';
    remap(header.value);
    return;
  }
  if (t.sheet !== book.value.sheet) read(file.value, t.sheet, t);
  else applyPreset(t);
}
async function saveTemplate() {
  if (
    p.templates.some((t) => t.title === name.value.trim()) &&
    !window.confirm('已有同名模板，要更新它的欄位設定嗎？')
  )
    return;
  emit('busy', true);
  emit('error', '');
  try {
    await p.api('forms/template', 'POST', {
      kind: p.kind.key,
      title: name.value.trim(),
      header: header.value,
      sheet: book.value.sheet,
      mapping: mapping.value,
    });
    p.toast('已儲存欄位模板');
    name.value = '';
    emit('reload');
  } catch (e) {
    emit('error', e.message);
  } finally {
    emit('busy', false);
  }
}
function map() {
  const rows = table.value
    .slice(header.value)
    .map((line) => Object.fromEntries(p.kind.fields.map((f) => [f.key, line[mapping.value[f.key]] ?? ''])))
    .filter((row) => !blank(row));
  if (!rows.length || rows.length > 500)
    return emit('error', '表頭以後需有 1 至 500 筆資料，請檢查表頭行或拆分檔案。');
  if (p.hasRows && !window.confirm('這會以此次匯入取代目前錄入的明細，確定繼續？')) return;
  emit('mapped', {
    rows,
    file: file.value.data,
    filename: file.value.name,
    sheet: book.value.sheet,
    header: header.value,
    mapping: { ...mapping.value },
  });
  reset();
}
</script>
<template>
  <section
    class="board workbook"
    @dragover.prevent
    @drop.prevent="!busy && $event.dataTransfer.files[0] && read($event.dataTransfer.files[0])"
  >
    <input
      ref="picker"
      hidden
      type="file"
      accept=".xlsx"
      @change="
        if ($event.target.files[0]) read($event.target.files[0]);
        $event.target.value = '';
      "
    />
    <div class="card-heading">
      <FileSpreadsheet /> <strong>{{ file?.name || '匯入 Excel 工作表' }}</strong
      ><span class="spacer"></span>
      <a :href="'/api/forms/sample?kind=' + kind.key" class="btn" download><Download />下載空白範本</a>
      <button v-if="book" class="btn" @click="reset"><X />取消選檔</button>
    </div>
    <div v-if="!book" class="drop">
      <div class="symbol"><FileSpreadsheet /></div>
      <h3>拖入{{ kind.title }}或從電腦選取</h3>
      <p>支援 .xlsx，最大 5 MB，每批最多 500 筆。請先移除無關分頁和敏感資料。</p>
      <div class="rack">
        <button class="btn primary" @click="picker.click()"><Upload />選擇 Excel 檔案</button>
        <button v-if="preview && kind.key === 'salary'" class="btn" @click="tryExample">
          <FileSpreadsheet />載入薪資範例
        </button>
      </div>
    </div>
    <template v-else>
      <div class="selectors">
        <label
          >工作表
          <select
            :value="book.sheet"
            @change="
              read(file, Number($event.target.value));
              $event.target.value = book.sheet;
            "
          >
            <option v-for="(s, i) in book.sheets" :key="i" :value="i">{{ i + 1 }}．{{ s }}</option>
          </select>
        </label>
        <label
          >表頭行<input
            :value="header"
            type="number"
            min="1"
            :max="table.length"
            @change="
              remap($event.target.value);
              template = '';
              $event.target.value = header;
            "
        /></label>
        <label
          >欄位對應模板
          <select
            :value="template"
            @change="
              selectTemplate($event.target.value);
              $event.target.value = template;
            "
          >
            <option value="">自動辨識或手動對應</option>
            <option v-for="t in templates" :key="t.id" :value="t.id">{{ t.title }}</option>
          </select>
        </label>
      </div>
      <div class="warn" v-for="w in book.warnings" :key="w">{{ w }}</div>
      <div v-if="!table.length || !cols.length" class="info">工作表沒有資料，請切換工作表。</div>
      <template v-else>
        <div class="scroll">
          <table class="records">
            <thead>
              <tr>
                <th>原表</th>
                <th v-for="col in cols" :key="col">{{ columnName(col) }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(line, i) in table.slice(header - 1, header + 3)" :key="i">
                <th>{{ header + i }}</th>
                <td v-for="col in cols" :key="col" :title="line[col]">{{ line[col] || '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="selectors fields">
          <label v-for="f in kind.fields" :key="f.key"
            >{{ f.title }}{{ f.required ? ' *' : '' }}
            <select :value="mapping[f.key] ?? ''" @change="choose(f.key, $event.target.value)">
              <option value="">不匯入</option>
              <option
                v-for="col in cols"
                :key="col"
                :value="col"
                :disabled="Object.values(mapping).includes(col) && mapping[f.key] !== col"
              >
                {{ columnName(col) }}．{{ table[header - 1]?.[col] || '無標題' }}
              </option>
            </select>
          </label>
        </div>
        <div class="card-footer">
          <input v-model="name" placeholder="新模板名稱（選填）" maxlength="60" aria-label="新模板名稱" />
          <button class="btn" :disabled="!name.trim() || !canMap" @click="saveTemplate">
            <Save />儲存模板
          </button>
          <span class="spacer"></span>
          <button class="btn primary" :disabled="!canMap" @click="map"><Check />套用欄位並預覽</button>
        </div>
      </template>
    </template>
  </section>
</template>
<style scoped>
.workbook a {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  text-decoration: none;
}
strong {
  overflow-wrap: anywhere;
}
.drop {
  display: flex;
  flex-direction: column;
  text-align: center;
  align-items: center;
  gap: 9px;
  margin: 18px;
  padding: 36px 18px;
  background: var(--bg-subtle);
  border: 1px dashed var(--brand-border);
  border-radius: var(--radius-md);
}
.symbol {
  display: grid;
  place-items: center;
  background: var(--success-bg);
  color: var(--success);
  border-radius: var(--radius-lg);
  width: 54px;
  height: 54px;
  margin-bottom: 4px;
}
.symbol svg {
  width: 28px;
  height: 28px;
}
.drop button {
  margin-top: 8px;
}
.selectors {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(75px, 0.7fr) minmax(0, 1.5fr);
  gap: 12px;
  padding: 14px 18px;
}
.fields {
  grid-template-columns: repeat(auto-fit, minmax(min(170px, 100%), 1fr));
}
.selectors label {
  display: grid;
  gap: 5px;
  min-width: 0;
  font-weight: 600;
  font-size: 13px;
  color: var(--text-secondary);
}
select,
input {
  min-width: 0;
  max-width: 100%;
  height: 36px;
  padding: 0 9px;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
}
.warn {
  margin: 0 18px 10px;
  padding: 8px 12px;
  color: var(--warning);
  background: var(--warning-bg);
}
.scroll {
  border-block: 1px solid var(--border-subtle);
}
.records td,
.records th {
  padding: 5px 12px;
  max-width: 185px;
  white-space: nowrap;
  text-overflow: ellipsis;
  overflow: hidden;
}
.records tbody tr:first-child td {
  background: var(--brand-bg);
  color: var(--brand);
  font-weight: 600;
}
@media (max-width: 650px) {
  .selectors {
    grid-template-columns: 1fr;
  }
  .fields {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
