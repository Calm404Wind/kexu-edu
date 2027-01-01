<script setup>
import { computed, ref } from 'vue';
import { ArrowRight } from 'lucide-vue-next';
import BaseDialog from '../../components/layout/BaseDialog.vue';
import { labels, customValues } from './stock.js';
import ExtraFields from './ExtraFields.vue';

const p = defineProps({api:Function,item:Object,kind:String,original:Object,moves:Array});
const pairs = ref([]);
const emit = defineEmits(['saved','close']);
const i = p.item, kind=p.kind;
const qty = ref(kind==='count' ? i.quantity : 1);
const note = ref(''),recipient=ref(''),saving=ref(false),error=ref('');
const taking = ['out','loan'].includes(kind);
const maximum = taking ? i.quantity : p.original ? p.original.remaining : i.kind==='device'?1:undefined;
const preview = computed(()=>kind==='count'?qty.value:i.quantity+(taking?-1:1)*Number(qty.value));
async function save() {
  if (saving.value) return;
  if (kind==='count' && !note.value.trim()) {error.value='請填寫盤點原因。';return;}
  saving.value = true;
  error.value = '';
  try {
    await p.api('warehouse/move','POST',{kind,item_id:i.id,version:i.version,qty:qty.value,
      ref_id:p.original?.id,recipient:recipient.value,note:note.value,extra:customValues(pairs.value)});
    emit('saved',labels[kind]+'已登記');
  } catch(e) {error.value=e.message;}
  finally {saving.value=false;}
}
</script>

<template>
  <BaseDialog :title="labels[kind]" :saving="saving" :error="error" @submit="save" @close="emit('close')">
    <div class="summary">
      <b>{{i.title}}</b>
      <p>{{i.code}} · {{i.edition || i.unit}} · {{i.location || '未指定庫位'}}</p>
      <div>可用庫存 <strong>{{i.quantity}}</strong><ArrowRight/><strong>{{preview===''?'—':preview}}</strong> {{i.unit}}</div>
    </div>
    <div v-if="original" class="source">
      原單 {{original.batch}} · {{original.recipient}} {{original.student}} {{original.class_name}}
      <p>尚可{{labels[kind]}} {{original.remaining}} {{i.unit}}</p>
    </div>
    <label v-if="taking">{{kind==='loan'?'借用人':'領用人或部門'}}<input v-model.trim="recipient" maxlength="120" required autocomplete="off"/></label>
    <p v-if="kind==='out'">發給班級學生時請用「班級發放」，才能記入每位學生的領用紀錄。</p>
    <label>{{kind==='count'?'實盤庫存':labels[kind]+'數量'}}
      <input type="number" v-model="qty" required :min="kind==='count'?0:1" step="1" :max="maximum" :readonly="i.kind==='device' && kind!=='count'"/>
    </label>
    <label>{{kind==='count'?'盤點原因':'備註'}}<textarea maxlength="1000" v-model="note" :required="kind==='count'" rows="2"
      :placeholder="kind==='count'?'請說明本次盤點及差異':'可填寫外部單號、用途或交接說明'"/></label>
    <ExtraFields v-model="pairs" :records="moves" movement/>
    <template #footer>
      <button type="button" class="btn" @click="emit('close')">取消</button>
      <button class="btn primary">{{saving?'儲存中…':'確認'+labels[kind]}}</button>
    </template>
  </BaseDialog>
</template>
<style scoped>
.summary {background:var(--brand-bg);padding:16px;border-radius:12px;overflow-wrap:anywhere}
.summary div {display:flex;align-items:center;gap:9px;color:var(--brand);font-size:14px;margin-top:12px}
.summary strong {font-size:19px}
p,.source {font-size:13px;color:var(--text-secondary);line-height:1.6;overflow-wrap:anywhere;margin:4px 0 0}
</style>
