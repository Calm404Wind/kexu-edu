<script setup>
import { computed, ref, watch } from 'vue';
import { ArrowRight, Plus, Layers3 } from 'lucide-vue-next';
import { types } from '../../utils/schedule.js';
import PageTemplate from '../../components/layout/PageTemplate.vue';
import DataToolbar from '../../components/layout/DataToolbar.vue';
import DataTableCard from '../../components/layout/DataTableCard.vue';
import EmptyState from '../../components/layout/EmptyState.vue';
import { RefreshCw } from 'lucide-vue-next';
import PageTabs from '../../components/layout/PageTabs.vue';

const props = defineProps({ db: Object, week: String, which: String, busy: Boolean });
const emit = defineEmits(['refresh', 'tab', 'focus', 'dialog']);
const search = ref('');
const items = computed(() =>
  Object.entries(types).map(([key, label]) => ({ key, label, count: props.db.resources[key]?.length || 0 })),
);
watch(
  () => props.which,
  () => {
    search.value = '';
  },
);
const reslist = computed(() =>
  (props.db.resources[props.which] || []).filter((n) =>
    n.toLowerCase().includes(search.value.trim().toLowerCase()),
  ),
);
const counts = computed(() => {
  const result = new Map();
  for (const lesson of props.db.lessons) {
    for (const key of props.which === 'student' ? lesson.students : [lesson[props.which]]) {
      result.set(key, (result.get(key) || 0) + 1);
    }
  }
  return result;
});
</script>
<template>
  <PageTemplate
    title="基礎資料"
    description="班級預設名單只會套用到之後新增的課次。班級和人員請使用唯一代號。"
  >
    <template #actions
      ><button class="btn primary" :disabled="busy" @click="emit('dialog', 'resource')">
        <Plus />新增{{ types[which] }}
      </button></template
    >
    <template #subtabs
      ><PageTabs :items="items" :model-value="which" @update:model-value="emit('tab', $event)"
    /></template>
    <DataToolbar
      :key="which"
      v-model:search="search"
      :placeholder="'搜尋' + types[which] + '名稱'"
      :count="reslist.length"
      ><template #actions
        ><button
          type="button"
          class="btn icon"
          @click="emit('refresh')"
          title="重新載入"
          aria-label="重新載入"
          :disabled="busy"
        >
          <RefreshCw :class="{ spin: busy }" /></button></template
    ></DataToolbar>
    <DataTableCard sticky-first-col :empty="!reslist.length">
      <template #empty
        ><EmptyState
          :icon="Layers3"
          :title="search ? '沒有相符的資料' : '尚未建立' + types[which]"
          :description="search ? '請更換搜尋關鍵字。' : '可使用上方新增按鈕建立資料。'"
      /></template>
      <table class="records">
        <thead>
          <tr>
            <th>{{ types[which] }}名稱</th>
            <th v-if="which === 'group'">預設名單</th>
            <th>所選週課次（{{ week }} 起）</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="n in reslist" :key="n">
            <td>{{ n }}</td>
            <td v-if="which === 'group'">{{ db.rosters[n]?.length || 0 }} 人</td>
            <td>{{ counts.get(n) || 0 }} 節</td>
            <td>
              <button class="text" v-if="which === 'group'" @click="emit('dialog', 'resource', n)">
                編輯名單
              </button>
              <button v-if="which !== 'subject'" class="text" @click="emit('focus', which, n)">
                查看課表 <ArrowRight /></button
              ><span v-else>可於新增課次時選用</span>
            </td>
          </tr>
        </tbody>
      </table>
    </DataTableCard></PageTemplate
  >
</template>
