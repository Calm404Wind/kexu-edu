<script setup>
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue';
import {
  ArrowLeft,
  CalendarDays,
  CheckCircle2,
  ChevronRight,
  ClipboardList,
  Clock,
  LogIn,
  NotebookPen,
  RefreshCw,
  Undo2,
  UserMinus,
  Users,
} from 'lucide-vue-next';
import { today, now, mon, minutesBetween, dayNames, weekDays } from '../../utils/date.js';
import PageTemplate from '../../components/layout/PageTemplate.vue';
import PageTabs from '../../components/layout/PageTabs.vue';
import KpiStrip from '../../components/layout/KpiStrip.vue';
import DataToolbar from '../../components/layout/DataToolbar.vue';
import DataTableCard from '../../components/layout/DataTableCard.vue';
import EmptyState from '../../components/layout/EmptyState.vue';
import WeekPicker from '../../components/ui/WeekPicker.vue';
import RegistrationPanel from '../../components/registration/RegistrationPanel.vue';

const props = defineProps({
  api: Function,
  user: Object,
  db: Object,
  toast: Function,
  week: String,
  lessonId: Number,
  routeTab: String,
});
const emit = defineEmits(['refresh', 'tab', 'week', 'lesson', 'signing']);
const academic = computed(() => ['admin', 'academic'].includes(props.user.role));
const staff = computed(() => academic.value || props.user.role === 'mentor');
const teacher = computed(() => props.user.role === 'teacher');
const status = { blank: '未點名', draft: '草稿', submitted: '待覆核', approved: '已核准' };
const roll = { present: '出席', late: '遲到', early: '早退', leave: '請假', absent: '缺勤' };
const leaves = { requested: '待審批', approved: '待銷假', returned: '已銷假', rejected: '已駁回' };
const tabs = computed(() => [
  { key: 'roll', label: '逐課點名', icon: ClipboardList },
  { key: 'follow', label: '缺勤跟進', count: data.value?.stats.missing || undefined, icon: UserMinus },
  ...(teacher.value
    ? []
    : [
        { key: 'leave', label: '請銷假', icon: NotebookPen },
        { key: 'campus', label: '到離校', icon: LogIn },
      ]),
]);
const fmt = (d) => d?.slice(0, 16).replace('T', ' ');
const week = computed(() => mon(props.week || today()));
const tab = computed(() => (tabs.value.some((t) => t.key === props.routeTab) ? props.routeTab : 'roll'));
const descriptions = {
  roll: '選擇課次點名及登記實授。每週統計包含已儲存的草稿。',
  follow: '按課次核對缺勤，登記聯絡與跟進結果。',
  leave: '管理本週假單和逾期未結事項。銷假後，請在「到離校」另行登記返校。',
  campus: '按學生及時間查閱本週到校和離校紀錄。',
};
const description = computed(() => {
  if (!props.lessonId) return descriptions[tab.value];
  const lesson = detail.value?.lesson;
  return lesson
    ? [lesson.date, lesson.start + '–' + lesson.end, lesson.subject, lesson.group || lesson.kind].join(' · ')
    : '';
});
const loadingWeek = ref(false),
  loadingLesson = ref(false),
  saving = ref(false);
const working = ref(false);
const registration = ref(null);
const registrationPanel = ref(null);
const showRegistration = computed(() => teacher.value || academic.value);
const inkByStudent = computed(() => new Map(registration.value?.students.map((s) => [s.student, s]) || []));
const busy = computed(() => loadingWeek.value || loadingLesson.value || saving.value || working.value);
const error = ref('');
const data = ref(null),
  detail = ref(null);
const search = ref(''),
  stage = ref(''),
  day = ref(''),
  onlyPending = ref(false);
const byName = ref('');
const queries = reactive({ follow: '', leave: '', campus: '' });
const people = computed(
  () => data.value?.pupils.filter((x) => x.student.includes(byName.value.trim())) || [],
);
const lessonFilters = computed(() => [
  day.value && {
    label: day.value,
    clear: () => {
      day.value = '';
    },
  },
  stage.value && {
    label: status[stage.value],
    clear: () => {
      stage.value = '';
    },
  },
]);
const followText = reactive({}),
  reply = reactive({}),
  returns = reactive({});
const lease = reactive({ student: '', starts: '', ends: '', reason: '' });
const campus = reactive({ student: '', stamp: '', direction: 'in', note: '' });
const days = computed(() => weekDays(week.value));
const records = computed(
  () =>
    data.value?.lessons.filter(
      (l) =>
        (!day.value || l.date === day.value) &&
        (!stage.value || (l.record?.status || 'blank') === stage.value) &&
        [l.subject, l.teacher, l.group, l.room].join(' ').includes(search.value.trim()),
    ) || [],
);
const editable = computed(
  () =>
    (teacher.value || (academic.value && registration.value?.mandatory === false)) &&
    (!detail.value?.record || detail.value.record.status === 'draft'),
);
const missing = computed(
  () =>
    data.value?.missing.filter(
      (x) => (!onlyPending.value || !x.result) && x.student.includes(queries.follow.trim()),
    ) || [],
);
const leaveRows = computed(
  () => data.value?.leaves.filter((x) => x.student.includes(queries.leave.trim())) || [],
);
const eventRows = computed(
  () => data.value?.events.filter((x) => x.student.includes(queries.campus.trim())) || [],
);
const followKey = (row) => row.lesson_id + '/' + row.student;
const lessonsById = computed(() => new Map(data.value?.lessons.map((item) => [item.id, item])));
const label = (id) => {
  const l = lessonsById.value.get(id);
  return l ? [l.date.slice(5), l.start, l.subject, l.group, l.teacher].join(' ') : '#' + id;
};
const marks = computed(() => detail.value?.marks || []);
const pending = computed(() => marks.value.filter((x) => x.status === 'pending').length);
const stats = computed(() => {
  const s = data.value.stats;
  return [
    { label: '應到人次', value: s.expected, icon: Users, tone: 'brand' },
    { label: '出席', value: s.present, icon: CheckCircle2, tone: 'success' },
    { label: '遲到 / 早退', value: s.late + ' / ' + s.early, icon: Clock, tone: 'warning' },
    { label: '請假', value: s.leave, icon: NotebookPen, tone: 'brand' },
    { label: '缺勤', value: s.absent, icon: UserMinus, tone: 'danger' },
    { label: '未點 / 待核', value: s.unmarked + s.pending, icon: ClipboardList, tone: 'draft' },
  ];
});
const duration = computed(() =>
  detail.value?.start && detail.value?.end
    ? Math.max(0, minutesBetween(detail.value.start, detail.value.end))
    : 0,
);
const unconfirmedLeave = computed(() =>
  marks.value.some((row) => row.status === 'leave' && !row.approved_leave),
);
const explanationNeeded = computed(() =>
  marks.value.some((row) => row.approved_leave && row.status !== 'leave' && !row.note.trim()),
);
const submitHint = computed(() => {
  if (showRegistration.value && !registration.value) return '請先更新課程登記';
  if (registration.value?.mandatory) {
    if (!teacher.value) return '由任課教師提交課程登記';
    if (!registration.value.teacher_signed_at) return '請先完成教師簽名';
    if (
      registration.value.photo_required &&
      !registration.value.photo_at &&
      !registration.value.photo_exception
    )
      return '請使用一體機拍照，或登記設備異常';
    for (const row of marks.value) {
      const signed = inkByStudent.value.get(row.student)?.signed_at;
      if (!signed && ['present', 'late', 'early'].includes(row.status)) return row.student + ' 尚未簽名';
      if (signed && ['absent', 'leave'].includes(row.status) && !row.note.trim())
        return row.student + ' 已簽名，請說明出勤差異或撤回誤簽';
    }
  }
  if (!duration.value) return '請核對實授時間';
  if (unconfirmedLeave.value) return '請修正未獲批假的請假紀錄';
  if (pending.value) return '尚有 ' + pending.value + ' 人待核';
  if (explanationNeeded.value) return '請在備註說明與假單不同的原因';
  if (!detail.value?.progress.trim()) return '提交前請填寫教學進度';
  return '';
});

function request(path, method, body) {
  return props.api('attendance/' + path, method, body);
}
function report(e) {
  error.value = e.message;
  props.toast(e.message);
}

// The parent owns the route. Only changes of the relevant key trigger requests.
// A browser back/forward action can supersede a read even while controls are disabled.
let weekRead = 0,
  lessonRead = 0,
  savedDetail = '';
async function readLesson(id) {
  const key = ++lessonRead;
  if (!id || detail.value?.lesson.id !== id) {
    registration.value = null;
    detail.value = null;
    savedDetail = '';
  }
  loadingLesson.value = !!id;
  if (!id) return;
  try {
    const item = await request('lesson/' + id);
    if (lessonRead !== key) return;
    const r = item.record;
    detail.value = {
      ...item,
      start: r?.actual_start.slice(11, 16) || item.lesson.start,
      end: r?.actual_end.slice(11, 16) || item.lesson.end,
      progress: r?.progress || '',
      note: '',
    };
    savedDetail = JSON.stringify(detail.value);
  } catch (e) {
    if (lessonRead === key) report(e);
  } finally {
    if (lessonRead === key) loadingLesson.value = false;
  }
}
async function readWeek() {
  const key = ++weekRead;
  loadingWeek.value = true;
  try {
    const result = await request('week?monday=' + week.value);
    if (weekRead !== key) return;
    data.value = result;
    const stamp = now();
    for (const row of result.leaves) {
      if (row.status === 'approved' && !returns[row.id]) {
        returns[row.id] = stamp > row.starts ? stamp : row.ends.slice(0, 16);
      }
    }
  } catch (e) {
    if (weekRead === key) {
      data.value = null;
      report(e);
    }
  } finally {
    if (weekRead === key) loadingWeek.value = false;
  }
}
function changeWeek(value) {
  if (value && mon(value) !== week.value) emit('week', mon(value));
}
function changedView() {
  if (saving.value || working.value || registrationPanel.value?.isEditing()) return false;
  return (
    !detail.value ||
    JSON.stringify(detail.value) === savedDetail ||
    window.confirm('點名或實授內容尚未儲存。確定要放棄變更嗎？')
  );
}
defineExpose({ changedView });
function reload() {
  if (busy.value || !changedView()) return;
  error.value = '';
  readWeek();
  if (props.lessonId) readLesson(props.lessonId);
}
function reloadIfIdle() {
  if (
    busy.value ||
    document.hidden ||
    !props.lessonId ||
    detail.value?.lesson.id !== props.lessonId ||
    registrationPanel.value?.isEditing() ||
    document.activeElement?.matches('input, textarea, select, [contenteditable]') ||
    JSON.stringify(detail.value) !== savedDetail
  )
    return;
  error.value = '';
  readLesson(props.lessonId);
}
function setMark(row, value) {
  if (busy.value || !editable.value || (value === 'leave' && !row.approved_leave)) return;
  row.status = value;
}
function completeRoll() {
  for (const row of marks.value) {
    if (registration.value?.mandatory && !inkByStudent.value.get(row.student)?.signed_at) continue;
    if (row.status === 'pending') row.status = row.approved_leave ? 'leave' : 'present';
  }
}
function resetSigned(student) {
  for (const row of marks.value) {
    if ((!student || row.student === student) && ['present', 'early', 'late'].includes(row.status))
      row.status = row.approved_leave ? 'leave' : 'pending';
  }
}
async function write(path, body, message, after, method = 'POST', targetWeek = week.value) {
  if (busy.value) return;
  error.value = '';
  saving.value = true;
  try {
    await request(path, method, body);
    props.toast(message);
    after?.();
    if (detail.value) savedDetail = JSON.stringify(detail.value);
  } catch (e) {
    report(e);
    return;
  } finally {
    saving.value = false;
  }
  // A cross-week registration will refresh via the parent's week change.
  if (targetWeek !== week.value) {
    emit('week', targetWeek);
    return;
  }
  emit('refresh');
  if (props.lessonId) readLesson(props.lessonId);
  readWeek();
}
function save(action) {
  const d = detail.value;
  const body = {
    action,
    version: d.record?.version || 0,
    lesson_version: d.lesson.version,
    registration_version: registration.value?.id ? registration.value.version : 0,
    start: d.start,
    end: d.end,
    progress: d.progress,
    marks: d.marks.map(({ student, status, note }) => ({ student, status, note })),
  };
  write('lesson/' + d.lesson.id, body, action === 'draft' ? '已儲存草稿' : '已提交教務覆核', null, 'PUT');
}
function review(action) {
  const d = detail.value;
  if (action === 'approve' && !window.confirm('覆核通過後，點名、實授及課酬依據將永久鎖定。確定已核對？'))
    return;
  write(
    'lesson/' + d.lesson.id + '/review',
    { action, version: d.record.version, note: d.note },
    action === 'approve' ? '實授已核准並鎖定' : '已退回修改',
  );
}
function follow(row) {
  const key = followKey(row);
  write(
    'follow',
    { lesson_id: row.lesson_id, student: row.student, result: followText[key] },
    '已登記跟進結果',
    () => delete followText[key],
  );
}
function addLeave() {
  write(
    'leaves',
    { ...lease },
    '已提交假單',
    () => {
      lease.reason = '';
      lease.student = '';
    },
    'POST',
    mon(lease.starts.slice(0, 10)),
  );
}
function decide(row, action) {
  write(
    'leaves/' + row.id,
    { action, note: reply[row.id], returned_at: returns[row.id] },
    '假單已更新',
    () => delete reply[row.id],
  );
}
function addEvent() {
  write(
    'campus',
    { ...campus },
    '登記成功',
    () => {
      campus.student = '';
      campus.note = '';
    },
    'POST',
    mon(campus.stamp.slice(0, 10)),
  );
}
watch(
  week,
  (value) => {
    day.value = '';
    error.value = '';
    const stamp = value === mon(today()) ? now() : value + 'T08:00';
    Object.assign(lease, { starts: stamp, ends: stamp.slice(0, 10) + 'T18:00' });
    campus.stamp = stamp;
    readWeek();
  },
  { immediate: true },
);
watch(
  () => props.lessonId,
  (id) => {
    error.value = '';
    readLesson(id);
  },
  { immediate: true },
);
watch(tab, () => {
  error.value = '';
});
onBeforeUnmount(() => {
  ++weekRead;
  ++lessonRead;
});
</script>

<template>
  <PageTemplate title="考勤與實授" :description="description" class="att" :aria-busy="busy">
    <template #context>
      <button v-if="lessonId" class="btn" :disabled="saving" @click="emit('lesson', null)">
        <ArrowLeft />返回清單
      </button>
      <WeekPicker v-else :week="week" :disabled="busy" @week="changeWeek" />
      <button
        v-if="lessonId || !data"
        class="btn"
        :disabled="busy"
        @click="reload"
        aria-label="重新載入"
        title="重新載入"
      >
        <RefreshCw />
      </button>
    </template>
    <template v-if="!lessonId" #subtabs>
      <PageTabs
        :items="tabs"
        :model-value="tab"
        :disabled="busy"
        @update:model-value="!busy && tab !== $event && emit('tab', $event)"
      />
    </template>
    <template v-if="!lessonId && tab === 'roll' && data" #kpis>
      <KpiStrip :items="stats" />
    </template>

    <p role="alert" class="notice" v-if="error">{{ error }}</p>
    <EmptyState
      v-if="lessonId ? !detail : !data"
      :icon="ClipboardList"
      :title="busy ? '正在讀取考勤資料…' : '未取得考勤資料'"
      :description="busy ? '' : '請重新載入，或返回清單選擇其他課次。'"
    />

    <section v-else-if="detail" class="roll-detail">
      <RegistrationPanel
        v-if="showRegistration"
        :key="detail.lesson.id + ':' + detail.lesson.version + ':' + (detail.record?.version || 0)"
        ref="registrationPanel"
        :api="api"
        :teacher="teacher"
        :detail="detail"
        :editable="editable"
        :busy="busy"
        :toast="toast"
        @state="registration = $event"
        @stale="reloadIfIdle"
        @signing="emit('signing')"
        @working="working = $event"
        @revoke="resetSigned"
      />
      <div class="board block">
        <div class="bar">
          <h2>實授紀錄</h2>
          <span class="pill" :class="detail.record?.status">{{
            status[detail.record?.status || 'blank']
          }}</span>
        </div>
        <p class="muted">
          {{ detail.lesson.teacher || '未排教師' }}　{{ detail.lesson.room || '未排課室' }}　應到
          {{ marks.length }} 人
        </p>
        <p v-if="detail.record?.review_note" class="notice">
          {{ detail.record.status === 'approved' ? '覆核意見' : '上次退回意見' }}　{{
            detail.record.review_note
          }}
        </p>
        <div class="row">
          <label>實授開始<input type="time" v-model="detail.start" :disabled="busy || !editable" /></label>
          <label>實授結束<input type="time" v-model="detail.end" :disabled="busy || !editable" /></label>
          <strong>{{ duration }} 分鐘</strong>
        </div>
        <label class="progress-note"
          >教學進度
          <textarea
            v-model="detail.progress"
            :disabled="busy || !editable"
            rows="2"
            maxlength="2000"
            placeholder="填寫本節授課內容、完成範圍與作業，提交時必填"
          ></textarea>
        </label>
      </div>
      <div class="board block roster">
        <div class="bar">
          <h3>
            學生點名　<span class="muted">已點 {{ marks.length - pending }} / {{ marks.length }}</span>
          </h3>
          <button
            class="btn"
            v-if="editable && pending && registration"
            :disabled="busy || (registration.mandatory && !registration.teacher_signed_at)"
            @click="completeRoll"
          >
            {{ registration.mandatory ? '確認已簽者出席，保留已批假' : '其餘出席，保留已批假' }}
          </button>
        </div>
        <p class="notice" v-if="!marks.length || !detail.lesson.teacher">
          請先回課表補齊教師與學生名單，才能點名及提交實授。
        </p>
        <div v-for="row in marks" :key="row.student" class="rollline">
          <div class="pupil">
            <strong>{{ row.student }}</strong>
            <span
              v-if="
                inkByStudent.get(row.student)?.real_name &&
                inkByStudent.get(row.student).real_name !== row.student
              "
            >
              {{ inkByStudent.get(row.student).real_name }}
            </span>
            <span
              v-if="registration?.teacher_signed_at"
              class="pill"
              :class="inkByStudent.get(row.student)?.signed_at ? 'approved' : 'pending'"
            >
              {{
                inkByStudent.get(row.student)?.signed_at
                  ? '已簽 ' + inkByStudent.get(row.student).signed_at.slice(11, 16)
                  : '未簽'
              }}
            </span>
            <span v-if="row.status === 'pending'" class="pill pending">待核</span>
            <span v-if="row.approved_leave" class="pill approved">已批假</span>
            <button
              v-if="editable && row.status !== 'pending'"
              class="reset-mark"
              type="button"
              :aria-label="row.student + '重設為待核'"
              title="重設為待核"
              :disabled="busy"
              @click="setMark(row, 'pending')"
            >
              <Undo2 />
            </button>
          </div>
          <div class="segments" role="group" :aria-label="row.student + '出勤'">
            <button
              v-for="(title, id) in roll"
              :key="id"
              type="button"
              :class="id"
              :aria-pressed="row.status === id"
              :disabled="busy || !editable || (id === 'leave' && !row.approved_leave)"
              :title="id === 'leave' && !row.approved_leave ? '此時段沒有已核准的假單' : undefined"
              @click="setMark(row, id)"
            >
              {{ title }}
            </button>
          </div>
          <input
            :aria-label="row.student + '點名備註'"
            v-model="row.note"
            maxlength="250"
            :disabled="busy || !editable"
            :placeholder="
              row.approved_leave && row.status !== 'leave' ? '與假單不同，請說明原因' : '點名備註'
            "
          />
        </div>
        <p class="muted" v-if="detail.record?.status === 'approved'">
          已由 {{ detail.record.reviewed_by }} 覆核，出勤和實授已鎖定。
        </p>
      </div>
      <div v-if="editable && marks.length && detail.lesson.teacher" class="board sticky-bar">
        <div class="grow">
          <strong aria-live="polite"
            >已點 {{ marks.length - pending }} / {{ marks.length }}　{{ duration }} 分鐘</strong
          >
          <p class="muted">儲存後鎖定課次與名單。{{ submitHint }}</p>
        </div>
        <div class="row actions">
          <button class="btn" :disabled="busy || !registration || !duration || unconfirmedLeave" @click="save('draft')">
            儲存草稿
          </button>
          <button class="btn primary" :disabled="busy || !!submitHint" @click="save('submit')">
            提交實授
          </button>
        </div>
      </div>
      <div v-else-if="academic && detail.record?.status === 'submitted'" class="board sticky-bar">
        <p class="muted review-note">請核對出勤及實授時數。缺勤須先跟進，核准後無法退回。</p>
        <input
          v-model="detail.note"
          class="grow"
          :placeholder="
            registration?.photo_exception ? '本節有拍照異常，請填寫核實結果' : '覆核意見，退回時必填'
          "
          aria-label="覆核意見"
          maxlength="500"
          :disabled="busy"
        />
        <div class="row actions">
          <button class="btn" :disabled="busy || !registration || !detail.note.trim()" @click="review('return')">
            退回修改
          </button>
          <button
            class="btn primary"
            :disabled="busy || !registration || (!!registration.photo_exception && !detail.note.trim())"
            @click="review('approve')"
          >
            核准並鎖定
          </button>
        </div>
      </div>
    </section>

    <template v-else-if="tab === 'roll'">
      <details class="pupils">
        <summary class="board">每週學生出勤統計　{{ data.pupils.length }} 人</summary>
        <DataToolbar
          v-model:search="byName"
          :count="people.length"
          :disabled="busy"
          placeholder="搜尋學生姓名"
        />
        <DataTableCard :empty="!people.length" sticky-first-col>
          <template #empty>
            <EmptyState :icon="Users" title="沒有符合條件的學生" description="請調整姓名或選擇其他週次。" />
          </template>
          <table class="records" aria-label="每週學生出勤統計">
            <thead>
              <tr>
                <th>學生</th>
                <th>應到</th>
                <th>出席</th>
                <th>遲到</th>
                <th>早退</th>
                <th>請假</th>
                <th>缺勤</th>
                <th>待點</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="p in people" :key="p.student">
                <td>
                  <strong>{{ p.student }}</strong>
                </td>
                <td>{{ p.expected }}</td>
                <td>{{ p.present }}</td>
                <td>{{ p.late }}</td>
                <td>{{ p.early }}</td>
                <td>{{ p.leave }}</td>
                <td :class="{ warn: p.absent }">{{ p.absent }}</td>
                <td>{{ p.pending + p.unmarked }}</td>
              </tr>
            </tbody>
          </table>
        </DataTableCard>
      </details>
      <DataToolbar
        v-model:search="search"
        :count="records.length"
        :filters="lessonFilters"
        :disabled="busy"
        placeholder="搜尋科目、教師、班級或課室"
      >
        <select v-model="day" aria-label="日期" :disabled="busy">
          <option value="">全週</option>
          <option v-for="(date, i) in days" :value="date" :key="date">
            {{ date.slice(5) }} {{ dayNames[i] }}
          </option>
        </select>
        <select v-model="stage" aria-label="實授狀態" :disabled="busy">
          <option value="">所有狀態</option>
          <option v-for="(name, id) in status" :value="id" :key="id">{{ name }}</option>
        </select>
        <template #actions>
          <button class="btn" :disabled="busy" @click="reload"><RefreshCw />重新整理</button>
        </template>
      </DataToolbar>
      <DataTableCard :empty="!records.length" sticky-first-col :class="{ changing: loadingWeek }">
        <template #empty>
          <EmptyState
            :icon="CalendarDays"
            title="所選範圍沒有課次"
            description="請調整篩選條件或切換週次。"
          />
        </template>
        <table class="records lessons" aria-label="本週課次及點名進度">
          <thead>
            <tr>
              <th>課次</th>
              <th>日期及時間</th>
              <th>教師及課室</th>
              <th>已點 / 應到</th>
              <th>實授狀態</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="l in records" :key="l.id" @click="!busy && emit('lesson', l.id)">
              <td>
                <button class="link" :disabled="busy" :aria-label="label(l.id) + '查看課次'">
                  {{ l.subject }}
                </button>
                <small>{{ l.group || l.kind }}</small>
              </td>
              <td>
                {{ l.date.slice(5) }}<small>{{ l.start }}–{{ l.end }}</small>
              </td>
              <td>
                {{ l.teacher || '未排教師' }}<small>{{ l.room || '未排課室' }}</small>
              </td>
              <td>{{ l.expected ? l.marked + ' / ' + l.expected : '待補名單' }}</td>
              <td>
                <span class="pill" :class="l.record?.status">{{ status[l.record?.status || 'blank'] }}</span>
              </td>
              <td>
                <button class="btn" :disabled="busy" :aria-label="label(l.id) + '點名詳情'">
                  {{ (teacher || academic) && (!l.record || l.record.status === 'draft') ? '點名' : '查看' }}
                  <ChevronRight />
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </DataTableCard>
    </template>

    <template v-else>
      <DataToolbar
        :key="tab"
        v-model:search="queries[tab]"
        :count="tab === 'follow' ? missing.length : tab === 'leave' ? leaveRows.length : eventRows.length"
        :disabled="busy"
        placeholder="搜尋學生姓名"
      >
        <label v-if="tab === 'follow'" class="row">
          <input type="checkbox" v-model="onlyPending" :disabled="busy" />只看待跟進
        </label>
        <template #actions>
          <button class="btn" :disabled="busy" @click="reload"><RefreshCw />重新整理</button>
        </template>
      </DataToolbar>

      <DataTableCard
        v-if="tab === 'follow'"
        :empty="!missing.length"
        sticky-first-col
        :class="{ changing: loadingWeek }"
      >
        <template #header
          ><h3>本週缺勤　{{ data.stats.missing }} 筆待跟進</h3></template
        >
        <template #empty>
          <EmptyState
            :icon="UserMinus"
            title="沒有符合條件的缺勤紀錄"
            description="可切換週次或調整篩選條件。"
          />
        </template>
        <table class="records" aria-label="缺勤跟進">
          <thead>
            <tr>
              <th>學生</th>
              <th>缺勤課次及備註</th>
              <th>跟進狀態</th>
              <th>跟進結果</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in missing" :key="followKey(r)">
              <td>
                <strong>{{ r.student }}</strong>
              </td>
              <td>
                <button class="link" :disabled="busy" @click="emit('lesson', r.lesson_id)">
                  {{ label(r.lesson_id) }}
                </button>
                <small v-if="r.note">點名備註　{{ r.note }}</small>
              </td>
              <td>
                <span class="pill" :class="r.result ? 'approved' : 'submitted'">{{
                  r.result ? '已處理' : '待跟進'
                }}</span>
              </td>
              <td>
                <p v-if="r.result">{{ r.by_user }}　{{ r.result }}</p>
                <form v-else-if="staff" class="row response" @submit.prevent="follow(r)">
                  <input
                    class="grow"
                    required
                    v-model="followText[followKey(r)]"
                    :aria-label="r.student + '跟進結果'"
                    maxlength="500"
                    placeholder="聯絡情況及跟進結果"
                    :disabled="busy"
                  />
                  <button class="btn primary" :disabled="busy">完成跟進</button>
                </form>
                <span v-else>—</span>
              </td>
            </tr>
          </tbody>
        </table>
      </DataTableCard>

      <template v-else-if="tab === 'leave'">
        <form class="board block" v-if="staff" @submit.prevent="addLeave">
          <h3>登記請假</h3>
          <div class="row formfields">
            <label
              >學生<select v-model="lease.student" required>
                <option value="" disabled>選擇學生</option>
                <option v-for="s in data.students" :key="s">{{ s }}</option>
              </select></label
            >
            <label>開始<input type="datetime-local" v-model="lease.starts" required /></label>
            <label>預計返校<input type="datetime-local" v-model="lease.ends" required /></label>
            <label class="grow"
              >請假事由<input required v-model="lease.reason" maxlength="500" placeholder="請填寫簡要事由"
            /></label>
            <button class="btn primary" :disabled="busy">提交假單</button>
          </div>
        </form>
        <DataTableCard :empty="!leaveRows.length" sticky-first-col :class="{ changing: loadingWeek }">
          <template #header><h3>本週假單及逾期未結事項</h3></template>
          <template #empty>
            <EmptyState
              :icon="NotebookPen"
              title="沒有符合條件的假單"
              description="可切換週次或調整篩選條件。"
            />
          </template>
          <table class="records" aria-label="請假和銷假紀錄">
            <thead>
              <tr>
                <th>學生</th>
                <th>請假時段</th>
                <th>事由與審批紀錄</th>
                <th>狀態</th>
                <th v-if="staff">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in leaveRows" :key="r.id">
                <td>
                  <strong>{{ r.student }}</strong>
                </td>
                <td class="times">
                  {{ fmt(r.starts) }}<small>至 {{ fmt(r.ends) }}</small>
                </td>
                <td>
                  {{ r.reason }}
                  <small>登記人 {{ r.submitted_by }}</small>
                  <small v-if="r.reviewed_by">審批人 {{ r.reviewed_by }}　{{ r.review_note }}</small>
                  <small v-if="r.returned_at"
                    >返校 {{ fmt(r.returned_at) }} · 銷假人 {{ r.returned_by }}</small
                  >
                </td>
                <td>
                  <span class="pill" :class="r.overdue ? 'absent' : r.status">
                    {{ r.overdue ? '逾期未銷假' : leaves[r.status] }}
                  </span>
                </td>
                <td v-if="staff">
                  <div v-if="academic && r.status === 'requested'" class="row response">
                    <input
                      class="grow"
                      v-model="reply[r.id]"
                      maxlength="500"
                      :disabled="busy"
                      :aria-label="r.student + '審批意見'"
                      placeholder="審批意見，駁回時必填"
                    />
                    <button class="btn" :disabled="busy || !reply[r.id]?.trim()" @click="decide(r, 'reject')">
                      駁回
                    </button>
                    <button class="btn primary" :disabled="busy" @click="decide(r, 'approve')">
                      核准請假
                    </button>
                  </div>
                  <div v-else-if="r.status === 'approved'" class="row response formfields">
                    <label
                      >實際返校<input type="datetime-local" v-model="returns[r.id]" :disabled="busy"
                    /></label>
                    <button class="btn" :disabled="busy || !returns[r.id]" @click="decide(r, 'return')">
                      確認銷假
                    </button>
                  </div>
                  <span v-else>—</span>
                </td>
              </tr>
            </tbody>
          </table>
        </DataTableCard>
      </template>

      <template v-else-if="tab === 'campus'">
        <form class="board block" v-if="staff" @submit.prevent="addEvent">
          <h3>登記到離校</h3>
          <div class="row formfields">
            <label
              >學生<select v-model="campus.student" required>
                <option value="" disabled>選擇學生</option>
                <option v-for="s in data.students" :key="s">{{ s }}</option>
              </select></label
            >
            <label
              >類型<select v-model="campus.direction">
                <option value="in">到校</option>
                <option value="out">離校</option>
              </select></label
            >
            <label>日期及時間<input type="datetime-local" required v-model="campus.stamp" /></label>
            <button class="btn" type="button" @click="campus.stamp = now()">現在</button>
            <label class="grow">備註<input v-model="campus.note" maxlength="250" placeholder="選填" /></label>
            <button class="btn primary" :disabled="busy">確認登記</button>
          </div>
        </form>
        <DataTableCard :empty="!eventRows.length" sticky-first-col :class="{ changing: loadingWeek }">
          <template #header><h3>本週到離校紀錄</h3></template>
          <template #empty>
            <EmptyState
              :icon="LogIn"
              title="沒有符合條件的到離校紀錄"
              description="可切換週次或調整篩選條件。"
            />
          </template>
          <table class="records" aria-label="到校和離校紀錄">
            <thead>
              <tr>
                <th>學生</th>
                <th>類型</th>
                <th>日期及時間</th>
                <th>登記人</th>
                <th>備註</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in eventRows" :key="r.id">
                <td>
                  <strong>{{ r.student }}</strong>
                </td>
                <td>
                  <span class="pill" :class="{ approved: r.direction === 'in' }">{{
                    r.direction === 'in' ? '到校' : '離校'
                  }}</span>
                </td>
                <td class="times">{{ fmt(r.stamp) }}</td>
                <td>{{ r.by_user }}</td>
                <td>{{ r.note || '—' }}</td>
              </tr>
            </tbody>
          </table>
        </DataTableCard>
      </template>
    </template>
  </PageTemplate>
</template>

<style scoped>
.roll-detail {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
  overflow-wrap: anywhere;
}
.changing {
  opacity: 0.65;
  pointer-events: none;
}
.att h2,
.att h3,
.att p {
  margin: 0;
}
.att h2 {
  font-size: 19px;
}
.att h3 {
  font-size: 16px;
}
.att .block {
  padding: 20px;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 14px;
}
.att .row,
.att .bar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}
.att .bar {
  justify-content: space-between;
}
.att .muted {
  font-weight: 400;
  font-size: 13px;
  margin: 0;
}
.att label:not(.row) {
  display: grid;
  gap: 5px;
  color: var(--text-secondary);
  font-size: 13px;
  min-width: 0;
}
.att input:not([type='checkbox']),
.att select,
.att textarea {
  padding: 7px 10px;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  min-width: 0;
  min-height: 38px;
  max-width: 100%;
  background-color: var(--bg-surface);
  color: var(--text-primary);
}
.att input:disabled,
.att select:disabled,
.att textarea:disabled {
  opacity: 1;
  background-color: var(--bg-subtle);
}
.att input[type='checkbox'] {
  height: 17px;
  width: 17px;
  accent-color: var(--brand);
}
.att textarea {
  resize: vertical;
  width: 100%;
}
.att .grow {
  flex: 1 1 190px;
}
.att .formfields {
  align-items: flex-end;
}
.att .actions {
  justify-content: flex-end;
}
.att summary {
  padding: 13px 18px;
  cursor: pointer;
  font-weight: 600;
  display: list-item;
  list-style-position: inside;
}
.att .pupils[open] > * + * {
  margin-top: 12px;
}
.att .warn {
  color: var(--danger);
  font-weight: 600;
}
.att .lessons tbody tr {
  cursor: pointer;
}
.att .records small {
  display: block;
  color: var(--text-muted);
  font-size: 13px;
}
.att .records th,
.att .times {
  white-space: nowrap;
}
.att .response {
  min-width: 226px;
}
.att .pill {
  white-space: nowrap;
  display: inline-block;
  font-size: 13px;
  font-weight: 500;
  padding: 3px 9px;
  background: var(--bg-subtle);
  color: var(--text-secondary);
  border-radius: var(--radius-sm);
}
.att .pending,
.att .submitted,
.att .draft,
.att .requested {
  background-color: var(--warning-bg);
  color: var(--warning);
}
.att .approved,
.att .returned {
  background-color: var(--success-bg);
  color: var(--success);
}
.att .pill.absent,
.att .rejected {
  background-color: var(--danger-bg);
  color: var(--danger);
}
.att .link {
  color: var(--brand);
  white-space: normal;
  text-align: left;
}
.att .rollline {
  display: grid;
  grid-template-columns: minmax(150px, 1fr) minmax(300px, 2fr) minmax(160px, 1.5fr);
  gap: 12px;
  align-items: center;
  padding-top: 9px;
  border-top: 1px solid var(--border-subtle);
}
.att .roster {
  gap: 9px;
}
.att .pupil {
  display: flex;
  align-items: center;
  gap: 5px;
  flex-wrap: wrap;
}
.att .pupil .pill {
  padding: 2px 5px;
  font-size: 12px;
}
.att .reset-mark {
  color: var(--text-muted);
  padding: 7px;
  border-radius: var(--radius-sm);
}
.att .reset-mark:hover {
  background: var(--bg-subtle);
  color: var(--brand);
}
.att .segments {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-md);
  overflow: hidden;
}
.att .segments button {
  color: var(--text-secondary);
  font-size: 13px;
  min-height: 36px;
  outline-offset: -3px;
}
.att .segments button + button {
  border-left: 1px solid var(--border-subtle);
}
.att .segments button[aria-pressed='false']:hover:not(:disabled) {
  color: var(--brand);
  background: var(--bg-subtle);
}
.att .segments button[aria-pressed='true'] {
  background: var(--warning-bg);
  color: var(--warning);
  box-shadow: inset 0 -3px currentColor;
  font-weight: 700;
  opacity: 1;
}
.att .segments .present[aria-pressed='true'] {
  background: var(--success-bg);
  color: var(--success);
}
.att .segments .absent[aria-pressed='true'] {
  background: var(--danger-bg);
  color: var(--danger);
}
.att .segments .leave[aria-pressed='true'] {
  background: var(--bg-subtle);
  color: var(--brand);
}
.att .rollline :is(button, input) {
  scroll-margin-bottom: 155px;
}
/* Keep this outside the roster because .board clips its descendants. */
.att .sticky-bar {
  position: sticky;
  bottom: 0;
  z-index: 2;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 15px;
  padding: 12px 18px calc(12px + env(safe-area-inset-bottom, 0px));
  background: var(--bg-surface);
  box-shadow: var(--shadow-float);
}
.att .review-note {
  flex-basis: 100%;
}
@media (max-width: 740px) {
  .att .rollline {
    grid-template-columns: minmax(0, 1fr);
    gap: 7px;
  }
  .att .segments button {
    min-height: 42px;
    font-size: 14px;
  }
  .att .pupil {
    min-height: 31px;
  }
}
@media (max-width: 620px) {
  .att .block {
    padding: 14px;
  }
  .att .row,
  .att .bar {
    gap: 7px;
  }
  .att .formfields label {
    flex: auto;
  }
  .att .formfields input,
  .att .formfields select {
    width: 100%;
  }
  .att .sticky-bar {
    padding: 10px 12px calc(10px + env(safe-area-inset-bottom, 0px));
    gap: 7px;
  }
  .att .sticky-bar .actions {
    flex-basis: 100%;
  }
  .att .sticky-bar .btn {
    flex: 1;
  }
  .att .formfields label.grow {
    flex-basis: 100%;
  }
}
</style>
