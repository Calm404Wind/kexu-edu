<script setup>
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue';
import { ArrowLeft, ChevronLeft, ChevronRight, RefreshCw, Undo2 } from 'lucide-vue-next';
import { today, now, add, mon, minutesBetween, dayNames, weekDays } from './utils/date.js';
import { useDebounce } from './utils/useDebounce.js';

const props = defineProps({
  api: Function,
  user: Object,
  db: Object,
  toast: Function,
  week: String,
  lessonId: Number,
  routeTab: String,
});
const emit = defineEmits(['refresh', 'tab', 'week', 'lesson']);
const academic = computed(() => ['admin', 'academic'].includes(props.user.role));
const staff = computed(() => academic.value || props.user.role === 'mentor');
const teacher = computed(() => props.user.role === 'teacher');
const status = { blank: '未點名', draft: '草稿', submitted: '待覆核', approved: '已核准' };
const roll = { present: '出席', late: '遲到', early: '早退', leave: '請假', absent: '缺勤' };
const leaves = { requested: '待審批', approved: '待銷假', returned: '已銷假', rejected: '已駁回' };
const tabs = computed(() => ({
  roll: '逐課點名',
  follow: '缺勤跟進',
  ...(teacher.value ? {} : { leave: '請銷假', campus: '到離校' }),
}));
const fmt = (d) => d?.slice(0, 16).replace('T', ' ');
const week = computed(() => mon(props.week || today()));
const tab = computed(() => (Object.hasOwn(tabs.value, props.routeTab) ? props.routeTab : 'roll'));
const loadingWeek = ref(false),
  loadingLesson = ref(false),
  saving = ref(false);
const busy = computed(() => loadingWeek.value || loadingLesson.value || saving.value);
const error = ref('');
const data = ref(null),
  detail = ref(null);
const search = ref(''),
  stage = ref(''),
  day = ref(''),
  onlyPending = ref(false);
const byName = ref('');
const studentQuery = useDebounce(byName);
const lessonQuery = useDebounce(search);
const people = computed(
  () => data.value?.pupils.filter((x) => x.student.includes(studentQuery.value.trim())) || [],
);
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
        [l.subject, l.teacher, l.group, l.room].join(' ').includes(lessonQuery.value.trim()),
    ) || [],
);
const editable = computed(
  () =>
    (teacher.value || academic.value) && (!detail.value?.record || detail.value.record.status === 'draft'),
);
const missing = computed(() => data.value?.missing.filter((x) => !onlyPending.value || !x.result) || []);
const followKey = (row) => row.lesson_id + '/' + row.student;
const label = (id) => {
  const l = data.value.lessons.find((x) => x.id === id);
  return l ? [l.date.slice(5), l.start, l.subject, l.group, l.teacher].join(' ') : '#' + id;
};
const marks = computed(() => detail.value?.marks || []);
const pending = computed(() => marks.value.filter((x) => x.status === 'pending').length);
const stats = computed(() => {
  const s = data.value.stats;
  return [
    ['應到人次', s.expected],
    ['出席', s.present],
    ['遲到 / 早退', s.late + ' / ' + s.early],
    ['請假', s.leave],
    ['缺勤', s.absent],
    ['未點 / 待核', s.unmarked + s.pending],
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
  if (saving.value) return false;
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
function setMark(row, value) {
  if (busy.value || !editable.value || (value === 'leave' && !row.approved_leave)) return;
  row.status = value;
}
function completeRoll() {
  for (const row of marks.value) {
    if (row.status === 'pending') row.status = row.approved_leave ? 'leave' : 'present';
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
  <section class="att" :class="{ changing: loadingWeek && !lessonId }" :aria-busy="busy">
    <div class="bar">
      <template v-if="lessonId">
        <button class="btn" :disabled="saving" @click="emit('lesson', null)"><ArrowLeft />返回清單</button>
        <strong v-if="detail"
          >{{ detail.lesson.date }}　{{ detail.lesson.start }}–{{ detail.lesson.end }}</strong
        >
      </template>
      <template v-else>
        <div class="tabs">
          <button
            v-for="(item, i) in tabs"
            :key="i"
            :disabled="busy"
            :class="{ chosen: tab === i }"
            :aria-pressed="tab === i"
            @click="tab !== i && emit('tab', i)"
          >
            {{ item
            }}<span v-if="i === 'follow' && data?.stats.missing" class="count">{{ data.stats.missing }}</span>
          </button>
        </div>
        <div class="row">
          <button class="btn" :disabled="busy" aria-label="上一週" @click="changeWeek(add(week, -7))">
            <ChevronLeft />
          </button>
          <input
            aria-label="選取週內日期"
            type="date"
            min="2001-01-01"
            max="2098-12-31"
            :value="week"
            :disabled="busy"
            @change="
              changeWeek($event.target.value);
              $event.target.value = week;
            "
          />
          <button class="btn" :disabled="busy" aria-label="下一週" @click="changeWeek(add(week, 7))">
            <ChevronRight />
          </button>
          <button class="btn" :disabled="busy" @click="changeWeek(today())">本週</button>
        </div>
      </template>
      <button class="btn" :disabled="busy" @click="reload" aria-label="重新載入" title="重新載入">
        <RefreshCw />
      </button>
    </div>
    <p role="alert" class="notice" v-if="error">{{ error }}</p>
    <div class="empty board" v-if="lessonId ? !detail : !data">
      {{ busy ? '正在讀取考勤資料…' : '未取得考勤資料，請重新載入。' }}
    </div>

    <template v-else-if="detail">
      <div class="board block">
        <div class="bar">
          <h2>{{ detail.lesson.subject }} · {{ detail.lesson.group || detail.lesson.kind }}</h2>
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
          <button class="btn" v-if="editable && pending" :disabled="busy" @click="completeRoll">
            其餘出席，保留已批假
          </button>
        </div>
        <p class="notice" v-if="!marks.length || !detail.lesson.teacher">
          請先回課表補齊教師與學生名單，才能點名及提交實授。
        </p>
        <div v-for="row in marks" :key="row.student" class="rollline">
          <div class="pupil">
            <strong>{{ row.student }}</strong>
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
          <button class="btn" :disabled="busy || !duration || unconfirmedLeave" @click="save('draft')">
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
          placeholder="覆核意見，退回時必填"
          aria-label="覆核意見"
          maxlength="500"
          :disabled="busy"
        />
        <div class="row actions">
          <button class="btn" :disabled="busy || !detail.note.trim()" @click="review('return')">
            退回修改
          </button>
          <button class="btn primary" :disabled="busy" @click="review('approve')">核准並鎖定</button>
        </div>
      </div>
    </template>

    <template v-else-if="tab === 'roll'">
      <div class="board metrics">
        <div v-for="[name, value] in stats" :key="name">
          <span>{{ name }}</span
          ><strong>{{ value }}</strong>
        </div>
      </div>
      <details class="board pupils">
        <summary>每週學生出勤統計　{{ data.pupils.length }} 人</summary>
        <div class="bar">
          <input type="search" aria-label="搜尋學生統計" placeholder="搜尋學生" v-model="byName" />
          <span class="muted">統計全週課次，含草稿。未點及待核另列。</span>
        </div>
        <div class="pupilrow" v-for="p in people" :key="p.student">
          <strong>{{ p.student }}</strong>
          <span>應到 {{ p.expected }}</span
          ><span>出席 {{ p.present }}</span
          ><span>遲到 {{ p.late }}</span> <span>早退 {{ p.early }}</span
          ><span>請假 {{ p.leave }}</span> <span :class="{ warn: p.absent }">缺勤 {{ p.absent }}</span
          ><span>待點 {{ p.pending + p.unmarked }}</span>
        </div>
        <div v-if="!people.length" class="empty">找不到符合條件的學生。</div>
      </details>
      <div class="board block">
        <div class="bar">
          <div class="row filters">
            <input
              type="search"
              v-model="search"
              placeholder="搜尋科目、教師、班級或課室"
              aria-label="搜尋課次"
            />
            <select v-model="day" aria-label="日期">
              <option value="">全週</option>
              <option v-for="(date, i) in days" :value="date" :key="date">
                {{ date.slice(5) }} {{ dayNames[i] }}
              </option>
            </select>
            <select v-model="stage" aria-label="實授狀態">
              <option value="">所有狀態</option>
              <option v-for="(name, id) in status" :value="id" :key="id">{{ name }}</option>
            </select>
          </div>
          <small class="muted">全週統計含草稿　清單 {{ records.length }} 節</small>
        </div>
        <div v-if="!records.length" class="empty">所選範圍沒有課次。</div>
        <button
          class="lesson"
          v-for="l in records"
          :key="l.id"
          :disabled="busy"
          @click="emit('lesson', l.id)"
        >
          <div>
            <strong>{{ l.date.slice(5) }}　{{ l.start }}–{{ l.end }}</strong
            ><small>{{ l.teacher || '未排教師' }} · {{ l.room || '未排課室' }}</small>
          </div>
          <div>
            <strong>{{ l.subject }}</strong
            ><small>{{ l.group || l.kind }}</small>
          </div>
          <span class="muted">{{ l.expected ? '已點 ' + l.marked + ' / ' + l.expected : '待補名單' }}</span>
          <span class="pill" :class="l.record?.status">{{ status[l.record?.status || 'blank'] }}</span>
          <ChevronRight />
        </button>
      </div>
    </template>

    <div class="board block" v-else-if="tab === 'follow'">
      <div class="bar">
        <h3>本週缺勤　{{ data.stats.missing }} 筆待跟進</h3>
        <label class="row"><input type="checkbox" v-model="onlyPending" />只看待跟進</label>
      </div>
      <div v-if="!missing.length" class="empty">沒有符合條件的缺勤紀錄。</div>
      <div class="entry" v-for="r in missing" :key="followKey(r)">
        <div class="bar">
          <strong
            >{{ r.student }}　<button class="link" :disabled="busy" @click="emit('lesson', r.lesson_id)">
              {{ label(r.lesson_id) }}
            </button></strong
          >
          <span class="pill" :class="r.result ? 'approved' : 'submitted'">{{
            r.result ? '已處理' : '待跟進'
          }}</span>
        </div>
        <p v-if="r.note">點名備註　{{ r.note }}</p>
        <p v-if="r.result" class="muted">{{ r.by_user }}　{{ r.result }}</p>
        <form v-else-if="staff" class="row" @submit.prevent="follow(r)">
          <input
            class="grow"
            required
            v-model="followText[followKey(r)]"
            :aria-label="r.student + '跟進結果'"
            maxlength="500"
            placeholder="填寫聯絡情況及跟進結果"
          />
          <button class="btn primary" :disabled="busy">完成跟進</button>
        </form>
      </div>
    </div>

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
      <div class="board block">
        <h3>本週假單及逾期未結事項</h3>
        <p class="muted">教務核准後，對應課次會提示已批假。銷假會更新請假時段，返校另在「到離校」登記。</p>
        <div v-if="!data.leaves.length" class="empty">暫無假單。</div>
        <div v-for="r in data.leaves" :key="r.id" class="entry">
          <div class="bar">
            <strong>{{ r.student }}　{{ fmt(r.starts) }} 至 {{ fmt(r.ends) }}</strong>
            <span class="pill" :class="r.overdue ? 'absent' : r.status">{{
              r.overdue ? '逾期未銷假' : leaves[r.status]
            }}</span>
          </div>
          <p>{{ r.reason }}</p>
          <p class="muted">
            登記人 {{ r.submitted_by }}
            <template v-if="r.reviewed_by"> · 審批人 {{ r.reviewed_by }}　{{ r.review_note }}</template>
            <template v-if="r.returned_at">
              · 返校 {{ fmt(r.returned_at) }} · 銷假人 {{ r.returned_by }}</template
            >
          </p>
          <div v-if="academic && r.status === 'requested'" class="row">
            <input
              class="grow"
              v-model="reply[r.id]"
              maxlength="500"
              :aria-label="r.student + '審批意見'"
              placeholder="審批意見，駁回時必填"
            />
            <button class="btn" :disabled="busy || !reply[r.id]?.trim()" @click="decide(r, 'reject')">
              駁回
            </button>
            <button class="btn primary" :disabled="busy" @click="decide(r, 'approve')">核准請假</button>
          </div>
          <div class="row formfields" v-if="staff && r.status === 'approved'">
            <label>實際返校<input type="datetime-local" v-model="returns[r.id]" /></label>
            <button class="btn" :disabled="busy || !returns[r.id]" @click="decide(r, 'return')">
              確認銷假
            </button>
          </div>
        </div>
      </div>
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
      <div class="board block">
        <h3>本週到離校紀錄　{{ data.events.length }} 筆</h3>
        <div class="empty" v-if="!data.events.length">暫無到離校紀錄。</div>
        <div class="entry" v-for="r in data.events" :key="r.id">
          <div class="row">
            <strong>{{ r.student }}</strong
            ><span class="pill" :class="{ approved: r.direction === 'in' }">{{
              r.direction === 'in' ? '到校' : '離校'
            }}</span>
            {{ fmt(r.stamp) }}<span class="muted">登記人 {{ r.by_user }}</span>
          </div>
          <p v-if="r.note">{{ r.note }}</p>
        </div>
      </div>
    </template>
  </section>
</template>

<style scoped>
.att {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
  overflow-wrap: anywhere;
}
.att > * {
  min-width: 0;
}
.att.changing > .board:not(.empty) {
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
.att .bar,
.att .tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}
.att .bar {
  justify-content: space-between;
}
.att .tabs {
  gap: 2px;
  height: auto;
  padding: 4px;
  background: var(--bg-subtle);
  border-radius: var(--radius-md);
}
.att .tabs button {
  min-height: 35px;
}
.att .count {
  border-radius: var(--radius-md);
  background: var(--danger);
  color: var(--bg-surface);
  padding: 0 6px;
  font-size: 12px;
}
.att .muted {
  color: var(--text-muted);
  font-weight: 400;
  font-size: 13px;
}
.att .empty {
  text-align: center;
  padding: 36px 12px;
  color: var(--text-muted);
}
.att .notice {
  border-radius: var(--radius-sm);
  color: var(--warning);
  padding: 11px 14px;
  background: var(--warning-bg);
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
.att .metrics {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  padding: 18px 0;
  row-gap: 16px;
}
.att .metrics div {
  padding: 0 16px;
  border-right: 1px solid var(--border-subtle);
  color: var(--text-muted);
  font-size: 13px;
}
.att .metrics div:last-child {
  border-right: none;
}
.att .metrics strong {
  display: block;
  color: var(--text-primary);
  font-size: 22px;
  font-variant-numeric: tabular-nums;
}
.att .metrics div:nth-child(5) strong {
  color: var(--danger);
}
.att .pupils {
  padding: 12px 20px;
}
.att summary {
  cursor: pointer;
  font-weight: 600;
}
.att .pupils .bar {
  margin: 13px 0;
}
.att .pupilrow {
  display: grid;
  grid-template-columns: 1.5fr repeat(7, 1fr);
  gap: 5px;
  padding: 10px 0;
  color: var(--text-secondary);
  border-top: 1px solid var(--border-subtle);
  font-size: 13px;
}
.att .pupilrow .warn {
  color: var(--danger);
  font-weight: 600;
}
.att .filters input {
  width: 235px;
}
.att .lesson {
  display: grid;
  grid-template-columns: minmax(152px, 1fr) minmax(120px, 1fr) minmax(95px, auto) 77px 20px;
  gap: 10px;
  width: 100%;
  text-align: left;
  white-space: normal;
  justify-items: start;
  padding: 13px 6px;
  margin-bottom: -14px;
  border-top: 1px solid var(--border-subtle);
}
.att .lesson:last-child {
  margin-bottom: 0;
}
.att .lesson:hover {
  background: var(--bg-subtle);
}
.att .lesson small {
  display: block;
  color: var(--text-muted);
  font-size: 13px;
}
.att .pill {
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
.att .entry {
  display: grid;
  gap: 9px;
  padding-top: 13px;
  border-top: 1px solid var(--border-subtle);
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
@media (max-width: 980px) {
  .att .pupilrow {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
  .att .metrics {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
  .att .lesson {
    grid-template-columns: 1.2fr 1fr;
    gap: 6px;
  }
  .att .lesson svg {
    display: none;
  }
  .att .lesson > :nth-child(even) {
    justify-self: end;
    text-align: right;
  }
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
  .att {
    gap: 12px;
  }
  .att .block {
    padding: 14px;
  }
  .att .row,
  .att .bar {
    gap: 7px;
  }
  .att .bar > .tabs {
    width: 100%;
  }
  .att .tabs button {
    padding: 0 7px;
    flex: 1 1 45%;
    min-height: 39px;
  }
  .att .btn {
    min-height: 40px;
    padding: 0 10px;
  }
  .att .metrics div {
    padding: 0 9px;
    font-size: 12px;
  }
  .att .metrics strong {
    font-size: 19px;
  }
  .att .filters input {
    width: 100%;
  }
  .att .filters select,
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
  .att .lesson {
    padding: 11px 0;
    font-size: 13px;
  }
  .att .lesson small {
    font-size: 12px;
  }
  .att .formfields label.grow {
    flex-basis: 100%;
  }
}
</style>
