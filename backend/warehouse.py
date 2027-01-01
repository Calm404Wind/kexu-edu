"""School resource catalogue, append-only stock movements and live class distribution."""
import math
from uuid import uuid4

from fastapi import APIRouter
from psycopg.types.json import Jsonb

import core
import engine as E
import warehouse_files


router = APIRouter(prefix='/api/warehouse')
router.include_router(warehouse_files.router)
WRITERS = ('academic', 'store')
READERS = (*WRITERS, 'director')
# Updating the catalogue or a class plan must not allow physical stock changes.
STOCK_WRITERS = ('store', 'admin')
UNITS = {'book': '本', 'exam': '份', 'material': '份', 'device': '台'}
ACTIONS = {'in': '入庫', 'out': '領用', 'count': '盤點', 'loan': '設備借出',
           'return': '退回', 'back': '設備歸還'}
MAX_QTY = 1_000_000_000


def init(c):
    c.execute("""
        CREATE TABLE IF NOT EXISTS warehouse_item (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            version integer NOT NULL DEFAULT 1,
            kind text NOT NULL CHECK (kind IN ('book','exam','material','device')),
            code text NOT NULL, title text NOT NULL, edition text NOT NULL,
            subject text NOT NULL, unit text NOT NULL, location text NOT NULL, room text NOT NULL,
            minimum integer NOT NULL CHECK (minimum >= 0),
            quantity integer NOT NULL DEFAULT 0 CHECK (quantity >= 0),
            loaned integer NOT NULL DEFAULT 0 CHECK (loaned IN (0,1)),
            archived boolean NOT NULL DEFAULT false, note text NOT NULL,
            extra jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(extra) = 'object'),
            CHECK (CASE WHEN kind = 'device' THEN quantity + loaned <= 1 ELSE loaned = 0 END),
            CHECK (NOT archived OR quantity + loaned = 0)
        );
        CREATE UNIQUE INDEX IF NOT EXISTS warehouse_code ON warehouse_item(lower(code));
        CREATE TABLE IF NOT EXISTS warehouse_plan (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            item_id bigint NOT NULL REFERENCES warehouse_item,
            class_name text NOT NULL, per_student integer NOT NULL CHECK (per_student BETWEEN 1 AND 1000),
            UNIQUE(item_id,class_name)
        );
        CREATE TABLE IF NOT EXISTS warehouse_move (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            item_id bigint NOT NULL REFERENCES warehouse_item,
            kind text NOT NULL CHECK (kind IN ('in','out','count','issue','return','loan','back')),
            delta integer NOT NULL, balance integer NOT NULL CHECK (balance >= 0),
            day date NOT NULL DEFAULT current_date, created timestamptz NOT NULL DEFAULT clock_timestamp(),
            operator text NOT NULL, batch text NOT NULL,
            recipient text NOT NULL, class_name text NOT NULL, student text NOT NULL, note text NOT NULL,
            ref_id bigint, UNIQUE(id,item_id), FOREIGN KEY (ref_id,item_id) REFERENCES warehouse_move(id,item_id),
            CHECK ((kind IN ('return','back')) = (ref_id IS NOT NULL)),
            CHECK (kind='count' OR (kind IN ('in','return','back') AND delta>0)
                   OR (kind IN ('issue','loan','out') AND delta<0)),
            UNIQUE(batch,student)
        );
        ALTER TABLE warehouse_move
            ADD COLUMN IF NOT EXISTS extra jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(extra)='object');
        CREATE INDEX IF NOT EXISTS warehouse_move_item ON warehouse_move(item_id,student);
        CREATE INDEX IF NOT EXISTS warehouse_move_parent ON warehouse_move(ref_id) WHERE ref_id IS NOT NULL;
    """)
    warehouse_files.init(c)


def _int(value, label, minimum=0, maximum=MAX_QTY):
    if type(value) is not int or not minimum <= value <= maximum:
        raise E.ScheduleError(f'{label}請填 {minimum} 至 {maximum} 的整數。')
    return value


def _extra(fields):
    if not isinstance(fields, dict) or len(fields) > 40:
        raise E.ScheduleError('自訂欄位最多 40 項。')
    result = {}
    for key, value in fields.items():
        name = E._text(key, '自訂欄位名稱', 60, True)
        if name in result or name in ('__proto__', 'constructor', 'prototype'):
            raise E.ScheduleError('請核對自訂欄位名稱。')
        if isinstance(value, str):
            value = E._text(value, '自訂欄位內容', 500)
        elif type(value) not in (bool, int, float) or abs(value) > 2**53-1 or not math.isfinite(value):
            raise E.ScheduleError('自訂欄位內容請使用文字、數值或布林值。')
        result[name] = value
    return Jsonb(result)


def _item(c, ident, *, version=None, allow_archived=False):
    row = c.execute('SELECT * FROM warehouse_item WHERE id=%s', (E._id(ident),)).fetchone()
    if not row:
        raise E.ScheduleError('找不到物品。', 404)
    if version is not None and E._id(version, '版本號') != row['version']:
        raise E.ScheduleError('物品或庫存已有變動，請重新整理後核對。', 409)
    if row['archived'] and not allow_archived:
        raise E.ScheduleError('物品已停用，請先重新啟用。', 409)
    return row


def _group(c, value):
    group = E._text(value, '班級', required=True)
    if not c.execute("SELECT 1 FROM resource WHERE kind='group' AND name=%s", (group,)).fetchone():
        raise E.ScheduleError('找不到班級，請先到教務開班。', 409)
    return group


def save_item(c, data):
    core.require(*WRITERS)
    core.lock_write(c)
    old = {}
    if data.get('id') is not None:
        old = _item(c, data['id'], version=E._id(data.get('version'), '版本號'), allow_archived=True)
    raw = old | data
    kind = E._text(raw.get('kind'), '類別', 16, True)
    if kind not in UNITS:
        raise E.ScheduleError('請選擇教材、試卷、教學資料或設備。')
    fields = dict(kind=kind, minimum=_int(raw.get('minimum', 0), '最低庫存'),
                  extra=_extra(raw.get('extra', {})), note=E._text(raw.get('note'), '備註', 1000),
                  archived=raw.get('archived', False))
    if type(fields['archived']) is not bool:
        raise E.ScheduleError('請核對停用狀態。')
    for k, label in [('code','物品編號'), ('title','名稱'), ('edition','版次'), ('subject','科目'),
                     ('unit','單位'), ('location','存放位置'), ('room','教室')]:
        fields[k] = E._text(raw.get(k), label, required=k in ('code', 'title'))
        if '\r' in fields[k] or '\n' in fields[k]:
            raise E.ScheduleError(f'{label}請填一行文字。')
    fields['unit'] = fields['unit'] or UNITS[kind]
    if fields['room'] and not c.execute("SELECT 1 FROM resource WHERE kind='room' AND name=%s",
                                         (fields['room'],)).fetchone():
        raise E.ScheduleError('找不到該教室，請先核對教務的教室資料。', 409)
    ident = old.get('id', 0)
    if c.execute('SELECT 1 FROM warehouse_item WHERE lower(code)=lower(%s) AND id<>%s',
                 (fields['code'], ident)).fetchone():
        raise E.ScheduleError('物品編號已使用，請核對包括停用項目在內的目錄。', 409)
    if old:
        planned = c.execute('SELECT 1 FROM warehouse_plan WHERE item_id=%s', (ident,)).fetchone()
        if fields['archived'] and (old['quantity'] or old['loaned'] or planned):
            raise E.ScheduleError('請先清空庫存、歸還設備及取消班級需求，再停用物品。', 409)
        if any(fields[k] != old[k] for k in ('kind','code','edition','unit')):
            if planned or c.execute("""SELECT 1 FROM warehouse_move WHERE item_id=%s
                                       UNION ALL SELECT 1 FROM warehouse_file WHERE item_id=%s LIMIT 1""",
                                    (ident, ident)).fetchone():
                raise E.ScheduleError('已有流水、班級需求或檔案，不能更換編號、類別、版次或單位。請另建項目。', 409)
        row = c.execute("""UPDATE warehouse_item SET
                kind=%(kind)s, code=%(code)s, title=%(title)s, edition=%(edition)s, subject=%(subject)s,
                unit=%(unit)s, location=%(location)s, room=%(room)s, minimum=%(minimum)s,
                note=%(note)s, extra=%(extra)s, archived=%(archived)s, version=version+1
                WHERE id=%(id)s RETURNING id,version""", fields | {'id':ident}).fetchone()
    else:
        row = c.execute("""INSERT INTO warehouse_item
                (kind,code,title,edition,subject,unit,location,room,minimum,note,extra,archived)
                VALUES (%(kind)s,%(code)s,%(title)s,%(edition)s,%(subject)s,
                    %(unit)s,%(location)s,%(room)s,%(minimum)s,%(note)s,%(extra)s,%(archived)s)
                RETURNING id,version""", fields).fetchone()
    action = '停用物品' if fields['archived'] else '更新物品' if old else '新增物品'
    core.audit(c, action, fields['code'])
    return dict(ok=True, **row)


def _plan(c, item_id, group):
    return c.execute("SELECT id,per_student FROM warehouse_plan WHERE item_id=%s AND class_name=%s",
                     (item_id,group)).fetchone()


def save_plan(c, data):
    core.require(*WRITERS)
    core.lock_write(c)
    row = _item(c, data.get('item_id'), version=data.get('version'))
    if row['kind'] == 'device':
        raise E.ScheduleError('設備按單台借還，不可列入班級發放。')
    group = _group(c, data.get('class_name'))
    count = _int(data.get('per_student'), '每人份數', 0, 1000)
    if 'expected_per_student' in data:
        previous = _plan(c, row['id'], group)
        if _int(data['expected_per_student'], '原每人份數', 0, 1000) != (previous or {}).get('per_student', 0):
            raise E.ScheduleError('班級需求有變動，請重新整理後核對。', 409)
    if count:
        c.execute("""INSERT INTO warehouse_plan(item_id,class_name,per_student) VALUES(%s,%s,%s)
                     ON CONFLICT(item_id,class_name) DO UPDATE SET per_student=excluded.per_student""",
                  (row['id'],group,count))
    else:
        c.execute('DELETE FROM warehouse_plan WHERE item_id=%s AND class_name=%s', (row['id'],group))
    core.audit(c, '更新班級需求' if count else '取消班級需求', f"{group} · {row['code']} · 每人 {count}")
    return dict(ok=True)


# Net holdings follow the student across transfers. Extra copies held by one
# student cannot cancel another student's shortage.
def _plans(c):
    return c.execute("""
        WITH holdings AS (
            SELECT item_id,student,-sum(delta) AS qty FROM warehouse_move
            WHERE student<>'' GROUP BY item_id,student
        ), totals AS (
            SELECT p.id,count(n.student) AS students,
                   sum(least(coalesce(h.qty,0),p.per_student))::bigint AS issued
            FROM warehouse_plan p
            LEFT JOIN home_group g ON g.class_name=p.class_name
            LEFT JOIN LATERAL unnest(g.students) n(student) ON true
            LEFT JOIN holdings h ON h.item_id=p.item_id AND h.student=n.student
            GROUP BY p.id
        )
        SELECT p.*,t.students,t.issued,t.students*p.per_student AS need,
               t.students*p.per_student-t.issued AS pending
        FROM warehouse_plan p JOIN totals t USING(id) ORDER BY p.class_name,p.id
    """).fetchall()


def roster(c, item, group):
    plan = _plan(c, item['id'], group)
    if not plan:
        raise E.ScheduleError('請先設定這個班級的發放需求。', 409)
    # Only expose the identifiers and display names needed for handing out stock.
    people = c.execute("""
        WITH held AS (
            SELECT student,class_name,-sum(delta) AS qty FROM warehouse_move
            WHERE item_id=%s AND student<>'' GROUP BY student,class_name HAVING sum(delta)<0
        ), totals AS (
            SELECT student,sum(qty)::bigint AS issued,
                   array_agg(class_name ORDER BY class_name) FILTER (WHERE class_name<>%s) AS other_classes
            FROM held GROUP BY student
        )
        SELECT n.student,coalesce(nullif(p.real_name,''),n.student) AS name,
               coalesce(t.issued,0) AS issued, greatest(%s-coalesce(t.issued,0),0) AS pending,
               coalesce(t.other_classes,'{}') AS other_classes
        FROM home_group g CROSS JOIN LATERAL unnest(g.students) WITH ORDINALITY n(student,seq)
        LEFT JOIN person_profile p ON p.kind='student' AND p.name=n.student
        LEFT JOIN totals t ON n.student=t.student
        WHERE g.class_name=%s ORDER BY n.seq
    """, (item['id'], group, plan['per_student'], group)).fetchall()
    stamp = c.execute("SELECT xmin::text AS stamp FROM home_group WHERE class_name=%s", (group,)).fetchone()
    return dict(version=item['version'], per_student=plan['per_student'], students=people,
                roster_version=str(plan['id']) + '-' + (stamp['stamp'] if stamp else '0'))

def _batch():
    return 'CK-' + uuid4().hex[:16].upper()


def _balance(c, row, quantity, loaned):
    if quantity < 0:
        raise E.ScheduleError(f"現有庫存 {row['quantity']} {row['unit']}，數量不足，請核對。", 409)
    if quantity > MAX_QTY:
        raise E.ScheduleError('庫存超過可登記上限。')
    if row['kind'] == 'device' and quantity + loaned > 1:
        raise E.ScheduleError('每個設備編號只對應一台，請為其他設備另建編號。', 409)
    return c.execute("""UPDATE warehouse_item SET quantity=%s,loaned=%s,version=version+1
                        WHERE id=%s RETURNING id,version,quantity AS balance""",
                     (quantity,loaned,row['id'])).fetchone()


def _record(c, item_id, kind, batch, delta, balance, note, recipient, group='', student='', ref_id=None, *, extra):
    return c.execute("""INSERT INTO warehouse_move
            (item_id,kind,batch,delta,balance,note,recipient,class_name,student,ref_id,operator,extra)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
            (item_id,kind,batch,delta,balance,note,recipient,group,student,ref_id,core.actor()['username'],extra)
            ).fetchone()['id']


def move(c, data):
    core.require(*STOCK_WRITERS)
    core.lock_write(c)
    row = _item(c, data.get('item_id'), version=E._id(data.get('version'), '版本號'))
    kind = E._text(data.get('kind'), '操作', 16, True)
    if kind not in ACTIONS:
        raise E.ScheduleError('請選擇庫存操作。')
    device = row['kind'] == 'device'
    if (device and kind in ('out','return')) or (not device and kind in ('loan','back')):
        raise E.ScheduleError('設備請使用借出及歸還，其他物品請使用領用及退回。')
    qty = _int(data.get('qty'), '數量', int(kind != 'count'), 1 if device else MAX_QTY)
    note = E._text(data.get('note'), '備註', 1000, required=kind=='count')
    extra = _extra(data.get('extra', {}))
    recipient = E._text(data.get('recipient'), '領用人', required=kind in ('out','loan'))
    old, loaned = row['quantity'], row['loaned']
    group = student = ''
    ref_id = None
    if kind in ('return','back'):
        ref_id = E._id(data.get('ref_id'), '原單明細')
        original = c.execute("""
            SELECT m.kind,m.class_name,m.student,m.recipient,
                   -m.delta-coalesce((SELECT sum(delta) FROM warehouse_move WHERE ref_id=m.id),0) AS remaining
            FROM warehouse_move m WHERE m.id=%s AND m.item_id=%s
        """, (ref_id,row['id'])).fetchone()
        if not original or original['kind'] not in (('loan',) if device else ('out','issue')):
            raise E.ScheduleError('請核對退回物品與原領用明細。', 409)
        if qty > original['remaining']:
            raise E.ScheduleError(f"這筆最多可退回 {original['remaining']} {row['unit']}。", 409)
        group, student, recipient = original['class_name'], original['student'], original['recipient']
        if device:
            loaned = 0
    if kind == 'loan':
        if loaned:
            raise E.ScheduleError('此設備尚未歸還。', 409)
        loaned = 1
    delta = qty-old if kind == 'count' else -qty if kind in ('out','loan') else qty
    after = _balance(c, row, old+delta, loaned)
    batch = _batch()
    move_id = _record(c, row['id'], kind, batch, delta, after['balance'], note, recipient,
                      group, student, ref_id, extra=extra)
    core.audit(c, ACTIONS[kind], f"{batch} · {row['code']} · {delta:+d} {row['unit']}")
    return dict(ok=True, batch=batch, move_id=move_id, **after)


def issue(c, data):
    core.require(*STOCK_WRITERS)
    core.lock_write(c)
    item = _item(c, data.get('item_id'), version=E._id(data.get('version'), '版本號'))
    group = _group(c, data.get('class_name'))
    details = roster(c, item, group)
    if (_int(data.get('per_student'), '每人份數', 1, 1000) != details['per_student'] or
            data.get('roster_version', details['roster_version']) != details['roster_version']):
        raise E.ScheduleError('班級需求或名冊有變動，請重新整理後核對。', 409)
    students = data.get('students')
    if not isinstance(students, list) or not students or len(students) > 1000:
        raise E.ScheduleError('請選擇 1 至 1000 名學生。')
    students = [E._text(s, '學生代號', required=True) for s in students]
    if len(set(students)) != len(students):
        raise E.ScheduleError('名單內有重複學生。')
    note = E._text(data.get('note'), '備註', 1000)
    extra = _extra(data.get('extra', {}))
    by_student = {s['student']: s for s in details['students']}
    if any(s not in by_student or not by_student[s]['pending'] for s in students):
        raise E.ScheduleError('所選學生已領足或不在本班，請重新核對名單。', 409)
    total = sum(by_student[s]['pending'] for s in students)
    balance = item['quantity']
    after = _balance(c, item, balance-total, 0)
    batch = _batch()
    for student in students:
        member = by_student[student]
        balance -= member['pending']
        _record(c, item['id'], 'issue', batch, -member['pending'], balance, note,
                member['name'], group, student, extra=extra)
    core.audit(c, '按班發放', f"{batch} · {group} · {item['code']} · {len(students)} 人 · {total} {item['unit']}")
    return dict(ok=True, batch=batch, qty=total, students=len(students), **after)


@router.get('')
def index():
    user = core.require(*READERS)
    with core.db() as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        items = c.execute("SELECT * FROM warehouse_item ORDER BY archived,id DESC").fetchall()
        classes = c.execute("""
            SELECT r.name AS class_name,coalesce(p.year,'') AS year,coalesce(p.course,'') AS course,
                   coalesce(cardinality(g.students),0) AS count FROM resource r
            LEFT JOIN class_profile p ON p.class_name=r.name LEFT JOIN home_group g ON g.class_name=r.name
            WHERE r.kind='group' ORDER BY year DESC,r.name
        """).fetchall()
        moves = c.execute("""
            SELECT m.*, CASE WHEN m.kind IN ('issue','out','loan') THEN -m.delta-coalesce(r.qty,0)
                              ELSE 0 END AS remaining
            FROM warehouse_move m LEFT JOIN (
                SELECT ref_id,sum(delta) qty FROM warehouse_move WHERE ref_id IS NOT NULL GROUP BY ref_id
            ) r ON m.id=r.ref_id ORDER BY m.id DESC
        """).fetchall()
        resources = c.execute("SELECT kind,name FROM resource WHERE kind IN ('room','subject') ORDER BY name").fetchall()
        return dict(items=items, classes=classes, plans=_plans(c), moves=moves,
                    can_move_stock=user['role'] in STOCK_WRITERS,
                    rooms=[r['name'] for r in resources if r['kind']=='room'],
                    subjects=[r['name'] for r in resources if r['kind']=='subject'])


@router.get('/summary')
def summary():
    core.require(*READERS)
    with core.db() as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        stats = c.execute("""SELECT count(*) FILTER (WHERE minimum>0 AND quantity<minimum) AS low,
                                    count(*) FILTER (WHERE loaned=1) AS loans
                             FROM warehouse_item WHERE NOT archived""").fetchone()
        return dict(pending=sum(p['pending'] for p in _plans(c)), **stats)


@router.get('/roster')
def class_roster(item_id: int, class_name: str):
    core.require(*READERS)
    with core.db() as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        return roster(c, _item(c, item_id), _group(c, class_name))


@router.post('/items')
def write_item(data: dict):
    with core.db() as c:
        return save_item(c, data)


@router.post('/plan')
def write_plan(data: dict):
    with core.db() as c:
        return save_plan(c, data)


@router.post('/move')
def write_move(data: dict):
    with core.db() as c:
        return move(c, data)


@router.post('/issue')
def write_issue(data: dict):
    with core.db() as c:
        return issue(c, data)
