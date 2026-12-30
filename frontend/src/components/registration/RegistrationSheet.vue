<script setup>
import { computed, onMounted, onBeforeUnmount, ref, shallowRef } from 'vue';
import { Printer, X } from 'lucide-vue-next';
import { minutesBetween } from '../../utils/date.js';
import InkPreview from './InkPreview.vue';

const props = defineProps({
  api: { type: Function, required: true },
  detail: { type: Object, required: true },
});
const emit = defineEmits(['close']);
const proof = shallowRef(null);
const error = ref('');
const photoState = ref('none');
const closeButton = ref(null);
const lesson = computed(() => props.detail.lesson);
const stage = computed(() => props.detail.record?.status || 'blank');
const labels = {
  blank: '實授未儲存',
  draft: '實授草稿',
  submitted: '已提交 · 待覆核',
  approved: '教務已核准',
};
const attendance = {
  pending: '待核',
  present: '出席',
  late: '遲到',
  early: '早退',
  absent: '缺勤',
  leave: '請假',
};
const duration = computed(() => minutesBetween(props.detail.start, props.detail.end));
const rows = computed(() => {
  const marks = new Map(props.detail.marks.map((m) => [m.student, m]));
  const signatures = new Map(proof.value.signatures.map((s) => [s.student, s]));
  return proof.value.students.map((s) => ({
    ...s,
    mark: marks.get(s.student),
    signature: signatures.get(s.student),
  }));
});
const stamp = (iso) => iso?.slice(0, 19).replace('T', ' ') || '—';
const signedTime = (iso) => (iso?.startsWith(lesson.value.date) ? iso.slice(11, 19) : stamp(iso));
function print() {
  window.print();
}
async function load() {
  error.value = '';
  proof.value = null;
  const id = lesson.value.id;
  try {
    const result = await props.api('registration/' + id + '/evidence');
    if (id !== lesson.value.id || result.lesson_id !== id || result.lesson_version !== lesson.value.version)
      throw new Error('本節課次已變更，請關閉並重新載入點名資料。');
    photoState.value = result.jpeg ? 'loading' : 'none';
    proof.value = result;
  } catch (e) {
    error.value = e.message;
  }
}
function escape(e) {
  if (e.key === 'Escape' && !e.isComposing) {
    e.stopPropagation();
    emit('close');
  }
}
let app, wasInert, previousFocus;
onMounted(() => {
  app = document.getElementById('app');
  wasInert = app.inert;
  previousFocus = document.activeElement;
  app.inert = true;
  document.body.classList.add('registration-open');
  document.addEventListener('keydown', escape, true);
  closeButton.value.focus({ preventScroll: true });
  load();
});
onBeforeUnmount(() => {
  document.removeEventListener('keydown', escape, true);
  document.body.classList.remove('registration-open');
  app.inert = wasInert;
  previousFocus?.focus({ preventScroll: true });
});
</script>

<template>
  <Teleport to="body">
    <section class="registration-sheet" role="dialog" aria-modal="true" aria-label="課程登記表">
      <div class="sheet-actions">
        <button type="button" class="btn" ref="closeButton" @click="emit('close')"><X />關閉</button>
        <button
          type="button"
          class="btn primary"
          :disabled="!proof || photoState === 'loading' || photoState === 'error'"
          @click="print"
        >
          <Printer />列印或存 PDF
        </button>
      </div>
      <article class="sheet-page">
        <div v-if="error" class="notice" role="alert">
          {{ error }} <button type="button" class="btn" @click="load">重試</button>
        </div>
        <p v-else-if="!proof" role="status">正在讀取本節簽名及課堂照片…</p>
        <template v-else>
          <div class="sheet-title">
            <h1>課程登記表</h1>
            <strong>{{ labels[stage] }}</strong>
          </div>
          <p class="notice" v-if="stage === 'blank' || stage === 'draft'">
            預覽包含畫面上的點名與實授內容，可能有尚未儲存的變更。簽名與照片以伺服器紀錄為準。
          </p>
          <h2>{{ lesson.subject }} · {{ lesson.group || lesson.kind }}</h2>
          <p class="meta">
            課次 #{{ lesson.id }}　{{ lesson.date }}　{{ lesson.start }}–{{ lesson.end }}　{{
              lesson.room || '未排課室'
            }}
          </p>
          <div class="teacher-ink">
            <div>
              <h3>授課教師　{{ proof.teacher }}</h3>
              <p class="meta">簽名時間　{{ stamp(proof.teacher_signed_at) }}</p>
            </div>
            <InkPreview :ink="proof.teacher_ink" />
          </div>
          <p>
            <strong>實授時段</strong>　{{ detail.start || '—' }}–{{ detail.end || '—' }}
            <span v-if="duration > 0">（{{ duration }} 分鐘）</span>
          </p>
          <p class="progress"><strong>教學進度</strong>　{{ detail.progress || '尚未填寫' }}</p>
          <p v-if="stage === 'approved' && detail.record.review_note" class="progress">
            <strong>覆核意見</strong>　{{ detail.record.review_note }}
          </p>
          <h3>學生簽名　{{ proof.signatures.length }} / {{ rows.length }} 人</h3>
          <table>
            <thead>
              <tr class="paper-id">
                <th colspan="4">
                  課次 #{{ lesson.id }}　{{ lesson.date }}　{{ lesson.subject }}　{{ labels[stage] }}
                </th>
              </tr>
              <tr>
                <th>學生</th>
                <th>手寫簽名</th>
                <th>簽名時間</th>
                <th>出勤</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in rows" :key="row.student">
                <td>
                  {{ row.real_name || row.student }}
                  <small v-if="row.real_name && row.real_name !== row.student">{{ row.student }}</small>
                </td>
                <td>
                  <InkPreview v-if="row.signature" :ink="row.signature.ink" />
                  <span v-else class="meta">未簽</span>
                </td>
                <td>{{ signedTime(row.signature?.signed_at) }}</td>
                <td>{{ attendance[row.mark?.status] || '待核' }}</td>
              </tr>
            </tbody>
          </table>
          <div class="photo-block">
            <h3>課堂照片</h3>
            <template v-if="proof.jpeg">
              <p class="meta">接收時間　{{ stamp(proof.photo_at) }}</p>
              <img
                :src="'data:image/jpeg;base64,' + proof.jpeg"
                alt="本節課堂照片"
                @load="photoState = 'ready'"
                @error="photoState = 'error'"
              />
              <p v-if="photoState === 'error'" class="notice" role="alert">
                無法讀取照片，請關閉後重新開啟。
              </p>
            </template>
            <p v-else-if="proof.photo_exception">設備異常　{{ proof.photo_exception }}</p>
            <p v-else>{{ proof.photo_required ? '尚未拍攝' : proof.photo_policy }}</p>
          </div>
        </template>
      </article>
    </section>
  </Teleport>
</template>

<style scoped>
:global(body.registration-open) {
  overflow: hidden;
}
.registration-sheet {
  position: fixed;
  inset: 0;
  z-index: 1500;
  background: var(--bg-app);
  overflow: auto;
  overscroll-behavior: contain;
  padding: 0 12px 24px;
  font-variant-numeric: tabular-nums;
}
.sheet-actions,
.sheet-page {
  max-width: 860px;
  margin: auto;
}
.sheet-actions,
.sheet-title,
.teacher-ink {
  display: flex;
  gap: var(--space-3);
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
}
.sheet-actions {
  position: sticky;
  top: 0;
  padding: 12px 0;
  background: var(--bg-app);
}
.sheet-page {
  padding: clamp(14px, 4vw, 34px);
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-lg);
  overflow-wrap: anywhere;
}
.sheet-title {
  border-bottom: 2px solid var(--brand);
  color: var(--brand);
  padding-bottom: 10px;
}
.sheet-title + .notice,
.sheet-page h2,
.photo-block,
.progress + h3 {
  margin-top: 16px;
}
.sheet-page h3 {
  font-size: 15px;
}
.teacher-ink {
  margin: 14px 0;
  padding: 10px 0;
  border-block: 1px solid var(--border-subtle);
}
.teacher-ink .ink-preview {
  width: min(180px, 100%);
}
.meta,
small {
  color: var(--text-muted);
}
small {
  display: block;
}
.progress {
  margin-top: 6px;
  white-space: pre-wrap;
}
table {
  border-collapse: collapse;
  table-layout: fixed;
  margin-top: 8px;
  width: 100%;
}
td,
th {
  padding: 6px 4px;
  border-bottom: 1px solid var(--border-subtle);
  text-align: center;
}
th {
  background: var(--bg-muted);
}
th:first-child,
td:first-child {
  text-align: left;
  width: 29%;
}
th:nth-child(2) {
  width: 30%;
}
th:last-child {
  width: 16%;
}
td .ink-preview {
  height: 46px;
}
.paper-id {
  display: none;
}
img {
  display: block;
  width: 100%;
  max-height: 540px;
  object-fit: contain;
  margin-top: 8px;
}
@media (max-width: 500px) {
  .sheet-page {
    font-size: 13px;
  }
  .sheet-actions .btn {
    min-height: 44px;
  }
  td,
  th {
    padding-inline: 1px;
    font-size: 12px;
  }
}
@page registration-form {
  size: A4 portrait;
  margin: 12mm;
}
@media print {
  :global(body.registration-open) {
    overflow: visible;
  }
  :global(body.registration-open #app) {
    display: none !important;
  }
  .registration-sheet {
    page: registration-form;
    position: static;
    overflow: visible;
    padding: 0;
    background: var(--bg-surface);
  }
  .sheet-actions {
    display: none;
  }
  .sheet-page {
    border: 0;
    padding: 0;
    max-width: none;
    font-size: 10pt;
  }
  .teacher-ink,
  .photo-block,
  tr {
    break-inside: avoid;
  }
  h3 {
    break-after: avoid;
  }
  thead {
    display: table-header-group;
  }
  .paper-id {
    display: table-row;
  }
  .paper-id th {
    width: auto;
    background: transparent;
  }
  td,
  th {
    padding: 2px 4px;
  }
  td .ink-preview {
    height: 10mm;
  }
  img {
    max-height: 110mm;
  }
}
</style>
