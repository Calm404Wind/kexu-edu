"""Staff-only admissions register. One prospect per candidate and exam cohort.

Contact history is append-only. Signing and enrolment share the same transaction
and lock as contact updates, so a stale tab cannot repeat either operation.
"""
from datetime import datetime
import re
import unicodedata

from fastapi import APIRouter
from psycopg import sql

import admission_convert
import core
import engine as E
import school_year


router = APIRouter(prefix='/api/admissions')
READERS = ('academic', 'reception', 'director')
WRITERS = ('admin', 'academic', 'reception')
OPEN = {'new', 'following', 'booked', 'visited'}
LABELS = {
    'web':'官網留言',
    'create': '登記諮詢', 'edit': '更新諮詢', 'follow': '記錄跟進', 'book': '預約到訪',
    'visit': '確認到訪', 'close': '結案', 'reopen': '重開諮詢',
    'sign': '登記簽約', 'enrol': '確認入學分班',
}
PROFILE = {
    'name': '考生姓名', 'exam_year': '考試屆別', 'track': '考試類別', 'program': '意向班型',
    'guardian': '聯絡人', 'relation': '關係', 'phone': '聯絡電話', 'source': '來源',
    'owner': '負責人', 'consent': '跟進同意', 'next_day': '下次跟進', 'note': '諮詢備註',
}
RECEPTION_FIELDS = set(PROFILE) | {
    'id', 'version', 'stage', 'created', 'updated', 'first_day', 'appointment',
    'visit_day', 'signed_day', 'enrolled_day',
}


def init(c):
    c.execute("""
        CREATE TABLE IF NOT EXISTS admission_case (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            version integer NOT NULL DEFAULT 1,
            stage text NOT NULL DEFAULT 'new'
              CHECK (stage IN ('new','following','booked','visited','signed','enrolled','closed')),
            name text NOT NULL, name_key text NOT NULL,
            exam_year integer NOT NULL CHECK (exam_year BETWEEN 2000 AND 2099),
            track text NOT NULL CHECK (track IN ('中考','高考')),
            program text NOT NULL, guardian text NOT NULL, relation text NOT NULL,
            phone text NOT NULL, source text NOT NULL,
            owner text NOT NULL REFERENCES staff_account(username),
            consent boolean NOT NULL DEFAULT false, first_day date NOT NULL,
            next_day date, appointment timestamp, visit_day date, note text NOT NULL,
            created timestamptz NOT NULL DEFAULT clock_timestamp(),
            updated timestamptz NOT NULL DEFAULT clock_timestamp(),
            CHECK (next_day IS NULL OR (consent AND next_day >= first_day)),
            CHECK (visit_day IS NULL OR visit_day >= first_day),
            CHECK (appointment IS NULL OR appointment::date >= first_day)
        );
        CREATE INDEX IF NOT EXISTS admission_identity
            ON admission_case(exam_year,track,name_key);
        CREATE INDEX IF NOT EXISTS admission_updated ON admission_case(updated DESC,id DESC);
        CREATE TABLE IF NOT EXISTS admission_event (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            case_id bigint NOT NULL REFERENCES admission_case,
            kind text NOT NULL, day date NOT NULL, note text NOT NULL,
            operator text NOT NULL, created timestamptz NOT NULL DEFAULT clock_timestamp()
        );
        CREATE INDEX IF NOT EXISTS admission_history ON admission_event(case_id,id DESC);
    """)
    admission_convert.init(c)


def _day(raw, today, first=None):
    day = today if raw is None or raw == '' else E._date(raw)
    if day > today or (first and day < first):
        raise E.ScheduleError('日期不能早於首次諮詢或晚於今天。')
    return day


def _owner(c, raw, user):
    owner = E._text(raw, '負責人', 40) or user['username']
    if not c.execute("""SELECT 1 FROM staff_account
            WHERE username=%s AND active AND role=ANY(%s)""", (owner, list(WRITERS))).fetchone():
        raise E.ScheduleError('請選擇在職的招生接待、教務或管理員。')
    return owner


def _contact_plan(c, data, user, earliest, previous=None):
    previous = previous or {}
    owner = _owner(c, data.get('owner', previous.get('owner')), user)
    consent = data.get('consent', previous.get('consent', False))
    if type(consent) is not bool:
        raise E.ScheduleError('請確認是否同意跟進。')
    raw = data.get('next_day')
    next_day = None if raw is None or raw == '' else E._date(raw)
    if next_day and not consent:
        raise E.ScheduleError('未獲同意不能安排主動回訪，請清空下次跟進日期。')
    if next_day and next_day < earliest:
        raise E.ScheduleError('下次跟進不能早於本次聯絡日期。')
    return dict(owner=owner, consent=consent, next_day=next_day)


def _profile(c, data, user, first_day, old=None):
    old = old or {}
    # Only editable fields are accepted here. No workflow state or school key
    # can be supplied through a case creation or contact edit.
    values = {k: data.get(k, old.get(k)) for k in PROFILE}
    if 'consent' not in data and not old:
        values['consent'] = False
    if 'next_day' not in data and old.get('next_day'):
        values['next_day'] = old['next_day'].isoformat()
    values.update(_contact_plan(c, values, user, first_day, old))
    for key, limit in [('name',120), ('track',2), ('program',120), ('guardian',120),
                       ('relation',120), ('phone',120), ('source',120), ('note',1000)]:
        values[key] = E._text(values[key], PROFILE[key], limit, key in ('name','track'))
        if key != 'note' and re.search(r'[\r\n]', values[key]):
            raise E.ScheduleError(PROFILE[key] + '請只填一行。')
    values['source'] = values['source'] or '未知'
    if values['track'] not in ('中考','高考'):
        raise E.ScheduleError('請選擇中考或高考。')
    year = values['exam_year']
    if type(year) not in (int, str) or not re.fullmatch(r'20[0-9]{2}', str(year)):
        raise E.ScheduleError('考試屆別請填四位年份，例如 2027。')
    values['exam_year'] = int(year)
    values['name_key'] = ''.join(unicodedata.normalize('NFKC', values['name']).casefold().split())
    # A shared guardian phone alone is never evidence of the same student.
    duplicates = ''
    if any(values[k] != old.get(k) for k in ('name_key','exam_year','track')):
        matches = c.execute("""SELECT id,name,exam_year,track,stage,program,owner
                 FROM admission_case WHERE exam_year=%s AND track=%s AND name_key=%s
                 ORDER BY updated DESC LIMIT 20""",
                 (values['exam_year'],values['track'],values['name_key'])).fetchall()
        if matches:
            reason = E._text(data.get('duplicate_reason'), '重名核對說明', 300)
            if not reason:
                raise E.ScheduleError('已有同名、同屆的考生。請先核對原記錄，確為不同考生再填寫重名說明。',409,matches)
            duplicates = '已核對為不同考生 · ' + reason
    return values, duplicates


def _plan_note(plan):
    consent = '同意跟進' if plan['consent'] else '未同意主動跟進'
    parts = ['負責人 ' + plan['owner'], consent]
    if plan['next_day']:
        parts.append('下次跟進 ' + plan['next_day'].isoformat())
    return ' · '.join(parts)


def _event(c, ident, kind, day, note, user):
    c.execute("""INSERT INTO admission_event(case_id,kind,day,note,operator)
                 VALUES (%s,%s,%s,%s,%s)""", (ident,kind,day,note,user['username']))
    # The general activity page does not need names, contact details or contract terms.
    core.audit(c, LABELS[kind], f'招生記錄 #{ident}')


def create_case(c, data, user):
    core.lock_write(c)
    today = c.execute('SELECT current_date AS d').fetchone()['d']
    first_day = _day(data.get('first_day'),today)
    values, duplicates = _profile(c, data, user, first_day)
    row = c.execute("""INSERT INTO admission_case
        (name,name_key,exam_year,track,program,guardian,relation,phone,source,owner,consent,first_day,next_day,note)
        VALUES (%(name)s,%(name_key)s,%(exam_year)s,%(track)s,%(program)s,%(guardian)s,%(relation)s,
                %(phone)s,%(source)s,%(owner)s,%(consent)s,%(first_day)s,%(next_day)s,%(note)s) RETURNING *""",
        dict(values,first_day=first_day)).fetchone()
    details = [values['note'], '來源 ' + values['source'], _plan_note(values), duplicates]
    _event(c,row['id'],'create',first_day,'\n'.join(filter(None,details)),user)
    return row


def _contact(c, row, action, data, user, today):
    stage, first = row['stage'], row['first_day']
    if action == 'reopen':
        if stage != 'closed':
            raise E.ScheduleError('只有已結案的諮詢可以重開。',409)
        return {'stage':'visited' if row['visit_day'] else 'following'}, today, E._text(data.get('note'),'重開說明',1000)
    if stage not in OPEN:
        raise E.ScheduleError('這筆記錄已結案、簽約或入學，不能修改接待資料。',409)
    if action == 'close':
        reason = E._text(data.get('note'),'結案原因',1000,True)
        return dict(stage='closed',appointment=None,next_day=None), today, reason
    if action == 'edit':
        changes, duplicates = _profile(c,data,user,first,row)
        if changes['source'] != row['source'] and c.execute(
                "SELECT 1 FROM web_inquiry WHERE case_id=%s AND first_case", (row['id'],)).fetchone():
            raise E.ScheduleError('此記錄來自官網，首次渠道已保留。後續來源請在跟進中記錄。',409)
        changed = [label for k,label in PROFILE.items() if changes[k] != row[k]]
        if not changed:
            raise E.ScheduleError('資料沒有變更。')
        details = ['更新' + '、'.join(changed), _plan_note(changes), duplicates]
        if '諮詢備註' in changed:
            details.append(changes['note'])
        return changes, today, '\n'.join(filter(None, details))

    note = E._text(data.get('note'),'跟進內容' if action=='follow' else '備註',1000,action=='follow')
    if action == 'book':
        raw = data.get('appointment')
        if not isinstance(raw,str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(:00)?',raw):
            raise E.ScheduleError('請填寫預約日期和時間。')
        try:
            stamp = datetime.fromisoformat(raw)
        except ValueError:
            raise E.ScheduleError('請核對預約日期和時間。') from None
        if stamp.date() < first or row['visit_day']:
            raise E.ScheduleError('預約不能早於首次諮詢，已到訪請改用跟進紀錄。')
        label = '改期至' if stage=='booked' else '預約'
        details = f'{label} {stamp:%Y-%m-%d %H:%M}'
        return dict(stage='booked',appointment=stamp),today,'\n'.join(filter(None,[details,note]))
    day = _day(data.get('day'),today,first)
    if action == 'visit':
        if row['visit_day'] and day < row['visit_day']:
            raise E.ScheduleError('再次到訪不能早於首次到訪。')
        changes = dict(stage='visited',visit_day=row['visit_day'] or day,appointment=None)
        if 'owner' in data:
            changes['owner'] = _owner(c, data['owner'], user)
            if changes['owner'] != row['owner']:
                note = '\n'.join(filter(None,[note, '轉交負責人 ' + changes['owner']]))
        return changes,day,note
    plan = _contact_plan(c,data,user,day,row)
    plan['stage'] = 'following' if stage == 'new' else stage
    return plan,day,note + '\n' + _plan_note(plan)


def act(c, ident, action, data, user):
    if action not in LABELS or action in ('create','web'):
        raise E.ScheduleError('找不到此項招生操作。',404)
    convert = action in ('sign','enrol')
    if convert and user['role'] not in ('admin','academic'):
        raise E.ScheduleError('只有教務或管理員可登記簽約和入學。',403)
    core.lock_write(c)
    ident = E._id(ident)
    row = c.execute('SELECT * FROM admission_case WHERE id=%s FOR UPDATE',(ident,)).fetchone()
    if not row:
        raise E.ScheduleError('找不到此筆招生記錄。',404)
    if row['version'] != E._id(data.get('version'),'版本號'):
        raise E.ScheduleError('這筆記錄已更新，請重新整理並核對後再操作。',409)
    today = c.execute('SELECT current_date AS d').fetchone()['d']
    if convert:
        note = admission_convert.apply(c,row,action,data,user)
        day = _day(data.get('day'),today,row['first_day']) if action=='sign' else today
    else:
        changes, day, note = _contact(c,row,action,data,user,today)
        # Column names originate from our action-specific dictionaries only.
        assignments = sql.SQL(', ').join(
            sql.SQL('{}=%s').format(sql.Identifier(k)) for k in changes
        )
        c.execute(sql.SQL('UPDATE admission_case SET {} WHERE id=%s').format(assignments),
                  (*changes.values(),ident))
    result = c.execute("""UPDATE admission_case SET version=version+1,updated=clock_timestamp()
                          WHERE id=%s RETURNING *""", (ident,)).fetchone()
    _event(c,ident,action,day,note,user)
    return result


def _visible(row, user):
    if user['role'] == 'reception':
        return {k:v for k,v in row.items() if k in RECEPTION_FIELDS}
    return {k:v for k,v in row.items() if k != 'name_key'}


def _detail(c,row,user):
    if not row:
        raise E.ScheduleError('找不到此筆招生記錄。',404)
    ident = row['id']
    events = c.execute("""SELECT kind,day,note,operator,created FROM admission_event
                          WHERE case_id=%s ORDER BY id DESC""",(ident,)).fetchall()
    if user['role'] == 'reception':
        for event in events:
            if event['kind'] in ('sign','enrol'):
                event['note'] = LABELS[event['kind']]
        contracts = []
    else:
        contracts = admission_convert.contracts(c,ident)
    web = c.execute("""SELECT id,receipt,first_case,created,source,program,utm_source,utm_campaign,
                   utm_content,declared_source,subjects,questions,note,consent,handled
                   FROM web_inquiry WHERE case_id=%s ORDER BY id DESC""",(ident,)).fetchall()
    return dict(item=_visible(row,user),events=events,contracts=contracts,web=web)


@router.get('')
def index():
    user = core.require(*READERS)
    with core.db() as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        rows = c.execute('SELECT * FROM admission_case ORDER BY updated DESC,id DESC').fetchall()
        owners = c.execute("""SELECT username,display_name,role FROM staff_account WHERE active
                              AND role=ANY(%s) ORDER BY display_name,username""",(list(WRITERS),)).fetchall()
        classes,students,subjects = [],[],[]
        if user['role'] in ('admin','academic'):
            classes = c.execute("""SELECT p.class_name,p.year,p.course,p.capacity,
                      coalesce(cardinality(g.students),0) AS count FROM class_profile p
                      LEFT JOIN home_group g USING(class_name) ORDER BY p.year DESC,p.class_name""").fetchall()
            for profile in classes:
                profile.update(school_year.class_cohort(profile))
            students = c.execute("""SELECT r.name,coalesce(p.real_name,'') AS real_name,
                        coalesce(p.grade,'') AS grade,coalesce(p.year,'') AS year,
                        ARRAY(SELECT class_name FROM home_group WHERE r.name=ANY(students)
                              ORDER BY class_name) AS groups
                    FROM resource r LEFT JOIN person_profile p USING(kind,name)
                    WHERE r.kind='student' ORDER BY r.name""").fetchall()
            subjects = [s['name'] for s in c.execute(
                "SELECT name FROM resource WHERE kind='subject' ORDER BY name")]
        return dict(items=[_visible(r,user) for r in rows],owners=owners,
                    classes=classes,students=students,subjects=subjects,exam_year=school_year.current(c))


@router.get('/summary/today')
def today_summary():
    core.require(*READERS)
    with core.db() as c:
        return c.execute("""SELECT
            count(*) FILTER (WHERE stage IN ('new','following','booked','visited')
                AND consent AND next_day<=current_date) AS due,
            count(*) FILTER (WHERE stage='booked' AND appointment::date<=current_date) AS visits,
            count(*) FILTER (WHERE stage='signed') AS signed FROM admission_case""").fetchone()


@router.get('/{ident}')
def detail(ident: int):
    user = core.require(*READERS)
    with core.db() as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        row = c.execute('SELECT * FROM admission_case WHERE id=%s',(E._id(ident),)).fetchone()
        return _detail(c,row,user)


@router.post('')
def create(data: dict):
    user = core.require(*WRITERS)
    with core.db() as c:
        return _detail(c,create_case(c,data,user),user)


@router.post('/{ident}/{action}')
def update(ident: int,action: str,data: dict):
    user = core.require('academic') if action in ('sign','enrol') else core.require(*WRITERS)
    with core.db() as c:
        return _detail(c,act(c,ident,action,data,user),user)
