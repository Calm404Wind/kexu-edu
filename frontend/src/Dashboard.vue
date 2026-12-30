<script setup>
import { computed, ref, onMounted, onBeforeUnmount, watch } from 'vue';
import {
  CalendarDays,
  ChevronRight,
  UsersRound,
  ClipboardCheck,
  Clock3,
  ArrowUpRight,
} from 'lucide-vue-next';
import { today as campusToday, dayNames } from './utils/date.js';
import * as echarts from 'echarts/core';
import { BarChart } from 'echarts/charts';
import { GridComponent } from 'echarts/components';
import { SVGRenderer } from 'echarts/renderers';
echarts.use([BarChart, GridComponent, SVGRenderer]);
const p = defineProps(['api', 'user', 'db', 'week', 'days', 'menus', 'toast']);
const emit = defineEmits(['go', 'detail']);
const stats = computed(() => p.db.stats || {});
const lessons = computed(() => p.db.lessons);
const measures = computed(() => [
  ['已排課次', lessons.value.length, '節', CalendarDays, 'week'],
  [
    '涉及學生',
    new Set(lessons.value.flatMap((x) => x.students)).size,
    '人',
    UsersRound,
    p.user.role === 'teacher' ? 'week' : 'registry',
  ],
  ['待覆核實授', stats.value.submitted || 0, '節', Clock3, 'attendance'],
  ['已核准實授', stats.value.approved || 0, '節', ClipboardCheck, 'attendance'],
]);
const active = ref(0);
const dates = computed(() => p.days.map((day) => lessons.value.filter((x) => x.date === day)));
const tasks = computed(() =>
  [
    ['source', '待處理的排課衝突', p.db.pending],
    ...(lessons.value.some((x) => !x.published)
      ? [['week', '尚未發布的課次', lessons.value.filter((x) => !x.published).length]]
      : []),
    [
      'attendance',
      '未完成的點名與實授',
      lessons.value.filter((x) => x.published).length -
        (stats.value.approved || 0) -
        (stats.value.submitted || 0),
    ],
    ['grades', '待審核的考試', stats.value.exams],
    ['finance', '待審核的退費', stats.value.refunds],
  ].filter(([key, name, n]) => n !== undefined && p.menus.some((a) => a[0] === key)),
);
const chart = ref(null);
let graph, observer;
function redraw() {
  const today = campusToday();
  active.value = p.days.includes(today)
    ? p.days.indexOf(today)
    : Math.max(
        0,
        dates.value.findIndex((arr) => arr.length),
      );
  if (!graph) return;
  const css = getComputedStyle(chart.value);
  const token = (name) => css.getPropertyValue('--' + name).trim();
  const bars = [token('accent'), token('accent-alt')];
  graph.setOption({
    animation: false,
    grid: { left: 32, bottom: 30, top: 23, right: 4 },
    xAxis: {
      type: 'category',
      data: dayNames,
      axisTick: { show: false },
      axisLine: { show: false },
      axisLabel: { color: token('text-secondary') },
    },
    yAxis: {
      type: 'value',
      minInterval: 1,
      axisLabel: { color: token('text-muted') },
      splitLine: { lineStyle: { color: token('border-subtle') } },
    },
    series: [
      {
        type: 'bar',
        data: dates.value.map((x) => x.length),
        barMaxWidth: 44,
        label: { show: true, position: 'top', color: token('text-secondary'), fontWeight: 600 },
        itemStyle: { color: (o) => (o.dataIndex < 5 ? bars[0] : bars[1]), borderRadius: [6, 6, 0, 0] },
      },
    ],
  });
}
onMounted(() => {
  graph = echarts.init(chart.value, null, { renderer: 'svg' });
  graph.on('click', (e) => (active.value = e.dataIndex));
  observer = new ResizeObserver(() => graph.resize());
  observer.observe(chart.value);
  redraw();
});
watch(() => p.db, redraw);
onBeforeUnmount(() => {
  observer?.disconnect();
  graph?.dispose();
});
</script>
<template>
  <div class="dash">
    <div class="measures">
      <button v-for="([title, value, unit, icon, dest], i) in measures" @click="emit('go', dest)">
        <div class="micon"><component :is="icon" /></div>
        <div>
          <span>{{ title }}</span
          ><strong
            >{{ value }} <small>{{ unit }}</small></strong
          >
        </div>
      </button>
    </div>
    <div class="dataRow">
      <div class="paper">
        <div class="rack">
          <h3>每日課次</h3>
          <div class="spacer"></div>
          <span class="muted">依目前職務範圍統計</span>
        </div>
        <div class="plot" ref="chart" aria-label="每日課次長條圖"></div>
      </div>
      <div class="paper tasks">
        <h3>待辦事項</h3>
        <button v-for="[dest, name, n] in tasks" @click="emit('go', dest)">
          {{ name }}
          <div class="spacer"></div>
          <b :class="{ warn: n > 0 }">{{ n }}</b
          ><ChevronRight />
        </button>
        <div v-if="!tasks.length" class="muted">目前沒有待辦事項</div>
      </div>
    </div>
    <div class="paper">
      <div class="rack">
        <h3>當日課程</h3>
        <div class="spacer"></div>
        <button class="text" @click="emit('go', 'week')">開啟每週課表<ArrowUpRight /></button>
      </div>
      <div class="daytabs">
        <button v-for="(d, i) in days" :class="{ on: active === i }" @click="active = i">
          {{ dayNames[i] }} <small>{{ d.slice(5).replace('-', '/') }}</small>
        </button>
      </div>
      <div v-if="!dates[active].length" class="muted">這一天尚無課程</div>
      <button v-for="x in dates[active]" :key="x.id" class="dayitem" @click="emit('detail', x)">
        <strong
          >{{ x.start }} <span>– {{ x.end }}</span></strong
        ><b>{{ x.subject }}{{ x.published ? '' : ' · 草稿' }}</b
        ><span>{{ x.group || x.kind }}</span
        ><span>{{ x.teacher || '教師待定' }}</span
        ><span>{{ x.room || '教室待定' }}</span
        ><ChevronRight />
      </button>
    </div>
  </div>
</template>
<style scoped>
.dash {
  display: grid;
  gap: 18px;
  min-width: 0;
}
.measures,
.dataRow {
  display: grid;
  gap: 18px;
  grid-template-columns: repeat(4, minmax(0, 1fr));
}
.dataRow {
  grid-template-columns: 1.7fr 1fr;
}
.measures button,
.paper {
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-lg);
  padding: 20px 23px;
  text-align: left;
  min-width: 0;
  box-shadow: var(--shadow-card);
}
.measures button {
  gap: 15px;
  justify-content: flex-start;
}
.measures button:hover {
  border-color: var(--brand-border);
}
.measures strong {
  font-size: 28px;
  line-height: 1.2;
  display: block;
  margin-top: 3px;
}
.measures span,
.measures small,
.muted,
.dayitem span,
.daytabs small {
  font-size: 13px;
  color: var(--text-muted);
  font-weight: 400;
}
.micon {
  display: grid;
  place-items: center;
  width: 44px;
  height: 44px;
  border-radius: var(--radius-lg);
  background: var(--brand-bg);
  color: var(--brand);
}
.micon svg {
  width: 22px;
  height: 22px;
}
.measures button:nth-child(2) .micon {
  background: var(--draft-bg);
  color: var(--draft);
}
.measures button:nth-child(3) .micon {
  background: var(--warning-bg);
  color: var(--warning);
}
.measures button:last-child .micon {
  background: var(--success-bg);
  color: var(--success);
}
.plot {
  height: 207px;
  margin: 12px 0 -6px;
}
.plot :deep(svg) {
  width: 100%;
  height: 100%;
  stroke-width: initial;
}
.tasks h3 {
  margin-bottom: 10px;
}
.tasks button,
.dayitem {
  display: flex;
  width: 100%;
  height: 51px;
  border-bottom: 1px solid var(--border-subtle);
  text-align: left;
}
.tasks b {
  background: var(--bg-muted);
  border-radius: var(--radius-sm);
  font-size: 13px;
  min-width: 26px;
  text-align: center;
  padding: 1px 6px;
}
.tasks b.warn {
  color: var(--warning);
  background: var(--warning-bg);
}
.tasks svg,
.dayitem svg {
  color: var(--icon-muted);
}
.tasks button:hover,
.dayitem:hover {
  background: var(--brand-bg);
}
.paper button:last-child {
  border: none;
}
.daytabs {
  display: flex;
  border-bottom: 1px solid var(--border-subtle);
  margin: 14px 0;
}
.daytabs button {
  padding: 12px 0;
  flex: 1;
  font-weight: 600;
}
.daytabs .on {
  color: var(--brand);
  box-shadow: inset 0 -3px var(--brand);
  background: var(--brand-bg);
  border-radius: var(--radius-sm) var(--radius-sm) 0 0;
}
.dayitem {
  display: grid;
  grid-template-columns: 140px 1fr 1.5fr 1fr 1fr 20px;
  gap: 8px;
}
.dayitem > * {
  overflow: hidden;
  text-overflow: ellipsis;
}
.dayitem strong {
  font-variant-numeric: tabular-nums;
}
@media (max-width: 1180px) {
  .measures button {
    padding: 16px 13px;
    gap: 10px;
  }
  .measures,
  .dataRow,
  .dash {
    gap: 12px;
  }
  .paper {
    padding: 18px;
  }
  .dataRow {
    grid-template-columns: 1.4fr 1fr;
  }
}
@media (max-width: 860px) {
  .measures {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .dataRow {
    grid-template-columns: 100%;
  }
  .daytabs button {
    flex-direction: column;
    gap: 2px;
    font-size: 13px;
  }
  .daytabs small {
    font-size: 11px;
  }
  .micon {
    height: 34px;
    width: 34px;
    border-radius: var(--radius-md);
  }
  .measures strong {
    font-size: 23px;
  }
  .paper {
    padding: 15px;
  }
  .dayitem {
    height: auto;
    min-height: 54px;
    padding: 8px 0;
    grid-template-columns: 1.2fr 1fr 1fr 15px;
    gap: 4px;
    font-size: 13px;
  }
  .dayitem span {
    font-size: 12px;
  }
  .dayitem > span:nth-child(4) {
    grid-column: 2;
  }
  .dayitem svg {
    grid-area: 1/4/3/5;
  }
  .dayitem > strong {
    grid-row: 1/3;
  }
  .dayitem > strong span {
    display: block;
  }
  .plot {
    height: 162px;
  }
}
</style>
