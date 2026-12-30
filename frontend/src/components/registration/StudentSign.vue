<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { CheckCircle2, LockKeyhole, RefreshCw } from 'lucide-vue-next';
import BaseDialog from '../layout/BaseDialog.vue';
import SignatureDialog from './SignatureDialog.vue';

const props = defineProps({ api: { type: Function, required: true } });
const emit = defineEmits(['unlock', 'logout']);
const sheet = ref(null);
const selected = ref('');
const students = computed(() => sheet.value?.students || []);
const current = computed(() => students.value.find((s) => s.student === selected.value && !s.signed_at));
const signed = computed(() => students.value.filter((s) => s.signed_at).length);
const refreshing = ref(false);
const saving = ref(false);
const refreshError = ref('');
const submitError = ref('');
const notice = ref('');
const unlockOpen = ref(false);
const unlocking = ref(false);
const unlockError = ref('');
const password = ref('');
let timer,
  requestId,
  readVersion = 0;

function choose(student = '') {
  selected.value = student;
  requestId = null;
  submitError.value = '';
  notice.value = '';
}

// A read started before a write must not restore an unsigned copy of the roster.
function invalidateRead() {
  readVersion++;
  refreshing.value = false;
}
async function refresh() {
  if (refreshing.value || saving.value || unlockOpen.value) return;
  const version = ++readVersion;
  refreshing.value = true;
  try {
    const data = await props.api('registration/locked');
    if (version !== readVersion) return;
    const changed = sheet.value?.id !== data.id;
    sheet.value = data;
    refreshError.value = '';
    if (changed) choose();
    if (selected.value && !current.value) {
      choose();
      notice.value = '名單已更新，請核對簽到狀態。';
    }
    // Auto-open once. Polling must not reopen a pad that the student has closed.
    if (changed && data.students.length === 1 && !data.students[0].signed_at)
      choose(data.students[0].student);
  } catch (e) {
    if (version === readVersion) refreshError.value = e.message || '暫時無法更新名單。';
  } finally {
    if (version === readVersion) refreshing.value = false;
  }
}

async function sign(ink) {
  const row = current.value;
  if (!row || saving.value || unlockOpen.value) return;
  invalidateRead();
  saving.value = true;
  submitError.value = '';
  try {
    requestId ??= crypto.randomUUID();
    await props.api('registration/student', 'POST', {
      registration_id: sheet.value.id,
      student: row.student,
      ink,
      request_id: requestId,
    });
    // Disable this seat and unmount the pad immediately, even if the next read fails.
    row.signed_at = true;
    choose();
    notice.value = row.student + ' 已完成簽到。';
  } catch (e) {
    submitError.value = e.message || '未能確認簽到結果，請重試。';
    return;
  } finally {
    saving.value = false;
  }
  refresh();
}

function openUnlock() {
  invalidateRead();
  unlockOpen.value = true;
  unlockError.value = '';
}
function closeUnlock() {
  password.value = '';
  unlockOpen.value = false;
  refresh();
}
async function unlock() {
  if (!password.value || unlocking.value) return;
  unlocking.value = true;
  unlockError.value = '';
  try {
    await props.api('registration/unlock', 'POST', { password: password.value });
    emit('unlock');
  } catch (e) {
    unlockError.value = e.message || '未能解鎖，請再試。';
  } finally {
    password.value = '';
    unlocking.value = false;
  }
}
onMounted(() => {
  refresh();
  timer = setInterval(() => {
    if (!document.hidden) refresh();
  }, 5000);
});
onBeforeUnmount(() => {
  clearInterval(timer);
  invalidateRead();
});
</script>

<template>
  <main class="student-sign">
    <header class="line">
      <h1>學生簽到</h1>
      <button class="btn" :disabled="saving" @click="openUnlock"><LockKeyhole />返回教師端</button>
    </header>
    <section v-if="sheet" class="board">
      <div class="line lesson">
        <div>
          <h2>{{ [sheet.group, sheet.subject].filter(Boolean).join(' · ') || '本節課程' }}</h2>
          <p class="muted">{{ sheet.date }}　{{ sheet.teacher }}</p>
        </div>
        <strong class="count">已簽 {{ signed }} / {{ students.length }}</strong>
      </div>
      <SignatureDialog
        v-if="current"
        :key="sheet.id + ':' + current.student"
        :title="
          [current.student, current.real_name !== current.student && current.real_name]
            .filter(Boolean)
            .join('　')
        "
        :busy="saving"
        :error="submitError"
        :submit-label="submitError ? '重新提交' : '確認簽到'"
        @close="choose()"
        @confirm="sign"
      >
        <span>{{ sheet.subject }} · {{ sheet.date }}</span>
        <button v-if="students.length > 1" class="text" type="button" :disabled="saving" @click="choose()">
          重新選擇
        </button>
      </SignatureDialog>
      <div class="body">
        <p v-if="notice" class="success" role="status"><CheckCircle2 /> {{ notice }}</p>
        <h3 v-if="!students.length">本節暫無學生，請老師核對名單。</h3>
        <h3 v-else-if="signed === students.length">本節已全員簽到，請交回老師。</h3>
        <h3 v-else>請選擇自己的代號或姓名</h3>
        <div class="roster">
          <button
            v-for="s in students"
            :key="s.student"
            class="seat"
            :disabled="!!s.signed_at || saving"
            @click="choose(s.student)"
          >
            <strong>{{ s.student }}</strong>
            <span v-if="s.real_name && s.real_name !== s.student">{{ s.real_name }}</span>
            <span v-if="s.signed_at" class="success"><CheckCircle2 /> 已簽</span>
          </button>
        </div>
      </div>
    </section>
    <p v-else-if="!refreshError" class="startup" role="status">正在讀取本節名單…</p>
    <div v-if="refreshError" class="line problem" role="alert">
      <span>{{ refreshError }}</span>
      <button class="btn" :disabled="refreshing || saving" @click="refresh"><RefreshCw />重試</button>
    </div>
    <BaseDialog
      v-if="unlockOpen"
      title="返回教師端"
      :busy="unlocking"
      :error="unlockError"
      @close="closeUnlock"
      @submit="unlock"
    >
      <label>
        教師帳號密碼
        <input
          v-model="password"
          type="password"
          autocomplete="new-password"
          autocapitalize="off"
          spellcheck="false"
          data-1p-ignore
          data-lpignore="true"
          required
        />
      </label>
      <template #footer>
        <button type="button" class="btn danger" @click="emit('logout')">登出</button>
        <span class="spacer"></span>
        <button type="button" class="btn" @click="closeUnlock">取消</button>
        <button class="btn primary" :disabled="!password || unlocking">
          {{ unlocking ? '核對中…' : '解鎖' }}
        </button>
      </template>
    </BaseDialog>
  </main>
</template>

<style scoped>
.student-sign {
  --gap: clamp(12px, 2.3vw, 26px);
  max-width: 1120px;
  margin: auto;
  padding: var(--gap);
  overflow-wrap: anywhere;
}
.line {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-2);
}
header {
  margin-bottom: var(--gap);
}
.line .btn {
  min-height: 44px;
}
.lesson {
  padding: var(--gap);
  background: var(--bg-subtle);
  border-bottom: 1px solid var(--border-subtle);
}
.count {
  color: var(--brand);
  font-size: 17px;
  font-variant-numeric: tabular-nums;
}
.body {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-4);
  padding: var(--gap);
}
.roster {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(132px, 100%), 1fr));
  gap: var(--space-2);
}
.seat {
  padding: var(--space-2);
  min-height: 74px;
  gap: 2px;
  flex-direction: column;
  color: var(--text-secondary);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-md);
  white-space: normal;
  font-size: 16px;
}
.seat strong {
  font-size: 18px;
}
.seat:hover:enabled {
  color: var(--brand);
  background: var(--brand-bg);
}
.seat:disabled {
  opacity: 1;
  color: var(--text-muted);
  background: var(--bg-subtle);
  border-color: var(--border-subtle);
}
.success {
  color: var(--success);
  font-weight: 600;
}
.seat .success {
  font-size: 14px;
}
.problem {
  color: var(--danger);
  padding: var(--space-3);
  background: var(--danger-bg);
  border-radius: var(--radius-md);
  margin-top: var(--space-3);
}
@media (max-width: 480px) {
  .roster {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  h1 {
    font-size: 21px;
  }
  h2 {
    font-size: 17px;
  }
}
@media (orientation: landscape) and (max-height: 520px) {
  .student-sign {
    --gap: 8px;
  }
  header {
    margin-bottom: 4px;
  }
  h1,
  h2 {
    font-size: 17px;
  }
  .lesson > div {
    display: flex;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
  }
  .body {
    gap: var(--space-2);
  }
}
</style>
