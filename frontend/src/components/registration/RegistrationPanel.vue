<script setup>
import { computed, ref, onActivated, onDeactivated, onBeforeUnmount, onMounted } from 'vue';
import { Camera, CheckCircle2, ClipboardList, PenLine, RefreshCw, Users } from 'lucide-vue-next';
import BaseDialog from '../layout/BaseDialog.vue';
import SignatureDialog from './SignatureDialog.vue';
import ClassroomCamera from './ClassroomCamera.vue';
import RegistrationSheet from './RegistrationSheet.vue';

const props = defineProps({
  api: Function,
  detail: Object,
  teacher: Boolean,
  busy: Boolean,
  toast: Function,
  editable: Boolean,
});
const emit = defineEmits(['state', 'stale', 'signing', 'working', 'revoke']);
const lesson = computed(() => props.detail.lesson);
const path = 'registration/' + lesson.value.id;
const record = ref(null);
const signed = computed(() => record.value?.students.filter((r) => r.signed_at) || []);
const active = computed(() => !!record.value?.teacher_signed_at);
const stale = computed(
  () =>
    record.value &&
    (record.value.lesson_version !== lesson.value.version ||
      record.value.record_version !== (props.detail.record?.version || 0) ||
      (record.value.status || '') !== (props.detail.record?.status || '')),
);
const canWrite = computed(
  () =>
    props.teacher &&
    props.editable &&
    !stale.value &&
    !!lesson.value.teacher &&
    !!lesson.value.students.length,
);
const mode = ref('');
const saving = ref(false);
const reading = ref(false);
const reason = ref('');
const selected = ref('');
const error = ref('');
const failure = ref('');
const labels = {
  teacher: '教師本人簽名',
  photo: '一體機課堂拍照',
  fault: '登記拍照異常',
  revoke: '撤回學生誤簽',
  void: '作廢本次登記',
};
let seq = 0;
let timer;
let paused = false;
let openedRecord;
const stamp = (t) => (t ? t.slice(11, 19) : '');
async function refresh() {
  const key = ++seq;
  reading.value = true;
  try {
    const value = await props.api(path);
    if (key !== seq || paused) return;
    const previous = record.value;
    record.value = value;
    failure.value = '';
    // Another teacher window can withdraw a signature between two reads.
    // Reset only the affected marks, retaining all typed notes and progress.
    if (canWrite.value && previous?.id && previous.version !== value.version) {
      if (previous.id !== value.id) emit('revoke', null);
      else {
        const current = new Map(value.students.map((s) => [s.student, s.signed_at]));
        for (const s of previous.students) {
          if (s.signed_at && current.get(s.student) !== s.signed_at) emit('revoke', s.student);
        }
      }
    }
    // A failed write also refreshes progress. Never let a second click apply
    // old ink, a photo or a correction to the registration just fetched.
    if (
      mode.value && mode.value !== 'sheet' &&
      (stale.value || openedRecord.id !== value.id || openedRecord.version !== value.version)
    ) {
      mode.value = '';
      error.value = '本節登記或實授已有變動，已關閉舊視窗。請核對最新資料後再操作。';
      props.toast(error.value);
    }
    emit('state', stale.value ? null : value);
    if (stale.value) emit('stale');
  } catch (e) {
    if (key !== seq || paused) return;
    failure.value = e.message;
    emit('state', null);
  } finally {
    if (key === seq) reading.value = false;
  }
}
function resume() {
  if (timer) return;
  paused = false;
  refresh();
  timer = setInterval(() => {
    if (
      !document.hidden && !props.busy && !saving.value && !reading.value && !mode.value &&
      props.detail.record?.status !== 'approved'
    )
      refresh();
  }, 5000);
}
function pause() {
  clearInterval(timer);
  timer = null;
  paused = true;
  ++seq;
  reading.value = false;
  mode.value = '';
}
onMounted(resume);
onActivated(resume);
onDeactivated(pause);
onBeforeUnmount(pause);
function open(value, student = '') {
  openedRecord = record.value;
  error.value = '';
  reason.value = '';
  selected.value = student;
  mode.value = value;
}
function close() {
  if (!saving.value) mode.value = '';
}
async function send(action, extra = {}) {
  if (saving.value || !canWrite.value) return;
  const target = action === 'lock' ? record.value : openedRecord;
  if (action !== 'lock' && !mode.value) return;
  saving.value = true;
  emit('working', true);
  error.value = '';
  ++seq;
  reading.value = false;
  try {
    await props.api(path + '/' + action, 'POST', {
      lesson_version: target.lesson_version,
      version: target.version,
      ...extra,
    });
    mode.value = '';
    if (action === 'lock') {
      emit('signing');
      return;
    }
    if (action === 'revoke' || action === 'void') emit('revoke', action === 'void' ? null : selected.value);
    props.toast(
      {
        teacher: '教師已簽名，可開啟學生簽寫',
        photo: '課堂拍照紀錄已保存',
        revoke: '已撤回，請學生重新簽寫',
        void: '本次登記已作廢',
      }[action],
    );
    await refresh();
  } catch (e) {
    error.value = e.message;
    await refresh();
  } finally {
    saving.value = false;
    emit('working', false);
  }
}
function submitReason() {
  if (!reason.value.trim()) return;
  send(mode.value === 'fault' ? 'photo' : mode.value, {
    reason: reason.value.trim(),
    ...(mode.value === 'revoke' ? { student: selected.value } : {}),
  });
}
defineExpose({ isEditing: () => !!mode.value || saving.value });
</script>

<template>
  <section class="board registration">
    <div class="heading">
      <h2>課程登記</h2>
      <span class="muted">{{ lesson.teacher }} · {{ lesson.room || '未設教室' }}</span>
      <div class="tools">
        <button v-if="active" class="btn" :disabled="busy" @click="open('sheet')">
          <ClipboardList />查看登記表
        </button>
        <button class="btn icon" aria-label="更新簽寫進度" :disabled="reading || busy" @click="refresh">
          <RefreshCw :class="{ spin: reading }" />
        </button>
      </div>
    </div>
    <p class="notice" v-if="failure" role="alert">{{ failure }}　請重新更新進度。</p>
    <p class="notice" v-else-if="stale">課次或實授狀態已有變動。請先核對未存內容，再重新載入課次。</p>
    <p v-else-if="!record" class="muted">正在讀取登記…</p>
    <template v-else-if="!active && !editable">
      <p class="muted">本節沒有手寫登記紀錄。</p>
    </template>
    <template v-else>
      <div class="steps">
        <section :class="{ done: active }">
          <h3><CheckCircle2 v-if="active" /><PenLine v-else />教師簽名</h3>
          <p>
            {{
              active ? '已簽於 ' + stamp(record.teacher_signed_at) : '由任課教師先簽名，確認後鎖定本節名單。'
            }}
          </p>
          <button v-if="canWrite && !active" class="btn primary" :disabled="busy" @click="open('teacher')">
            教師簽名
          </button>
        </section>
        <section :class="{ done: signed.length && signed.length === record.students.length }">
          <h3><Users />學生簽寫　{{ signed.length }} / {{ record.students.length }}</h3>
          <p>{{ active ? '學生選本人代號簽寫，返回時須驗證教師密碼。' : '待教師簽名後開放。' }}</p>
          <button
            v-if="canWrite && active"
            class="btn primary"
            :disabled="busy || signed.length === record.students.length"
            @click="send('lock')"
          >
            開啟學生簽寫
          </button>
        </section>
        <section :class="{ done: record.photo_at || !record.photo_required, fault: record.photo_exception }">
          <h3>
            <Camera />課堂照片 ·
            {{
              !record.photo_required
                ? '免拍'
                : record.photo_at
                  ? '已保存'
                  : record.photo_exception
                    ? '異常'
                    : '待拍'
            }}
          </h3>
          <p>
            {{
              record.photo_exception ||
              (record.photo_at ? '收件時間 ' + stamp(record.photo_at) : record.photo_policy)
            }}
          </p>
          <div v-if="active && canWrite && record.photo_required" class="photo-actions">
            <button class="btn" :disabled="busy" @click="open('photo')">
              {{ record.photo_at ? '重拍' : '一體機拍照' }}
            </button>
            <button v-if="!record.photo_at" class="text" :disabled="busy" @click="open('fault')">
              設備異常
            </button>
          </div>
        </section>
      </div>
      <div v-if="canWrite && active" class="corrections">
        <button v-if="signed.length" class="text" :disabled="busy" @click="open('revoke', signed[0].student)">
          撤回學生誤簽
        </button>
        <button class="text" :disabled="busy" @click="open('void')">作廢本次登記</button>
      </div>
      <p v-else-if="!teacher && editable" class="muted">
        請任課教師用本人帳號完成師生簽寫及提交，教務在此覆核。
      </p>
    </template>
    <p v-if="error && !mode" role="alert" class="notice">{{ error }}</p>
    <RegistrationSheet v-if="mode === 'sheet'" :api="api" :detail="detail" @close="close" />
    <SignatureDialog
      v-else-if="mode === 'teacher'"
      :title="labels.teacher"
      :busy="saving"
      :error="error"
      submit-label="確認教師簽名"
      @close="close"
      @confirm="(ink) => send('teacher', { ink })"
    >
      {{ lesson.subject }} · {{ lesson.teacher }} · {{ lesson.date }} {{ lesson.start }}
    </SignatureDialog>
    <BaseDialog
      v-else-if="mode"
      class="registration-modal"
      :title="labels[mode]"
      :saving="saving"
      :error="error"
      @close="close"
      @submit="['revoke', 'void', 'fault'].includes(mode) && submitReason()"
    >
      <p class="muted">{{ lesson.subject }} · {{ lesson.teacher }} · {{ lesson.date }} {{ lesson.start }}</p>
      <ClassroomCamera v-if="mode === 'photo'" :busy="saving" @confirm="(jpeg) => send('photo', { jpeg })" />
      <template v-else>
        <label v-if="mode === 'revoke'"
          >選擇誤簽學生
          <select v-model="selected">
            <option v-for="s in signed" :key="s.student" :value="s.student">
              {{ s.student }} {{ s.real_name }}
            </option>
          </select>
        </label>
        <p v-if="mode === 'void'" class="notice">
          本次師生簽名及照片將一併作廢，需要全員重新簽寫。已儲存的實授草稿仍會鎖定課表。
        </p>
        <p v-if="mode === 'fault'" class="muted">請說明無法拍攝的原因，提交後由教務核對。</p>
        <label>原因<textarea v-model="reason" maxlength="250" rows="3" required /></label>
        <button class="btn primary" type="submit" :disabled="!reason.trim() || saving">
          確認{{ labels[mode] }}
        </button>
      </template>
    </BaseDialog>
  </section>
</template>

<style scoped>
.registration {
  padding: 18px;
  display: grid;
  gap: 14px;
  min-width: 0;
}
.heading,
.tools,
.photo-actions,
.corrections,
.steps h3 {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.heading .tools {
  margin-left: auto;
}
.steps {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}
.steps section {
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-md);
  background: var(--bg-subtle);
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 9px;
  align-items: flex-start;
}
.steps h3 {
  font-size: 15px;
  line-height: 1.4;
  color: var(--text-heading);
  gap: 7px;
}
.steps svg {
  width: 18px;
  height: 18px;
  color: var(--brand);
}
.steps section.done h3,
.steps .done svg {
  color: var(--success);
}
.steps section.fault h3,
.steps .fault svg {
  color: var(--warning);
}
.steps p {
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.6;
  margin: 0 0 auto;
}
.corrections {
  justify-content: end;
  gap: 18px;
}
.registration-modal.base-dialog {
  width: min(750px, calc(100vw - 24px));
}
@media (max-width: 850px) {
  .registration {
    padding: 13px;
    gap: 10px;
  }
  .steps {
    grid-template-columns: 1fr;
  }
  .steps section {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    padding: 11px;
    align-items: center;
    gap: 6px;
  }
  .steps p {
    grid-column: 1/-1;
    margin: 0;
  }
  .steps section > .btn,
  .steps .photo-actions {
    grid-column: 2;
    grid-row: 1;
  }
  .steps section > .photo-actions {
    flex-direction: column;
    align-items: end;
    gap: 3px;
  }
}
@media (max-width: 450px) {
  .steps section {
    display: flex;
    align-items: flex-start;
  }
  .steps section > .btn {
    width: 100%;
  }
  .steps section > .photo-actions {
    flex-direction: row;
    align-items: center;
    gap: 10px;
  }
}
</style>
