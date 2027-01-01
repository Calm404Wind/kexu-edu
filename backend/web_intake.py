"""Local prospectus intake. The public endpoint accepts a message and returns only a receipt."""
import re
import unicodedata
from uuid import UUID, uuid4

from fastapi import APIRouter

import admissions
import core
import engine as E
import outreach_config


router = APIRouter()
INBOX = '/api/admissions/web'
WEB = {'username': '官網'}
MAX_PER_PHONE = 8
MAX_PER_MINUTE = 120


def init(c):
    c.execute("""
        CREATE TABLE IF NOT EXISTS web_inquiry (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            request_id uuid NOT NULL UNIQUE, receipt text NOT NULL UNIQUE,
            case_id bigint REFERENCES admission_case,
            status text NOT NULL CHECK (status IN ('new','repeat','review')),
            first_case boolean GENERATED ALWAYS AS (status='new') STORED,
            source text NOT NULL, utm_source text NOT NULL,
            utm_campaign text NOT NULL, utm_content text NOT NULL, declared_source text NOT NULL,
            program_id text NOT NULL, program text NOT NULL, track text NOT NULL,
            exam_year integer NOT NULL CHECK (exam_year BETWEEN 2000 AND 2099),
            name text NOT NULL, name_key text NOT NULL, phone text NOT NULL, guardian text NOT NULL,
            relation text NOT NULL, privacy boolean NOT NULL CHECK (privacy), consent boolean NOT NULL,
            note text NOT NULL, subjects text NOT NULL, questions text[] NOT NULL,
            created timestamptz NOT NULL DEFAULT clock_timestamp(),
            handled boolean NOT NULL DEFAULT false, handled_by text, handled_at timestamptz,
            CHECK ((status='review')=(case_id IS NULL)),
            CHECK (NOT handled OR case_id IS NOT NULL),
            CHECK (handled=(handled_at IS NOT NULL) AND handled=(handled_by IS NOT NULL))
        );
        CREATE INDEX IF NOT EXISTS web_inquiry_cases ON web_inquiry(case_id,id);
        CREATE UNIQUE INDEX IF NOT EXISTS web_first_submission ON web_inquiry(case_id) WHERE first_case;
        CREATE INDEX IF NOT EXISTS web_received ON web_inquiry(created DESC);
        CREATE INDEX IF NOT EXISTS web_unread ON web_inquiry(status) WHERE NOT handled;
    """)


def _text(value, label, limit=120, required=False, multiline=False):
    value = E._text(value, label, limit, required)
    if any(unicodedata.category(ch) in ('Cc', 'Cs') and not (multiline and ch in '\n\r\t') for ch in value):
        raise E.ScheduleError(f'请核对{label}。')
    return value


def _channel(value):
    key = _text(value, '来源', 64).lower()
    return key if not key or key in outreach_config.CHANNELS else 'unknown'


def _phone_key(value):
    return re.sub(r'[^0-9]', '', unicodedata.normalize('NFKC', value))


def _clean(data):
    request_id = _text(data.get('request_id'), '提交编号', 36, True)
    try:
        request_id = UUID(request_id)
    except ValueError:
        raise E.ScheduleError('请刷新页面后重新提交。') from None
    if request_id.version != 4 or data.get('website', '') != '':
        raise E.ScheduleError('请刷新页面后重新提交。')
    if data.get('privacy') is not True or type(data.get('consent', False)) is not bool:
        raise E.ScheduleError('请确认本次咨询的资料使用及联系选择。')
    year = data.get('exam_year')
    if type(year) is not int or not 2000 <= year <= 2099:
        raise E.ScheduleError('请核对考生的考试年份。')
    phone = unicodedata.normalize('NFKC', _text(data.get('phone'), '联系电话', 40, True))
    if not re.fullmatch(r'\+?[0-9() -]+', phone) or not 7 <= len(_phone_key(phone)) <= 15:
        raise E.ScheduleError('联系电话应含 7 至 15 位数字。')
    questions = data.get('questions', [])
    if not isinstance(questions, list) or len(questions) > 10:
        raise E.ScheduleError('请选择最多 10 个问题。')
    return dict(
        request_id=request_id,
        program_id=_text(data.get('program_id'), '班型', 80, True),
        exam_year=year, name=_text(data.get('name'), '考生姓名', required=True),
        guardian=_text(data.get('guardian'), '家长姓名', required=True), phone=phone,
        relation=_text(data.get('relation'), '与考生关系', 60),
        privacy=True, consent=data.get('consent', False),
        subjects=_text(data.get('subjects'), '选科', 100),
        questions=[_text(q, '问题', required=True) for q in questions],
        note=_text(data.get('note'), '留言', 350, multiline=True),
        utm_source=_channel(data.get('utm_source')) or 'website',
        utm_campaign=outreach_config.tag(data.get('utm_campaign')),
        utm_content=outreach_config.tag(data.get('utm_content')),
        declared_source=_channel(data.get('declared_source')),
    )


def _source(row):
    # A tagged link wins over recollection. For untagged visits retain the parent's answer.
    key = row['utm_source']
    if key == 'website' and not row['utm_campaign'] and not row['utm_content']:
        key = row['declared_source'] or key
    return outreach_config.CHANNELS[key]


def _owners_choice(c):
    account = c.execute("""SELECT username FROM staff_account
        WHERE active AND role IN ('reception','academic','admin')
        ORDER BY CASE role WHEN 'reception' THEN 0 WHEN 'academic' THEN 1 ELSE 2 END,
                 must_change,id LIMIT 1""").fetchone()
    if not account:
        raise E.ScheduleError('暂时无法接收咨询，请稍后重试。', 503)
    return account['username']


def _message(row):
    parts = ['官網諮詢 ' + row['receipt'], row['program'], row['subjects']]
    lines = [' · '.join(filter(None, parts)), row['note'], *row['questions']]
    return '\n'.join(filter(None, lines))


def _new_case(c, row, actor, reason=''):
    note = _message(row)
    if len(note) > 1000:
        note = note[:974] + '…（完整內容見官網收件）'
    data = {k:row[k] for k in ('exam_year','track','name','guardian','relation','phone',
                               'program','source','consent')}
    data.update(note=note, first_day=row['created'].date().isoformat(), owner=_owners_choice(c),
                duplicate_reason=reason)
    return admissions.create_case(c, data, actor)['id']


def _append(c, row, ident, actor):
    # Never overwrite staff-approved contact details, consent, source or a terminal stage.
    message = _message(row) + '\n本次來源 ' + row['source'] + ' · ' + (
        '同意跟進' if row['consent'] else '未同意主動跟進')
    c.execute("""UPDATE admission_case SET updated=clock_timestamp(),version=version+1
        WHERE id=%s""", (ident,))
    admissions._event(c, ident, 'web', row['created'].date(), message, actor)


def _candidates(c, row):
    return c.execute("""SELECT id,phone FROM admission_case
            WHERE exam_year=%s AND track=%s AND name_key=%s ORDER BY updated DESC,id DESC""",
            (row['exam_year'], row['track'], row['name_key'])).fetchall()


def _throttle(c, phone):
    counts = c.execute("""SELECT count(*) AS total,
              count(*) FILTER (WHERE regexp_replace(phone,'[^0-9]','','g')=%s) AS same_phone
            FROM web_inquiry WHERE created >= statement_timestamp() - interval '60 seconds'""",
            (_phone_key(phone),)).fetchone()
    if counts['same_phone'] >= MAX_PER_PHONE or counts['total'] >= MAX_PER_MINUTE:
        raise E.ScheduleError('提交较频繁，请稍后重试。', 429)


def receive(c, data):
    row = _clean(data)
    # All staff and family writes run under the same lock. Retries cost no extra quota.
    core.lock_write(c)
    previous = c.execute("SELECT * FROM web_inquiry WHERE request_id=%s", (row['request_id'],)).fetchone()
    if previous:
        if any(previous[k] != v for k, v in row.items()):
            raise E.ScheduleError('这次提交的内容已变更，请重新提交。', 409)
        return dict(ok=True, receipt=previous['receipt'])
    _throttle(c, row['phone'])
    program = next((p for p in outreach_config.programs() if p['id']==row['program_id']), None)
    if program is None:
        raise E.ScheduleError('没有找到该班型，请重新选择。')
    row.update(name_key=''.join(unicodedata.normalize('NFKC',row['name']).casefold().split()),
               program=program['name'], track=program['track'], source=_source(row),
               receipt='HB-' + uuid4().hex[:20].upper(),
               created=c.execute('SELECT clock_timestamp() AS t').fetchone()['t'])
    candidates = _candidates(c, row)
    matched = [r['id'] for r in candidates if _phone_key(r['phone']) == _phone_key(row['phone'])]
    if not candidates:
        row.update(case_id=_new_case(c, row, WEB), status='new')
    elif len(matched) == 1:
        row.update(case_id=matched[0], status='repeat')
        _append(c, row, matched[0], WEB)
    else:
        row.update(case_id=None, status='review')
    ident = c.execute("""INSERT INTO web_inquiry
        (request_id,receipt,case_id,status,source,utm_source,utm_campaign,utm_content,declared_source,
         program_id,program,exam_year,track,name,name_key,phone,guardian,relation,privacy,consent,
         note,subjects,questions,created)
        VALUES (%(request_id)s,%(receipt)s,%(case_id)s,%(status)s,%(source)s,%(utm_source)s,
          %(utm_campaign)s,%(utm_content)s,%(declared_source)s,%(program_id)s,%(program)s,
          %(exam_year)s,%(track)s,%(name)s,%(name_key)s,%(phone)s,%(guardian)s,%(relation)s,
          %(privacy)s,%(consent)s,%(note)s,%(subjects)s,%(questions)s,%(created)s)
        RETURNING id""", row).fetchone()['id']
    core.audit(c, '官網收件', f'官網諮詢 #{ident}')
    return dict(ok=True, receipt=row['receipt'])


@router.post('/family/submit')
def submit(data: dict):
    if not outreach_config.local_only():
        raise E.ScheduleError('此頁僅供本機試用。', 403)
    with core.db() as c:
        return receive(c, data)


def _summary(c):
    return c.execute("""SELECT count(*) AS unread,
        count(*) FILTER (WHERE status='review') AS review FROM web_inquiry WHERE NOT handled""").fetchone()


@router.get(INBOX + '/summary')
def summary():
    core.require(*admissions.READERS)
    with core.db() as c:
        return _summary(c)


@router.get(INBOX + '/inbox')
def inbox():
    core.require(*admissions.READERS)
    with core.db() as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        rows = c.execute("""SELECT w.id,w.receipt,w.case_id,w.status,w.handled,w.handled_by,w.handled_at,
                 w.first_case,w.source,w.utm_source,w.utm_campaign,w.utm_content,w.declared_source,
                 w.program_id,w.program,w.exam_year,w.track,w.name,w.phone,w.guardian,w.relation,
                 w.consent,w.note,w.subjects,w.questions,w.created,
                 CASE WHEN w.status='review' THEN ARRAY(
                    SELECT a.id FROM admission_case a WHERE a.name_key=w.name_key
                      AND a.track=w.track AND a.exam_year=w.exam_year ORDER BY a.updated DESC,a.id DESC
                 ) ELSE '{}' END AS case_ids
               FROM web_inquiry w ORDER BY w.id DESC""").fetchall()
        return dict(items=rows, channels=outreach_config.CHANNELS, **_summary(c))


@router.post(INBOX + '/{ident}/resolve')
def resolve(ident: int, data: dict):
    actor = core.require(*admissions.WRITERS)
    with core.db() as c:
        core.lock_write(c)
        row = c.execute("SELECT * FROM web_inquiry WHERE id=%s FOR UPDATE", (E._id(ident),)).fetchone()
        if not row:
            raise E.ScheduleError('找不到此筆官網諮詢。', 404)
        if row['handled']:
            raise E.ScheduleError('此筆已處理，請重新整理後核對。', 409)
        action = data.get('action')
        case_id, status = row['case_id'], row['status']
        if status == 'review' and action == 'link':
            case_id = E._id(data.get('case_id'))
            if case_id not in [x['id'] for x in _candidates(c, row)]:
                raise E.ScheduleError('請重新核對同名、同屆和同類別的考生。', 409)
            status = 'repeat'
            _append(c, row, case_id, actor)
        elif status == 'review' and action == 'new':
            reason = _text(data.get('reason'), '重名核對說明', 300, True)
            case_id = _new_case(c, row, actor, reason)
            status = 'new'
        elif status == 'review' or action != 'read':
            raise E.ScheduleError('請按收件狀態選擇標記已讀、關聯舊檔或確認另建。')
        c.execute("""UPDATE web_inquiry SET case_id=%s,status=%s,
            handled=true,handled_at=clock_timestamp(),handled_by=%s WHERE id=%s""",
            (case_id, status, actor['username'], ident))
        core.audit(c, '處理官網諮詢', f"官網諮詢 #{ident} · 招生記錄 #{case_id}")
        return dict(ok=True, case_id=case_id)
