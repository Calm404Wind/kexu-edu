<script setup>
import BaseDialog from './components/BaseDialog.vue';
import { ref, onMounted, computed, watch } from 'vue';
import { today as campusToday } from './utils/date.js';
import { downloadXlsx } from './utils/export.js';
import { useDebounce } from './utils/useDebounce.js';
import { registryTabs } from './utils/schedule.js';
import { Plus, Download, Upload, Search, ArrowRightLeft } from 'lucide-vue-next';
const p = defineProps(['api', 'user', 'db', 'toast', 'routeTab']);
const emit = defineEmits(['refresh', 'focus', 'tab']);
const edit = ['admin', 'academic'].includes(p.user.role);
const tabs =
  p.user.role === 'mentor'
    ? ['學生檔案']
    : ['學生檔案', '教師檔案', '開班設定', '報讀履歷', ...(edit ? ['批次匯入'] : [])];
const tab = computed(() => Math.max(0, registryTabs.indexOf(p.routeTab))),
  q = ref(''),
  group = ref(''),
  people = ref([]),
  events = ref([]),
  classes = ref([]),
  f = ref(null),
  op = ref(''),
  err = ref(''),
  busy = ref(false);
const groups = computed(() => p.db.resources.group || []);
const today = campusToday();
const search = useDebounce(q);
function switchTab(i) {
  emit('tab', registryTabs[i]);
}
watch(tab, () => {
  close();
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
  return source.filter((x) => Object.values(x).join(' ').toLowerCase().includes(search.value.toLowerCase()));
});
const oldGroups = computed(
  () => people.value.find((x) => x.name === f.value?.student && x.kind === 'student')?.groups || [],
);
const file = ref(''),
  preview = ref([]),
  chooser = ref(null);
const title = computed(() =>
  op.value === 'enrol' ? '報讀、轉班與退班' : (f.value?.new ? '新增' : '編輯') + tabs[tab.value],
);
function open(x) {
  op.value = tab.value === 2 ? 'class' : 'person';
  err.value = '';
  f.value = x ? { ...x } : { kind: tab.value ? 'teacher' : 'student', new: true };
}
function enrol(x) {
  op.value = 'enrol';
  err.value = '';
  f.value = { student: x.name, from_group: '', to_group: '', day: today, sync: false };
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
  file.value = '';
  preview.value = [];
  if (!x) return;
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
    preview.value = [];

    await load();
    emit('refresh');
    busy.value = false;
    switchTab(0);
  });
}
function close() {
  if (!busy.value) {
    f.value = null;
    err.value = '';
  }
}
defineExpose({ changedView: () => !busy.value });
onMounted(load);
</script>
<template>
  <div class="rack regtabs">
    <button
      class="btn"
      :class="{ primary: tab === i }"
      v-for="(t, i) in tabs"
      @click="switchTab(i)"
      :disabled="busy"
    >
      {{ t }}
    </button>
  </div>
  <div class="error" v-if="!f && err" role="alert">{{ err }}</div>
  <div class="roster-panel" v-if="tab === 4">
    <h3>從 Excel 新增學生與班級</h3>
    <p>
      請下載範本，第一行欄位請保留。每名學生使用唯一代號。同時報讀多班可用「、」分隔班名，尚未建立的班級會自動新增。遇到重複代號會停止整批匯入。匯入只更新預設名單。
    </p>
    <div class="rack">
      <button class="btn" @click="xlsx(false)"><Download />下載範本</button>
      <input ref="chooser" type="file" @change="inspect" accept=".xlsx" :disabled="busy" />
      <button v-if="preview.length" class="btn primary" :disabled="busy" @click="apply">
        <Upload />確認匯入 {{ preview.length }} 人
      </button>
    </div>
    <div v-if="preview.length" class="scroll">
      <table class="records">
        <thead>
          <tr>
            <th v-for="n in ['代號', '姓名', '年級', '學年', '班級', '監護人', '關係', '電話', '備註']">
              {{ n }}
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in preview">
            <td v-for="v in r">{{ v }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
  <div class="roster-panel" v-else>
    <div class="rack">
      <div class="search"><Search /><input v-model.trim="q" placeholder="搜尋名單或班級" /></div>
      <select v-if="tab === 0" v-model="group">
        <option value="">所有班級</option>
        <option v-for="n in groups">{{ n }}</option>
      </select>
      <span>共 {{ rows.length }} 筆</span>
      <div class="spacer"></div>
      <button v-if="!tab && user.role !== 'mentor'" class="btn" @click="xlsx(true)">
        <Download />匯出全校名冊
      </button>
      <button v-if="edit && tab < 3" class="btn primary" @click="open()">
        <Plus />新增{{ ['學生', '教師', '班級'][tab] }}
      </button>
    </div>
    <p v-if="!tab">代號用於課表、點名和結算。姓名可另行補上。報讀同時保留原班，轉班請指定原班及新班。</p>
    <p v-else-if="tab === 2">學年和學期用於識別各屆班級。班名請包含屆別，開班期間供教務核對。</p>
    <p v-else-if="tab === 3">顯示最近 1,000 筆新增與變更記錄。既有試排名單沒有補建虛構的報讀日期。</p>
    <div class="scroll">
      <table class="records">
        <thead>
          <tr v-if="tab < 2">
            <th>代號</th>
            <th>姓名</th>
            <th>{{ tab ? '任教科目' : '年級／學年' }}</th>
            <th v-if="!tab">在讀班級</th>
            <th v-if="!tab">監護人</th>
            <th>聯絡電話</th>
            <th></th>
          </tr>
          <tr v-if="tab === 2">
            <th>班級</th>
            <th>學年／學期</th>
            <th>起訖日期</th>
            <th>課程</th>
            <th>班主任</th>
            <th>人數／上限</th>
            <th></th>
          </tr>
          <tr v-if="tab === 3">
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
          <tr v-for="r in rows">
            <template v-if="tab < 2">
              <td>
                <button class="text" @click="emit('focus', r.kind, r.name)">{{ r.name }}</button>
              </td>
              <td>{{ r.real_name || '—' }}</td>
              <td>{{ [r.grade, r.year].filter(Boolean).join(' · ') || '—' }}</td>
              <td v-if="!tab">{{ r.groups.join('、') || '待編班' }}</td>
              <td v-if="!tab">{{ [r.guardian, r.relation].filter(Boolean).join(' · ') || '—' }}</td>
              <td>{{ r.phone || '—' }}</td>
              <td>
                <div class="regact">
                  <button class="text" @click="open(r)">{{ edit ? '編輯' : '查看' }}</button
                  ><button class="text" v-if="!tab && edit" @click="enrol(r)">
                    <ArrowRightLeft />報讀／轉退
                  </button>
                </div>
              </td></template
            >
            <template v-else-if="tab === 2"
              ><td>
                <button class="text" @click="emit('focus', 'group', r.class_name)">{{ r.class_name }}</button>
              </td>
              <td>{{ r.year || '待補' }} {{ r.term }}</td>
              <td>{{ r.starts }} 至 {{ r.ends }}</td>
              <td>{{ r.course }}</td>
              <td>{{ r.advisor }}</td>
              <td>{{ db.rosters[r.class_name]?.length || 0 }} / {{ r.capacity || '不限' }}</td>
              <td><button v-if="edit" class="text" @click="open(r)">設定</button></td></template
            >
            <template v-else
              ><td>{{ r.day }}</td>
              <td>{{ r.student }}</td>
              <td>{{ r.from_group ? (r.to_group ? '轉班' : '退班') : '報讀' }}</td>
              <td>{{ r.from_group || '—' }}</td>
              <td>{{ r.to_group || '—' }}</td>
              <td>{{ r.reason }}</td>
              <td>{{ r.operator }}</td></template
            >
          </tr>
        </tbody>
      </table>
      <div v-if="!rows.length" class="regempty">暫無相符記錄</div>
    </div>
  </div>
  <BaseDialog
    v-if="f"
    :title="edit ? title : tabs[tab]"
    :busy="busy"
    body-class="schoolform"
    @close="close"
    @submit="edit && save()"
  >
    <template v-if="op === 'person'"
      ><div class="pair">
        <label
          >唯一代號<input required v-model.trim="f.name" :disabled="!f.new" placeholder="例如 S001"
        /></label>
        <label>姓名<input v-model.trim="f.real_name" :disabled="!edit" /></label>
      </div>
      <div class="pair">
        <label>{{ tab ? '任教科目' : '年級' }}<input v-model.trim="f.grade" :disabled="!edit" /></label
        ><label>學年<input v-model="f.year" :disabled="!edit" /></label>
      </div>
      <div class="pair" v-if="!tab">
        <label>監護人<input v-model="f.guardian" :disabled="!edit" /></label
        ><label>關係<input v-model="f.relation" :disabled="!edit" /></label>
      </div>
      <label
        >{{ tab ? '聯絡電話' : '監護人電話' }}<input type="tel" v-model="f.phone" :disabled="!edit" /></label
    ></template>
    <template v-else-if="op === 'class'">
      <label>班級名稱<input v-model.trim="f.class_name" :disabled="!f.new" required /></label>
      <div class="pair">
        <label>學年<input required v-model="f.year" placeholder="2026–2027" /></label
        ><label>學期<input v-model="f.term" /></label>
      </div>
      <div class="pair">
        <label>開班日期<input required type="date" v-model="f.starts" /></label
        ><label>結束日期<input required type="date" v-model="f.ends" /></label>
      </div>
      <label>課程<input v-model="f.course" /></label>
      <div class="pair">
        <label>班主任<input list="teachers" v-model="f.advisor" /></label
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
          <option v-for="n in oldGroups">{{ n }}</option>
        </select></label
      >
      <label
        >新班級<select v-model="f.to_group" :required="!f.from_group">
          <option value="">{{ f.from_group ? '只退原班' : '請選擇' }}</option>
          <option v-for="n in groups.filter((x) => !oldGroups.includes(x))">{{ n }}</option>
        </select></label
      >
      <label>業務日期<input type="date" v-model="f.day" :max="today" required /></label>
      <label>原因或備註<input v-model="f.reason" :required="!!f.from_group" /></label>
      <label class="check"><input type="checkbox" v-model="f.sync" />一併更新尚未開始的普通班課</label>
      <p>名單立即生效。未勾選時，已排課次保持原樣。同步若遇衝突將整筆撤回。轉退班不會自動退款。</p></template
    >
    <label v-if="op === 'person'"
      >備註<textarea v-model="f.note" maxlength="500" :disabled="!edit"></textarea>
    </label>
    <div class="error" v-if="err" role="alert">{{ err }}</div>
    <template #footer>
      <button type="button" @click="close" :disabled="busy" class="btn">返回</button
      ><button v-if="edit" class="btn primary" :disabled="busy">
        {{ op === 'enrol' ? (f.from_group ? (f.to_group ? '確認轉班' : '確認退班') : '確認報讀') : '儲存' }}
      </button>
    </template></BaseDialog
  >
</template>
<style scoped>
.regtabs {
  margin-bottom: 16px;
}
.regact {
  display: flex;
  gap: 18px;
  align-items: center;
}
.regempty {
  padding: 44px;
  color: var(--text-muted);
  text-align: center;
}
.roster-panel td {
  min-width: 78px;
  max-width: 290px;
  overflow-wrap: anywhere;
}
.roster-panel td:last-child {
  white-space: nowrap;
}
.roster-panel input[type='file'] {
  max-width: 100%;
}
.roster-panel select {
  padding: 7px 10px;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-md);
  max-width: 100%;
}
.pair {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
</style>
