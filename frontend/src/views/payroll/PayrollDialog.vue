<script setup>
import { computed, reactive, ref } from 'vue';
import { Calculator, CircleAlert, LockKeyhole } from 'lucide-vue-next';
import BaseDialog from '../../components/layout/BaseDialog.vue';
import { money, net, qty, units, fixed, payItems, suggestedPay, differences, statuses } from './payrollMath.js';

const props = defineProps({
  api: Function, row: Object, action: String, month: String,
  profiles: Map, sources: Map, addable: Array, generatable: Array, adjustments: Array,
});
const emit = defineEmits(['close', 'saved']);
const titles = {
  view: '工資明細', generate: '生成月度工資草稿', profile: '設定薪資檔案',
  save: props.row.id ? '編輯工資草稿' : '新增工資草稿',
  submit: '提交覆核', approve: '核准並鎖定', reject: '退回草稿', paid: '登記發薪', adjust: '跨月調整',
};
const verbs = { profile: '儲存檔案', generate: '生成草稿', save: '儲存草稿', adjust: '建立調整單' };
const editing = ['save', 'profile'].includes(props.action);
const [year, m] = props.month.split('-').map(Number);
const nextMonth = new Date(Date.UTC(year, m, 1)).toISOString().slice(0, 7);
const form = reactive({ note: '', proof: '', month: nextMonth, amount: '' });
const error = ref(''), busy = ref(false), stale = ref(false);
const confirmDiscard = ref(false);
const source = computed(() => props.sources.get(form.teacher || props.row.teacher));
const profile = computed(() => props.profiles.get(form.teacher || props.row.teacher));
const issues = computed(() => differences(editing ? form : props.row, source.value));
const total = computed(() => net(form));
const estimate = computed(() => suggestedPay(form.qty, profile.value?.rate));
const adjustments = computed(() => props.adjustments.filter(
  (x) => x.slip_id === props.row.id || x.origin_id === props.row.id,
));
const time = (v) => v?.slice(0, 16).replace('T', ' ');
const showNotes = ['approve','reject','adjust'].includes(props.action);
const blocked = computed(() => props.action === 'generate' && !props.generatable.length ||
  props.action === 'submit' && ((issues.value.length && !props.row.note) || units(props.row.total) < 0n));

function loadProfile() {
  for (const field of Object.keys(fixed)) form[field] = profile.value?.[field] ?? '0';
}
function loadTeaching() {
  form.qty = source.value?.qty ?? '0';
  form.pay = source.value?.pay ?? '0';
}
function setTeacher(teacher) {
  form.teacher = teacher;
  form.version = props.row.version || 0;
  loadProfile();
  if (props.action === 'save') {
    loadTeaching();
    form.adjustment = props.row.adjustment || '0';
    form.expected = props.row.expected ?? '';
    if (props.row.id) {
      for (const field of [...Object.keys(fixed), 'qty', 'pay']) form[field] = props.row[field];
    }
  } else form.rate = props.row.rate ?? '0';
  form.note = props.row.note || '';
}
if (editing) setTeacher(props.row.teacher || props.addable[0]);
const stateText = () => JSON.stringify(form);
let initial = stateText();
function selectTeacher(event) {
  if (initial !== stateText() && !window.confirm('切換教師將清除這張未儲存的草稿，是否繼續？')) {
    event.target.value = form.teacher;
    return;
  }
  setTeacher(event.target.value);
  initial = stateText();
}
function close() {
  if (busy.value) return;
  if (stale.value && initial !== stateText()) {
    confirmDiscard.value = true;
    return;
  }
  if (initial === stateText() || window.confirm('放棄尚未儲存的修改？')) emit('close', stale.value);
}
function payload() {
  const { action, row, month } = props;
  const values = { teacher: form.teacher, version: form.version, note: form.note };
  if (editing) for (const field of Object.keys(fixed)) values[field] = form[field];
  if (action === 'generate') return { month };
  if (action === 'save') return {
    month, rows: [{ ...values, pay: form.pay, qty: form.qty, expected: form.expected || null }],
  };
  if (action === 'profile') return { ...values, rate: form.rate };
  const data = { id: row.id, version: row.version };
  if (action === 'paid') data.proof = form.proof;
  if (showNotes) data.note = form.note;
  if (action === 'adjust') Object.assign(data, { amount: form.amount, month: form.month });
  return data;
}
async function save() {
  if (props.action === 'view' || busy.value || stale.value || blocked.value) return;
  if (props.action === 'save' && !total.value) {
    error.value = '請檢查所有金額，最多兩位小數。';
    return;
  }
  error.value = '';
  busy.value = true;
  try {
    const result = await props.api('payroll/' + props.action, 'POST', payload());
    const message = {
      generate: '已生成 ' + result.count + ' 張工資草稿', save: '工資草稿已儲存', profile: '薪資檔案已儲存',
      submit: '已送交另一位主管覆核', approve: '工資已核准並鎖定', reject: '已退回草稿',
      paid: '發薪憑證已登記', adjust: '調整金額已計入 ' + form.month + ' 工資草稿',
    };
    emit('saved', message[props.action]);
  } catch (e) {
    stale.value = !!e.conflicts?.some((conflict) => conflict.kind === 'payroll_stale');
    error.value = stale.value
      ? e.message + '本次未儲存。請保留需要的輸入，關閉後核對最新記錄。'
      : e.message;
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <BaseDialog class="salary-dialog" :title="titles[action]" :saving="busy" :error="error" @close="close" @submit="save">
    <template v-if="action === 'generate'">
      <div class="summary"><b>{{ month }}</b> · 可生成 {{ generatable.length }} 張草稿</div>
      <template v-if="generatable.length">
        <p>從薪資檔案填入固定項，課時和課酬取自本月已核定記錄。已有工資單的教師將自動跳過。</p>
        <div class="teacher-list">
          <div v-for="name in generatable" :key="name">
            <b>{{ name }}</b>
            <small>{{ profiles.has(name) ? '已建檔' : '未建檔，固定項為 0' }}</small>
            <small>課酬 ¥ {{ money(sources.get(name)?.pay ?? 0) }}</small>
          </div>
        </div>
        <small>生成後請核對每位教師的課酬及差異。此操作不會發薪或新增課酬流水。</small>
      </template>
      <p v-else>本月沒有可生成的工資單。請先建立薪資檔案、覆核實授，或使用「新增工資」逐人填寫。</p>
    </template>
    <template v-else-if="editing">
      <label v-if="action === 'save' && !row.id">教師 · {{ month }}
        <select :value="form.teacher" @change="selectTeacher" required>
          <option v-for="name in addable" :key="name" :value="name">{{ name }}</option>
        </select>
      </label>
      <div v-else class="summary"><strong>{{ row.teacher }}</strong>
        <span v-if="action === 'save'">{{ month }} · {{ row.source }}{{ row.source_id ? ' #' + row.source_id : '' }}</span>
        <span v-else>固定月薪項目 · 元</span>
      </div>
      <div v-if="row.decision" class="notice">退回原因 · {{ row.decision }}</div>
      <div v-if="action === 'save' && profile" class="line">
        <b>每月固定項（元）</b>
        <button class="text" type="button" @click="loadProfile">套用薪資檔案</button>
      </div>
      <div class="fields">
        <label v-for="(name,k) in fixed" :key="k">{{ name }}
          <input v-model.trim="form[k]" inputmode="decimal" required maxlength="15" autocomplete="off" />
        </label>
      </div>
      <template v-if="action === 'save'">
        <div class="line">
          <b>已核定 {{ qty(source?.qty ?? 0) }} 課時 · ¥ {{ money(source?.pay ?? 0) }}</b>
          <button v-if="source" class="text" type="button" @click="loadTeaching">套用核定值</button>
        </div>
        <div class="fields">
          <label>課時<input v-model.trim="form.qty" required inputmode="decimal" maxlength="13" /></label>
          <label>課酬（元）<input v-model.trim="form.pay" required inputmode="decimal" maxlength="15" /></label>
        </div>
        <div v-if="Number(profile?.rate) > 0" class="line estimate">
          <span><Calculator /> 單價 ¥ {{ money(profile.rate) }} · 試算 ¥ {{ money(estimate) }}</span>
          <button class="text" type="button" :disabled="!estimate" @click="form.pay = estimate">套用試算</button>
        </div>
        <div class="fields">
          <label>原表實發（選填）<input v-model.trim="form.expected" maxlength="15" placeholder="僅用於比對" inputmode="decimal" /></label>
          <label>跨月調整<input :value="money(form.adjustment)" disabled /></label>
        </div>
        <div class="summary">
          <b>實發試算</b><strong>¥ {{ money(total) }}</strong>
        </div>
        <small v-if="total && units(total) < 0n" class="danger">實發為負數，只能暫存草稿。</small>
        <div v-if="issues.length" class="notice"><CircleAlert /> {{ issues.join(' · ') }}，送審前須填寫說明。</div>
      </template>
      <template v-else>
        <label>通用課時單價（元）<input v-model.trim="form.rate" inputmode="decimal" maxlength="15" required /></label>
        <small>單價只用於編輯工資時試算，不會改變已核定的實授課酬。無固定單價時填 0。</small>
      </template>
      <label>{{ action === 'profile' ? '備註' : '差異說明或備註' }}
        <textarea rows="2" v-model.trim="form.note" maxlength="500"></textarea>
      </label>
    </template>
    <template v-else>
      <div class="summary"><strong>{{ row.teacher }}</strong><span>{{ month }} · {{ statuses[row.status] }}</span></div>
      <div class="line"><span>工資單 #{{ row.id }} · {{ row.source }}{{ row.source_id ? ' #' + row.source_id : '' }}</span><span>{{ qty(row.qty) }} 課時</span></div>
      <div class="fields totals">
        <div v-for="(name,key) in payItems" :key="key" class="line"><span>{{ name }}</span><b>{{ money(row[key]) }}</b></div>
      </div>
      <div class="summary"><b>實發合計</b><strong>¥ {{ money(row.total) }}</strong></div>
      <div class="reference">
        <div>已核定 · {{ qty(source?.qty ?? 0) }} 課時，課酬 ¥ {{ money(source?.pay ?? 0) }}</div>
        <div v-if="row.expected != null">原表實發 · ¥ {{ money(row.expected) }}</div>
        <div v-if="issues.length" class="warn">{{ issues.join(' · ') }}</div>
        <div v-if="row.note">差異說明或備註 · {{ row.note }}</div>
        <div v-if="row.submitted_by">送審 · {{ row.submitted_by }}　{{ time(row.submitted_at) }}</div>
        <div v-if="row.reviewed_by">覆核 · {{ row.reviewed_by }}　{{ time(row.reviewed_at) }}　{{ row.decision }}</div>
        <div v-if="row.paid_at">發薪 · {{ row.paid_by }}　{{ time(row.paid_at) }}　憑證 {{ row.proof }}</div>
      </div>
      <div v-if="adjustments.length" class="reference">
        <b>關聯調整單</b>
        <div v-for="a in adjustments" :key="a.id">
          #{{ a.id }} · {{ a.origin_month }} → {{ a.month }} · ¥ {{ money(a.amount) }} · {{ a.note }}（{{ a.operator }}）
        </div>
      </div>
      <template v-if="action === 'adjust'">
        <div class="fields">
          <label>調整月份<input type="month" v-model="form.month" :min="nextMonth" max="2099-12" required /></label>
          <label>調整金額（元）<input v-model.trim="form.amount" required maxlength="16" placeholder="補發填正，扣回填負" /></label>
        </div>
        <small>原單維持鎖定。調整計入後續月份的草稿，無草稿時會自動建立。</small>
      </template>
      <template v-else-if="action === 'paid'">
        <label>發薪憑證號<input v-model.trim="form.proof" required maxlength="120" placeholder="請填寫實際發薪憑證號" /></label>
        <div class="notice">請先確認已線下發薪。此處只登記憑證，不會轉帳。</div>
      </template>
      <div v-else-if="action === 'submit'" :class="blocked ? 'notice' : 'reference'">
        {{ blocked ? '請先編輯草稿，補齊差異說明並確保實發金額不為負數。' : '提交後須由另一位校長或管理員核准。' }}
      </div>
      <div v-else-if="action === 'approve'" class="notice"><LockKeyhole /> 核准後教師能查看本人工資條。若需更正，須另建跨月調整單。</div>
      <label v-if="showNotes">{{ { approve:'審核意見（選填）', reject:'退回原因', adjust:'調整原因' }[action] }}
        <textarea v-model.trim="form.note" :required="action !== 'approve'" maxlength="500" rows="2"></textarea>
      </label>
    </template>
    <template #footer>
      <template v-if="confirmDiscard">
        <button class="btn" type="button" @click="confirmDiscard = false">保留輸入</button>
        <button class="btn redbtn" type="button" @click="emit('close', true)">放棄輸入並更新</button>
      </template>
      <template v-else>
        <button class="btn" type="button" @click="close">{{ stale ? '關閉並更新' : action === 'view' ? '關閉' : '取消' }}</button>
        <button v-if="action !== 'view'" class="btn primary" :class="{redbtn:action === 'reject'}"
          type="submit" :disabled="busy || stale || blocked">{{ busy ? '處理中…' : verbs[action] || titles[action] }}</button>
      </template>
    </template>
  </BaseDialog>
</template>

<style scoped>
.salary-dialog.base-dialog { width: min(570px, calc(100vw - 24px)); font-variant-numeric: tabular-nums; }
.salary-dialog :deep(.dbody) { gap: 12px; overflow-wrap: anywhere; }
.line, .summary { display: flex; align-items: center; justify-content: space-between; gap: 6px; flex-wrap: wrap; font-size: 13px; }
.line button { padding: 0; }
.fields { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 10px 16px; }
.fields label { min-width: 0; }
.fields input { min-width: 0; }
.summary, .notice, .reference { padding: 10px 12px; background: var(--brand-bg); border-radius: var(--radius-md); }
.summary strong { font-size: 17px; color: var(--brand); }
.totals .line span, small, .estimate { color: var(--text-muted); }
.notice { color: var(--warning); background: var(--warning-bg); font-size: 13px; }
.reference { display: grid; gap: 4px; background: var(--bg-subtle); font-size: 13px; white-space: pre-wrap; }
.teacher-list > div { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; padding: 7px 0; gap: 8px; border-bottom: 1px solid var(--border-subtle); }
@media (max-width: 440px) { .fields { gap: 9px; } .totals { grid-template-columns: 1fr; } }
</style>
