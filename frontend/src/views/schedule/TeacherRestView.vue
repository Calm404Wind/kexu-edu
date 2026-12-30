<script setup>
import { Plus, CalendarClock } from 'lucide-vue-next';
import { ref, computed } from 'vue';
import { time } from '../../utils/date.js';
import PageTemplate from '../../components/layout/PageTemplate.vue';
import DataToolbar from '../../components/layout/DataToolbar.vue';
import DataTableCard from '../../components/layout/DataTableCard.vue';
import EmptyState from '../../components/layout/EmptyState.vue';
import { RefreshCw } from 'lucide-vue-next';
import WeekPicker from '../../components/ui/WeekPicker.vue';

const props = defineProps({ db: Object, week: String, requestedWeek: String, busy: Boolean });
const emit = defineEmits(['week', 'dialog', 'refresh']);
const search = ref('');
const rows = computed(() =>
  props.db.rests.filter((r) =>
    [r.teacher, r.reason, r.date].join(' ').toLowerCase().includes(search.value.trim().toLowerCase()),
  ),
);
</script>
<template>
  <PageTemplate title="教師禁排" description="設定休息、會議或請假時段，避免安排同一位教師上課。">
    <template #context><WeekPicker :week="requestedWeek" @week="emit('week', $event)" /></template>
    <template #actions
      ><button class="btn primary" :disabled="busy" @click="emit('dialog', 'rest')">
        <Plus />新增禁排
      </button></template
    >
    <DataToolbar v-model:search="search" placeholder="搜尋教師、日期或原因" :count="rows.length"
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
    <DataTableCard :empty="!rows.length" sticky-first-col>
      <template #empty
        ><EmptyState
          :icon="CalendarClock"
          :title="search ? '沒有相符的禁排記錄' : '本週尚未設定禁排'"
          :description="search ? '請更換搜尋條件。' : '請確認教師休息、會議或請假的起訖時間，再設定禁排。'"
      /></template>
      <table class="records">
        <thead>
          <tr>
            <th>教師</th>
            <th>日期</th>
            <th>時段</th>
            <th>原因</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="x in rows" :key="x.id">
            <td>{{ x.teacher }}</td>
            <td>{{ x.date }}</td>
            <td>{{ time(x) }}</td>
            <td>{{ x.reason }}</td>
            <td>
              <button class="text" :disabled="busy" @click="emit('dialog', 'unrest', x)">解除禁排</button>
            </td>
          </tr>
        </tbody>
      </table>
    </DataTableCard></PageTemplate
  >
</template>
