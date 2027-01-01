<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import * as echarts from 'echarts/core';
import { BarChart } from 'echarts/charts';
import { GridComponent, TooltipComponent } from 'echarts/components';
import { SVGRenderer } from 'echarts/renderers';
import { money, span, trendRows } from './report.js';
echarts.use([BarChart, GridComponent, TooltipComponent, SVGRenderer]);

const props = defineProps({report:Object});
const finance = ref(false);
const trend = computed(()=>trendRows(props.report));
const fields = computed(()=>finance.value
  ? [['received','實收','#416ddd'],['refunded','退款','#e39136'],['net','淨收','#149682']]
  : [['count','首詢','#416ddd'],['signed','簽約','#e39136'],['enrolled','入學','#149682']]);
const empty=computed(()=>!trend.value.rows.some(r=>fields.value.some(([k])=>r[k]!==0)));
const target = ref(null);
let chart, observer;
function draw() {
  if (!chart) return;
  const { rows } = trend.value;
  const isMoney = finance.value;
  const columns = fields.value;
  chart.setOption({
    animation:false, textStyle:{fontFamily:'Microsoft JhengHei, sans-serif',color:'#60708a'},
    grid:{left:6,right:9,top:14,bottom:5,containLabel:true},
    xAxis:{type:'category',data:rows.map(r=>r.label),axisTick:{show:false},axisLine:{lineStyle:{color:'#dfe6f0'}},
      axisLabel:{margin:12,hideOverlap:true,fontSize:11}},
    yAxis:{type:'value',minInterval:isMoney?0.01:1,splitNumber:4,splitLine:{lineStyle:{type:'dashed',color:'#e3eaf5'}},
      axisLabel:{fontSize:11,formatter:v=>Math.abs(v)>=10000?+(v/10000).toFixed(2)+'萬':v.toLocaleString('zh-Hant')}},
    tooltip:{trigger:'axis',confine:true,renderMode:'richText',axisPointer:{type:'shadow',shadowStyle:{color:'#eff4ff'}},
      formatter: points=>{
        const r=rows[points[0].dataIndex];
        return [span(r.start,r.end),...columns.map(([k,name])=>name+'　'+(isMoney?money(r[k])+' 元':r[k]+' 人'))].join('\n');
      }},
    series:columns.map(([key,name,color])=>({
      name,type:'bar',barMaxWidth:28,barGap:'14%',barCategoryGap:'26%',itemStyle:{color,borderRadius:[3,3,0,0]},
      data:rows.map(r=>isMoney?r[key]/100:r[key]),
    })),
  },true);
}
onMounted(()=>{
  chart=echarts.init(target.value,null,{renderer:'svg'});
  draw();
  observer=new ResizeObserver(()=>chart?.resize());
  observer.observe(target.value);
});
watch([trend,finance],draw);
onBeforeUnmount(()=>{observer?.disconnect();chart?.dispose();chart=null;});
</script>

<template>
  <section class="paper trend">
    <header>
      <h2>經營趨勢</h2>
      <div class="mode">
        <button type="button" :aria-pressed="!finance" @click="finance=false">招生</button>
        <button type="button" :aria-pressed="finance" @click="finance=true">收退費</button>
      </div>
    </header>
    <div class="legend">
      <span v-for="[key,title,color] in fields" :key="key"><i :style="{background:color}"></i>{{title}}</span>
      <span>按{{trend.by}} · {{finance?'元':'人'}}</span>
    </div>
    <div class="plot">
      <div ref="target" class="graph" role="img" :aria-label="finance?'實收、退款及淨收趨勢':'首詢、簽約及入學趨勢'"></div>
      <div v-if="empty" class="no-activity">所選期間各項{{finance?'收退費':'招生'}}數據均為零</div>
    </div>
    <details>
      <summary>檢視趨勢數據</summary>
      <div class="points">
        <table>
          <thead><tr><th>日期</th><th v-for="[key,title] in fields" :key="key">{{title}}</th></tr></thead>
          <tbody><tr v-for="r in trend.rows" :key="r.start"><th>{{span(r.start,r.end)}}</th>
            <td v-for="[key] in fields" :key="key">{{finance?money(r[key]):r[key]}}</td>
          </tr></tbody>
        </table>
      </div>
    </details>
  </section>
</template>
<style scoped>
.trend {display:flex;flex-direction:column;min-width:0}
header,.legend,.legend span,.mode {display:flex;align-items:center;gap:7px}
header {justify-content:space-between}
h2 {font-size:16px}
.mode {padding:3px;gap:2px;background:var(--bg-muted);border-radius:9px}
.mode button {font-size:13px;padding:5px 12px;border-radius:7px;color:var(--text-muted)}
.mode button[aria-pressed=true] {background:white;box-shadow:var(--shadow-card);color:var(--brand);font-weight:650}
.legend {font-size:12px;gap:18px;margin-top:12px;color:var(--text-secondary)}
.legend i {width:9px;height:9px;border-radius:3px}
.legend span:last-child {margin-left:auto;color:var(--text-muted)}
.plot {position:relative;height:185px;flex:1 0 185px;width:100%;margin:8px 0}
.graph {position:absolute;inset:0}
.graph :deep(svg) {width:100%;height:100%;stroke-width:initial}
.no-activity {position:absolute;inset:0;display:grid;place-items:center;background:white;color:var(--text-muted)}
summary {cursor:pointer;color:var(--text-muted);font-size:12px;width:fit-content}
.points {overflow:auto;max-height:198px}
table {width:100%;font-size:12px}
td,th {padding:8px;text-align:right;white-space:nowrap}
th:first-child {text-align:left}
@media(max-width:500px){.legend {gap:10px}.legend span {gap:4px}.mode button {padding:5px 9px}}
</style>
