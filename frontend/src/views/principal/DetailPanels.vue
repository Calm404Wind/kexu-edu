<script setup>
import { computed } from 'vue';
import { ArrowUpRight, ChevronRight } from 'lucide-vue-next';
import { mon } from '../../utils/date.js';
import { funnel, kindNames, ledgerLines, money, percent } from './report.js';

const props=defineProps({ report:Object, tab:String });
const emit=defineEmits(['open']);
const p=computed(()=>props.report.period);
const a=computed(()=>props.report.admissions);
const cohort=computed(()=>a.value.cohort);
const o=computed(()=>props.report.outreach);
const e=computed(()=>props.report.education);
const w=computed(()=>props.report.warehouse);
const f=computed(()=>props.report.finance);
function open(page,tab,params) { emit('open',page,tab,params); }
function campaign(all) {
  open('campaign','report',{start:p.value.start,end:p.value.end,scope:all?'all':'web'});
}
</script>

<template>
  <template v-if="tab==='growth'">
    <section class="paper">
      <div class="title"><h2>本期首次諮詢的後續轉化</h2><button class="jump" @click="open('intake','all')">接待清單<ArrowUpRight/></button></div>
      <div class="funnel">
        <div v-for="[key,title] in funnel" :key="key">
          <span>{{title}}</span>
          <div class="number"><strong>{{cohort[key]}}</strong><small>{{percent(cohort[key],cohort.count)}}</small></div>
          <div class="track"><i :style="{width:cohort.count?percent(cohort[key],cohort.count):'0'}"/></div>
        </div>
      </div>
      <div class="line-info">
        <span>直接簽約 <b>{{cohort.direct}} 人</b></span><span>退出 <b>{{cohort.withdrawn}} 人</b></span>
        <span>淨簽約人數（含待入學） <b>{{cohort.retained}} 人</b></span><span>該批累計淨收 <b>{{money(cohort.net)}} 元</b></span>
      </div>
      <p class="note">首詢含人工建檔，進度統計到今天，各階段都以首詢人數為分母。淨簽約人數為簽約減已退班離冊，包含已簽待入學。直接簽約可跳過到訪。</p>
      <p v-if="cohort.unverified" class="note warning">有 {{cohort.unverified}} 筆跨屆報讀缺少可核實的轉入紀錄，未扣除可能的退出，淨簽約人數或偏高。<button class="jump" @click="open('registry','history')">核對學籍異動<ArrowUpRight/></button></p>
      <p class="note">按辦理日期看，本期共有 {{a.current.signed}} 人首次簽約、{{a.current.enrolled}} 人入學，含更早諮詢的個案。</p>
    </section>
    <section class="paper">
      <div class="title"><h2>官網諮詢</h2><button class="jump" @click="campaign(false)">官網首詢報表<ArrowUpRight/></button></div>
      <div class="figures">
        <div><span>提交總數</span><strong>{{o.submitted}} 筆</strong><small>再詢 {{o.repeat}} · 待核對 {{o.pending}}</small></div>
        <div><span>首次建檔</span><strong>{{o.cohort.count}} 人</strong><small>佔全部首詢 {{percent(o.cohort.count,cohort.count)}}</small></div>
        <div><span>首詢後簽約</span><strong>{{o.cohort.signed}} 人</strong><small>簽約率 {{percent(o.cohort.signed,o.cohort.count)}}</small></div>
        <div><span>首詢後入學</span><strong>{{o.cohort.enrolled}} 人</strong><small>入學率 {{percent(o.cohort.enrolled,o.cohort.count)}}</small></div>
      </div>
    </section>
    <section class="paper">
      <div class="title"><h2>全渠道招生與收款</h2><button class="jump" @click="campaign(true)">全部首詢報表<ArrowUpRight/></button></div>
      <div v-if="o.channels.length" class="scroll" tabindex="0" aria-label="全渠道招生明細" role="region">
        <table>
          <thead><tr><th>渠道</th><th>官網提交</th><th>首詢</th><th>跟進</th><th>到訪</th><th>簽約</th><th>入學</th><th>入學率</th><th>退出</th><th>淨簽約人數（含待入學）</th><th>累計淨收（元）</th></tr></thead>
          <tbody>
            <tr v-for="r in o.channels" :key="r.source">
              <th scope="row">{{r.source}}</th><td>{{r.submitted}}</td><td>{{r.count}}</td><td>{{r.followed}}</td><td>{{r.visited}}</td><td>{{r.signed}}</td>
              <td>{{r.enrolled}}</td><td>{{percent(r.enrolled,r.count)}}</td><td>{{r.withdrawn}}</td><td>{{r.retained}}</td><td>{{money(r.net)}}</td>
            </tr>
          </tbody>
          <tfoot><tr><th>合計</th><td>{{o.submitted}}</td><td>{{cohort.count}}</td><td>{{cohort.followed}}</td><td>{{cohort.visited}}</td><td>{{cohort.signed}}</td>
            <td>{{cohort.enrolled}}</td><td>{{percent(cohort.enrolled,cohort.count)}}</td><td>{{cohort.withdrawn}}</td><td>{{cohort.retained}}</td><td>{{money(cohort.net)}}</td></tr></tfoot>
        </table>
      </div>
      <p class="empty" v-else>本期沒有新增首詢或官網提交。</p>
      <p class="note">提交按當次渠道列出，其餘按首次建檔渠道歸屬。累計淨收只計這批個案已轉入財務的招生合同，含後續收款、退費及沖銷。全校本期收款請看「財務收支」。</p>
    </section>
  </template>
  <template v-else-if="tab==='operations'">
    <section class="paper">
      <div class="title">
        <h2>教務運作</h2>
        <button class="jump" @click="open('attendance','roll',{week:mon(p.end)})">結束日當週考勤<ArrowUpRight/></button>
      </div>
      <div class="figures">
        <div><span>目前在讀</span><strong>{{e.students}} 人</strong><small>{{e.classes}} 個班級 · {{e.full}} 個滿班</small></div>
        <div><span>有限額班級入座率</span><strong>{{percent(e.capped_students,e.capacity)}}</strong><small>{{e.capped_students}} / {{e.capacity}} 席</small></div>
        <div><span>本期核准實授</span><strong>{{e.approved}} 節</strong><small>{{e.minutes}} 分鐘 · 待審 {{e.submitted}} 節</small></div>
        <div><span>已點名出席率</span><strong>{{percent(e.attended,e.marked)}}</strong><small>出席 {{e.attended}} / 已點 {{e.marked}} 人次</small></div>
      </div>
      <div class="line-info">
        <span>本期排課 <b>{{e.scheduled}} 節</b></span><span>已發佈 <b>{{e.published}} 節</b></span>
        <span>點名覆蓋 <b>{{percent(e.marked,e.expected)}}</b></span><span>請假 <b>{{e.leave}} 人次</b></span><span>缺勤 <b>{{e.absent}} 人次</b></span>
      </div>
      <p class="note">排課含草稿，排除已取消課次。出席含遲到、早退，已點名含請假和缺勤，含暫存點名。應到 {{e.expected}} 人次，未點名和待核對不計入出席率。</p>
    </section>
    <section class="paper">
      <div class="title"><h2>班級、考勤與教材發放</h2>
        <button class="jump" @click="open('registry','class')">查閱班級<ArrowUpRight/></button></div>
      <div v-if="e.groups.length" class="scroll" role="region" aria-label="各班教務與發放" tabindex="0">
        <table>
          <thead><tr><th>班級</th><th>在讀 / 班額</th><th>排課</th><th>核准實授</th><th>出席 / 已點名</th><th>出席率</th><th>應發</th><th>待發</th><th>發放記錄</th></tr></thead>
          <tbody><tr v-for="g in e.groups" :key="g.name">
            <th scope="row">{{g.name}}</th><td>{{g.students}} / {{g.capacity||'未設'}}</td><td>{{g.scheduled}}</td><td>{{g.approved}}</td>
            <td>{{g.attended}} / {{g.marked}}</td><td>{{percent(g.attended,g.marked)}}</td><td>{{g.need}}</td><td :class="{warning:g.pending}">{{g.pending}}</td>
            <td><button class="jump" :aria-label="g.name+'發放明細'" @click="open('warehouse','dispatch',{className:g.name})">查閱<ChevronRight/></button></td>
          </tr></tbody>
        </table>
      </div>
      <p v-else class="empty">目前沒有已登記班級。</p>
      <p class="note">排課、實授和出席按所選日期計算。班額及應發、待發按目前名冊計算。跨班學生在各班分別列出，全校在讀只計一人。無班別課次只列入全校合計。</p>
    </section>
    <section class="paper">
      <div class="title"><h2>倉庫與設備</h2><button class="jump" @click="open('warehouse','ledger')">收發流水<ArrowUpRight/></button></div>
      <div class="figures">
        <div><span>本期班級發放</span><strong>{{w.issued}} 份</strong><small>同期退回 {{w.returned}} 份</small></div>
        <div><span>目前待發</span><strong>{{w.remaining}} 份</strong><small>去重後應發 {{w.unique_need}} 份</small></div>
        <div><span>目前庫存缺口</span><strong>{{w.shortage}} 份</strong><small>按相同物品和版本核算</small></div>
        <div><span>目前借出設備</span><strong>{{w.loans}} 台</strong><button class="jump" @click="open('warehouse','loans')">設備借還<ArrowUpRight/></button></div>
      </div>
      <div class="line-info">
        <span v-for="k in w.kinds" :key="k.kind">{{kindNames[k.kind]}} <b>{{k.items}} 種</b></span>
        <button class="jump" @click="open('warehouse','low')">低庫存 {{w.low}} 種<ArrowUpRight/></button>
      </div>
      <p class="note">同一學生跨班使用同版教材時，以所需最高份數扣除已領份數。逐項再扣可用庫存才是缺口，低庫存另按各項安全庫存判斷。</p>
    </section>
  </template>
  <template v-else-if="tab==='cash'">
    <section class="paper">
      <div class="title"><h2>合同與學費</h2><button class="jump" @click="open('finance-tuition','accounts')">購課賬戶<ArrowUpRight/></button></div>
      <div class="figures">
        <div><span>本期招生簽約額</span><strong>{{money(a.current.amount)}} 元</strong><small>新簽及追加 {{a.current.contracts}} 份合同</small></div>
        <div><span>本期學費淨收</span><strong>{{money(f.net)}} 元</strong><small>實收減實退</small></div>
        <div><span>目前合同未收</span><strong>{{money(f.outstanding)}} 元</strong><small>已入財務 {{f.outstanding_contracts}} 份未收足</small></div>
        <div><span>目前可用餘額</span><strong>{{money(f.available)}} 元</strong><small>已扣消課、退款及預留</small></div>
      </div>
      <p class="note">招生簽約額含已簽待分班的合同。合同未收按已轉入財務的合同金額減累計實收，退費不增加未收額。未設定付款期限，未收金額不代表逾期。</p>
    </section>
    <section class="paper">
      <div class="title"><h2>收退費、消課與薪酬</h2>
        <button class="jump" @click="open('finance-ledger','ledger',{ledgerMonth:p.end.slice(0,7)})">{{p.end.slice(0,7)}} 收支總帳<ArrowUpRight/></button>
      </div>
      <div class="scroll" tabindex="0" role="region" aria-label="本期與上期金額比較">
        <table><thead><tr><th>項目（元）</th><th>本期</th><th>上期</th><th>增減</th></tr></thead>
          <tbody><tr v-for="[key,title] in ledgerLines" :key="key" :class="{important:key==='net'}">
            <th scope="row">{{title}}</th><td>{{money(f[key])}}</td><td>{{money(f.previous[key])}}</td>
            <td>{{f[key]>f.previous[key]?'+':''}}{{money(f[key]-f.previous[key])}}</td>
          </tr></tbody>
        </table>
      </div>
      <div class="line-info">
        <button class="jump" @click="open('finance-tuition','refunds')">退費待審 {{f.pending_refunds}} 筆 · 已批待退 {{f.approved_refunds}} 筆<ArrowUpRight/></button>
        <span>目前預留 <b>{{money(f.reserved)}} 元</b></span>
        <button class="jump" @click="open('payroll','monthly')">工資管理<ArrowUpRight/></button>
      </div>
      <p class="note">流水按過帳日期計算，沖銷計在沖銷當期。總帳按月顯示，跨月時可切換月份。工資按實際發薪日計算，核定課酬單列，避免與工資重複相加。學費淨收尚未扣除營運成本。</p>
    </section>
  </template>
</template>
