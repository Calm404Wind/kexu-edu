<script setup>
import { ref, computed } from 'vue';
import { ClipboardCheck, Trash2, ArrowRightLeft, Pencil } from 'lucide-vue-next';
import { add, mon, time, dateName } from '../utils/date.js';
import { kinds, types, subjectClass, names } from '../utils/schedule.js';
import BaseDialog from './BaseDialog.vue';
const props = defineProps({
  request: Object,
  route: Object,
  filters: Object,
  canPlan: Boolean,
  official: Boolean,
  db: Object,
  api: Function,
});
const emit = defineEmits(['close', 'saved', 'focus', 'attend']);
const { api, filters } = props;
const tab = ref(props.route.page === 'week' ? props.route.tab : 'group');
const week = ref(props.route.week);
const current = computed(() => filters[tab.value]);
const which = computed(() => props.route.tab);
const f = ref({}),
  modal = ref(''),
  err = ref(''),
  conflicts = ref([]),
  confirm = ref(false),
  saving = ref(false);
function close() {
  if (!saving.value) emit('close');
}
function focus(t, n) {
  emit('focus', t, n);
}
function attend() {
  emit('attend', f.value.id);
}
function reviewDrafts(lesson) {
  const root = lesson.origin_id || lesson.id;
  const items = props.db.lessons.filter((x) => !x.published && (x.origin_id || x.id) === root);
  show('publish', { items });
}
function show(m, x = {}) {
  f.value = structuredClone(JSON.parse(JSON.stringify(x)));
  modal.value = m;
  err.value = '';
  conflicts.value = [];
  confirm.value = false;
}
function create(d = week.value, s = '08:00', e = '08:55') {
  const t = tab.value,
    g = t === 'group' ? current.value : '',
    stu = t === 'student' ? [current.value] : props.db.rosters[g] || [];
  show('edit', {
    published: !props.official,
    date: d,
    start: s,
    end: e,
    kind: '班課',
    subject: '',
    teacher: t === 'teacher' ? current.value : '',
    room: t === 'room' ? current.value : '',
    group: g,
    people: stu.join('、'),
    note: '',
  });
}
function edit(x) {
  show('edit', { ...x, people: x.students.join('、') });
}
function resolve(p) {
  show('edit', {
    ...p.data,
    published: true,
    pending_id: p.id,
    people: '',
    note: p.data.note || '',
    alert: p.reason,
  });
}
function move(x) {
  show('edit', {
    date: x.date,
    start: x.start,
    end: x.end,
    kind: '一對一',
    subject: '',
    teacher: '',
    room: '',
    group: '',
    people: x.students[0],
    origin_id: x.id,
    options: x.students,
    note: '',
    baseTitle: x.subject,
  });
}
function fillGroup() {
  const roster = props.db.rosters[f.value.group];
  f.value.people = roster?.join('、') || '';
}
function openCopy() {
  show('copy', {
    published: !props.official,
    from: week.value,
    to: add(week.value, 7),
    group: filters.group,
    changes: false,
  });
}
function resource(n = '') {
  show('resource', {
    kind: which.value,
    name: n,
    existing: !!n,
    people: (props.db.rosters[n] || []).join('、'),
  });
}
function rest() {
  show('rest', {
    date: week.value,
    start: '12:00',
    end: '14:00',
    teacher: filters.teacher,
    reason: '休息',
  });
}
function setPupil(n) {
  let a = names(f.value.people);
  if (a.includes(n)) a = a.filter((v) => v !== n);
  else if (f.value.kind === '一對一') a = [n];
  else a.push(n);
  f.value.people = a.join('、');
}
const buttonCaption = computed(
  () =>
    ({
      edit: f.value.id ? '儲存修改' : f.value.origin_id ? '確認轉課' : '儲存課次',
      rest: '設定禁排',
      copy: '複製課表',
      publish: '確認發布',
      resource: '儲存資料',
      unrest: '解除禁排',
      detail: '確認取消課次',
    })[modal.value],
);
async function save() {
  if (saving.value || !props.canPlan) return;
  saving.value = true;
  err.value = '';
  conflicts.value = [];
  const x = { ...f.value };
  let result,
    msg = '已儲存',
    dest,
    selected;
  try {
    switch (modal.value) {
      case 'edit':
        x.students = names(x.people);
        for (const k of ['people', 'options', 'alert', 'baseTitle', 'displaced']) delete x[k];
        result = await api('lessons' + (x.id ? '/' + x.id : ''), x.id ? 'PUT' : 'POST', x);
        msg = x.origin_id ? '已更新原課和轉課名單' : x.id ? '課次已更新' : '已新增課次';
        week.value = mon(result.date);
        if (props.route.page === 'home') dest = 'week';
        if (x.origin_id) {
          dest = 'week';
          tab.value = 'student';
          selected = x.students[0];
        } else if (x.pending_id) {
          tab.value = 'group';
          selected = x.group;
          dest = 'week';
        } else if (
          !(tab.value === 'student' ? x.students.includes(current.value) : x[tab.value] === current.value)
        ) {
          const t = ['group', 'teacher', 'student', 'room'].find((k) =>
            k === 'student' ? x.students.length : x[k],
          );
          if (t) {
            tab.value = t;
            selected = t === 'student' ? x.students[0] : x[t];
          }
        }
        break;
      case 'detail':
        result = await api('lessons/' + x.id + '?version=' + x.version, 'DELETE');
        msg = result.restored?.length ? '轉課已取消，已恢復原課名單' : '課次已取消';
        break;
      case 'rest':
        await api('rests', 'POST', x);
        week.value = mon(x.date);
        msg = '已設定禁排時段';
        break;
      case 'unrest':
        await api('rests/' + x.id, 'DELETE');
        msg = '已解除禁排';
        break;
      case 'publish':
        result = await api('publish', 'POST', { items: x.items.map(({ id, version }) => ({ id, version })) });
        msg = '已發布 ' + result.count + ' 節課';
        break;
      case 'copy':
        x.to = mon(x.to);
        result = await api('copy', 'POST', x);
        week.value = x.to;
        tab.value = 'group';
        selected = x.group;
        msg = '已複製 ' + result.count + ' 節課';
        break;
      case 'resource':
        if (x.kind === 'group') x.students = names(x.people);
        await api('resources', 'POST', x);
        msg = '已更新' + types[x.kind] + '資料';
        break;
    }
    const patch = { week: week.value };
    if (dest === 'week' || props.route.page === 'week') {
      Object.assign(patch, { page: 'week', tab: tab.value, resource: selected || current.value });
    }
    saving.value = false;
    emit('saved', patch, msg);
  } catch (e) {
    err.value = e.message;
    conflicts.value = e.conflicts || [];
    requestAnimationFrame(() =>
      document.querySelector('.dialog .error')?.scrollIntoView({ block: 'nearest' }),
    );
  } finally {
    saving.value = false;
  }
}
const title = computed(
  () =>
    ({
      detail: '課次詳情',
      edit: f.value.origin_id
        ? '安排個別調課'
        : f.value.id
          ? '修改課次'
          : f.value.pending_id
            ? '處理待排課次'
            : '新增課次',
      unrest: '解除禁排時段',
      rest: '新增教師禁排',
      resource: (f.value.existing ? '編輯' : '新增') + types[f.value.kind],
      copy: '複製班級週課表',
      publish: '核對待發布課次',
    })[modal.value],
);
const { kind, data } = props.request;
switch (kind) {
  case 'create':
    create(data?.date, data?.start, data?.end);
    break;
  case 'resolve':
    resolve(data);
    break;
  case 'resource':
    resource(data);
    break;
  case 'rest':
    rest();
    break;
  case 'copy':
    openCopy();
    break;
  default:
    show(kind, data);
}
defineExpose({ changedView: () => !saving.value });
</script>
<template>
  <BaseDialog
    :key="modal"
    :title="title"
    :busy="saving"
    @close="close"
    @submit="(modal !== 'detail' || confirm) && save()"
  >
    <template v-if="modal === 'detail'">
      <div class="hero" :class="subjectClass(f)">
        <h2>
          {{ f.subject }} <small>{{ f.kind }}</small>
        </h2>
        <div>{{ f.date }}　週{{ dateName(f.date) }}　{{ time(f) }}</div>
      </div>
      <dl>
        <dt>班級</dt>
        <dd>{{ f.group || '獨立課次' }}</dd>
        <dt>任課教師</dt>
        <dd>{{ f.teacher || '待指定' }}</dd>
        <dt>教室</dt>
        <dd>{{ f.room || '待指定' }}</dd>
        <dt>課次編號</dt>
        <dd>
          #{{ f.id }} <template v-if="f.origin_id"> · 原課 #{{ f.origin_id }}</template>
        </dd>
        <dt>資料來源</dt>
        <dd>{{ f.source || '手動' }}</dd>
        <template v-if="f.note"
          ><dt>備註</dt>
          <dd>{{ f.note }}</dd></template
        >
      </dl>
      <div class="sub">應到名單 · {{ f.students.length }} 人</div>
      <div class="pills">
        <button
          type="button"
          v-for="n in f.students"
          @click="
            close();
            focus('student', n);
          "
        >
          {{ n }}
        </button>
        <p v-if="!f.students.length">原表未提供學生名單，可在修改課次時補上。</p>
      </div>
      <p v-if="f.displaced.length" class="info">
        已轉課 {{ f.displaced.join('、') }}。請先取消相應的替代課次，才可編輯或取消這節原課。
      </p>
      <p v-if="f.origin_id" class="info">取消此課次後，系統會自動把學生放回原課名單。</p>
      <button class="btn primary" type="button" v-if="!confirm && f.published" @click="attend">
        <ClipboardCheck />點名與實授
      </button>
      <div v-if="!f.published && !confirm" class="info">
        未發布的課次僅教務與主管可見。
        <button type="button" class="text" v-if="canPlan" @click="reviewDrafts(f)">核對並發布</button>
      </div>
      <div v-if="confirm" class="error">確認取消這節課嗎？課次將從四種課表移除。</div>
    </template>
    <template v-if="modal === 'publish'">
      <div>共 {{ f.items.length }} 節，含關聯調課。發布後，任課教師和班主任可查看並辦理考勤。</div>
      <div class="info" v-if="f.items.some((x) => !x.teacher || !x.students.length)">
        部分課次缺少教師或名單，需補齊才能點名。
      </div>
      <div class="previewLesson" v-for="x in f.items" :key="x.id">
        <strong>{{ x.date }}　{{ time(x) }}　{{ x.subject }}</strong>
        <p>{{ x.group || x.kind }} · {{ x.teacher || '未排教師' }} · {{ x.students.length }} 人</p>
      </div>
    </template>
    <label class="check" v-if="modal === 'copy' || (modal === 'edit' && !f.id && !f.origin_id)"
      ><input type="checkbox" v-model="f.published" />儲存後立即發布，取消勾選則存為草稿</label
    >
    <div class="info" v-if="modal === 'edit' && f.id">
      此課次{{ f.published ? '已發布，修改會同步至職員課表。' : '仍為草稿，修改後可另行發布。' }}
    </div>
    <template v-if="modal === 'edit' || modal === 'rest'">
      <div class="info" v-if="f.alert">原表 {{ f.source }}　{{ f.alert }}</div>
      <div class="info" v-if="f.origin_id">
        從「{{ f.baseTitle }}」轉出。學生會在相同時段改上新課，原班其他人保持不變。
      </div>
      <div class="pair" v-if="modal === 'edit'">
        <label
          >科目<input
            required
            list="subjects"
            v-model.trim="f.subject"
            maxlength="100"
            placeholder="例如數學"
        /></label>
        <label
          >上課形式<select v-model="f.kind">
            <option v-for="k in f.origin_id ? ['一對一', '一對二', '一對三', '個別調課'] : kinds" :value="k">
              {{ k }}
            </option>
          </select></label
        >
      </div>
      <label
        >日期<input
          type="date"
          v-model="f.date"
          required
          min="2001-01-01"
          max="2098-12-31"
          :disabled="!!f.origin_id"
      /></label>
      <div class="pair">
        <label>開始時間<input type="time" v-model="f.start" required :disabled="!!f.origin_id" /></label
        ><label>結束時間<input type="time" v-model="f.end" required :disabled="!!f.origin_id" /></label>
      </div>
      <label v-if="modal === 'edit' && !f.origin_id"
        >班級（更換後會載入該班預設名單）<input
          v-model.trim="f.group"
          list="groups"
          placeholder="選擇或輸入班級"
          @change="fillGroup"
          maxlength="120"
      /></label>
      <div class="pair">
        <label
          >教師<input
            v-model.trim="f.teacher"
            :required="modal === 'rest'"
            placeholder="選擇或輸入教師"
            list="teachers"
            maxlength="120" /></label
        ><label v-if="modal === 'edit'"
          >教室<input v-model.trim="f.room" placeholder="選擇或輸入教室" list="rooms" maxlength="120"
        /></label>
      </div>
      <label v-if="modal === 'rest'">禁排原因<input v-model="f.reason" maxlength="500" /></label>
      <template v-else>
        <div class="sub">參課學生 · {{ names(f.people).length }} 人</div>
        <div class="pills choose" v-if="f.origin_id">
          <button
            type="button"
            v-for="n in f.options"
            :class="{ picked: names(f.people).includes(n) }"
            @click="setPupil(n)"
          >
            {{ n }}
          </button>
        </div>
        <template v-else>
          <textarea
            v-model="f.people"
            rows="3"
            placeholder="使用頓號、逗號或換行分隔，留空表示尚無名單"
          ></textarea>
          <div class="attach">
            <select
              @change="
                if ($event.target.value && !names(f.people).includes($event.target.value))
                  setPupil($event.target.value);
                $event.target.value = '';
              "
            >
              <option value="">＋ 從已有學生加入</option>
              <option v-for="n in db.resources.student">{{ n }}</option></select
            ><button type="button" class="text" @click="f.people = ''">清空名單</button>
          </div>
        </template>
        <label
          >備註<textarea v-model.trim="f.note" maxlength="2000" rows="2" placeholder="選填"></textarea>
        </label>
      </template>
    </template>
    <template v-if="modal === 'resource'">
      <label
        >{{ types[f.kind] }}名稱<input
          required
          v-model.trim="f.name"
          :disabled="f.existing"
          maxlength="120"
          placeholder="請輸入唯一名稱或代號"
      /></label>
      <label v-if="f.kind === 'group'"
        >預設學生名單 · {{ names(f.people).length }} 人<textarea
          rows="7"
          placeholder="學生名稱以頓號、逗號或換行分隔"
          v-model="f.people"
        ></textarea>
      </label>
      <p>同名資料視作同一資源。如有同名，請附加編號以作區分。</p>
    </template>
    <template v-if="modal === 'unrest'"
      ><p>{{ f.teacher }}　{{ f.date }}　{{ time(f) }}</p>
      <p>解除後，可以重新安排這個時段的課程。</p></template
    >
    <template v-if="modal === 'copy'"
      ><label
        >班級<select v-model="f.group">
          <option v-for="g in db.resources.group">{{ g }}</option>
        </select></label
      >
      <label>來源週<input type="date" disabled v-model="f.from" /></label>
      <label
        >目標週的任意日期<input type="date" min="2001-01-01" max="2098-12-31" v-model="f.to" required
      /></label>
      <p v-if="f.to">將排入 {{ mon(f.to) }} 至 {{ add(mon(f.to), 6) }}。</p>
      <label class="check"><input type="checkbox" v-model="f.changes" />一併複製個人調課及個輔</label>
      <div class="info">
        未勾選時，學生依原班名單上課。遇到任何衝突都會撤回整週複製，不會覆蓋既有課表。
      </div></template
    >
    <div class="error" role="alert" v-if="err">
      {{ err }}
      <div v-for="c in conflicts.slice(0, 4)">
        {{ c.type }} · {{ c.resource }}　{{ c.date }} {{ time(c) }} {{ c.subject }}
      </div>
      <div v-if="conflicts.length > 4">另有 {{ conflicts.length - 4 }} 項衝突。</div>
    </div>
    <template #footer>
      <button v-if="modal === 'detail' && !canPlan" type="button" class="btn" @click="close">關閉</button>
      <template v-else-if="modal === 'detail' && !confirm">
        <button
          type="button"
          class="text danger"
          :disabled="!!f.displaced.length"
          @click="
            confirm = true;
            err = '';
          "
        >
          <Trash2 />取消課次
        </button>
        <div class="spacer"></div>
        <button v-if="!f.origin_id && f.students.length" type="button" class="btn" @click="move(f)">
          <ArrowRightLeft />個別調課
        </button>
        <button v-if="!f.origin_id && !f.displaced.length" type="button" class="btn primary" @click="edit(f)">
          <Pencil />修改
        </button>
        <button type="button" v-if="f.origin_id" class="btn" @click="close">關閉</button>
      </template>
      <template v-else
        ><button type="button" class="btn" @click="confirm ? (confirm = false) : close()">返回</button>
        <button class="btn primary" :class="{ redbtn: confirm || modal === 'unrest' }" :disabled="saving">
          {{ saving ? '處理中…' : buttonCaption }}
        </button></template
      >
    </template>
  </BaseDialog>
</template>
