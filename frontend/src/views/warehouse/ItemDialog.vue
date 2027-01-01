<script setup>
import { reactive, ref, computed } from 'vue';
import ExtraFields from './ExtraFields.vue';
import BaseDialog from '../../components/layout/BaseDialog.vue';
import { kinds, units, customValues } from './stock.js';

const p = defineProps({ api:Function, db:Object, item:Object, kind:String, room:String });
const emit = defineEmits(['saved','close']);
const saving = ref(false), error = ref('');
const f = reactive({
  kind:p.kind||'book',code:'',title:'',edition:'',unit:units[p.kind]||'本',subject:'',location:'',
  room:p.room||'',minimum:0,note:'',...p.item,
});
const pairs = ref(Object.entries(p.item?.extra||{}).map(([key,value])=>({key,value})));
const device = computed(()=>f.kind==='device');
const locations = [...new Set(p.db.items.map(x=>x.location).filter(Boolean))];
function setKind() {
  f.unit = units[f.kind];
  f.minimum = 0;
  f.room = '';
}
async function save() {
  if (saving.value) return;
  saving.value = true;
  error.value = '';
  try {
    const {id,version,kind,code,title,edition,unit,subject,location,room,minimum,note} = f;
    const result = await p.api('warehouse/items','POST',{id,version,kind,code,title,edition,unit,
      subject,location,room,minimum,note,extra:customValues(pairs.value)});
    emit('saved',result.id,p.item?'物品資料已更新':p.db.can_move_stock?'已建檔，可入庫或上傳附件':'已建檔，可上傳附件。實物入庫請交倉管辦理。');
  } catch (e) { error.value=e.message; }
  finally { saving.value=false; }
}
</script>
<template>
  <BaseDialog :title="item?'編輯物品':'新增物品'" :error="error" :saving="saving" @submit="save" @close="emit('close')"
    style="width:min(690px,calc(100vw - 24px))">
    <div class="iform">
      <label>類別<select v-model="f.kind" @change="setKind" :disabled="!!item">
        <option v-for="(label,key) in kinds" :key="key" :value="key">{{label}}</option>
      </select></label>
      <label>物品編號<input v-model="f.code" required :readonly="!!item" maxlength="120" :placeholder="device?'每台設備使用唯一編號':'同版教材共用一個編號'"/></label>
      <label>物品名稱<input v-model="f.title" required maxlength="120" placeholder="例如 中考數學精練"/></label>
      <label>{{device?'型號':'版次'}}<input v-model="f.edition" maxlength="120" :placeholder="device?'設備型號':'例如 2027 春季版'"/></label>
      <label v-if="device">關聯教室<select v-model="f.room">
        <option value="">未指定</option><option v-for="roomName in db.rooms" :key="roomName">{{roomName}}</option>
      </select></label>
      <label v-else>科目<input v-model="f.subject" maxlength="120" list="wh-subject" placeholder="可另填跨科主題"/></label>
      <label>庫位<input v-model="f.location" maxlength="120" list="wh-location" placeholder="例如 主庫 A-03"/></label>
      <datalist id="wh-subject"><option v-for="s in db.subjects" :key="s">{{s}}</option></datalist>
      <datalist id="wh-location"><option v-for="s in locations" :key="s">{{s}}</option></datalist>
      <label>單位<input v-model="f.unit" required maxlength="120" :readonly="device"/></label>
      <label>安全庫存<input v-model="f.minimum" type="number" required min="0" :max="device?1:undefined" step="1"/></label>
    </div>
    <p class="helper">{{item?'已有流水、附件或備書計畫時會保留原版次與單位。換版請另建檔。':'先建檔再入庫，純電子資料可直接上傳附件。'}}安全庫存填 0 可關閉提醒。</p>
    <ExtraFields v-model="pairs" :records="db.items"/>
    <label>內部備註<textarea v-model="f.note" maxlength="1000" rows="2" placeholder="可留空，教師資源頁不會顯示"/></label>
    <template #footer>
      <button type="button" class="btn" @click="emit('close')">取消</button>
      <button class="btn primary">{{saving?'儲存中…':item?'儲存修改':'建立檔案'}}</button>
    </template>
  </BaseDialog>
</template>
<style scoped>
.iform {display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:13px 16px}
.iform label {min-width:0}
.iform input[readonly] {background:var(--bg-subtle);color:var(--text-secondary)}
.helper {font-size:13px;line-height:1.6;margin:0;color:var(--text-secondary)}
@media(max-width:510px){.iform{grid-template-columns:minmax(0,1fr);gap:10px}}
</style>
