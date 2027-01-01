<script setup>
import { ref, onMounted, onBeforeUnmount, computed, watch } from 'vue';
import {
  Plus,
  Download,
  Upload,
  ArrowRightLeft,
  FileSpreadsheet,
  ContactRound,
  RefreshCw,
} from 'lucide-vue-next';
import BaseDialog from '../../components/layout/BaseDialog.vue';
import PageTemplate from '../../components/layout/PageTemplate.vue';
import PageTabs from '../../components/layout/PageTabs.vue';
import DataToolbar from '../../components/layout/DataToolbar.vue';
import DataTableCard from '../../components/layout/DataTableCard.vue';
import EmptyState from '../../components/layout/EmptyState.vue';
import { today as campusToday } from '../../utils/date.js';
import { downloadXlsx } from '../../utils/export.js';
import { registryTabs } from '../../utils/schedule.js';
import { contactSearch } from '../../utils/contactSearch.js';
const p = defineProps(['api', 'user', 'db', 'toast', 'routeTab', 'linkedStudent']);
const emit = defineEmits(['refresh', 'focus', 'tab', 'dispatch']);
const edit = ['admin', 'academic'].includes(p.user.role);
const tabs =
  p.user.role === 'mentor'
    ? ['學生檔案']
    : ['學生檔案', '教師檔案', '開班設定', '報讀履歷', ...(edit ? ['批次匯入'] : [])];
const descriptions = [
  '代號用於課表、點名和結算。點選代號可查看個人課表。',
  '點選教師代號查看任課安排。',
  '班名請包含屆別，並核對學年、學期及開班期間。',
  '顯示最近 1,000 筆報讀、轉班和退班記錄。試排名單只列出已登記的異動。',
  '請沿用範本首列欄名，每位學生使用唯一代號。重複代號會停止整批匯入。',
];
const placeholders = [
  '搜尋學生、監護人、電話或班級',
  '搜尋教師、電話或任教科目',
  '搜尋班級或課程',
  '搜尋學生、班級或經辦人',
];
const tab = computed(() => Math.max(0, registryTabs.slice(0, tabs.length).indexOf(p.routeTab))),
  q = ref(p.linkedStudent || ''),
  group = ref(''),
  people = ref([]),
  events = ref([]),
  classes = ref([]),
  f = ref(null),
  op = ref(''),
  err = ref(''),
  busy = ref(false);
const groups = computed(() => p.db.resources.group || []);
const today = ref(campusToday());
const filters = computed(() =>
  group.value
    ? [
        {
          label: group.value,
          clear: () => {
            group.value = '';
          },
        },
      ]
    : [],
);
const tabItems = computed(() => {
  const counts = [
    people.value.filter((r) => r.kind === 'student').length,
    people.value.filter((r) => r.kind === 'teacher').length,
    groups.value.length,
    events.value.length,
  ];
  return tabs.map((label, key) => ({ label, key, count: counts[key] }));
});
function switchTab(i) {
  if (!busy.value && i !== tab.value && tabs[i]) emit('tab', registryTabs[i]);
}
watch(tab, () => {
  f.value = null;
  q.value = '';
  group.value = '';
  err.value = '';
});
const rows = computed(() => {
  const source =
    tab.value === 2
      ? groups.value.map((n) => classes.value.find((g) => g.class_name === n) || { class_name: n })
      : tab.value === 3
        ? events.value
        : people.value.filter(
            (x) =>
              x.kind === (tab.value ? 'teacher' : 'student') &&
              (!group.value || x.groups.includes(group.value)),
          );
  if (!q.value.trim()) return source;
  const matches = contactSearch(q.value);
  return source.filter(x => matches(x.phone, [Object.values(x).join(' ')]));
});
const studentProfile = computed(() => people.value.find(x => x.kind === 'student' && x.name === f.value?.student));
const oldGroups = computed(() => studentProfile.value?.groups || []);
const classMap = computed(() => new Map(classes.value.map(c => [c.class_name, c])));
const sourceCohort = computed(() => {
  const groups = f.value?.from_group ? [f.value.from_group] : oldGroups.value;
  const profiles = groups.map(n => classMap.value.get(n)).filter(Boolean);
  const years = new Set(profiles.map(c => c.exam_year).filter(Boolean));
  if (!years.size && studentProfile.value?.exam_year) years.add(studentProfile.value.exam_year);
  return { years, tracks: new Set(profiles.map(c => c.track).filter(Boolean)) };
});
function mismatch(name) {
  const target = classMap.value.get(name);
  if (!target) return '';
  const { years, tracks } = sourceCohort.value;
  if (years.size && target.exam_year && !years.has(target.exam_year)) return '學年不符';
  if (tracks.size && target.track && !tracks.has(target.track)) return '考試類別不符';
  return '';
}
const conflict = computed(() => op.value === 'enrol' && f.value && mismatch(f.value.to_group));
watch(() => [f.value?.from_group, f.value?.to_group], () => {
  if (op.value === 'enrol' && f.value) f.value.confirm_cohort = false;
});
const file = ref(''),
  preview = ref([]),
  fileName = ref('');
const fields = [
  ['name', '代號'],
  ['real_name', '姓名'],
  ['grade', '年級'],
  ['year', '學年'],
  ['group', '班級'],
  ['guardian', '監護人'],
  ['relation', '關係'],
  ['phone', '電話'],
  ['note', '備註'],
];
let original = '';
const title = computed(() =>
  op.value === 'enrol' ? '報讀、轉班與退班' : (f.value?.new ? '新增' : '編輯') + tabs[tab.value],
);
function open(x) {
  op.value = tab.value === 2 ? 'class' : 'person';
  err.value = '';
  f.value = x
    ? { ...x }
    : tab.value === 2
      ? { new: true }
      : { kind: tab.value ? 'teacher' : 'student', new: true };
  original = JSON.stringify(f.value);
}
function enrol(x) {
  op.value = 'enrol';
  err.value = '';
  today.value = campusToday();
  f.value = { student: x.name, from_group: '', to_group: '', day: today.value, sync: false, confirm_cohort: false };
  original = JSON.stringify(f.value);
}
async function load() {
  try {
    const r = await p.api('registry');
    people.value = r.people;
    events.value = r.events;
    classes.value = r.classes;
  } catch (e) {
    err.value = e.message;
  }
}
async function run(fn) {
  if (busy.value) return;
  err.value = '';
  busy.value = true;
  try {
    await fn();
  } catch (e) {
    err.value = e.message;
  } finally {
    busy.value = false;
  }
}
function save() {
  run(async () => {
    const r = await p.api('registry/' + op.value, 'POST', f.value);
    p.toast(op.value === 'enrol' ? '已更新預設名單，同步 ' + r.updated + ' 節課' : '已儲存資料');
    f.value = null;
    await load();
    emit('refresh');
  });
}
function xlsx(full) {
  run(async () => {
    const r = await p.api('registry/xlsx?export=' + full);
    downloadXlsx(r.file, full ? '學生名冊.xlsx' : '學生名冊範本.xlsx');
  });
}
function inspect(e) {
  const x = e.target.files[0];
  e.target.value = '';
  if (!x) return;
  file.value = '';
  fileName.value = x.name;
  preview.value = [];
  run(async () => {
    if (x.size > 3100000) throw Error('請使用 3 MB 以內的範本。');
    file.value = await new Promise((resolve, reject) => {
      const fr = new FileReader();
      fr.onload = () => resolve(fr.result.split(',')[1]);
      fr.onerror = () => reject(Error('無法讀取檔案'));
      fr.readAsDataURL(x);
    });
    preview.value = (await p.api('registry/import', 'POST', { file: file.value })).rows;
  });
}
function apply() {
  run(async () => {
    const r = await p.api('registry/import', 'POST', { file: file.value, apply: true });
    p.toast('已新增 ' + r.rows.length + ' 名學生');
    file.value = '';
    fileName.value = '';
    preview.value = [];

    await load();
    emit('refresh');
    busy.value = false;
    switchTab(0);
  });
}
function close() {
  if (changedView()) {
    f.value = null;
    err.value = '';
  }
}
function hasEdits() {
  return edit && !!f.value && original !== JSON.stringify(f.value);
}
function changedView() {
  return !busy.value && (!hasEdits() || window.confirm('資料尚未儲存，確定放棄這些變更？'));
}
function unload(event) {
  if (hasEdits()) {
    event.preventDefault();
    event.returnValue = '';
  }
}
defineExpose({ changedView });
onMounted(() => {
  run(load);
  window.addEventListener('beforeunload', unload);
});
onBeforeUnmount(() => window.removeEventListener('beforeunload', unload));
</script>

<template>
  <PageTemplate title="學籍與報讀" :description="descriptions[tab]">
    <template v-if="edit && (tab < 3 || (tab === 4 && preview.length))" #actions>
      <button v-if="tab < 3" class="btn primary" :disabled="busy" @click="open()">
        <Plus />新增{{ ['學生', '教師', '班級'][tab] }}
      </button>
      <button v-else class="btn primary" :disabled="busy" @click="apply">
        <Upload />確認匯入 {{ preview.length }} 人
      </button>
    </template>
    <template #subtabs>
      <PageTabs :items="tabItems" :model-value="tab" :disabled="busy" @update:model-value="switchTab" />
    </template>
    <div class="error" v-if="!f && err" role="alert">{{ err }}</div>
    <template v-if="tab === 4">
      <DataToolbar :count="preview.length" :disabled="busy">
        <label class="btn choose-file">
          <Upload />選擇名冊
          <input type="file" accept=".xlsx" :disabled="busy" @change="inspect" />
        </label>
        <span v-if="fileName" class="filename">{{ fileName }}</span>
        <template #actions>
          <button class="btn" :disabled="busy" @click="xlsx(false)"><Download />下載範本</button>
        </template>
      </DataToolbar>
      <DataTableCard :empty="!preview.length" sticky-first-col>
        <template #header>
          多班報讀請用「、」分隔班名。匯入時會建立新班級並更新預設名單，已排課次保持原樣。
        </template>
        <template #empty>
          <EmptyState
            :icon="FileSpreadsheet"
            :title="busy ? '正在處理名冊' : '尚無匯入預覽'"
            description="請下載範本填寫資料，再選擇 .xlsx 名冊。核對預覽後確認匯入。"
          />
        </template>
        <table class="records registry">
          <thead>
            <tr>
              <th v-for="[key, label] in fields" :key="key">{{ label }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in preview" :key="row.name">
              <td v-for="[key] in fields" :key="key">{{ row[key] || '—' }}</td>
            </tr>
          </tbody>
        </table>
      </DataTableCard>
    </template>
    <template v-else>
      <DataToolbar
        :key="tab"
        v-model:search="q"
        :placeholder="placeholders[tab]"
        :count="rows.length"
        :filters="filters"
        :disabled="busy"
      >
        <select v-if="!tab" v-model="group" aria-label="篩選班級" :disabled="busy">
          <option value="">所有班級</option>
          <option v-for="n in groups" :key="n">{{ n }}</option>
        </select>
        <template #actions>
          <button class="btn" :disabled="busy" @click="run(load)"><RefreshCw />重新整理</button>
          <button v-if="!tab && user.role !== 'mentor'" class="btn" :disabled="busy" @click="xlsx(true)">
            <Download />匯出全校名冊
          </button>
        </template>
      </DataToolbar>
      <DataTableCard :empty="!rows.length" sticky-first-col>
        <template #empty>
          <EmptyState
            :icon="ContactRound"
            :title="busy ? '正在載入資料' : q || group ? '沒有相符的記錄' : '暫無' + tabs[tab]"
            :description="q || group ? '請調整搜尋詞或清除篩選。' : descriptions[tab]"
          />
        </template>
        <table class="records registry">
          <thead>
            <tr v-if="tab < 2">
              <th>代號</th>
              <th>姓名</th>
              <th>{{ tab ? '任教科目' : '年級／學年' }}</th>
              <th v-if="!tab">在讀班級</th>
              <th v-if="!tab">監護人</th>
              <th>聯絡電話</th>
              <th>操作</th>
            </tr>
            <tr v-else-if="tab === 2">
              <th>班級</th>
              <th>學年／學期</th>
              <th>起訖日期</th>
              <th>課程</th>
              <th>班主任</th>
              <th>人數／上限</th>
              <th v-if="edit">操作</th>
            </tr>
            <tr v-else>
              <th>登記日期</th>
              <th>學生</th>
              <th>類型</th>
              <th>原班</th>
              <th>新班</th>
              <th>原因</th>
              <th>經辦人</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in rows" :key="r.id ?? r.name ?? r.class_name">
              <template v-if="tab < 2">
                <td>
                  <button class="text" :disabled="busy" @click="emit('focus', r.kind, r.name)">
                    {{ r.name }}
                  </button>
                </td>
                <td>{{ r.real_name || '—' }}</td>
                <td>{{ [r.grade, r.year].filter(Boolean).join(' · ') || '—' }}</td>
                <td v-if="!tab">{{ r.groups.join('、') || '待編班' }}</td>
                <td v-if="!tab">{{ [r.guardian, r.relation].filter(Boolean).join(' · ') || '—' }}</td>
                <td>{{ r.phone || '—' }}</td>
                <td>
                  <div class="rack">
                    <button class="text" :disabled="busy" @click="open(r)">
                      {{ edit ? '編輯' : '查看' }}
                    </button>
                    <button class="text" v-if="!tab && edit" :disabled="busy" @click="enrol(r)">
                      <ArrowRightLeft />報讀／轉退
                    </button>
                  </div>
                </td>
              </template>
              <template v-else-if="tab === 2">
                <td>
                  <button class="text" :disabled="busy" @click="emit('focus', 'group', r.class_name)">
                    {{ r.class_name }}
                  </button>
                  <button v-if="['admin','director','academic'].includes(user.role)" class="text"
                    :disabled="busy" @click="emit('dispatch', r.class_name)">班級發放</button>
                </td>
                <td>{{ r.year || '待補' }} {{ r.term }}</td>
                <td>{{ r.starts && r.ends ? r.starts + ' 至 ' + r.ends : '—' }}</td>
                <td>{{ r.course || '—' }}</td>
                <td>{{ r.advisor || '—' }}</td>
                <td>{{ db.rosters[r.class_name]?.length || 0 }} / {{ r.capacity || '不限' }}</td>
                <td v-if="edit"><button class="text" :disabled="busy" @click="open(r)">設定</button></td>
              </template>
              <template v-else>
                <td>{{ r.day }}</td>
                <td>{{ r.student }}</td>
                <td>{{ r.from_group ? (r.to_group ? '轉班' : '退班') : '報讀' }}</td>
                <td>{{ r.from_group || '—' }}</td>
                <td>{{ r.to_group || '—' }}</td>
                <td>{{ r.reason || '—' }}</td>
                <td>{{ r.operator }}</td>
              </template>
            </tr>
          </tbody>
        </table>
      </DataTableCard>
    </template>
  </PageTemplate>
  <BaseDialog
    v-if="f"
    :title="edit ? title : tabs[tab]"
    :busy="busy"
    :error="err"
    body-class="schoolform"
    @close="close"
    @submit="edit && save()"
  >
    <template v-if="op === 'person'"
      ><div class="form-grid-2">
        <label
          >唯一代號<input required v-model.trim="f.name" :disabled="!f.new" placeholder="例如 S001"
        /></label>
        <label>姓名<input v-model.trim="f.real_name" :disabled="!edit" /></label>
      </div>
      <div class="form-grid-2">
        <label>{{ tab ? '任教科目' : '年級' }}<input v-model.trim="f.grade" :disabled="!edit" /></label
        ><label>學年<input v-model="f.year" :disabled="!edit" /></label>
      </div>
      <div class="form-grid-2" v-if="!tab">
        <label>監護人<input v-model="f.guardian" :disabled="!edit" /></label
        ><label>關係<input v-model="f.relation" :disabled="!edit" /></label>
      </div>
      <label
        >{{ tab ? '聯絡電話' : '監護人電話' }}<input type="tel" v-model="f.phone" :disabled="!edit" /></label
    ></template>
    <template v-else-if="op === 'class'">
      <datalist id="registry-teachers">
        <option v-for="teacher in db.resources.teacher" :key="teacher" :value="teacher" />
      </datalist>
      <label>班級名稱<input v-model.trim="f.class_name" :disabled="!f.new" required /></label>
      <div class="form-grid-2">
        <label>學年<input required v-model="f.year" placeholder="2026–2027" /></label
        ><label>學期<input v-model="f.term" /></label>
      </div>
      <div class="form-grid-2">
        <label>開班日期<input required type="date" v-model="f.starts" /></label
        ><label>結束日期<input required type="date" v-model="f.ends" /></label>
      </div>
      <label>課程<input v-model="f.course" /></label>
      <div class="form-grid-2">
        <label>班主任<input list="registry-teachers" v-model="f.advisor" /></label
        ><label
          >人數上限<input
            type="number"
            min="0"
            max="1000"
            v-model.number="f.capacity"
            placeholder="0 表示不限"
        /></label></div
    ></template>
    <template v-else>
      <h3>{{ f.student }}</h3>
      <label
        >原班級<select v-model="f.from_group">
          <option value="">保留原班，另行報讀</option>
          <option v-for="n in oldGroups" :key="n">{{ n }}</option>
        </select></label
      >
      <label
        >新班級<select v-model="f.to_group" :required="!f.from_group">
          <option value="">{{ f.from_group ? '只退原班' : '請選擇' }}</option>
          <option v-for="n in groups.filter((x) => !oldGroups.includes(x))" :key="n" :value="n"
            :disabled="!!f.from_group && !!mismatch(n)">{{ n }}{{ mismatch(n) ? ' · ' + mismatch(n) : '' }}</option>
        </select></label
      >
      <p v-if="conflict && f.from_group" role="alert" class="error">{{ conflict }}，請選擇同屆同類別的班級。跨屆或轉讀其他考試請另行報讀。</p>
      <label v-else-if="conflict" class="check"><input type="checkbox" v-model="f.confirm_cohort" required />
        {{ conflict }}，已核對另行報讀安排並保留原班。請填寫原因。
      </label>
      <p v-else-if="f.from_group">只可直接轉到學年和考試類別相符的班級。跨屆或轉讀其他考試請另行報讀。</p>
      <label>業務日期<input type="date" v-model="f.day" :max="today" required /></label>
      <label>原因或備註<input v-model="f.reason" :required="!!f.from_group || !!conflict" /></label>
      <label class="check"><input type="checkbox" v-model="f.sync" />一併更新尚未開始的普通班課</label>
      <p>名單立即生效。未勾選時，已排課次保持原樣。同步若遇衝突將整筆撤回。轉退班不會自動退款。</p></template
    >
    <label v-if="op === 'person'"
      >備註<textarea v-model="f.note" maxlength="500" :disabled="!edit"></textarea>
    </label>
    <template #footer>
      <button type="button" @click="close" :disabled="busy" class="btn">返回</button
      ><button v-if="edit" class="btn primary" :disabled="busy || !!(conflict && (f.from_group || !f.confirm_cohort || !f.reason?.trim()))">
        {{ op === 'enrol' ? (f.from_group ? (f.to_group ? '確認轉班' : '確認退班') : '確認報讀') : '儲存' }}
      </button>
    </template></BaseDialog
  >
</template>

<style scoped>
.registry td {
  min-width: 78px;
  max-width: 290px;
}
.registry .rack {
  flex-wrap: nowrap;
}
.registry td:first-child .text {
  max-width: min(210px, 35vw);
  white-space: normal;
  text-align: left;
}
.choose-file {
  position: relative;
  overflow: hidden;
  cursor: pointer;
}
.choose-file:focus-within {
  outline: 2px solid var(--brand);
  outline-offset: 2px;
}
.choose-file input {
  position: absolute;
  inset: 0;
  width: 100%;
  opacity: 0;
  cursor: pointer;
}
.filename {
  color: var(--text-muted);
  overflow-wrap: anywhere;
}
</style>
