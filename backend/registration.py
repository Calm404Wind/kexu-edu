"""Teacher-led sign-in. A shared screen is a restricted staff session, never a student login."""
import base64
import io
from uuid import UUID

from fastapi import APIRouter, Request, Response
from PIL import Image
from psycopg.types.json import Jsonb

import auth
import classroom
import core
import engine as E

router = APIRouter(prefix="/api/registration")
SIGNING_ROUTES = {
    ("GET", "/api/auth/me"), ("GET", "/api/registration/locked"),
    ("POST", "/api/registration/student"), ("POST", "/api/registration/unlock"),
}


def init(c):
    # Store the original lesson version and student code. Editing a voided lesson
    # rebuilds lesson_member, so archived evidence must not pin those transient rows.
    c.execute("""
        CREATE TABLE IF NOT EXISTS lesson_registration (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            lesson_id bigint NOT NULL REFERENCES lesson, lesson_version integer NOT NULL,
            teacher text NOT NULL, opened_by text NOT NULL,
            teacher_ink jsonb NOT NULL, teacher_signed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            photo_required boolean NOT NULL, photo_policy text NOT NULL,
            photo_exception text NOT NULL DEFAULT '',
            version bigint NOT NULL DEFAULT 1,
            voided_at timestamptz, voided_by text, void_reason text
        );
        CREATE UNIQUE INDEX IF NOT EXISTS registration_active ON lesson_registration(lesson_id)
            WHERE voided_at IS NULL;
        CREATE TABLE IF NOT EXISTS student_signature (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            registration_id bigint NOT NULL REFERENCES lesson_registration,
            student text NOT NULL, ink jsonb NOT NULL, request_id uuid NOT NULL UNIQUE,
            signed_at timestamptz NOT NULL DEFAULT clock_timestamp(), by_user text NOT NULL,
            revoked_at timestamptz, revoked_by text, reason text
        );
        CREATE UNIQUE INDEX IF NOT EXISTS signature_active ON student_signature(registration_id,student)
            WHERE revoked_at IS NULL;
        CREATE TABLE IF NOT EXISTS lesson_photo (
            registration_id bigint PRIMARY KEY REFERENCES lesson_registration,
            jpeg bytea NOT NULL CHECK (octet_length(jpeg) BETWEEN 1 AND 1048576),
            received_at timestamptz NOT NULL DEFAULT clock_timestamp(), uploaded_by text NOT NULL
        );
    """)


def _active(c, lid):
    return c.execute("""
        SELECT r.id,r.lesson_id,r.lesson_version,r.teacher_signed_at,r.teacher,r.version,
               r.photo_required,r.photo_policy,r.photo_exception,p.received_at AS photo_at
        FROM lesson_registration r LEFT JOIN lesson_photo p ON p.registration_id=r.id
        WHERE r.lesson_id=%s AND r.voided_at IS NULL
    """, (lid,)).fetchone()


def _last_version(c, lid):
    # An unsigned lesson can have a voided registration. An open teacher pad
    # must detect a sign-and-void cycle even if the roster did not change.
    return c.execute(
        "SELECT coalesce(max(version),0) AS version FROM lesson_registration WHERE lesson_id=%s", (lid,)
    ).fetchone()["version"]


def _teacher():
    u = core.require("teacher")
    if u["role"] != "teacher" or not u.get("teacher"):
        raise E.ScheduleError("請由本節任課教師登入操作。", 403)
    return u


def _lesson(c, lid, write=False):
    u = _teacher() if write else core.require("teacher", "academic")
    lesson = E._lesson(c, E._id(lid))
    if not lesson["published"] or (u["role"] == "teacher" and u.get("teacher") != lesson["teacher"]):
        raise E.ScheduleError("無權操作此課次。", 403)
    if write and c.execute("SELECT 1 FROM teaching_record WHERE lesson_id=%s AND status<>'draft'",
                           (lid,)).fetchone():
        raise E.ScheduleError("實授已提交或覆核，登記已鎖定。", 409)
    return lesson


def _check(version, expected):
    if type(version) is not int or version != expected:
        raise E.ScheduleError("課程登記已變更，請更新簽寫進度後再試。", 409)


def _official(c):
    return c.info.dbname == "edu_school"


def _mandatory(c, lid):
    # Never ask students to come back to sign an old draft or returned V1.5 record.
    return _official(c) and not c.execute(
        "SELECT 1 FROM teaching_record WHERE lesson_id=%s AND legacy_roll", (lid,)
    ).fetchone()


def _end_signing(c, rid):
    # Removing the credential logs out the shared screen. Setting its mode to
    # NULL here would silently restore full teacher privileges on an unattended PC.
    c.execute("DELETE FROM staff_session WHERE signing_id=%s", (rid,))


def _registration(c, lid, data):
    lesson = _lesson(c, lid, write=True)
    row = _active(c, lid)
    if not row:
        raise E.ScheduleError("請任課教師先簽名。", 409)
    _check(row["lesson_version"], lesson["version"])
    _check(data.get("version"), row["version"])
    return row


def _ink(value):
    bad = E.ScheduleError("筆跡無效，請在書寫區重新簽名。")
    if not isinstance(value, dict):
        raise bad
    w, h, lines = value.get("width"), value.get("height"), value.get("strokes")
    if not all(type(v) is int and 100 <= v <= 2000 for v in (w, h)):
        raise bad
    if not isinstance(lines, list) or not 1 <= len(lines) <= 150:
        raise bad
    total = 0
    drawn = False
    for line in lines:
        if not isinstance(line, list) or not line:
            raise bad
        total += len(line)
        if total > 12000:
            raise bad
        for p in line:
            if (not isinstance(p, list) or len(p) != 2 or type(p[0]) is not int or type(p[1]) is not int
                    or not 0 <= p[0] <= w or not 0 <= p[1] <= h):
                raise bad
            drawn |= (p[0] - line[0][0])**2 + (p[1] - line[0][1])**2 >= 36
    if not drawn:
        raise bad
    return {"width": w, "height": h, "strokes": lines}


def _jpeg(raw):
    # Decode, bound dimensions before decompressing and strip metadata by re-encoding.
    if not isinstance(raw, str) or not 0 < len(raw) <= 1398104:
        raise E.ScheduleError("照片須為 1 MB 以內的 JPEG。")
    try:
        data = base64.b64decode(raw, validate=True)
        if len(data) > 1048576:
            raise ValueError
        with Image.open(io.BytesIO(data), formats=["JPEG"]) as image:
            if max(image.size) > 1600 or min(image.size) < 64:
                raise ValueError
            result = io.BytesIO()
            image.convert("RGB").save(result, format="JPEG", quality=82)
            if result.tell() > 1048576:
                raise ValueError
            return result.getvalue()
    except (OSError, ValueError, Image.DecompressionBombError) as ex:
        raise E.ScheduleError("照片無法讀取或過大，請重新拍攝。") from ex


def _roster(c, lesson, rid):
    return c.execute("""
        SELECT m.student,coalesce(p.real_name,'') AS real_name,s.signed_at
        FROM lesson_member m
        LEFT JOIN person_profile p ON p.name=m.student AND p.kind='student'
        LEFT JOIN student_signature s ON s.registration_id=%s AND s.student=m.student AND s.revoked_at IS NULL
        WHERE m.lesson_id=%s AND m.replaced_by IS NULL ORDER BY m.student
    """, (rid, lesson["id"])).fetchall()


def _locked(c, request):
    u = _teacher()
    key = u.get("signing_id")
    if not key:
        raise E.ScheduleError("請先開啟本節的學生簽寫模式。", 403)
    row = c.execute("""
        SELECT r.* FROM staff_session s JOIN lesson_registration r ON r.id=s.signing_id
        WHERE s.token=%s AND s.signing_id=%s AND s.uid=%s AND s.until_at>now() AND r.voided_at IS NULL
    """, (auth.key(request), key, u["id"])).fetchone()
    if not row:
        raise E.ScheduleError("本次簽寫已結束，請老師返回。", 409)
    lesson = _lesson(c, row["lesson_id"], write=True)
    _check(row["lesson_version"], lesson["version"])
    return lesson, row


@router.get("/locked")
def locked(request: Request):
    with core.db() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        lesson, row = _locked(c, request)
        fields = {k: lesson[k] for k in ("subject", "date", "teacher", "group")}
        return dict(fields, id=row["id"], lesson_id=lesson["id"], students=_roster(c, lesson, row["id"]))


@router.post("/unlock")
def unlock(data: dict, request: Request, response: Response):
    u = _teacher()
    if not u.get("signing_id"):
        raise E.ScheduleError("本裝置未進入簽寫模式。", 409)
    # Reuse the staff password verifier, rate limits and session rotation.
    auth.login({"username": u["username"], "password": data.get("password")}, response, request)
    with core.db() as c:
        core.lock_write(c)
        c.execute("DELETE FROM staff_session WHERE token=%s", (auth.key(request),))
    return {"ok": True}


@router.post("/student")
def student(data: dict, request: Request):
    _teacher()
    with core.db() as c:
        core.lock_write(c)
        lesson, row = _locked(c, request)
        if "registration_id" in data:
            _check(data["registration_id"], row["id"])
        code = E._text(data.get("student"), "學生", required=True)
        if code not in lesson["students"]:
            raise E.ScheduleError("不在本節有效名單內。", 403)
        ink = _ink(data.get("ink"))
        try:
            rid = UUID(str(data.get("request_id")))
        except ValueError as ex:
            raise E.ScheduleError("請求編號無效。") from ex
        prior = c.execute("""
            SELECT registration_id,student,ink,signed_at,revoked_at FROM student_signature WHERE request_id=%s
        """, (rid,)).fetchone()
        if prior:
            if (prior["registration_id"] == row["id"] and prior["student"] == code
                    and prior["ink"] == ink and not prior["revoked_at"]):
                return {"signed_at": prior["signed_at"]}
            raise E.ScheduleError("簽名已變更，請核對後再試。", 409)
        saved = c.execute("""
            INSERT INTO student_signature(registration_id,student,ink,request_id,by_user)
            VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING signed_at
        """, (row["id"], code, Jsonb(ink), rid, core.actor()["username"])).fetchone()
        if not saved:
            raise E.ScheduleError("此學生已簽名。如有誤請老師撤回。", 409)
        c.execute("UPDATE lesson_registration SET version=version+1 WHERE id=%s", (row["id"],))
        core.audit(c, "學生簽名", f"課次 #{lesson['id']} · {code}")
        return saved


@router.get("/{lid}")
def progress(lid: int):
    with core.db() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        lesson = _lesson(c, lid)
        row = _active(c, lid)
        if not row:
            required, policy = classroom.photo_policy(c, lesson)
            row = dict(id=None, lesson_id=lid, lesson_version=lesson["version"], version=_last_version(c, lid),
                       teacher_signed_at=None, photo_required=required, photo_policy=policy,
                       photo_at=None, photo_exception="")
        row["students"] = _roster(c, lesson, row["id"])
        row["mandatory"] = bool(row["id"]) or _mandatory(c, lid)
        state = c.execute(
            "SELECT status,version FROM teaching_record WHERE lesson_id=%s", (lid,)
        ).fetchone()
        row["status"] = state["status"] if state else None
        row["record_version"] = state["version"] if state else 0
        return row


@router.get("/{lid}/evidence")
def evidence(lid: int):
    with core.db() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        lesson = _lesson(c, lid)
        row = _active(c, lid)
        if not row:
            raise E.ScheduleError("尚未登記。", 404)
        proof = c.execute("""
            SELECT r.teacher_ink, p.jpeg FROM lesson_registration r
            LEFT JOIN lesson_photo p ON p.registration_id=r.id WHERE r.id=%s
        """, (row["id"],)).fetchone()
        jpeg = proof.pop("jpeg")
        proof["jpeg"] = base64.b64encode(jpeg).decode("ascii") if jpeg else None
        proof["signatures"] = c.execute("""
            SELECT student,ink,signed_at FROM student_signature
            WHERE registration_id=%s AND revoked_at IS NULL ORDER BY student
        """, (row["id"],)).fetchall()
        return dict(row, **proof, students=_roster(c, lesson, row["id"]))


@router.post("/{lid}/teacher")
def teacher(lid: int, data: dict):
    with core.db() as c:
        core.lock_write(c)
        l = _lesson(c, lid, write=True)
        _check(data.get("lesson_version"), l["version"])
        if not l["students"]:
            raise E.ScheduleError("請先設定參課名單。")
        if _active(c, lid):
            raise E.ScheduleError("老師已簽名，請更新進度。", 409)
        previous = _last_version(c, lid)
        _check(data.get("version", 0), previous)
        required, policy = classroom.photo_policy(c, l)
        saved = c.execute("""
            INSERT INTO lesson_registration(lesson_id,lesson_version,teacher,opened_by,teacher_ink,
                photo_required,photo_policy,version)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s)
            RETURNING id,version,teacher_signed_at
        """, (lid, l["version"], l["teacher"], core.actor()["username"],
              Jsonb(_ink(data.get("ink"))), required, policy, previous + 1)).fetchone()
        core.audit(c, "教師簽名", f"課次 #{lid} · 登記 #{saved['id']}")
        return saved


@router.post("/{lid}/lock")
def lock(lid: int, data: dict, request: Request):
    with core.db() as c:
        core.lock_write(c)
        row = _registration(c, lid, data)
        _check(data.get("lesson_version"), row["lesson_version"])
        if not c.execute("""
            UPDATE staff_session SET signing_id=%s WHERE token=%s AND uid=%s AND signing_id IS NULL
                AND until_at>now() RETURNING uid
        """, (row["id"], auth.key(request), core.actor()["id"])).fetchone():
            raise E.ScheduleError("請重新登入後再開啟簽寫模式。", 409)
        core.audit(c, "開啟學生簽寫", f"課次 #{lid}")
        return {"ok": True}


@router.post("/{lid}/revoke")
def revoke(lid: int, data: dict):
    with core.db() as c:
        core.lock_write(c)
        row = _registration(c, lid, data)
        code = E._text(data.get("student"), "學生", required=True)
        reason = E._text(data.get("reason"), "撤回原因", 250, True)
        if not c.execute("""
            UPDATE student_signature SET revoked_at=clock_timestamp(),revoked_by=%s,reason=%s
            WHERE registration_id=%s AND student=%s AND revoked_at IS NULL RETURNING id
        """, (core.actor()["username"], reason, row["id"], code)).fetchone():
            raise E.ScheduleError("找不到有效簽名，請更新進度。", 409)
        c.execute("UPDATE lesson_registration SET version=version+1 WHERE id=%s", (row["id"],))
        core.audit(c, "撤回學生簽名", f"課次 #{lid} · {code}")
        return {"ok": True}


@router.post("/{lid}/void")
def void(lid: int, data: dict):
    with core.db() as c:
        core.lock_write(c)
        row = _registration(c, lid, data)
        reason = E._text(data.get("reason"), "作廢原因", 250, True)
        c.execute("""
            UPDATE lesson_registration SET voided_at=clock_timestamp(),voided_by=%s,void_reason=%s
            WHERE id=%s
        """, (core.actor()["username"], reason, row["id"]))
        _end_signing(c, row["id"])
        core.audit(c, "作廢課程登記", f"課次 #{lid} · 登記 #{row['id']}")
        return {"ok": True}


@router.post("/{lid}/photo")
def photo(lid: int, data: dict):
    _teacher()
    if "jpeg" in data and "reason" in data:
        raise E.ScheduleError("照片與設備異常請擇一提交。")
    jpeg = _jpeg(data["jpeg"]) if "jpeg" in data else None
    reason = "" if jpeg else E._text(data.get("reason"), "未拍照原因", 250, True)
    with core.db() as c:
        core.lock_write(c)
        row = _registration(c, lid, data)
        if not row["photo_required"]:
            raise E.ScheduleError("本節免拍，不收集照片。", 409)
        if jpeg:
            c.execute("""
                INSERT INTO lesson_photo(registration_id,jpeg,uploaded_by) VALUES(%s,%s,%s)
                ON CONFLICT(registration_id) DO UPDATE SET jpeg=excluded.jpeg,received_at=clock_timestamp(),
                    uploaded_by=excluded.uploaded_by
            """, (row["id"], jpeg, core.actor()["username"]))
        elif row["photo_at"]:
            raise E.ScheduleError("本節已有照片，無須登記設備異常。", 409)
        c.execute("UPDATE lesson_registration SET photo_exception=%s,version=version+1 WHERE id=%s",
                  (reason, row["id"]))
        core.audit(c, "保存課堂照片" if jpeg else "登記未拍照原因", f"課次 #{lid}")
        return {"ok": True}


def validate_roll(c, lid, data, marks, submitting):
    row = _active(c, lid)
    if not row and not _mandatory(c, lid) and not data.get("registration_version"):
        return  # Keep the trial database's original roll-call exercise.
    _teacher()
    if not submitting:
        return
    if not row:
        raise E.ScheduleError("請先由任課教師完成本節手寫登記。", 409)
    _check(data.get("registration_version"), row["version"])
    _check(data["lesson_version"], row["lesson_version"])
    if row["photo_required"] and not (row["photo_at"] or row["photo_exception"]):
        raise E.ScheduleError("請用一體機拍照，或登記設備異常原因。", 409)
    signed = {r["student"] for r in c.execute("""
        SELECT student FROM student_signature WHERE registration_id=%s AND revoked_at IS NULL
    """, (row["id"],))}
    for code, (mark, note) in marks.items():
        if mark in ("present", "late", "early") and code not in signed:
            raise E.ScheduleError(f"{code} 未簽名，請先完成學生簽寫。", 409)
        if code in signed and mark in ("leave", "absent") and not note:
            raise E.ScheduleError(f"{code} 已簽名，請在備註說明出勤差異或撤回誤簽。", 409)
    _end_signing(c, row["id"])
