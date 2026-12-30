<script setup>
import { computed, ref, onMounted, onBeforeUnmount, watch } from 'vue';
import {
  CalendarDays,
  CalendarPlus,
  ChevronRight,
  UsersRound,
  ClipboardCheck,
  Clock3,
  RefreshCw,
  CalendarClock,
  ListChecks,
} from 'lucide-vue-next';
import { today as campusToday, dayNames } from '../utils/date.js';
import { base } from '../utils/schedule.js';
import PageTemplate from '../components/layout/PageTemplate.vue';
import KpiStrip from '../components/layout/KpiStrip.vue';
import EmptyState from '../components/layout/EmptyState.vue';
import WeekPicker from '../components/ui/WeekPicker.vue';
import * as echarts from 'echarts/core';
import { BarChart } from 'echarts/charts';
import { GridComponent } from 'echarts/components';
import { SVGRenderer } from 'echarts/renderers';
echarts.use([BarChart, GridComponent, SVGRenderer]);

const props = defineProps({
  user: Object,
  db: Object,
  week: String,
  requestedWeek: String,
  days: Array,
  tasks: Array,
  busy: Boolean,
  official: Boolean,
  canPlan: Boolean,
});
const emit = defineEmits(['go', 'detail', 'week', 'refresh']);
const lessons = computed(() => props.db.lessons);
const measures = computed(() => {
  const stats = props.db.stats || {};
  return [
    {
      label: '已排課次',
      value: lessons.value.length,
      unit: '節',
      icon: CalendarDays,
      tone: 'brand',
      action: () => emit('go', 'week'),
    },
    {
      label: '涉及學生',
      value: new Set(lessons.value.flatMap((x) => x.students)).size,
      unit: '人',
      icon: UsersRound,
      tone: 'draft',
      action: () => emit('go', props.user.role === 'teacher' ? 'week' : 'registry'),
    },
    {
      label: '待覆核實授',
      value: stats.submitted || 0,
      unit: '節',
      icon: Clock3,
      tone: 'warning',
      action: () => emit('go', 'attendance', 'roll'),
    },
    {
      label: '已核准實授',
      value: stats.approved || 0,
      unit: '節',
      icon: ClipboardCheck,
      tone: 'success',
      action: () => emit('go', 'attendance', 'roll'),
    },
  ];
});
const active = ref(0);
const dates = computed(() => props.days.map((day) => lessons.value.filter((x) => x.date === day)));
const daily = computed(() => dates.value[active.value] || []);
const totals = computed(() => dates.value.map((items) => items.length));
const chartLabel = computed(() => totals.value.map((n, i) => dayNames[i] + ' ' + n + ' 節').join('，'));

// 切換週次時優先顯示今天或第一個有課日。同週重新整理保留選擇。
watch(
  () => props.week,
  () => {
    const today = props.days.indexOf(campusToday());
    active.value =
      today >= 0
        ? today
        : Math.max(
            0,
            dates.value.findIndex((arr) => arr.length),
          );
  },
  { immediate: true },
);

const chart = ref(null);
let graph, observer, frame;
function redraw() {
  if (!graph) return;
  const css = getComputedStyle(chart.value);
  const token = (name) => css.getPropertyValue('--' + name).trim();
  const radius = parseFloat(token('radius-sm'));
  const colors = [token('accent'), token('accent-alt')];
  const selectedColors = [token('brand'), token('success')];
  graph.setOption({
    animation: false,
    grid: { left: 32, bottom: 28, top: 26, right: 6 },
    xAxis: {
      type: 'category',
      data: dayNames,
      axisTick: { show: false },
      axisLine: { show: false },
      axisLabel: { color: token('text-secondary'), interval: 0 },
    },
    yAxis: {
      type: 'value',
      minInterval: 1,
      splitNumber: 4,
      axisLabel: { color: token('text-muted') },
      splitLine: { lineStyle: { color: token('border-subtle') } },
    },
    series: [
      {
        type: 'bar',
        data: totals.value,
        barMaxWidth: 44,
        label: { show: true, position: 'top', color: token('text-secondary'), fontWeight: 600 },
        itemStyle: {
          color: ({ dataIndex: i }) => (active.value === i ? selectedColors : colors)[i < 5 ? 0 : 1],
          borderRadius: [radius, radius, 0, 0],
        },
      },
    ],
  });
}
onMounted(() => {
  graph = echarts.init(chart.value, null, { renderer: 'svg' });
  graph.on('click', 'series.bar', ({ dataIndex }) => {
    active.value = dataIndex;
  });
  observer = new ResizeObserver(() => {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => graph.resize());
  });
  observer.observe(chart.value);
  redraw();
});
watch([() => props.db, active], redraw, { flush: 'post' });
onBeforeUnmount(() => {
  observer?.disconnect();
  cancelAnimationFrame(frame);
  graph?.dispose();
});
</script>

<template>
  <PageTemplate
    title="教務工作台"
    :description="
      !official && requestedWeek === base
        ? 'Excel 試排週，僅統計目前職務可見的資料。'
        : '查看本週課次、實授進度與待辦事項。'
    "
  >
    <template #actions>
      <button type="button" class="btn primary" @click="emit('go', 'week')">
        <CalendarPlus v-if="canPlan" /><CalendarDays v-else />{{ canPlan ? '前往排課' : '開啟課表' }}
      </button>
    </template>
    <template #context>
      <WeekPicker :trial="!official" :week="requestedWeek" @week="emit('week', $event)" />
    </template>
    <template #kpis><KpiStrip :items="measures" /></template>

    <section v-if="official && canPlan && !lessons.length" class="paper setup">
      <div>
        <h3>{{ db.resources.student?.length ? '這一週尚未排課' : '開始設定正式校務庫' }}</h3>
        <p>先登記教師、科目與教室，再匯入學生名冊及編班。發布課表後，教師就能進入課次點名。</p>
      </div>
      <div class="rack">
        <button class="btn" @click="emit('go', 'data')">基礎資料</button>
        <button class="btn" @click="emit('go', 'registry')">學籍與報讀</button>
      </div>
    </section>

    <div class="snapshot" :aria-busy="busy" :inert="busy">
      <div class="overview">
        <section class="paper">
          <div class="rack">
            <h3>每日課次</h3>
            <div class="spacer"></div>
            <span class="key">平日</span>
            <span class="key weekend">週末</span>
          </div>
          <div class="plot" ref="chart" role="img" :aria-label="'每日課次長條圖，' + chartLabel"></div>
        </section>
        <section class="paper tasks">
          <div class="rack">
            <h3>待辦事項</h3>
            <div class="spacer"></div>
            <button
              type="button"
              class="bare"
              aria-label="重新整理工作台"
              title="重新整理工作台"
              @click="emit('refresh')"
            >
              <RefreshCw />
            </button>
          </div>
          <button
            v-for="task in tasks"
            :key="task.page"
            class="task"
            @click="emit('go', task.page, task.tab)"
          >
            {{ task.label }}
            <span class="spacer"></span>
            <b :class="{ pending: task.count > 0 }">{{ task.count }}</b>
            <ChevronRight />
          </button>
          <EmptyState v-if="!tasks.length" :icon="ListChecks" title="目前沒有待辦事項" />
        </section>
      </div>
      <section class="paper agenda">
        <div class="rack">
          <h3>當日課程</h3>
          <span class="count" aria-live="polite">{{ dayNames[active] }} · {{ daily.length }} 節</span>
        </div>
        <div class="week-days" role="group" aria-label="選擇上課日期">
          <button
            v-for="(day, i) in days"
            :key="day"
            :aria-pressed="active === i"
            :aria-label="dayNames[i] + ' ' + day + '，' + totals[i] + ' 節'"
            @click="active = i"
          >
            {{ dayNames[i] }} <small>{{ day.slice(5).replace('-', '/') }}</small>
          </button>
        </div>
        <EmptyState
          v-if="!daily.length"
          :icon="CalendarClock"
          title="這一天尚無課程"
          description="選擇其他日期查看課程。"
        />
        <button v-for="x in daily" :key="x.id" class="dayitem" @click="emit('detail', x)">
          <strong
            >{{ x.start }} <span>– {{ x.end }}</span></strong
          >
          <b>{{ x.subject }}<small v-if="!x.published">草稿</small></b>
          <span>{{ x.group || x.kind }}</span>
          <span>{{ x.teacher || '教師待定' }}</span>
          <span>{{ x.room || '教室待定' }}</span>
          <ChevronRight />
        </button>
      </section>
    </div>
  </PageTemplate>
</template>

<style scoped>
.snapshot,
.overview {
  display: grid;
  gap: var(--page-gap);
  min-width: 0;
  grid-template-columns: minmax(0, 1fr);
}
.snapshot[aria-busy='true'] {
  opacity: 0.67;
}
.overview {
  grid-template-columns: minmax(0, 1.65fr) minmax(280px, 1fr);
}
.setup {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-4);
}
.setup > div:first-child {
  flex: 1 1 390px;
}
.setup p {
  margin: var(--space-1) 0 0;
  color: var(--text-secondary);
}
.key,
.count,
.week-days small,
.dayitem span {
  font-size: 13px;
  color: var(--text-secondary);
  font-weight: 400;
}
.key {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.key::before {
  content: '';
  width: 8px;
  height: 8px;
  border-radius: var(--radius-pill);
  background: var(--accent);
}
.key.weekend::before {
  background: var(--accent-alt);
}
.plot {
  height: 209px;
  margin-top: var(--space-3);
  cursor: pointer;
}
.plot :deep(svg) {
  width: 100%;
  height: 100%;
  stroke-width: initial;
}
.tasks .rack {
  margin-bottom: var(--space-1);
}
.tasks .bare {
  height: 28px;
  width: 28px;
}
.task,
.dayitem {
  display: flex;
  width: 100%;
  min-height: 43px;
  text-align: left;
}
.task + .task,
.dayitem + .dayitem {
  border-top: 1px solid var(--border-subtle);
}
.task b {
  background: var(--bg-muted);
  border-radius: var(--radius-sm);
  font-size: 13px;
  color: var(--text-muted);
  min-width: 26px;
  text-align: center;
  padding: 1px 6px;
}
.task b.pending {
  color: var(--warning);
  background: var(--warning-bg);
}
.task svg,
.dayitem svg {
  color: var(--icon-muted);
}
.task:hover,
.dayitem:hover,
.week-days button:hover {
  background: var(--bg-subtle);
}
.week-days {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  border-bottom: 1px solid var(--border-subtle);
  margin: var(--space-3) 0 var(--space-2);
  font-variant-numeric: tabular-nums;
}
.week-days button {
  padding: var(--space-3) 0;
  font-weight: 600;
  border-radius: var(--radius-sm) var(--radius-sm) 0 0;
}
.week-days [aria-pressed='true'],
.week-days [aria-pressed='true']:hover {
  color: var(--brand);
  box-shadow: inset 0 -3px var(--brand);
  background: var(--brand-bg);
}
.week-days [aria-pressed='true'] small {
  color: inherit;
}
.dayitem {
  display: grid;
  grid-template-columns: 114px minmax(0, 1.1fr) minmax(0, 1.4fr) repeat(2, minmax(0, 1fr)) 18px;
  gap: var(--space-2);
  min-height: 52px;
}
.dayitem > * {
  overflow: hidden;
  text-overflow: ellipsis;
}
.dayitem strong {
  font-variant-numeric: tabular-nums;
}
.dayitem small {
  display: inline-block;
  margin-left: 6px;
  font-size: 11px;
  font-weight: 500;
  padding: 1px 5px;
  background: var(--draft-bg);
  color: var(--draft);
  border-radius: var(--radius-sm);
}
@media (max-width: 800px) {
  .overview {
    grid-template-columns: minmax(0, 1fr);
  }
  .plot {
    height: 168px;
  }
  .week-days button {
    flex-direction: column;
    gap: 2px;
    font-size: 13px;
    padding: var(--space-2) 0;
  }
  .week-days small {
    font-size: 11px;
  }
  .dayitem {
    min-height: 60px;
    padding: var(--space-2) 0;
    grid-template-columns: 52px minmax(0, 1fr) minmax(0, 1.1fr) 16px;
    gap: var(--space-1);
    font-size: 13px;
  }
  .dayitem span {
    font-size: 12px;
  }
  .dayitem strong {
    grid-row: 1/3;
  }
  .dayitem strong span {
    display: block;
  }
  .dayitem svg {
    grid-area: 1/4/3/5;
  }
}
</style>
