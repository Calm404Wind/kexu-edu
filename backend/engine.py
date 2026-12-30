"""Single-campus schedule service; use psycopg connections with dict_row.

Public writes use savepoints if the caller already opened a transaction.
All returned values are JSON primitives. Times are campus-local, not UTC.
"""

import re
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

from psycopg.errors import ExclusionViolation


class ScheduleError(Exception):
    def __init__(self, message, status=422, conflicts=None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.conflicts = conflicts or []


TUTORIALS = {"一對一": 1, "一對二": 2, "一對三": 3}
KINDS = {"班課", "自習", "晚輔", "早讀", "考試", "活動", "個別調課", *TUTORIALS}


@contextmanager
def _write(conn):
    # Serialise short multi-table writes per database. The GiST constraint is
    # also enforced if an external writer skips the application lock.
    try:
        with conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(159423, 1)")
            yield
    except ExclusionViolation as exc:
        raise ScheduleError("該時段已有其他安排，請重新載入課表。", 409) from exc


def init_db(conn):
    with _write(conn):
        conn.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))


def _id(value, label="編號"):
    if type(value) is not int or not 0 < value <= 9223372036854775807:
        raise ScheduleError(f"{label}必須是正整數。")
    return value


def _text(value, label, limit=120, required=False):
    if value is None:
        value = ""
    if not isinstance(value, str) or "\0" in value:
        raise ScheduleError(f"{label}格式不正確。")
    value = value.strip()
    if len(value) > limit:
        raise ScheduleError(f"{label}不可超過 {limit} 字。")
    if required and not value:
        raise ScheduleError(f"請填寫{label}。")
    return value


def _date(raw):
    try:
        if not isinstance(raw, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw):
            raise ValueError
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise ScheduleError("請使用有效日期，格式為 YYYY-MM-DD。") from exc


def _week(monday):
    day = _date(monday)
    if day.weekday() or day > date.max - timedelta(days=7):
        raise ScheduleError("請指定有效的週一日期。")
    return day, day + timedelta(days=7)


def _times(data):
    if not isinstance(data, dict):
        raise ScheduleError("課次資料格式不正確。")
    day = _date(data.get("date"))
    times = []
    for key in ["start", "end"]:
        raw = data.get(key)
        if not isinstance(raw, str) or not re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", raw):
            raise ScheduleError("時間格式應為 HH:MM，限 00:00 至 23:59。")
        times.append(datetime(day.year, day.month, day.day, int(raw[:2]), int(raw[3:])))
    if times[1] <= times[0]:
        raise ScheduleError("結束時間必須晚於同日的開始時間。")
    return tuple(times)


def _parse(data):
    times = _times(data)
    kind = _text(data.get("kind", "班課"), "課程形式")
    if kind not in KINDS:
        raise ScheduleError("請選擇有效的課程形式。")
    names = data.get("students", [])
    if not isinstance(names, list) or len(names) > 1000:
        raise ScheduleError("學生名單必須是清單，每節最多 1,000 人。")
    students = [_text(n, "學生姓名", required=True) for n in names]
    if len(set(students)) != len(students):
        raise ScheduleError("學生名單重複，請核對姓名。")
    if kind in TUTORIALS and len(students) != TUTORIALS[kind]:
        raise ScheduleError(f"{kind}課程請選擇 {TUTORIALS[kind]} 名學生。")
    origin = data.get("origin_id")
    if origin is not None:
        _id(origin, "原課編號")
        if kind not in TUTORIALS and kind != "個別調課":
            raise ScheduleError("從原課調出學生時，請選擇個輔或個別調課。")
    if (origin is not None or kind == "個別調課") and not students:
        raise ScheduleError("請選擇要調課的學生。")
    group = _text(data.get("group"), "班級")
    teacher = _text(data.get("teacher"), "教師")
    room = _text(data.get("room"), "教室")
    if not (students or group or teacher or room):
        raise ScheduleError("請至少選擇一項班級、學生、教師或教室資源。")
    subject = _text(data.get("subject"), "科目", required=True)
    source = _text(data.get("source"), "來源", 500)
    note = _text(data.get("note"), "備註", 2000)
    return (*times, subject, kind, teacher, room, group, source, note, origin), students


_TIMES = """
    to_char(lower(slot),'YYYY-MM-DD') AS date,
    to_char(lower(slot),'HH24:MI') AS start,
    to_char(upper(slot),'HH24:MI') AS "end"
"""
_LESSONS = f"""
    SELECT l.id, version, published, {_TIMES}, subject, kind, teacher, room,
           class_name AS "group", source, note, origin_id,
           ARRAY(SELECT student FROM lesson_member WHERE lesson_id=l.id
                 AND replaced_by IS NULL ORDER BY student) AS students,
           ARRAY(SELECT student FROM lesson_member WHERE lesson_id=l.id
                 AND replaced_by IS NOT NULL ORDER BY student) AS displaced
    FROM lesson l WHERE cancelled_at IS NULL
"""
_RESTS = f"SELECT id, {_TIMES}, teacher, reason FROM teacher_rest WHERE cancelled_at IS NULL"
_IN_WEEK = " AND lower(slot) >= %s::timestamp AND lower(slot) < %s::timestamp ORDER BY lower(slot), id"


def list_lessons(conn, monday):
    return conn.execute(_LESSONS + _IN_WEEK, _week(monday)).fetchall()


def list_rests(conn, monday):
    return conn.execute(_RESTS + _IN_WEEK, _week(monday)).fetchall()


def _lesson(conn, lesson_id, version=None):
    row = conn.execute(_LESSONS + " AND l.id = %s", (_id(lesson_id),)).fetchone()
    if not row:
        raise ScheduleError("找不到該課次，或課次已取消。", 404)
    if version is not None and row["version"] != _id(version, "版本號"):
        raise ScheduleError("課次已被修改，請重新整理後再操作。", 409)
    return row


def _book(conn, start, end, pairs, *, lesson_id=None, rest_id=None):
    # This preflight returns individual conflicts, inclusive of unavailable
    # teachers. The exclusion constraint still guards the subsequent INSERT.
    types, names = zip(*sorted(pairs))
    rows = conn.execute("""
        SELECT CASE WHEN b.rest_id IS NULL THEN b.resource_type ELSE '教師休息' END AS type,
               b.resource, COALESCE(l.subject, NULLIF(r.reason,''), '教師休息') AS subject,
               to_char(lower(b.slot),'YYYY-MM-DD') AS date,
               to_char(lower(b.slot),'HH24:MI') AS start,
               to_char(upper(b.slot),'HH24:MI') AS "end",
               (EXTRACT(EPOCH FROM LEAST(upper(b.slot),%s) - GREATEST(lower(b.slot),%s))/60)::int AS minutes,
               COALESCE(b.lesson_id, b.rest_id) AS id
        FROM unnest(%s::text[],%s::text[]) AS wanted(kind,name)
        JOIN resource_booking b ON b.resource_type=wanted.kind AND b.resource=wanted.name
        LEFT JOIN lesson l ON l.id=b.lesson_id
        LEFT JOIN teacher_rest r ON r.id=b.rest_id
        WHERE b.slot && tsrange(%s,%s,'[)')
        ORDER BY lower(b.slot), (b.resource_type='學生'), b.resource_type, b.resource
    """, (end, start, list(types), list(names), start, end)).fetchall()
    if rows:
        first = rows[0]
        raise ScheduleError(
            f"{first['type']}「{first['resource']}」與「{first['subject']}」"
            f"重疊 {first['minutes']} 分鐘。", 409, rows
        )
    conn.execute("""
        INSERT INTO resource_booking (resource_type,resource,slot,lesson_id,rest_id)
        SELECT kind, name, tsrange(%s,%s,'[)'), %s, %s
        FROM unnest(%s::text[],%s::text[]) AS wanted(kind,name)
    """, (start, end, lesson_id, rest_id, list(types), list(names)))


def _roster(conn, lesson_id, fields, students):
    start, end, _, _, teacher, room, group, *_ = fields
    pairs = [(t, n) for t, n in (("班級", group), ("教師", teacher), ("教室", room)) if n]
    pairs.extend(("學生", n) for n in students)
    _book(conn, start, end, pairs, lesson_id=lesson_id)
    conn.execute("""
        INSERT INTO lesson_member (lesson_id, student)
        SELECT %s, n FROM unnest(%s::text[]) AS names(n)
    """, (lesson_id, students))


def create_lesson(conn, data):
    fields, students = _parse(data)
    origin_id = fields[-1]
    with _write(conn):
        if origin_id:
            origin = _lesson(conn, origin_id)
            if origin["origin_id"]:
                raise ScheduleError("請先取消現有調課，再從原課安排。", 409)
            if fields[:2] != _times(origin):
                raise ScheduleError("個別轉課須與原課有相同的日期和起止時間。")
            if not set(students) <= set(origin["students"]):
                raise ScheduleError("原課名單已變動，請選擇仍在該課次的學生。", 409)
            conn.execute("""
                DELETE FROM resource_booking WHERE lesson_id=%s
                AND resource_type='學生' AND resource=ANY(%s::text[])
            """, (origin_id, students))
        lesson_id = conn.execute("""
            INSERT INTO lesson (slot,subject,kind,teacher,room,class_name,source,note,origin_id)
            VALUES (tsrange(%s,%s,'[)'), %s,%s,%s,%s,%s,%s,%s,%s) RETURNING id
        """, fields).fetchone()["id"]
        _roster(conn, lesson_id, fields, students)
        if origin_id:
            conn.execute("""
                UPDATE lesson_member SET replaced_by=%s WHERE lesson_id=%s
                AND student=ANY(%s::text[])
            """, (lesson_id, origin_id, students))
            conn.execute("UPDATE lesson SET version=version+1 WHERE id=%s", (origin_id,))
        return _lesson(conn, lesson_id)


def update_lesson(conn, lesson_id, data):
    if not isinstance(data, dict):
        raise ScheduleError("請提交要修改的課次資料。")
    with _write(conn):
        old = _lesson(conn, lesson_id, _id(data.get("version"), "版本號"))
        if old["origin_id"] or old["displaced"]:
            raise ScheduleError("該課次涉及個別轉課。請先取消替代課次，恢復原課後再修改。", 409)
        if data.get("origin_id") is not None:
            raise ScheduleError("請在原課使用個別調課功能。")
        fields, students = _parse({**old, **data, "source": old["source"]})
        conn.execute("DELETE FROM resource_booking WHERE lesson_id=%s", (lesson_id,))
        conn.execute("DELETE FROM lesson_member WHERE lesson_id=%s", (lesson_id,))
        conn.execute("""
            UPDATE lesson SET slot=tsrange(%s,%s,'[)'), subject=%s, kind=%s,
                teacher=%s, room=%s, class_name=%s, source=%s, note=%s,
                origin_id=%s, version=version+1 WHERE id=%s
        """, (*fields, lesson_id))
        _roster(conn, lesson_id, fields, students)
        return _lesson(conn, lesson_id)


def cancel_lesson(conn, lesson_id, version):
    with _write(conn):
        row = _lesson(conn, lesson_id, _id(version, "版本號"))
        if row["displaced"]:
            raise ScheduleError("該課仍有學生轉往其他課次，請先取消替代課次。", 409)
        conn.execute("DELETE FROM resource_booking WHERE lesson_id=%s", (lesson_id,))
        origin_id = row["origin_id"]
        if origin_id:
            origin = _lesson(conn, origin_id)
            _book(conn, *_times(origin), [("學生", n) for n in row["students"]], lesson_id=origin_id)
            conn.execute("UPDATE lesson_member SET replaced_by=NULL WHERE replaced_by=%s", (lesson_id,))
            conn.execute("UPDATE lesson SET version=version+1 WHERE id=%s", (origin_id,))
        conn.execute("""
            UPDATE lesson SET cancelled_at=now(),version=version+1 WHERE id=%s
        """, (lesson_id,))
        return {"id": lesson_id, "restored": row["students"] if origin_id else []}


def add_rest(conn, data):
    start, end = _times(data)
    teacher = _text(data.get("teacher"), "教師", required=True)
    reason = _text(data.get("reason"), "休息原因", 500)
    with _write(conn):
        rest_id = conn.execute("""
            INSERT INTO teacher_rest (slot,teacher,reason) VALUES (tsrange(%s,%s,'[)'),%s,%s)
            RETURNING id
        """, (start, end, teacher, reason)).fetchone()["id"]
        _book(conn, start, end, [("教師", teacher)], rest_id=rest_id)
        return conn.execute(_RESTS + " AND id=%s", (rest_id,)).fetchone()


def cancel_rest(conn, rest_id):
    with _write(conn):
        result = conn.execute("""
            UPDATE teacher_rest SET cancelled_at=now() WHERE id=%s AND cancelled_at IS NULL
        """, (_id(rest_id),))
        if result.rowcount != 1:
            raise ScheduleError("找不到這段休息時間，或該記錄已取消。", 404)
        conn.execute("DELETE FROM resource_booking WHERE rest_id=%s", (rest_id,))
        return {"id": rest_id}
