"""Hand signed cases to the registry and finance in the caller's transaction."""
from psycopg.errors import UniqueViolation

import attendance
import engine as E
import finance
import registry
import school_year


def init(c):
    c.execute("""
        ALTER TABLE admission_case
            ADD COLUMN IF NOT EXISTS student text,
            ADD COLUMN IF NOT EXISTS class_name text,
            ADD COLUMN IF NOT EXISTS signed_day date,
            ADD COLUMN IF NOT EXISTS enrolled_day date,
            ADD COLUMN IF NOT EXISTS synced integer NOT NULL DEFAULT 0;
        CREATE UNIQUE INDEX IF NOT EXISTS admission_student_cohort
            ON admission_case(student,exam_year) WHERE student IS NOT NULL;
        CREATE TABLE IF NOT EXISTS admission_contract (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            case_id bigint NOT NULL REFERENCES admission_case,
            code text NOT NULL UNIQUE,
            subject text NOT NULL,
            unit text NOT NULL CHECK(unit IN ('課時','小時','次','期')),
            qty numeric(12,3) NOT NULL CHECK(qty>0),
            amount numeric(14,2) NOT NULL CHECK(amount>0),
            day date NOT NULL,
            note text NOT NULL,
            operator text NOT NULL,
            created timestamptz NOT NULL DEFAULT clock_timestamp(),
            finance_id bigint UNIQUE REFERENCES finance_contract
        );
        CREATE INDEX IF NOT EXISTS admission_contract_case ON admission_contract(case_id,id);
    """)


def contracts(c, case_id):
    # Retain the fixed-point strings expected by the finance API.
    return finance._rows(c, """SELECT code,subject,unit,qty,amount,day,note,finance_id
        FROM admission_contract WHERE case_id=%s ORDER BY id""", (case_id,))


def check_contract_code(c, code):
    """Called under the common write lock, including ordinary finance creation."""
    code = E._text(code, '合同編號', required=True)
    # Standalone finance installations may not have the admissions module.
    if c.execute("SELECT to_regclass('admission_contract') AS relation").fetchone()['relation']:
        if c.execute("SELECT 1 FROM admission_contract WHERE code=%s", (code,)).fetchone():
            raise E.ScheduleError('此合同編號已用於招生簽約，請勿重複建單。', 409)


def _sign(c, case, data, user, today):
    if case['stage'] not in ('new', 'following', 'booked', 'visited', 'signed'):
        raise E.ScheduleError('此記錄目前不能簽約，請重新核對狀態。', 409)
    day = E._date(data.get('day'))
    earliest = max(d for d in (case['first_day'], case['visit_day'], case['signed_day']) if d)
    if not earliest <= day <= today:
        raise E.ScheduleError(f'簽約日期應在 {earliest} 至 {today} 之間。')
    code = finance._text(data, 'code', '合同編號')
    check_contract_code(c, code)
    if c.execute("SELECT 1 FROM finance_contract WHERE code=%s", (code,)).fetchone():
        raise E.ScheduleError('財務已有此合同編號，請核對後再辦理。', 409)
    subject = finance._text(data, 'subject', '科目')
    if subject != '全科' and not c.execute(
            "SELECT 1 FROM resource WHERE kind='subject' AND name=%s", (subject,)).fetchone():
        raise E.ScheduleError('請選擇全科或已登記科目。', 409)
    unit = finance._text(data, 'unit', '單位')
    if unit not in ('課時', '小時', '次', '期'):
        raise E.ScheduleError('請選擇計費單位。')
    qty = finance._number(data, 'qty', positive=True)
    amount = finance._number(data, 'amount', positive=True)
    note = finance._text(data, 'note', '備註', False, 500)
    c.execute("""INSERT INTO admission_contract(case_id,code,subject,unit,qty,amount,day,note,operator)
                 VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
              (case['id'], code, subject, unit, qty, amount, day, note, user['username']))
    c.execute("""UPDATE admission_case SET stage='signed', signed_day=coalesce(signed_day,%s),
                 next_day=NULL, appointment=NULL WHERE id=%s""", (day, case['id']))
    return '追加一份已簽合同，待辦入學。' if case['signed_day'] else '已登記簽約，待辦入學。'


def _student(c, case, data, year):
    name = E._text(data.get('student'), '學生代號', required=True)
    real_name = E._text(case['name'], '考生姓名', required=True)
    if c.execute("SELECT 1 FROM admission_case WHERE student=%s AND exam_year=%s",
                 (name, case['exam_year'])).fetchone():
        raise E.ScheduleError('此學生在同一考試屆別已有入學記錄，轉班請到「學籍與報讀」辦理。', 409)
    row = c.execute("""SELECT p.real_name FROM resource r LEFT JOIN person_profile p USING(kind,name)
                       WHERE r.kind='student' AND r.name=%s""", (name,)).fetchone()
    if data.get('mode') == 'existing':
        if not row or not row['real_name']:
            raise E.ScheduleError('找不到完整的學生檔案，請先在「學籍與報讀」核對姓名及代號。', 409)
        if row['real_name'].strip() != real_name:
            raise E.ScheduleError('學生檔案姓名與考生姓名不符，未綁定學籍。', 409)
        # An explicit binding must never replace an existing guardian, phone, or class.
        return name
    if data.get('mode') != 'new':
        raise E.ScheduleError('請選擇新建或綁定已有學籍。')
    if row:
        raise E.ScheduleError('學生代號已存在。請核對身份後選擇綁定，或使用其他代號。', 409)
    if data.get('confirm_new') is not True and c.execute(
            "SELECT 1 FROM person_profile WHERE kind='student' AND real_name=%s LIMIT 1",
            (real_name,)).fetchone():
        raise E.ScheduleError('已有同名學生。請核對代號並綁定已有學籍，或確認為同名不同人。', 409)
    profile = registry.clean(dict(name=name, real_name=real_name, grade=data.get('grade'), year=year,
                                  guardian=case['guardian'], relation=case['relation'], phone=case['phone']))
    registry.save_person(c, profile, 'student', 0)
    return name


def _sync(c, group, student):
    # Only future class lessons. Individual arrangements and past snapshots stay intact.
    lessons = c.execute("""SELECT id FROM lesson WHERE class_name=%s AND cancelled_at IS NULL
                           AND lower(slot)>=localtimestamp
                           AND kind NOT IN ('一對一','一對二','一對三','個別調課')
                           ORDER BY id""", (group,)).fetchall()
    count = 0
    for row in lessons:
        lesson = E._lesson(c, row['id'])
        if student in lesson['displaced']:
            raise E.ScheduleError('該學生已有個別調課，請核對後再同步。', 409)
        if student in lesson['students']:
            continue
        attendance.guard_lesson(c, row['id'])
        E.update_lesson(c, row['id'], dict(version=lesson['version'], students=lesson['students']+[student]))
        count += 1
    return count


def _enrol(c, case, data, user, today):
    if case['stage'] != 'signed' or not case['signed_day'] or case['student']:
        raise E.ScheduleError('僅已簽約且未入學的記錄可辦理入學。', 409)
    signed = contracts(c, case['id'])
    if not signed or any(row['finance_id'] is not None for row in signed):
        raise E.ScheduleError('合同記錄有變，請重新核對。', 409)
    group = E._text(data.get('class_name'), '班級', required=True)
    profile = c.execute('SELECT class_name,year,course FROM class_profile WHERE class_name=%s', (group,)).fetchone()
    if not profile:
        raise E.ScheduleError('請先在「學籍與報讀」完成開班設定。', 409)
    cohort = school_year.class_cohort(profile)
    if cohort['exam_year'] and cohort['exam_year'] != case['exam_year']:
        raise E.ScheduleError(f"班級為 {cohort['exam_year']} 屆，請選擇 {case['exam_year']} 屆班級。", 409)
    if cohort['track'] and cohort['track'] != case['track']:
        raise E.ScheduleError(f"此班屬於{cohort['track']}，請選擇{case['track']}班級。", 409)
    if not cohort['exam_year'] and data.get('confirm_year') is not True:
        raise E.ScheduleError('無法識別班級學年，請先核對考試屆別。', 409)
    sync = data.get('sync', False)
    if type(sync) is not bool:
        raise E.ScheduleError('請確認是否同步未開始的課次。')
    student = _student(c, case, data, profile['year'])
    registry.change(c, student, '', group, today, f"招生轉入 #{case['id']}")
    count = _sync(c, group, student) if sync else 0
    # A signed contract authorises a finance account, never a receipt or a balance.
    for row in signed:
        account = finance._contract(c, dict(row, student=student), user)
        c.execute('UPDATE admission_contract SET finance_id=%s WHERE code=%s', (account['id'], row['code']))
    c.execute("""UPDATE admission_case SET stage='enrolled', student=%s, class_name=%s,
                 enrolled_day=%s, synced=%s WHERE id=%s""", (student, group, today, count, case['id']))
    mode = '建立' if data['mode'] == 'new' else '綁定'
    return f"已{mode}學籍並編班，同步 {count} 節課，轉入財務合同 {len(signed)} 份。"


def apply(c, case, action, data, user):
    """The caller locks and versions the case, then records the returned event."""
    if user['role'] not in ('admin', 'academic'):
        raise E.ScheduleError('只有教務或管理員可辦理簽約和入學。', 403)
    handler = {'sign': _sign, 'enrol': _enrol}.get(action)
    if not handler:
        raise E.ScheduleError('不支援此操作。', 404)
    try:
        with c.transaction():
            today = c.execute('SELECT current_date AS day').fetchone()['day']
            return handler(c, case, data, user, today)
    except UniqueViolation as exc:
        raise E.ScheduleError('合同、學生或報讀記錄已存在，請核對後再辦理。', 409) from exc
