<script setup>
import { Plus, X } from 'lucide-vue-next';
import { useId, computed } from 'vue';

const pairs = defineModel({type:Array, required:true});
const p = defineProps({ records:Array, movement:Boolean });
const listId = useId();
const customKeys = computed(()=>[...new Set((p.records||[]).flatMap(x=>Object.keys(x.extra||{})))]);
function change(i,values) {
  pairs.value=pairs.value.map((row,index)=>i===index?{...row,...values}:row);
}
</script>
<template>
  <div class="custom">
    <div class="row">
      <strong>{{movement?'本單自訂欄位':'物品自訂欄位'}}</strong>
      <button type="button" class="btn" @click="pairs=[...pairs,{key:'',value:''}]" :disabled="pairs.length>=40"><Plus/>新增欄位</button>
    </div>
    <p v-if="!pairs.length">{{movement?'選填，例如採購單號、簽收人、預計歸還日。':'可補充出版社、採購批次、保養期限或其他日後需要的資料。'}}</p>
    <datalist :id="listId"><option v-for="s in customKeys" :key="s">{{s}}</option></datalist>
    <div v-for="(pair,i) in pairs" :key="i" class="pair">
      <input :value="pair.key" @input="change(i,{key:$event.target.value})" :aria-label="'欄位名稱 '+(i+1)"
        maxlength="60" :list="listId" placeholder="欄位名稱"/>
      <input :value="pair.value" @input="change(i,{value:$event.target.value})" :aria-label="'欄位內容 '+(i+1)" maxlength="500" placeholder="內容可稍後補上"/>
      <button type="button" :aria-label="'移除欄位 '+(i+1)" class="bare" @click="pairs=pairs.filter((x,n)=>n!==i)"><X/></button>
    </div>
  </div>
</template>
<style scoped>
.custom {background:var(--bg-subtle);border-radius:12px;padding:13px;display:grid;gap:10px}
.row {display:flex;align-items:center;justify-content:space-between;font-size:14px}
.row .btn {font-size:13px;height:32px}
p {font-size:13px;line-height:1.6;margin:0;color:var(--text-secondary)}
.pair {display:grid;grid-template-columns:minmax(0,2fr) minmax(0,3fr) auto;gap:7px;align-items:center}
.pair .bare {width:25px}
@media(max-width:510px){.custom{padding:10px}.pair{gap:5px}.pair input{padding:8px 6px}}
</style>
