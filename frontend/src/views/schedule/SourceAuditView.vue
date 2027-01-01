<script setup>
import { computed, ref, watch } from 'vue';
import { FileSpreadsheet } from 'lucide-vue-next';
import { time, weekday } from '../../utils/date.js';
import { sourceKeys } from '../../utils/schedule.js';
import PageTemplate from '../../components/layout/PageTemplate.vue';
import DataToolbar from '../../components/layout/DataToolbar.vue';
import DataTableCard from '../../components/layout/DataTableCard.vue';
import EmptyState from '../../components/layout/EmptyState.vue';
import { RefreshCw } from 'lucide-vue-next';
import PageTabs from '../../components/layout/PageTabs.vue';

const props = defineProps({ src: Object, tab: String, busy: Boolean });
const emit = defineEmits(['refresh', 'tab', 'dialog']);
const sourceTab = computed(() => sourceKeys[props.tab]);
const search = ref('');
const items = computed(() =>
  Object.entries(sourceKeys).map(([key, label]) => ({ key, label, count: props.src[key]?.length || 0 })),
);
watch(
  () => props.tab,
  () => {
    search.value = '';
  },
);
// Serialise each record once per source change, independent of typing.
const index = computed(() =>
  (props.src[props.tab] || []).map((row) => ({ row, text: JSON.stringify(row).toLowerCase() })),
);
const sourceRows = computed(() => {
  const needle = search.value.trim().toLowerCase();
  return index.value.filter((item) => item.text.includes(needle)).map((item) => item.row);
});
</script>
<template>
  <PageTemplate
    title="匯入核對"
    :description="
      '共 ' +
      src.sheets.length +
      ' 張工作表，初次匯入時排入 ' +
      (src.placed || 0) +
      ' 節基礎課，另保留 ' +
      src.changes.length +
      ' 筆個別調課差異供核對。'
    "
  >
    <template #subtabs
      ><PageTabs :items="items" :model-value="tab" @update:model-value="emit('tab', $event)"
    /></template>
    <DataToolbar :key="tab" v-model:search="search" placeholder="搜尋來源或內容" :count="sourceRows.length"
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
    <p class="muted" v-if="sourceTab === '原表對照'">
      教師和個人頁的可辨識時段，僅供交叉比對，不重複加入班表。
    </p>
    <p class="muted" v-else-if="sourceTab === '個人調課'">
      下表列出個人課表（A03）與原班課表（A02）的差異。請先核對學生身分和參課名單，再從原課安排個別調課。
    </p>
    <p class="muted" v-else-if="sourceTab === '核對提示'">
      以下是初次讀取原檔時的記錄，已修正的試排不會改寫原始提示。
    </p>
    <p class="muted" v-else-if="sourceTab === '待排課次'">
      下列課次和已排時段衝突，尚未寫入課表。請核對原表後調整時間或資源，再儲存。
    </p>

    <DataTableCard :empty="!sourceRows.length" sticky-first-col
      ><template #empty
        ><EmptyState :icon="FileSpreadsheet" :title="search ? '沒有相符的記錄' : '目前沒有' + sourceTab"
      /></template>
      <table class="records">
        <thead>
          <tr v-if="sourceTab === '工作表'">
            <th>編號</th>
            <th>工作簿</th>
            <th>類別</th>
            <th>隱藏行</th>
            <th>合併區</th>
            <th>識別結果</th>
          </tr>
          <tr v-else-if="sourceTab === '待排課次'">
            <th>來源</th>
            <th>班級與科目</th>
            <th>時段</th>
            <th>衝突原因</th>
            <th>操作</th>
          </tr>
          <tr v-else-if="sourceTab === '核對提示'">
            <th>頁序與座標</th>
            <th>原檔記錄</th>
          </tr>
          <tr v-else>
            <th>來源</th>
            <th>星期</th>
            <th>時段</th>
            <th>科目</th>
            <th>教師</th>
            <th>備註／教室</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in sourceRows">
            <template v-if="sourceTab === '工作表'"
              ><td>{{ r.code }}</td>
              <td>{{ r.book }}</td>
              <td>{{ r.category }}</td>
              <td>{{ r.hidden.join('、') || '—' }}</td>
              <td>{{ r.merges }}</td>
              <td>{{ r.remark }}</td></template
            >
            <template v-else-if="sourceTab === '待排課次'"
              ><td>{{ r.data.source }}</td>
              <td>{{ r.data.group }} · {{ r.data.subject }}</td>
              <td>{{ r.data.date }}<br />{{ time(r.data) }}</td>
              <td class="warn">{{ r.reason }}</td>
              <td><button class="btn" @click="emit('dialog', 'resolve', r)">調整排課</button></td></template
            >
            <template v-else-if="sourceTab === '核對提示'"
              ><td>{{ r.source }}</td>
              <td>{{ r.reason }}</td></template
            >
            <template v-else
              ><td>{{ r.source }}</td>
              <td>週{{ weekday[r.day - 1] }}</td>
              <td>{{ time(r) }}</td>
              <td>{{ r.subject }}</td>
              <td>{{ r.teacher || '—' }}</td>
              <td>{{ [r.note, r.room].filter(Boolean).join(' · ') || '—' }}</td></template
            >
          </tr>
        </tbody>
      </table>
    </DataTableCard></PageTemplate
  >
</template>
