<script setup>
import { computed, ref, watch } from 'vue';
import { ArrowRight, Search } from 'lucide-vue-next';
import { types } from '../utils/schedule.js';
import { useDebounce } from '../utils/useDebounce.js';
const props = defineProps({ db: Object, week: String, which: String });
const emit = defineEmits(['tab', 'focus', 'dialog']);
const q = ref(''),
  search = useDebounce(q);
watch(
  () => props.which,
  () => {
    q.value = '';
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
  <div class="toolbar">
    <div class="tabs">
      <button v-for="(v, k) in types" :class="{ chosen: which === k }" @click="emit('tab', k)" :key="k">
        {{ v }} {{ db.resources[k]?.length }}
      </button>
    </div>
    <div class="spacer"></div>
    <label class="search"><Search /><input v-model="q" placeholder="搜尋名稱" /></label>
  </div>
  <section class="board scroll">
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
    <div v-if="!reslist.length" class="empty">沒有符合條件的資料</div>
  </section>
</template>
