<script setup>
import { computed, ref } from 'vue';
import { History, RefreshCw } from 'lucide-vue-next';
import PageTemplate from '../../components/layout/PageTemplate.vue';
import DataTableCard from '../../components/layout/DataTableCard.vue';
import DataToolbar from '../../components/layout/DataToolbar.vue';
import EmptyState from '../../components/layout/EmptyState.vue';

const props = defineProps({ logs: { type: Array, default: () => [] }, busy: Boolean });
const emit = defineEmits(['refresh']);
const search = ref('');
const entries = computed(() => {
  const key = search.value.trim().toLowerCase();
  return key
    ? props.logs.filter((r) => [r.stamp, r.action, r.detail].join(' ').toLowerCase().includes(key))
    : props.logs;
});
</script>
<template>
  <PageTemplate title="操作紀錄" description="查閱最近 250 筆操作，核對帳號與資料異動。" :aria-busy="busy">
    <DataToolbar
      v-model:search="search"
      :count="entries.length"
      :disabled="busy"
      placeholder="搜尋時間、動作或內容"
    >
      <template #actions>
        <button class="btn" :disabled="busy" @click="emit('refresh')"><RefreshCw />重新整理</button>
      </template>
    </DataToolbar>
    <DataTableCard :empty="!entries.length" sticky-first-col>
      <template #empty>
        <EmptyState
          :icon="History"
          :title="busy ? '正在讀取操作紀錄…' : search.trim() ? '沒有符合條件的操作' : '暫無操作紀錄'"
          :description="!busy && search.trim() ? '請更換關鍵字或清除搜尋條件。' : ''"
        />
      </template>
      <table class="records" aria-label="最近操作紀錄">
        <thead>
          <tr>
            <th>時間</th>
            <th>動作</th>
            <th>內容</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(r, i) in entries" :key="r.id ?? i">
            <td class="stamp">{{ r.stamp }}</td>
            <td>{{ r.action }}</td>
            <td>{{ r.detail }}</td>
          </tr>
        </tbody>
      </table>
    </DataTableCard>
  </PageTemplate>
</template>

<style scoped>
.stamp {
  width: 15em;
  font-variant-numeric: tabular-nums;
}
@media (max-width: 620px) {
  .stamp {
    width: 9em;
  }
}
</style>
