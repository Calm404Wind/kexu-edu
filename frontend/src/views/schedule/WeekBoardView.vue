<script setup>
import { computed, toRefs } from 'vue';
import {
  Plus,
  CalendarPlus,
  CalendarRange,
  List,
  ArrowRightLeft,
  Clock3,
  Copy,
  Download,
  Printer,
  ChevronLeft,
  ChevronRight,
  Info,
} from 'lucide-vue-next';
import PageTemplate from '../../components/layout/PageTemplate.vue';
import DataToolbar from '../../components/layout/DataToolbar.vue';
import DataTableCard from '../../components/layout/DataTableCard.vue';
import EmptyState from '../../components/layout/EmptyState.vue';
import { RefreshCw } from 'lucide-vue-next';
import PageTabs from '../../components/layout/PageTabs.vue';
import WeekPicker from '../../components/ui/WeekPicker.vue';
import SearchSelect from '../../components/ui/SearchSelect.vue';
import { base, views, types, icons, subjectClass, display } from '../../utils/schedule.js';
import { today as campusToday, weekday, dateName, minutesBetween, time, weekDays } from '../../utils/date.js';
import { downloadCsv } from '../../utils/export.js';
const props = defineProps({
  db: Object,
  tab: String,
  current: String,
  busy: Boolean,
  week: String,
  requestedWeek: String,
  official: Boolean,
  canPlan: Boolean,
  list: Boolean,
});
const emit = defineEmits(['refresh', 'tab', 'week', 'resource', 'list', 'dialog']);
const { db, current, tab, week } = toRefs(props);
const today = campusToday();
const days = computed(() => weekDays(week.value));
const options = computed(() => db.value.resources[tab.value] || []);
const tabs = views.map((key) => ({ key, label: types[key], icon: icons[key] }));
const detail = (x) => emit('dialog', 'detail', x);
const create = (date, start, end) => emit('dialog', 'create', { date, start, end });
const sessions = computed(() => {
  const key = current.value,
    type = tab.value;
  if (!key) return [];
  const values = db.value.lessons.filter((x) =>
    type === 'student' ? x.students.includes(key) : x[type] === key,
  );
  if (type === 'teacher')
    values.push(
      ...db.value.rests
        .filter((x) => x.teacher === key)
        .map((x) => ({
          ...x,
          isRest: true,
          kind: '禁排',
          subject: '教師禁排',
          students: [],
          displaced: [],
          note: x.reason,
        })),
    );
  return values.sort((a, b) => (a.date + a.start).localeCompare(b.date + b.start));
});
const drafts = computed(() => {
  const roots = new Set(sessions.value.filter((x) => x.published === false).map((x) => x.origin_id || x.id));
  return db.value.lessons.filter((x) => !x.published && roots.has(x.origin_id || x.id));
});
const slots = computed(() => {
  const x = new Map();
  for (const l of sessions.value) {
    const k = time(l);
    if (!x.has(k)) x.set(k, { start: l.start, end: l.end, days: {} });
    (x.get(k).days[l.date] ||= []).push(l);
  }
  return [...x.values()].sort((a, b) => a.start.localeCompare(b.start) || a.end.localeCompare(b.end));
});
const minutes = computed(() => {
  const total = sessions.value.reduce((n, x) => n + (x.isRest ? 0 : minutesBetween(x.start, x.end)), 0);
  return Math.floor(total / 60) + ' 小時' + (total % 60 ? ' ' + (total % 60) + ' 分' : '');
});
function download() {
  downloadCsv(
    [
      [
        '日期',
        '星期',
        '開始',
        '結束',
        '科目',
        '類型',
        '班級',
        '教師',
        '教室',
        '發布狀態',
        '應到',
        '轉出',
        '來源',
        '備註',
      ],
      ...sessions.value.map((x) => [
        x.date,
        dateName(x.date),
        x.start,
        x.end,
        x.subject,
        x.kind,
        x.group,
        x.teacher,
        x.room,
        x.isRest ? '禁排' : x.published ? '已發布' : '草稿',
        x.students.length,
        x.displaced.length,
        x.source,
        x.note,
      ]),
    ],
    current.value + '課表-' + week.value + '.csv',
  );
}
const printPage = () => window.print();
</script>
<template>
  <PageTemplate title="每週課表" class="week-board" :class="{ refreshing: busy }" :aria-busy="busy">
    <template #context
      ><WeekPicker :week="requestedWeek" :trial="!official" @week="emit('week', $event)"
    /></template>
    <template v-if="canPlan" #actions
      ><button class="btn primary" :disabled="busy" @click="create()"><Plus />新增課次</button></template
    >
    <template #subtabs
      ><PageTabs
        :model-value="tab"
        :items="tabs"
        label="課表檢視對象"
        @update:model-value="emit('tab', $event)"
    /></template>
    <DataToolbar>
      <SearchSelect
        :key="tab"
        :options="options"
        :model-value="current"
        :label="types[tab]"
        @update:modelValue="emit('resource', $event)"
      />
      <template #actions>
        <button
          type="button"
          class="btn icon"
          @click="emit('refresh')"
          title="重新載入"
          aria-label="重新載入"
          :disabled="busy"
        >
          <RefreshCw :class="{ spin: busy }" />
        </button>
        <button
          class="btn publish-btn"
          :disabled="busy"
          v-if="canPlan && drafts.length"
          @click="emit('dialog', 'publish', { items: drafts })"
        >
          發布草稿 · {{ drafts.length }}
        </button>
        <button
          v-if="canPlan && tab === 'group'"
          class="btn short-action"
          aria-label="複製週課表"
          :disabled="busy"
          title="複製本班課表到另一週"
          @click="emit('dialog', 'copy')"
        >
          <Copy /><span>複製週課表</span>
        </button>
        <button
          class="btn short-action"
          aria-label="匯出"
          title="匯出 CSV"
          @click="download"
          :disabled="busy || !sessions.length"
        >
          <Download /><span>匯出</span>
        </button>
        <button class="btn icon" :disabled="busy" title="列印" aria-label="列印" @click="printPage">
          <Printer />
        </button>
        <div class="toggle">
          <button
            title="週曆檢視"
            :aria-pressed="!list"
            :class="{ chosen: !list }"
            @click="emit('list', false)"
          >
            <CalendarRange /></button
          ><button
            title="列表檢視"
            :aria-pressed="list"
            :class="{ chosen: list }"
            @click="emit('list', true)"
          >
            <List />
          </button>
        </div>
      </template>
    </DataToolbar>
    <DataTableCard :empty="!sessions.length" :inert="busy" :sticky-first-col="list" class="schedule-card">
      <template #header>
        <div class="strip">
          <strong>{{ current || '尚無資料' }}</strong
          ><span
            v-if="!official && current === '初三復讀班' && week === base"
            class="example-tag"
            title="30 個匿名示例學生，教師與教室為試排"
            >師生及教室為示例</span
          ><span class="bar"></span><span>{{ sessions.filter((x) => !x.isRest).length }} 節</span
          ><span class="sep"></span><span>{{ minutes }}</span>
          <div class="spacer"></div>
          <div class="legend">
            <span v-for="s in [...new Set(sessions.map((x) => x.subject))].slice(0, 7)" :key="s">
              <i class="dot" :class="s === '教師禁排' ? 'blocked' : subjectClass({ subject: s })"></i>{{ s }}
            </span>
          </div>
        </div>
      </template>
      <template #empty>
        <EmptyState
          :icon="CalendarPlus"
          :title="busy ? '正在載入課次' : '這週尚無課次'"
          description="可切換週次或選擇其他課表。"
        >
          <button v-if="!official && week !== base" class="btn" @click="emit('week', base)">
            回到試排週
          </button>
          <button v-if="canPlan" class="btn" @click="create()">新增課次</button>
        </EmptyState>
      </template>
      <table v-if="!list" class="schedule">
        <thead>
          <tr>
            <th>
              <span><Clock3 />時段</span>
            </th>
            <th v-for="(d, i) in days" :key="d" :class="{ weekend: i >= 5, today: d === today }">
              <span
                >週{{ weekday[i] }}<b>{{ d.slice(5).replace('-', '/') }}</b></span
              >
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="slot in slots" :key="time(slot)">
            <td class="time">
              <strong>{{ slot.start }}</strong
              ><small>{{ slot.end }}</small>
            </td>
            <td v-for="(d, i) in days" :key="d" :class="{ weekend: i > 4 }">
              <div class="slot-stack" :class="{ multi: slot.days[d]?.length > 1 }">
                <button
                  v-for="item in slot.days[d]"
                  :key="(item.isRest ? 'r' : 'l') + item.id"
                  class="event"
                  :class="[subjectClass(item), { blocked: item.isRest }]"
                  @click="detail(item)"
                  :title="
                    time(slot) + ' ' + item.subject + ' ' + (item.teacher || '') + ' ' + (item.room || '')
                  "
                >
                  <span class="eventtitle"
                    >{{ item.subject }}<small class="draft-flag" v-if="item.published === false">草稿</small
                    ><small v-if="!item.isRest && item.kind !== '班課' && item.kind !== item.subject">{{
                      item.kind === '個別調課' ? '調課' : item.kind
                    }}</small
                    ><ArrowRightLeft v-if="item.displaced?.length"
                  /></span>
                  <small
                    >{{
                      item.isRest
                        ? item.reason || '休息'
                        : tab === 'teacher' || tab === 'room'
                          ? item.group || display(item.teacher)
                          : display(item.teacher) || '未指定'
                    }}<template v-if="tab !== 'room' && item.room">
                      ·
                      {{ display(item.room).replace(' 號教室', '室').replace(' 教室', '室') }}</template
                    ></small
                  >
                </button>

                <button
                  v-if="canPlan"
                  :class="slot.days[d] ? 'slot-add' : 'slot-empty'"
                  :aria-label="'新增 ' + d + ' ' + slot.start"
                  :title="'新增 ' + d + ' ' + slot.start"
                  @click="create(d, slot.start, slot.end)"
                >
                  <Plus />
                </button>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
      <table v-else class="records">
        <thead>
          <tr>
            <th>日期</th>
            <th>時段</th>
            <th>科目</th>
            <th>班級／形式</th>
            <th>教師</th>
            <th>教室</th>
            <th>應到</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          <tr
            class="clickable"
            v-for="x in sessions"
            :key="(x.isRest ? 'rest' : 'lesson') + x.id"
            tabindex="0"
            @keydown.enter="detail(x)"
            @click="detail(x)"
          >
            <td>{{ x.date }} 週{{ dateName(x.date) }}</td>
            <td>{{ time(x) }}</td>
            <td>
              <i class="dot" :class="subjectClass(x)"></i>{{ x.subject
              }}<small v-if="x.published === false"> · 草稿</small>
            </td>
            <td>{{ x.group || x.kind }}</td>
            <td>{{ x.teacher || '—' }}</td>
            <td>{{ x.room || '—' }}</td>
            <td>{{ x.students.length || '—' }}</td>
            <td><ChevronRight /></td>
          </tr>
        </tbody>
      </table>
    </DataTableCard>
    <div class="hint" v-if="!official">
      <Info />日期為試排示例。初三復讀班的教師、教室及 30 名學員均為示例，點課次可查看 Excel
      來源。其他班級未填的資源不參與衝突檢查。
    </div>
  </PageTemplate>
</template>
