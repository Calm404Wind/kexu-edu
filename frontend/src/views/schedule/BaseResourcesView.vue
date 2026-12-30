<script setup>
import { computed, ref, watch } from 'vue';
import { ArrowRight, Plus, Layers3, RefreshCw } from 'lucide-vue-next';
import { types } from '../../utils/schedule.js';
import PageTemplate from '../../components/layout/PageTemplate.vue';
import DataToolbar from '../../components/layout/DataToolbar.vue';
import DataTableCard from '../../components/layout/DataTableCard.vue';
import EmptyState from '../../components/layout/EmptyState.vue';
import BaseDialog from '../../components/layout/BaseDialog.vue';
import PageTabs from '../../components/layout/PageTabs.vue';

const props = defineProps({ db: Object, week: String, which: String, busy: Boolean, api: Function, toast: Function });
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
const rooms = ref(null);
const readError = ref('');
const form = ref(null);
const saving = ref(false);
const saveError = ref('');
watch(
  [() => props.which, () => props.db],
  async ([which], _, onCleanup) => {
    if (which !== 'room') return;
    let stale = false;
    onCleanup(() => { stale = true; });
    rooms.value = null;
    readError.value = '';
    try {
      const list = await props.api('classrooms');
      if (!stale) rooms.value = new Map(list.map((r) => [r.room, r]));
    } catch (e) {
      if (!stale) readError.value = e.message;
    }
  },
  { immediate: true },
);
function editRoom(room) {
  saveError.value = '';
  form.value = { room, size: '', has_board: '', has_camera: '', version: 0, ...rooms.value.get(room) };
}
async function saveRoom() {
  if (saving.value) return;
  saving.value = true;
  saveError.value = '';
  try {
    const saved = await props.api('classrooms', 'PUT', form.value);
    rooms.value?.set(saved.room, saved);
    form.value = null;
    props.toast('已儲存教室設備設定');
  } catch (e) {
    saveError.value = e.message;
  } finally {
    saving.value = false;
  }
}
defineExpose({ changedView: () => !saving.value && !form.value });
</script>
<template>
  <PageTemplate
    title="基礎資料"
    :description="which === 'room'
      ? '一對一、單人個別調課及無一體機的小教室免拍。其他課次須拍照，未設定設備時預設須拍。'
      : '班級預設名單只會套用到之後新增的課次。班級和人員請使用唯一代號。'"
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
    <p v-if="which === 'room' && readError" role="alert" class="error">{{ readError }}</p>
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
            <th v-if="which === 'room'">教室類型及設備</th>
            <th>所選週課次（{{ week }} 起）</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="n in reslist" :key="n">
            <td>{{ n }}</td>
            <td v-if="which === 'group'">{{ db.rosters[n]?.length || 0 }} 人</td>
            <td v-if="which === 'room'">
              <template v-if="rooms?.has(n)">
                {{ rooms.get(n).size === 'large' ? '大教室' : '小教室' }} ·
                {{ rooms.get(n).has_board ? '有' : '無' }}一體機 ·
                {{ rooms.get(n).has_camera ? '有' : '無' }}攝影頭
              </template>
              <span v-else class="muted">{{ readError ? '無法讀取' : rooms ? '未設定' : '讀取中…' }}</span>
            </td>
            <td>{{ counts.get(n) || 0 }} 節</td>
            <td>
              <button
                v-if="which === 'room'"
                class="text"
                :aria-label="'設定教室設備 ' + n"
                :disabled="!rooms || busy"
                @click="editRoom(n)"
              >
                設定設備
              </button>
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
    </DataTableCard>
    <BaseDialog
      v-if="form"
      :title="form.room + ' · 教室設備'"
      :saving="saving"
      :error="saveError"
      body-class="schoolform"
      @close="form = null"
      @submit="saveRoom"
    >
      <label>教室類型
        <select v-model="form.size" required>
          <option value="" disabled>請選擇</option>
          <option value="large">大教室</option>
          <option value="small">小教室</option>
        </select>
      </label>
      <div class="form-grid-2">
        <label>一體機
          <select v-model="form.has_board" required>
            <option value="" disabled>請選擇</option>
            <option :value="true">有</option>
            <option :value="false">無</option>
          </select>
        </label>
        <label>攝影頭
          <select v-model="form.has_camera" required>
            <option value="" disabled>請選擇</option>
            <option :value="true">有</option>
            <option :value="false">無</option>
          </select>
        </label>
      </div>
      <p class="muted">設定只套用到尚未由教師簽名的課次。</p>
      <p v-if="form.size === 'small' && form.has_board === false" class="notice">
        無一體機的小教室免拍課堂照片。
      </p>
      <p v-else-if="form.size && form.has_board !== '' && form.has_camera !== ''" class="notice">
        除一對一及單人個別調課外，須拍攝一張課堂照片。
        <template v-if="!form.has_board || !form.has_camera">設備不齊時，請教師登記無法拍照的原因。</template>
      </p>
      <template #footer>
        <button type="button" class="btn" :disabled="saving" @click="form = null">取消</button>
        <button class="btn primary" type="submit" :disabled="saving">儲存設定</button>
      </template>
    </BaseDialog>
  </PageTemplate>
</template>
