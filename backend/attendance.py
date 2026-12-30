"""校內逐課點名、實授覆核、請銷假、到離校及缺勤跟進。"""
import re
from datetime import datetime

from fastapi import APIRouter

import engine as E
import registration
from core import actor, audit, db, lock_write, require

router = APIRouter(prefix="/api/attendance")
ROLL = ("present", "late", "absent", "leave", "pending", "early")
READERS = ("academic", "director", "mentor", "teacher")
STAFF = ("academic", "mentor")


def init(c):
    registration.init(c)
    c.execute("""
        CREATE TABLE IF NOT EXISTS teaching_record (
            lesson_id bigint PRIMARY KEY REFERENCES lesson,
            teacher text NOT NULL, actual_start timestamp NOT NULL, actual_end timestamp NOT NULL,
            minutes integer NOT NULL CHECK (minutes>0), progress text NOT NULL DEFAULT '',
            status text NOT NULL CHECK (status IN ('draft','submitted','approved')),
            version integer NOT NULL DEFAULT 1, saved_by text NOT NULL,
            saved_at timestamptz NOT NULL DEFAULT now(), submitted_at timestamptz,
            reviewed_by text, review_note text NOT NULL DEFAULT '', approved_at timestamptz,
            CHECK (actual_start < actual_end AND actual_start::date = actual_end::date),
            CHECK (minutes * 60 = EXTRACT(EPOCH FROM actual_end-actual_start)),
            CHECK ((status='approved')=(approved_at IS NOT NULL))
        );
        -- Grandfather only records that already existed before this upgrade.
        ALTER TABLE teaching_record ADD COLUMN IF NOT EXISTS legacy_roll boolean NOT NULL DEFAULT true;
        ALTER TABLE teaching_record ALTER COLUMN legacy_roll SET DEFAULT false;
        CREATE TABLE IF NOT EXISTS attendance (
            lesson_id bigint NOT NULL REFERENCES teaching_record, student text NOT NULL,
            status text NOT NULL CHECK (status IN ('present','late','absent','leave','pending','early')),
            note text NOT NULL DEFAULT '', PRIMARY KEY(lesson_id,student),
            FOREIGN KEY (lesson_id,student) REFERENCES lesson_member(lesson_id,student)
        );
        CREATE TABLE IF NOT EXISTS absence_followup (
            lesson_id bigint NOT NULL, student text NOT NULL, result text NOT NULL,
            by_user text NOT NULL, updated_at timestamptz DEFAULT now(),
            PRIMARY KEY(lesson_id,student),
            FOREIGN KEY (lesson_id,student) REFERENCES attendance
        );
        CREATE TABLE IF NOT EXISTS leave_request (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, student text NOT NULL,
            starts timestamp NOT NULL, ends timestamp NOT NULL, reason text NOT NULL,
            status text NOT NULL DEFAULT 'requested' CHECK(status IN ('requested','approved','rejected','returned')),
            submitted_by text NOT NULL, reviewed_by text, review_note text DEFAULT '',
            returned_at timestamp, returned_by text, CHECK (ends>starts),
            CHECK ((status='returned')=(returned_at IS NOT NULL))
        );
        CREATE INDEX IF NOT EXISTS leaves_for_student ON leave_request(student,starts,ends);
        CREATE TABLE IF NOT EXISTS campus_event (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, student text NOT NULL,
            stamp timestamp NOT NULL, direction text NOT NULL CHECK(direction IN ('in','out')),
            note text NOT NULL, by_user text NOT NULL, UNIQUE(student,stamp)
        );
        CREATE INDEX IF NOT EXISTS campus_by_time ON campus_event(stamp);
    """)


def guard_lesson(c, lid):
    if c.execute("SELECT 1 FROM teaching_record WHERE lesson_id=%s", (lid,)).fetchone():
        raise E.ScheduleError("課次已有點名或實授記錄，不能改期、取消或調動名單。", 409)
    if c.execute("SELECT 1 FROM lesson_registration WHERE lesson_id=%s AND voided_at IS NULL", (lid,)).fetchone():
        raise E.ScheduleError("課次已開始手寫登記。如簽錯課次，請先由任課教師作廢登記。", 409)


def _user(*roles):
    require(*roles)
    return actor()


def _who(u):
    return str(u["username"])


def _allowed(u, lesson):
    if not lesson['published']:
        return False
    if u["role"] == "teacher":
        return bool(u.get("teacher")) and u["teacher"] == lesson["teacher"]
    if u["role"] == "mentor":
        return bool(u.get("group")) and u["group"] == lesson["group"]
    return u["role"] in ("admin", "academic", "director")


def _student(c, u, name):
    name = E._text(name, "學生", required=True)
    if not c.execute("SELECT 1 FROM resource WHERE kind='student' AND name=%s", (name,)).fetchone():
        raise E.ScheduleError("請選擇已有的學生。", 422)
    if u["role"] == "mentor":
        if not u.get("group") or not c.execute(
            "SELECT 1 FROM home_group WHERE class_name=%s AND %s=ANY(students)", (u["group"], name)
        ).fetchone():
            raise E.ScheduleError("只能操作本班學員。", 403)
    return name


def _lesson(c, u, lid):
    lesson = E._lesson(c, E._id(lid))
    if not _allowed(u, lesson):
        raise E.ScheduleError("無權操作該課次。", 403)
    return lesson


def _clock(value):
    try:
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}", value):
            raise ValueError
        return datetime.fromisoformat(value)
    except ValueError as ex:
        raise E.ScheduleError("請填寫完整日期和時間。") from ex


def _check_version(data, expected):
    if type(data.get("version")) is not int or data["version"] != expected:
        raise E.ScheduleError("此紀錄已變動，請重新載入後再操作。", 409)


def _leaves(c, lesson):
    return {row["student"] for row in c.execute("""
        SELECT student FROM leave_request
        WHERE student=ANY(%s::text[]) AND status IN ('approved','returned')
          AND starts < %s AND COALESCE(returned_at,ends) > %s
    """, (lesson["students"], *reversed(E._times(lesson))))}


def _summary(lessons, rows):
    numbers = {k: 0 for k in ROLL}
    numbers["expected"] = sum(len(x["students"]) for x in lessons)
    for row in rows:
        numbers[row["status"]] += 1
    numbers["unmarked"] = numbers["expected"] - len(rows)
    numbers["attended"] = sum(numbers[k] for k in ("present","late","early"))
    numbers["missing"] = sum(1 for row in rows if row["status"] == "absent" and not row["result"])
    return numbers


def _by_student(lessons, rows):
    counts = {}
    for lesson in lessons:
        for student in lesson["students"]:
            if student not in counts:
                counts[student] = dict.fromkeys((*ROLL, "expected", "unmarked"), 0)
            counts[student]["expected"] += 1
            counts[student]["unmarked"] += 1
    for row in rows:
        stats = counts[row["student"]]
        stats[row["status"]] += 1
        stats["unmarked"] -= 1
    return [dict(student=name, **counts[name]) for name in sorted(counts)]


@router.get("/week")
def week(monday: str):
    u = _user(*READERS)
    start, end = E._week(monday)
    with db() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        lessons = [x for x in E.list_lessons(c, monday) if _allowed(u, x)]
        ids = [x["id"] for x in lessons]
        records = {r["lesson_id"]: r for r in c.execute("""
            SELECT lesson_id,status,minutes FROM teaching_record WHERE lesson_id=ANY(%s::bigint[])
        """, (ids,))}
        students = []
        leaves = []
        events = []
        if u["role"] != "teacher":
            if u["role"] == "mentor":
                group = c.execute("SELECT students FROM home_group WHERE class_name=%s", (u.get("group"),)).fetchone()
                students = group["students"] if group and u.get("group") else []
            else:
                students = [i["name"] for i in c.execute("SELECT name FROM resource WHERE kind='student' ORDER BY name")]
            leaves = c.execute("""
                SELECT *,status='approved' AND ends<localtimestamp AS overdue
                FROM leave_request WHERE student=ANY(%s::text[])
                  AND ((starts<%s AND greatest(ends,returned_at)>=%s)
                       OR (status IN ('approved','requested') AND starts<%s AND ends<localtimestamp))
                ORDER BY starts DESC,id DESC
            """, (students, end, start, end)).fetchall()
            events = c.execute("""
                SELECT * FROM campus_event WHERE student=ANY(%s::text[]) AND stamp>=%s AND stamp<%s
                ORDER BY stamp DESC,id DESC
            """, (students, start, end)).fetchall()
        rows = c.execute("""
            SELECT a.lesson_id,a.student,a.status,a.note,f.result,f.by_user
            FROM attendance a LEFT JOIN absence_followup f USING(lesson_id,student)
            WHERE a.lesson_id=ANY(%s::bigint[]) ORDER BY a.lesson_id,a.student
        """, (ids,)).fetchall()
        stats = _summary(lessons, rows)
        pupils = _by_student(lessons, rows)
        marked = {}
        for r in rows:
            if u["role"] == "teacher" and r["result"]:
                # Contact details stay with student support staff.
                r["result"], r["by_user"] = "已完成跟進", ""
            if r["status"] != "pending":
                marked[r["lesson_id"]] = marked.get(r["lesson_id"], 0) + 1
        for item in lessons:
            i = item["id"]
            item["expected"] = len(item.pop("students"))
            item["marked"] = marked.get(i, 0)
            item["record"] = records.get(i)
            for field in ("displaced", "source", "note"):
                item.pop(field, None)
        return dict(lessons=lessons, stats=stats, pupils=pupils, students=students, leaves=leaves, events=events,
                    missing=[r for r in rows if r["status"] == "absent"])


@router.get("/lesson/{lid}")
def get_roll(lid: int):
    u = _user(*READERS)
    with db() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        l = _lesson(c, u, lid)
        rec = c.execute("SELECT * FROM teaching_record WHERE lesson_id=%s", (lid,)).fetchone()
        rows = {x["student"]: x for x in c.execute("SELECT * FROM attendance WHERE lesson_id=%s", (lid,))}
        excused = _leaves(c, l)
        marks = []
        for n in l["students"]:
            default = "leave" if n in excused else "pending"
            row = rows.get(n, {"student": n, "status": default, "note": ""})
            marks.append(dict(row, approved_leave=n in excused))
        return {"lesson": l, "record": rec, "marks": marks}


@router.put("/lesson/{lid}")
def save_roll(lid: int, data: dict):
    u = _user("teacher", "academic")
    with db() as c:
        lock_write(c)
        l = _lesson(c, u, lid)
        if E._id(data.get("lesson_version"), "課次版本") != l["version"]:
            raise E.ScheduleError("排課資料已變動，請重新載入。", 409)
        prior = c.execute("SELECT status,version FROM teaching_record WHERE lesson_id=%s", (lid,)).fetchone()
        if prior and prior["status"] != "draft":
            raise E.ScheduleError("已提交或已覆核的課次不可直接更改。", 409)
        _check_version(data, prior["version"] if prior else 0)
        if not l["students"] or not l["teacher"]:
            raise E.ScheduleError("請先到課表補上任課教師和參課名單。")
        submitting = data.get("action") == "submit"
        if data.get("action") not in ("submit", "draft"):
            raise E.ScheduleError("請選擇儲存或提交。")
        marks = data.get("marks")
        if not isinstance(marks, list) or len(marks) != len(l["students"]):
            raise E.ScheduleError("應到名單數量不符，請重新載入。", 409)
        excused = _leaves(c, l)
        checked = {}
        for m in marks:
            if not isinstance(m, dict):
                raise E.ScheduleError("點名資料格式錯誤。")
            name = E._text(m.get("student"), "學生", required=True)
            mark = m.get("status")
            note = E._text(m.get("note"), "點名備註", 250)
            if mark not in ROLL or name in checked or name not in l["students"]:
                raise E.ScheduleError("名單或出勤狀態有誤，請重新載入。")
            if submitting and mark == "pending":
                raise E.ScheduleError("仍有待核學生，請先逐一點名。")
            if mark == "leave" and name not in excused:
                raise E.ScheduleError("請假標記須有已核准、時段相符的假單。", 409)
            if submitting and name in excused and mark != "leave" and not note:
                raise E.ScheduleError("有已批假單但出勤不同，請在該生備註註明原因。")
            checked[name] = (mark, note)
        registration.validate_roll(c, lid, data, checked, submitting)
        begin, end = E._times({**data, "date": l["date"]})
        total = int((end-begin).total_seconds()//60)
        progress = E._text(data.get("progress"), "教學進度", 2000, required=submitting)
        rec = c.execute("""
            INSERT INTO teaching_record(lesson_id,teacher,actual_start,actual_end,minutes,progress,
                                        status,saved_by,submitted_at)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s,CASE WHEN %s THEN now() END)
            ON CONFLICT(lesson_id) DO UPDATE SET actual_start=excluded.actual_start, actual_end=excluded.actual_end,
                minutes=excluded.minutes, progress=excluded.progress, status=excluded.status, saved_by=excluded.saved_by,
                submitted_at=excluded.submitted_at, saved_at=now(), version=teaching_record.version+1
            RETURNING status,version,minutes
        """, (lid,l["teacher"],begin,end,total,progress,"submitted" if submitting else "draft",
              _who(u),submitting)).fetchone()
        with c.cursor() as cur:
            cur.executemany("""
                INSERT INTO attendance(lesson_id,student,status,note) VALUES(%s,%s,%s,%s)
                ON CONFLICT(lesson_id,student) DO UPDATE SET status=excluded.status,note=excluded.note
            """, [(lid,name,*v) for name,v in checked.items()])
        audit(c,"提交實授" if submitting else "儲存點名",f"課次 #{lid}，{len(checked)} 人，{total} 分鐘")
        return rec


@router.post("/lesson/{lid}/review")
def review(lid: int, data: dict):
    u = _user("academic")
    with db() as c:
        lock_write(c)
        lesson = _lesson(c, u, lid)
        existing = c.execute("SELECT status,version FROM teaching_record WHERE lesson_id=%s", (lid,)).fetchone()
        if not existing or existing["status"] != "submitted":
            raise E.ScheduleError("只有待覆核的實授可以審核。", 409)
        _check_version(data, existing["version"])
        action = data.get("action")
        if action not in ("approve", "return"):
            raise E.ScheduleError("未知的覆核操作。")
        ok = action == "approve"
        note = E._text(data.get("note"), "覆核意見", 500, required=not ok)
        if ok:
            if not note and c.execute("""
                    SELECT 1 FROM lesson_registration WHERE lesson_id=%s
                    AND voided_at IS NULL AND photo_exception<>''
            """, (lid,)).fetchone():
                raise E.ScheduleError("本節有拍照異常，請核實原因並填寫覆核意見。")
            excused = _leaves(c, lesson)
            for row in c.execute("""
                    SELECT a.student,a.status,a.note,f.result FROM attendance a
                    LEFT JOIN absence_followup f USING(lesson_id,student) WHERE a.lesson_id=%s
            """, (lid,)):
                if row["status"] == "absent" and not row["result"]:
                    raise E.ScheduleError("有缺勤未跟進，請先在「缺勤跟進」登記處理結果。", 409)
                approved_leave = row["student"] in excused
                if (row["status"]=="leave" and not approved_leave) or (
                    approved_leave and row["status"]!="leave" and not row["note"]
                ):
                    raise E.ScheduleError("假單已變更，請先退回教師核對。", 409)
        rec = c.execute("""
            UPDATE teaching_record SET status=%s,version=version+1,reviewed_by=%s,review_note=%s,
                approved_at=CASE WHEN %s THEN now() END WHERE lesson_id=%s RETURNING status,version
        """, ("approved" if ok else "draft", _who(u),note,ok,lid)).fetchone()
        audit(c,"實授覆核通過" if ok else "退回實授",f"課次 #{lid}")
        return rec



@router.post("/follow")
def follow(data: dict):
    u = _user(*STAFF)
    with db() as c:
        lock_write(c)
        lid = E._id(data.get("lesson_id"))
        _lesson(c, u, lid)
        name = _student(c, u, data.get("student"))
        result = E._text(data.get("result"), "跟進結果", 500, required=True)
        saved = c.execute("""
            INSERT INTO absence_followup(lesson_id,student,result,by_user)
            SELECT a.lesson_id,a.student,%s,%s FROM attendance a JOIN teaching_record t USING(lesson_id)
            WHERE a.lesson_id=%s AND a.student=%s AND a.status='absent' AND t.status<>'approved'
            ON CONFLICT DO NOTHING RETURNING student
        """, (result, _who(u), lid, name)).fetchone()
        if not saved:
            raise E.ScheduleError("缺勤已處理或狀態有變，請重新載入。", 409)
        audit(c, "跟進缺勤", f"課次 #{lid}，已登記結果")
        return saved


@router.post("/campus")
def campus(data: dict):
    u = _user(*STAFF)
    with db() as c:
        lock_write(c)
        name = _student(c, u, data.get("student"))
        stamp = _clock(data.get("stamp"))
        direction = data.get("direction")
        if direction not in ("in", "out"):
            raise E.ScheduleError("請選擇到校或離校。")
        note = E._text(data.get("note"), "備註", 250)
        events = c.execute("""
            SELECT stamp,direction FROM campus_event WHERE student=%s AND stamp::date=%s
            ORDER BY stamp
        """, (name,stamp.date())).fetchall()
        if any(e["stamp"] == stamp for e in events):
            raise E.ScheduleError("該學生在這一分鐘已有登記。", 409)
        before = next((e for e in reversed(events) if e["stamp"] < stamp), None)
        after = next((e for e in events if e["stamp"] > stamp), None)
        if any(e and e["direction"] == direction for e in (before, after)):
            raise E.ScheduleError("同日連續兩次到校或離校，請先核對時間或補登漏記。", 409)
        event = c.execute("""
            INSERT INTO campus_event(student,stamp,direction,note,by_user)
            VALUES(%s,%s,%s,%s,%s) RETURNING id
        """, (name, stamp, direction, note, _who(u))).fetchone()
        audit(c, "登記到校" if direction=="in" else "登記離校", f"紀錄 #{event['id']}")
        return event


def _check_overlap(c, student, start, end, skip_id=0):
    if c.execute("""
        SELECT 1 FROM leave_request WHERE student=%s AND status!='rejected' AND id<>%s
          AND starts<%s AND COALESCE(returned_at,ends)>%s
    """, (student, skip_id, end, start)).fetchone():
        raise E.ScheduleError("與現有假單時段重疊，請先核對。", 409)


@router.post("/leaves")
def leave(data: dict):
    u = _user(*STAFF)
    with db() as c:
        lock_write(c)
        name = _student(c, u, data.get("student"))
        start, end = _clock(data.get("starts")), _clock(data.get("ends"))
        if end <= start:
            raise E.ScheduleError("假期結束時間必須晚於開始時間。")
        reason = E._text(data.get("reason"), "請假事由", 500, required=True)
        _check_overlap(c, name, start, end)
        row = c.execute("""
            INSERT INTO leave_request(student,starts,ends,reason,submitted_by)
            VALUES(%s,%s,%s,%s,%s) RETURNING id,status
        """, (name, start, end, reason, _who(u))).fetchone()
        audit(c, "登記請假", f"假單 #{row['id']}")
        return row


@router.post("/leaves/{leave_id}")
def decide_leave(leave_id: int, data: dict):
    action = data.get("action")
    if action not in ("approve", "reject", "return"):
        raise E.ScheduleError("請選擇核准、駁回或銷假。")
    u = _user(*STAFF) if action == "return" else _user("academic")
    with db() as c:
        lock_write(c)
        row = c.execute("SELECT * FROM leave_request WHERE id=%s", (E._id(leave_id),)).fetchone()
        if not row:
            raise E.ScheduleError("找不到假單。", 404)
        name = _student(c, u, row["student"])
        if action == "return":
            if row["status"] != "approved":
                raise E.ScheduleError("只有已核准並且尚未銷假的假單可以銷假。", 409)
            returned = _clock(data.get("returned_at"))
            if returned <= row["starts"]:
                raise E.ScheduleError("返校時間必須晚於假期開始時間。")
            _check_overlap(c, name, row["starts"], returned, leave_id)
            updated = c.execute("""
                UPDATE leave_request SET status='returned',returned_at=%s,returned_by=%s
                WHERE id=%s RETURNING id,status
            """, (returned, _who(u), leave_id)).fetchone()
        else:
            if row["status"] != "requested":
                raise E.ScheduleError("該假單已處理，請重新載入。", 409)
            note = E._text(data.get("note"), "審批意見", 500, required=action=="reject")
            updated = c.execute("""
                UPDATE leave_request SET status=%s,reviewed_by=%s,review_note=%s
                WHERE id=%s RETURNING id,status
            """, ("approved" if action=="approve" else "rejected", _who(u), note, leave_id)).fetchone()
        audit(c, {"approve":"核准請假","reject":"駁回請假","return":"銷假"}[action], f"假單 #{leave_id}")
        return updated
