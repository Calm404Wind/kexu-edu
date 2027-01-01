<script setup>
import { computed, ref, watch } from 'vue';
import {
  ArrowUpRight, BookOpen, CheckCircle2, ClipboardList, Download, PackageOpen,
  Plus, Search, Settings2, TriangleAlert, UsersRound,
} from 'lucide-vue-next';
import BaseDialog from '../../components/layout/BaseDialog.vue';
import { today } from '../../utils/date.js';
import { downloadCsv } from '../../utils/export.js';
import { kinds, customValues } from './stock.js';
import ExtraFields from './ExtraFields.vue';

const p = defineProps({
  api: Function, db: Object, user: Object, toast: Function,
  className: String, itemId: Number, busy: Boolean,
});
const emit = defineEmits(['refresh', 'select', 'item']);
const canPlan = computed(() => ['admin', 'academic', 'store'].includes(p.user.role));
const canMoveStock = computed(() => p.db.can_move_stock === true);
const title = item => [item.title, item.edition].filter(Boolean).join(' · ');
const materials = computed(() => (p.db.items || []).filter(x => x.kind !== 'device' && !x.archived));
const items = computed(() => new Map(materials.value.map(x => [x.id, x])));
const classes = computed(() => p.db.classes || []);
const plans = computed(() => (p.db.plans || []).filter(x => items.value.has(x.item_id)));
const group = computed(() => {
  if (p.className) return classes.value.find(c => c.class_name === p.className);
  const names = new Set(plans.value.filter(x => !p.itemId || x.item_id === p.itemId).map(x => x.class_name));
  return classes.value.find(c => names.has(c.class_name)) || classes.value[0];
});
const className = computed(() => group.value?.class_name || '');
const classPlans = computed(() => plans.value.filter(x => x.class_name === className.value)
  .map(x => ({ ...x, item:items.value.get(x.item_id) })));
const plan = computed(() => p.itemId ? classPlans.value.find(x => x.item_id === p.itemId) : classPlans.value[0]);
const item = computed(() => plan.value?.item);
const available = computed(() => {
  const assigned = new Set(classPlans.value.map(x => x.item_id));
  return materials.value.filter(x => !assigned.has(x.id));
});

const roster = ref(null), reading = ref(false), readError = ref('');
const dialog = ref(''), saving = ref(false), error = ref(''), note = ref('');
const pairs = ref([]);
const chosen = ref([]), query = ref(''), pendingOnly = ref(false);
const draftId = ref(null), perStudent = ref(1), receipt = ref(null);
const draft = computed(() => items.value.get(draftId.value));
const locked = computed(() => p.busy || saving.value);
const students = computed(() => roster.value?.students || []);
const pending = computed(() => students.value.filter(s => s.pending > 0));
const totalOf = rows => rows.reduce((n, s) => n + s.pending, 0);
const need = computed(() => totalOf(pending.value));
const short = computed(() => Math.max(0, need.value - (item.value?.quantity || 0)));
const displayed = computed(() => {
  const q = query.value.trim().toLowerCase();
  const rows = pendingOnly.value ? pending.value : students.value;
  return !q ? rows : rows.filter(s => [s.student, s.name].join(' ').toLowerCase().includes(q));
});
const eligible = computed(() => displayed.value.filter(s => s.pending > 0));
const selection = computed(() => new Set(chosen.value));
const selected = computed(() => pending.value.filter(s => selection.value.has(s.student)));
const total = computed(() => totalOf(selected.value));
const marked = computed(() => eligible.value.filter(s => selection.value.has(s.student)).length);
const canIssue = computed(() => canMoveStock.value && !locked.value && !!roster.value &&
  total.value > 0 && total.value <= item.value.quantity);
function toggleAll(on) {
  const codes = new Set(chosen.value);
  for (const row of eligible.value) {
    if (on) codes.add(row.student);
    else codes.delete(row.student);
  }
  chosen.value = [...codes];
}

watch([className, () => plan.value?.item_id], () => {
  query.value = '';
  pendingOnly.value = false;
  receipt.value = null;
});
// Never pair a selection from an earlier class, edition or data refresh with a new roster.
watch([className, () => plan.value?.item_id, () => p.db], async (_, __, invalidate) => {
  let current = true;
  invalidate(() => { current = false; });
  chosen.value = [];
  roster.value = null;
  reading.value = false;
  readError.value = '';
  if (!saving.value) dialog.value = '';
  if (!plan.value) return;
  reading.value = true;
  try {
    const params = new URLSearchParams({class_name:className.value, item_id:item.value.id});
    const data = await p.api('warehouse/roster?' + params);
    if (!current) return;
    if (data.version !== item.value.version || data.per_student !== plan.value.per_student) {
      readError.value = '備書計畫或庫存已更新，請重新整理後再核對。';
    } else {
      roster.value = data;
    }
  } catch (e) {
    if (current) readError.value = e.message;
  } finally {
    if (current) reading.value = false;
  }
}, {immediate:true});

function open(action) {
  if (locked.value || !(action === 'issue' ? canIssue.value : canPlan.value)) return;
  draftId.value = action === 'add'
    ? available.value.find(x => x.id === p.itemId)?.id || available.value[0]?.id
    : item.value.id;
  perStudent.value = action === 'add' ? 1 : plan.value.per_student;
  error.value = note.value = '';
  pairs.value = [];
  dialog.value = action;
}
const titles = {add:'新增備書', edit:'調整用量', remove:'移除計畫', issue:'確認班級發放'};
const buttons = {add:'加入備書清單', edit:'儲存用量', remove:'確認移除', issue:'確認發放'};
async function submit() {
  if (locked.value || !draft.value || !className.value) return;
  const action = dialog.value;
  if (!(action === 'issue' ? canIssue.value : canPlan.value)) return;
  const payload = { class_name:className.value, item_id:draft.value.id, version:draft.value.version };
  let nextId = draft.value.id;
  saving.value = true;
  error.value = '';
  try {
    if (action === 'issue') {
      const result = await p.api('warehouse/issue', 'POST', {
        ...payload, per_student:roster.value.per_student, roster_version:roster.value.roster_version,
        students:selected.value.map(s => s.student), note:note.value, extra:customValues(pairs.value),
      });
      receipt.value = result;
      chosen.value = [];
      roster.value = null;
      readError.value = '發放已完成，請重新整理名冊。';
      p.toast('已發放 ' + result.qty + ' ' + draft.value.unit + '，庫存已扣減');
    } else {
      await p.api('warehouse/plan', 'POST', {
        ...payload, expected_per_student:action === 'add' ? 0 : plan.value.per_student,
        per_student:action === 'remove' ? 0 : perStudent.value,
      });
      if (action === 'remove') nextId = null;
      p.toast(action === 'remove' ? '已移除計畫，保留歷史流水' : '已儲存備書計畫');
    }
  } catch (e) {
    error.value = e.message;
    saving.value = false;
    return;
  }
  saving.value = false;
  dialog.value = '';
  if (action !== 'issue') emit('select', className.value, nextId);
  emit('refresh');
}
function exportSheet() {
  const x = item.value;
  const rows = selected.value.length ? selected.value : pending.value;
  if (!rows.length) return;
  downloadCsv([
    ['班級','學生代號','姓名','物品編號','名稱','版次','單位','待領數','實領數','簽收日期','領取人簽名'],
    ...rows.map(s => [className.value, s.student, s.name, x.code, x.title, x.edition, x.unit, s.pending, '', '', '']),
  ], '班級簽收表-' + today() + '.csv');
}
defineExpose({ changedView:() => !saving.value && !dialog.value });
</script>
<template>
  <div class="dispatch">
    <div class="line group-picker">
      <label class="line">
        <UsersRound/> 領用班級
        <select :value="className" :disabled="locked || !classes.length"
                @change="emit('select', $event.target.value, null)">
          <option v-if="!group" value="" disabled>請選擇班級</option>
          <option v-for="g in classes" :key="g.class_name" :value="g.class_name">{{g.class_name}} · {{g.count}} 人</option>
        </select>
      </label>
      <span class="muted" v-if="group">{{[group.year, group.course].filter(Boolean).join(' · ')}}</span>
      <div class="spacer"></div>
      <button v-if="canPlan && group" class="btn" :disabled="locked || !available.length" @click="open('add')">
        <Plus/>新增備書
      </button>
    </div>

    <div v-if="!group" class="paper message">
      <UsersRound/>
      <b>{{busy ? '正在讀取教務名冊…' : classes.length ? '請重新選擇領用班級' : '暫無可用班級'}}</b>
      <p v-if="!classes.length && !busy">請由教務在「學籍與報讀」建立班級並完成分班。</p>
    </div>
    <div v-else class="workspace-grid">
      <section class="paper plans">
        <div class="line section-title"><BookOpen/><h3>備書清單</h3><span class="count">{{classPlans.length}}</span></div>
        <div v-if="classPlans.length" class="plan-list">
          <button v-for="x in classPlans" :key="x.id" class="plan-card" :disabled="locked"
                  :aria-pressed="plan?.item_id === x.item_id" @click="emit('select',className,x.item_id)">
            <span class="line split"><small>{{kinds[x.item.kind]}} · {{x.item.code}}</small>
              <small v-if="!x.need">未分班</small>
              <small v-else-if="!x.pending" class="done">已領齊</small>
              <small v-else-if="x.pending>x.item.quantity" class="warn">缺 {{x.pending-x.item.quantity}} {{x.item.unit}}</small>
              <small v-else>待發 {{x.pending}} {{x.item.unit}}</small>
            </span>
            <strong>{{title(x.item)}}</strong>
            <span class="meter"><span :style="{ width:(x.need ? Math.max(0,100-100*x.pending/x.need) : 0)+'%' }"/></span>
            <small class="line split"><span>每人 {{x.per_student}} {{x.item.unit}}</span>
              <span>已領 {{x.need-x.pending}} / {{x.need}} {{x.item.unit}}</span></small>
          </button>
        </div>
        <p v-else class="fine">這個班還沒有備書計畫。</p>
        <p v-if="canPlan && !available.length" class="fine">
          {{materials.length ? '可用物品都已加入。' : '請先在倉庫建立教材、試卷或教學資料。'}}
        </p>
      </section>

      <section v-if="plan" class="paper distribution">
        <div class="heading">
          <div class="line split">
            <div class="heading-copy">
              <h2>{{title(item)}}</h2>
              <div class="line">
                <button class="link" :disabled="locked" @click="emit('item', item.id)">{{item.code}}<ArrowUpRight/></button>
                <span class="muted">{{item.location || '未設庫位'}} · 每人 {{plan.per_student}} {{item.unit}}</span>
              </div>
            </div>
            <div class="line" v-if="canPlan">
              <button class="btn" :disabled="locked" @click="open('edit')"><Settings2/>調整用量</button>
              <button class="link subdued" :disabled="locked" @click="open('remove')">移除計畫</button>
            </div>
          </div>
          <div v-if="receipt" class="notice-line success" role="status">
            <CheckCircle2/><span>發放單 {{receipt.batch}} · {{receipt.students}} 人共領 {{receipt.qty}} {{item.unit}}，當時結餘 {{receipt.balance}} {{item.unit}}。</span>
          </div>
        </div>
        <div v-if="reading || busy" class="message" role="status">正在核對名冊與庫存…</div>
        <div v-else-if="readError" class="message" role="alert">
          <p>{{readError}}</p>
          <button class="btn" @click="emit('refresh')">重新整理</button>
        </div>
        <template v-else-if="roster">
          <div class="totals">
            <span>班級人數<strong>{{students.length}} <small>人</small></strong></span>
            <span>已領齊<strong>{{students.length-pending.length}} <small>人</small></strong></span>
            <span class="to-issue">尚待發放<strong>{{need}} <small>{{item.unit}}</small></strong></span>
            <span :class="{warn:short}">現有庫存<strong>{{item.quantity}} <small>{{item.unit}}</small></strong></span>
          </div>
          <div v-if="short" class="notice-line shortage"><TriangleAlert/>
            <span>全班尚缺 {{short}} {{item.unit}}。{{canMoveStock ? '可先勾選部分學生發放，補貨後再發給其他學生。' : '請與倉管核對補貨及分批發放安排。'}}</span>
            <button class="link" @click="emit('item',item.id)">查看庫存<ArrowUpRight/></button>
          </div>
          <div v-else-if="!need && students.length" class="notice-line success">
            <CheckCircle2/> 現有學生均已領齊。新生分班或有人退回後，重新整理可查看待補名單。
          </div>

          <div v-if="!students.length" class="message"><UsersRound/>班內尚無學生，完成分班後請重新整理。</div>
          <template v-else>
            <div class="line tools">
              <label class="lookup">
                <Search/><input v-model="query" type="search" placeholder="姓名或學生代號" aria-label="搜尋領用名冊"/>
              </label>
              <label class="line"><input v-model="pendingOnly" type="checkbox"/>只看待領 {{pending.length}} 人</label>
              <div class="spacer"></div>
              <button class="link" :disabled="!pending.length" @click="exportSheet">
                <Download/>{{selected.length ? '匯出已選簽收表' : '匯出待領簽收表'}}
              </button>
            </div>
            <div class="pupil-list">
              <table aria-label="班級領用名冊">
                <thead><tr>
                  <th v-if="canMoveStock" class="box"><input type="checkbox" aria-label="全選目前顯示的待領學生"
                    :checked="!!eligible.length && marked===eligible.length" :indeterminate="marked>0 && marked<eligible.length"
                    :disabled="!eligible.length || locked" @change="toggleAll($event.target.checked)"/></th>
                  <th>學生</th><th>已領</th><th>待領</th><th>領用狀態</th>
                </tr></thead>
                <tbody>
                  <tr v-for="row in displayed" :key="row.student" :class="{checked:selection.has(row.student)}">
                    <td v-if="canMoveStock" class="box"><input v-model="chosen" :value="row.student" type="checkbox"
                      :aria-label="'勾選 '+row.student+' '+row.name" :disabled="!row.pending || locked"/></td>
                    <td><b>{{row.name || row.student}}</b><small v-if="row.name && row.name!==row.student">{{row.student}}</small></td>
                    <td>{{row.issued}}</td>
                    <td :class="{'to-issue':row.pending}">{{row.pending}}</td>
                    <td><span :class="['badge', {fulfilled:!row.pending}]">{{row.pending ? (row.issued ? '待補發' : '待領') : '已領齊'}}</span>
                      <small v-if="row.other_classes?.length">曾於 {{row.other_classes.join('、')}} 領取</small></td>
                  </tr>
                </tbody>
              </table>
              <div class="message" v-if="!displayed.length">沒有符合條件的學生。</div>
            </div>
            <div v-if="canMoveStock" class="line split commit">
              <div>
                <div class="line"><b>已選 {{selected.length}} 人 · {{total}} {{item.unit}}</b>
                  <button class="link" v-if="selected.length" @click="chosen=[]">清空</button>
                </div>
                <p v-if="total>item.quantity" class="warn">超出現有庫存 {{total-item.quantity}} {{item.unit}}，請減少勾選人數。</p>
                <p v-if="selected.length>marked" class="warn">含篩選以外的 {{selected.length-marked}} 人。</p>
                <p v-if="!selected.length && need" class="muted">勾選實際領取的學生，每人按尚欠數量發足。</p>
              </div>
              <button class="btn primary" :disabled="!canIssue" @click="open('issue')"><PackageOpen/>發放給已選學生</button>
            </div>
          </template>
        </template>
      </section>
      <section v-else class="paper message">
        <ClipboardList/>
        <h3>{{itemId ? '此班未有這項備書計畫' : '為班級準備教材'}}</h3>
        <p>按班級設定每人領用量，系統會從教務名冊扣除已領的同版數量。</p>
        <button v-if="canPlan && available.length" class="btn primary" :disabled="locked" @click="open('add')">加入備書清單</button>
      </section>
    </div>

    <BaseDialog v-if="dialog" :title="titles[dialog]" :saving="saving" :error="error" @close="dialog=''" @submit="submit">
      <div class="review">
        <b>{{className}}</b>
        <div v-if="dialog!=='add'">{{title(draft)}} · {{draft.code}}</div>
      </div>
      <template v-if="dialog==='issue'">
        <p>本次發放給 <b>{{selected.length}} 人</b>，合計扣減 <b>{{total}} {{item.unit}}</b>。完成後餘 {{item.quantity-total}} {{item.unit}}。</p>
        <ul class="recipients">
          <li v-for="s in selected" :key="s.student" class="line split">
            <span>{{s.name}}　{{s.student}}</span><b>{{s.pending}} {{item.unit}}</b>
          </li>
        </ul>
        <label>發放備註<textarea v-model="note" maxlength="1000" rows="2" placeholder="選填，可記錄簽收單號或代領人"/></label>
        <ExtraFields v-model="pairs" :records="db.moves" movement/>
        <p class="muted">請核對實領名單與數量，確認後逐人記錄出庫。</p>
      </template>
      <p v-else-if="dialog==='remove'">移除後不再計算這個班的待發數量。已有領用流水和庫存保持不變。</p>
      <template v-else>
        <label v-if="dialog==='add'">教材、試卷或教學資料
          <select v-model="draftId" required>
            <option v-for="x in available" :key="x.id" :value="x.id">{{x.code}} · {{title(x)}} · 庫存 {{x.quantity}} {{x.unit}}</option>
          </select>
        </label>
        <label>每人領用量（{{draft.unit}}）<input v-model.number="perStudent" type="number" min="1" max="1000" step="1" required/></label>
        <p class="muted">先建立需求，確認發放時才扣庫存。轉班前領取的同版物品一併計算，調低用量不會自動退庫。</p>
      </template>
      <template #footer>
        <button type="button" class="btn" @click="dialog=''">取消</button>
        <button type="submit" class="btn primary" :class="{redbtn:dialog==='remove'}" :disabled="locked">
          {{saving ? '正在儲存…' : buttons[dialog]}}
        </button>
      </template>
    </BaseDialog>
  </div>
</template>

<style scoped>
.dispatch {display:grid;grid-template-columns:minmax(0,1fr);gap:15px;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.line {display:flex;flex-wrap:wrap;align-items:center;gap:9px}
.split {justify-content:space-between}
.muted,.fine,.subdued,small {color:var(--text-muted);font-size:13px}
.link {min-height:32px;font-size:13px;color:var(--brand);font-weight:600;gap:5px}
.link:hover:not(:disabled) {text-decoration:underline}
.link svg {width:15px;height:15px}
.link.subdued {color:var(--text-muted);font-weight:400}
.group-picker label {font-weight:600;min-width:0}
.group-picker select,.lookup {border:1px solid var(--border-strong);border-radius:var(--radius-md);background:white;height:38px;font-size:13px;padding:0 11px;max-width:100%;min-width:0}
.group-picker select {font-weight:600;width:clamp(200px,24vw,360px)}
.group-picker svg,.section-title svg {color:var(--brand)}
.group-picker .btn {color:var(--brand)}
.workspace-grid {display:grid;grid-template-columns:minmax(268px,28%) minmax(0,1fr);align-items:start;gap:16px}
.dispatch .paper {overflow:hidden;padding:0}
.section-title {padding:16px 18px;border-bottom:1px solid var(--border-subtle)}
.section-title h3 {font-size:16px}
.count {background:var(--bg-muted);color:var(--text-secondary);font-size:12px;padding:1px 8px;border-radius:10px}
.plan-list,.pupil-list,.recipients {overflow:auto;scrollbar-width:thin}
.plan-list {max-height:68vh}
.plan-card {display:grid;grid-template-columns:minmax(0,1fr);width:100%;padding:15px 18px;gap:7px;text-align:left;white-space:normal}
.plan-card+.plan-card,.commit {border-top:1px solid var(--border-subtle)}
.plan-card:hover {background:var(--bg-subtle)}
.plan-card[aria-pressed=true] {background:var(--brand-bg);box-shadow:inset 3px 0 var(--brand)}
.plan-card:focus-visible {outline-offset:-4px}
.plan-card small {font-size:12px}
.plan-card strong {font-size:15px}
.meter {display:block;border-radius:6px;height:5px;background:#dfe6f2;overflow:hidden;margin-top:4px}
.meter span {display:block;height:100%;background:var(--accent-alt);border-radius:inherit}
.fine {margin:16px 18px}
.done {color:var(--success)}
.warn {color:var(--warning)}
.heading {padding:19px 20px 14px}
.heading-copy {min-width:0;flex:1 1 210px}
.heading-copy .link {white-space:normal;text-align:left;min-width:0}
.heading-copy h2 {font-size:19px}
.totals {display:grid;grid-template-columns:repeat(4,minmax(0,1fr));margin:0 20px;padding:13px 6px;border-radius:10px;background:var(--bg-subtle)}
.totals span {font-size:13px;text-align:center;color:var(--text-secondary)}
.totals span+span {border-left:1px solid var(--border-subtle)}
.totals strong {display:block;font-size:21px;color:var(--text-heading)}
.totals span.to-issue,.to-issue strong,.to-issue {color:var(--brand);font-weight:650}
.totals span.warn,.warn strong {color:var(--warning)}
.totals small {font-weight:400}
.notice-line {display:flex;align-items:center;gap:8px;padding:11px 13px;margin:12px 20px 0;border-radius:9px;font-size:13px}
.shortage {color:var(--warning);background:var(--warning-bg)}
.shortage .link {margin-left:auto;color:inherit}
.success {color:var(--success);background:var(--success-bg)}
.heading .notice-line {margin:10px 0 0}
.tools {padding:14px 20px;gap:8px 15px;font-size:13px}
.lookup {display:flex;align-items:center;gap:6px;color:var(--text-muted);width:210px}
.lookup:focus-within {outline:2px solid var(--focus-ring)}
.lookup input {padding:0;width:100%;min-width:0;background:none;border:none;outline:none;font-size:13px}
input[type=checkbox] {accent-color:var(--brand);width:16px;height:16px;cursor:pointer;margin:0;vertical-align:middle}
input[type=checkbox]:disabled {cursor:default}
.pupil-list {max-height:clamp(260px,38vh,525px);border-top:1px solid var(--border-subtle)}
table {font-size:13px}
th,td {text-align:left;padding:10px 13px;border-bottom:1px solid var(--border-subtle)}
th {position:sticky;top:0;background:var(--bg-subtle);z-index:1;font-weight:600;color:var(--text-secondary);white-space:nowrap}
th:first-child,td:first-child {padding-left:20px}
.box {width:30px;padding-right:3px}
td small {display:block;font-size:12px;line-height:1.5}
td:nth-last-child(4) {width:39%}
td:last-child {width:31%}
tr:hover {background:var(--bg-subtle)}
tr.checked {background:var(--brand-bg)}
.badge {display:inline-block;border-radius:6px;padding:2px 8px;background:var(--warning-bg);color:var(--warning);font-size:12px;white-space:nowrap}
.fulfilled {color:var(--success);background:var(--success-bg)}
.commit {padding:14px 20px}
.commit p {font-size:12px}
.message,.dispatch .paper.message {display:grid;place-items:center;text-align:center;gap:10px;padding:42px 20px;color:var(--text-secondary)}
.message svg {color:var(--accent);width:30px;height:30px}
.review {background:var(--brand-bg);color:var(--info);border-radius:9px;padding:12px 14px;overflow-wrap:anywhere}
.recipients {list-style:none;padding:0;margin:0;max-height:28vh;border:1px solid var(--border-subtle);border-radius:8px;min-height:92px}
.recipients li {padding:8px 12px;overflow-wrap:anywhere;font-size:13px}
.recipients li+li {border-top:1px solid var(--border-subtle)}
.recipients li span {min-width:0;flex:1}
@media (max-width:1060px) {
  .workspace-grid {grid-template-columns:minmax(0,1fr)}
  .plan-list {display:flex;scroll-snap-type:x proximity}
  .plan-card {flex:1 0 min(245px,88%);scroll-snap-align:start;padding:13px 16px}
  .plan-card+.plan-card {border-top:none;border-left:1px solid var(--border-subtle)}
  .plan-card[aria-pressed=true] {box-shadow:inset 0 -3px var(--brand)}
  .section-title {padding:12px 16px}
}
@media (max-width:600px) {
  .group-picker {gap:6px}
  .group-picker label {width:100%;font-size:13px}
  .group-picker select {flex:1}
  .heading,.tools,.commit {padding:13px}
  .totals {margin:0 12px;padding:10px 2px}
  .totals span,.totals small {font-size:12px}
  .totals strong {font-size:18px}
  .lookup,.commit .btn {width:100%}
  .notice-line {margin:10px 12px 0;flex-wrap:wrap}
  .shortage .link {margin:0}
  th,td {padding:8px 5px}
  th:first-child,td:first-child {padding-left:12px}
  .box {width:25px}
  td:nth-last-child(4) {width:auto}
  td:last-child {width:28%}
  .tools {gap:5px 8px}
  .plan-card {gap:4px}
}
</style>
