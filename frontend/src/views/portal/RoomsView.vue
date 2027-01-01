<script setup>
import { computed, onMounted, ref } from 'vue';
import { Camera, CircleHelp, DoorOpen, Monitor, RefreshCw, Settings2 } from 'lucide-vue-next';
import DataToolbar from '../../components/layout/DataToolbar.vue';
import EmptyState from '../../components/layout/EmptyState.vue';
import KpiStrip from '../../components/layout/KpiStrip.vue';
import PageTemplate from '../../components/layout/PageTemplate.vue';

const props = defineProps({ api: Function, user: Object });
const emit = defineEmits(['edit','devices']);
const canEdit = computed(() => ['admin', 'academic'].includes(props.user.role));
const rooms = ref(null);
const busy = ref(false);
const error = ref('');
const search = ref('');
const size = ref('');
const equipment = ref('');
const devices = [
  { key: 'has_board', name: '一體機', icon: Monitor },
  { key: 'has_camera', name: '攝影頭', icon: Camera },
];
const unknown = (r) => !r.size || r.has_board == null || r.has_camera == null;
const matches = {
  board: (r) => r.has_board === true,
  camera: (r) => r.has_camera === true,
  both: (r) => r.has_board && r.has_camera,
  neither: (r) => r.has_board === false && r.has_camera === false,
  unknown,
};
const summary = computed(() => {
  const all = rooms.value || [];
  return [
    { label: '全部教室', value: all.length, icon: DoorOpen },
    { label: '配有一體機', value: all.filter(matches.board).length, icon: Monitor, tone: 'success' },
    { label: '配有攝影頭', value: all.filter(matches.camera).length, icon: Camera, tone: 'draft' },
    { label: '待設定', value: all.filter(unknown).length, icon: CircleHelp, tone: 'warning' },
  ].map((item) => ({ ...item, unit: '間' }));
});
const visible = computed(() => {
  const term = search.value.trim().toLowerCase();
  return (rooms.value || []).filter((r) =>
    r.room.toLowerCase().includes(term) &&
    (!size.value || r.size === size.value) &&
    (!equipment.value || matches[equipment.value](r)),
  );
});

function reset() {
  search.value = size.value = equipment.value = '';
}
async function load() {
  if (busy.value) return;
  error.value = '';
  busy.value = true;
  try {
    rooms.value = await props.api('portal/rooms');
  } catch (e) {
    rooms.value = null;
    error.value = e.message || '無法讀取教室設備，請重新整理。';
  } finally {
    busy.value = false;
  }
}
onMounted(load);
</script>

<template>
  <PageTemplate title="教室設備" description="按教室查閱已登記的一體機和攝影頭。未設定的設備需由教務核對。">
    <template #actions>
      <button class="btn" :disabled="busy" @click="load">
        <RefreshCw :class="{ spin: busy }" />重新整理
      </button>
      <button v-if="canEdit" class="btn primary" @click="emit('edit')"><Settings2 />設定設備</button>
    </template>
    <template #kpis><KpiStrip v-if="rooms" :items="summary" /></template>
    <div v-if="error" class="error" role="alert">{{ error }}</div>
    <p v-else-if="!rooms" role="status" class="muted">正在讀取教室設備…</p>
    <EmptyState v-else-if="!rooms.length" :icon="DoorOpen" title="尚未建立教室"
      :description="canEdit ? '點選「設定設備」，到基礎資料新增教室。' : '請聯絡教務建立教室。'" />
    <template v-else>
      <DataToolbar v-model:search="search" placeholder="搜尋教室名稱" :count="visible.length">
        <select v-model="size" aria-label="教室類型">
          <option value="">全部類型</option>
          <option value="large">大教室</option>
          <option value="small">小教室</option>
        </select>
        <select v-model="equipment" aria-label="設備配置">
          <option value="">全部配置</option>
          <option value="board">有一體機</option>
          <option value="camera">有攝影頭</option>
          <option value="both">兩者皆有</option>
          <option value="neither">兩者皆無</option>
          <option value="unknown">待設定</option>
        </select>
        <button v-if="search || size || equipment" type="button" class="btn" @click="reset">清除篩選</button>
      </DataToolbar>
      <EmptyState v-if="!visible.length" title="沒有相符的教室" description="請更換教室名稱或調整篩選條件。" />
      <div v-else class="rooms" :aria-busy="busy">
        <article v-for="room in visible" :key="room.room" class="paper">
          <div class="room-title">
            <h3>{{ room.room }}</h3>
            <span :class="{ pending: !room.size }">
              {{ room.size === 'large' ? '大教室' : room.size === 'small' ? '小教室' : '待設定' }}
            </span>
          </div>
          <dl>
            <div v-for="device in devices" :key="device.key">
              <dt><component :is="device.icon" />{{ device.name }}</dt>
              <dd :class="{ present: room[device.key], pending: room[device.key] == null }">
                {{ room[device.key] == null ? '未設定' : room[device.key] ? '有' : '無' }}
              </dd>
            </div>
          </dl>
          <button class="text assets" @click="emit('devices',room.room)">查看本室設備台帳 ↗</button>
        </article>
      </div>
    </template>
  </PageTemplate>
</template>

<style scoped>
.assets {margin-top:14px;font-size:13px;color:var(--brand)}
.rooms {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 268px), 1fr));
  gap: var(--space-4);
}
.room-title,
dl > div,
dt {
  display: flex;
  gap: var(--space-2);
  align-items: center;
}
.room-title,
dl > div {
  justify-content: space-between;
}
.room-title {
  padding-bottom: var(--space-3);
  border-bottom: 1px solid var(--border-subtle);
}
h3 {
  overflow-wrap: anywhere;
}
.room-title span {
  flex: none;
  padding: 3px 10px;
  border-radius: var(--radius-pill);
  background: var(--brand-bg);
  color: var(--brand);
  font-size: 12px;
}
dl {
  display: grid;
  grid-template-columns: 1fr;
  gap: var(--space-3);
  margin: var(--space-4) 0 0;
  color: var(--text-secondary);
}
dd {
  margin: 0;
  font-weight: 600;
  color: var(--text-muted);
}
.present { color: var(--success); }
.pending, .room-title .pending { color: var(--warning); }
.room-title .pending { background: var(--warning-bg); }
@media (max-width: 580px) {
  select { flex: 1 1 42%; }
  .rooms { gap: var(--space-3); }
}
</style>
