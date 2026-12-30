"""Teacher-led registration over HTTP, using test_api's disposable PostgreSQL schema."""
from base64 import b64encode
from io import BytesIO
from uuid import uuid4

import pytest
from PIL import Image

import attendance as attendance_module
import core
import registration as registration_module
from test_access import provision, second_device
from test_api import MON, ROSTER, SECOND, anyio_backend, cancel, client, create, ok

pytestmark = pytest.mark.anyio
REG = "/api/registration"
INK = {"width": 900, "height": 360, "strokes": [[[15, 10], [28, 90], [124, 192], [230, 120]]]}


async def teacher_login(admin, device, lesson):
    _, credentials = await provision(admin, "teacher", teacher=lesson["teacher"])
    ok(await device.post("/api/auth/login", json=credentials))
    password = uuid4().hex
    ok(await device.post("/api/auth/password", json=dict(old=credentials["password"], password=password)))
    return dict(credentials, password=password)


def registration(lesson):
    return f"{REG}/{lesson['id']}"


def attendance(lesson):
    return f"/api/attendance/lesson/{lesson['id']}"


def student_entry(student):
    return dict(student=student, ink=INK, request_id=str(uuid4()))


def submit(lesson, version, *statuses):
    return dict(action="submit", lesson_version=lesson["version"], version=0,
                registration_version=version, start=lesson["start"], end=lesson["end"],
                progress="例題講解", marks=[dict(student=name, status=state)
                                         for name, state in zip(lesson["students"], statuses, strict=True)])


async def sign_and_lock(device, lesson):
    path = registration(lesson)
    data = dict(lesson_version=lesson["version"])
    ok(await device.post(path + "/teacher", json=dict(data, ink=INK)))
    ok(await device.post(path + "/lock", json=data))


async def unlock(device, credentials):
    ok(await device.post(REG + "/unlock", json={"password": credentials["password"]}))


def jpeg():
    buf = BytesIO()
    Image.new("RGB", (640, 480), "navy").save(buf, "JPEG")
    return b64encode(buf.getvalue()).decode("ascii")


async def test_teacher_first_scope_and_schedule_lock(client):
    lesson = await create(client, dict(SECOND, students=ROSTER[:2]))
    other = await create(client, dict(SECOND, teacher="另一位教師", date="2026-04-14"))
    draft = await create(client, dict(SECOND, published=False, date="2026-04-15"))
    path = registration(lesson)
    payload = dict(lesson_version=lesson["version"], ink=INK)
    # Administrators may check records, but cannot provide the teacher's signature.
    assert (await client.post(path + "/teacher", json=payload)).status_code == 403
    async with second_device() as device:
        assert (await device.get(path)).status_code == 401
        await teacher_login(client, device, lesson)
        for target in (other, draft):
            assert (await device.get(registration(target))).status_code == 403
            assert (await device.post(registration(target) + "/teacher", json=payload)).status_code == 403
        assert (await device.post(path + "/lock", json={"lesson_version": 1})).status_code == 409
        assert (await device.post(path + "/teacher", json=dict(payload, lesson_version=2))).status_code == 409
        for strokes in ([], [[[0, 0], [901, 0]]], [[[False, 10], [23, 30]]], [[[1, 2], [3, 4]]] * 151):
            bad = dict(payload, ink=dict(INK, strokes=strokes))
            assert (await device.post(path + "/teacher", json=bad)).status_code == 422
        assert not ok(await device.get(path))["teacher_signed_at"]
        ok(await device.post(path + "/teacher", json=payload))
        assert ok(await device.get(path))["teacher_signed_at"]
        assert ok(await device.get(attendance(lesson)))["record"] is None
        # This course is locked even before a teaching_record or attendance row exists.
        assert (await cancel(client, lesson)).status_code == 409
        assert (await client.put(f"/api/lessons/{lesson['id']}", json=dict(
            version=lesson["version"], students=ROSTER[1:2]))).status_code == 409
        assert (await client.post("/api/lessons", json=dict(
            SECOND, origin_id=lesson["id"], kind="一對一", teacher="另一位教師",
            room="第二教室", group="", students=ROSTER[:1]))).status_code == 409


async def test_shared_screen_is_scoped_to_one_session_and_one_lesson(client):
    lesson = await create(client, dict(SECOND, students=ROSTER[:2]))
    path = registration(lesson)
    async with second_device() as screen, second_device() as phone:
        credentials = await teacher_login(client, screen, lesson)
        ok(await phone.post("/api/auth/login", json=credentials))
        await sign_and_lock(screen, lesson)
        # The teacher's second device still has access. The shared screen only gets the roster.
        ok(await phone.get("/api/board", params={"monday": MON}))
        for route in ("/api/board", path, attendance(lesson), "/api/attendance/week?monday=" + MON):
            assert (await screen.get(route)).status_code == 403
        assert (await screen.post(path + "/teacher", json={"lesson_version": 1, "ink": INK})).status_code == 403
        assert (await screen.post(REG + "/unlock", json={"password": uuid4().hex})).status_code in (401, 403)
        assert (await screen.get("/api/board")).status_code == 403
        assert (await screen.post(REG + "/student", json=student_entry(ROSTER[-1]))).status_code in (403, 422)
        data = student_entry(ROSTER[0])
        ok(await screen.post(REG + "/student", json=data))
        version = ok(await phone.get(path))["version"]
        ok(await screen.post(REG + "/student", json=data))
        assert (await screen.post(REG + "/student", json=student_entry(ROSTER[0]))).status_code == 409
        assert (await screen.post(REG + "/student", json=dict(data, student=ROSTER[1]))).status_code == 409
        limited = await screen.get(REG + "/locked")
        assert {row["student"] for row in ok(limited)["students"]} == set(ROSTER[:2])
        assert "strokes" not in limited.text and "jpeg" not in limited.text
        state = ok(await phone.get(path))
        assert state["version"] == version
        assert [r["student"] for r in state["students"] if r["signed_at"]] == [ROSTER[0]]
        await unlock(screen, credentials)
        ok(await screen.get(path))
        assert (await screen.post(REG + "/student", json=student_entry(ROSTER[1]))).status_code in (403, 409)
        assert "strokes" not in (await client.get("/api/history")).text


async def test_individual_resign_then_review_without_photo(client):
    lesson = await create(client, dict(SECOND, kind="一對一", students=ROSTER[:1], group=""))
    path = registration(lesson)
    roll = attendance(lesson)
    async with second_device() as device:
        credentials = await teacher_login(client, device, lesson)
        await sign_and_lock(device, lesson)
        original = student_entry(ROSTER[0])
        ok(await device.post(REG + "/student", json=original))
        await unlock(device, credentials)
        state = ok(await device.get(path))
        assert not state["photo_required"]
        revoke = dict(student=ROSTER[0], reason="學生選錯代號", version=state["version"])
        assert (await device.post(path + "/revoke", json=dict(revoke, reason=""))).status_code == 422
        ok(await device.post(path + "/revoke", json=revoke))
        state = ok(await device.get(path))
        assert not state["students"][0]["signed_at"]
        for status in ("present", "late", "early"):
            response = await device.put(roll, json=submit(lesson, state["version"], status))
            assert response.status_code in (409, 422)
        ok(await device.post(path + "/lock", json={"lesson_version": lesson["version"]}))
        ok(await device.post(REG + "/student", json=student_entry(ROSTER[0])))
        await unlock(device, credentials)
        current = ok(await device.get(path))
        assert (await device.put(roll, json=submit(lesson, state["version"], "present"))).status_code == 409
        submitted = ok(await device.put(roll, json=submit(lesson, current["version"], "present")))
        frozen = dict(revoke, version=current["version"])
        assert (await device.post(path + "/revoke", json=frozen)).status_code == 409
        reviewed = ok(await client.post(roll + "/review", json=dict(action="approve", version=submitted["version"])))
        assert reviewed["status"] == "approved"
        assert (await device.post(path + "/lock", json={"lesson_version": lesson["version"]})).status_code == 409
        assert (await device.post(path + "/revoke", json=frozen)).status_code == 409


async def test_group_requires_class_photo_or_recorded_exception(client):
    lesson = await create(client, dict(SECOND, students=ROSTER[:2]))
    path = registration(lesson)
    roll = attendance(lesson)
    async with second_device() as device:
        credentials = await teacher_login(client, device, lesson)
        await sign_and_lock(device, lesson)
        ok(await device.post(REG + "/student", json=student_entry(ROSTER[0])))
        await unlock(device, credentials)
        state = ok(await device.get(path))
        assert state["photo_required"] and not state["photo_at"]
        version = state["version"]
        assert (await device.put(roll, json=submit(lesson, version, "present", "absent"))).status_code in (409, 422)
        for invalid in ({"reason": "   "}, {"jpeg": "invalid!"}, {"jpeg": "bm90IGFuIGltYWdl"}):
            assert (await device.post(path + "/photo", json=dict(invalid, version=version))).status_code == 422
        image = jpeg()
        ok(await device.post(path + "/photo", json=dict(jpeg=image, version=version)))
        with_photo = ok(await device.get(path))
        assert with_photo["photo_at"] and not with_photo["photo_exception"]
        assert image not in (await client.get("/api/history")).text
        assert (await device.put(roll, json=submit(lesson, version, "present", "absent"))).status_code == 409
        current = with_photo["version"]
        saved = ok(await device.put(roll, json=submit(lesson, current, "present", "absent")))
        assert saved["status"] == "submitted"
        assert (await device.post(path + "/photo", json=dict(jpeg=image, version=current))).status_code == 409


async def test_photo_fault_has_reason_and_needs_review(client):
    lesson = await create(client, dict(SECOND, students=ROSTER[:2]))
    path = registration(lesson)
    async with second_device() as device:
        credentials = await teacher_login(client, device, lesson)
        await sign_and_lock(device, lesson)
        for name in lesson["students"]:
            ok(await device.post(REG + "/student", json=student_entry(name)))
        await unlock(device, credentials)
        reason = "一體機攝影頭故障，已通知教務"
        version = ok(await device.get(path))["version"]
        ok(await device.post(path + "/photo", json=dict(reason=reason, version=version)))
        state = ok(await client.get(path))
        assert state["photo_exception"] == reason and not state["photo_at"]
        saved = ok(await device.put(attendance(lesson), json=submit(lesson, state["version"], "late", "early")))
        assert saved["status"] == "submitted"
        review = attendance(lesson) + "/review"
        approval = dict(action="approve", version=saved["version"])
        assert (await client.post(review, json=approval)).status_code == 422
        approved = ok(await client.post(review, json=dict(approval, note="教務已核實攝影頭異常")))
        assert approved["status"] == "approved"


async def test_remote_void_and_submit_end_screen_without_restoring_teacher(client):
    lesson = await create(client, dict(SECOND, kind="一對一", students=ROSTER[:1], group=""))
    path, roll = registration(lesson), attendance(lesson)
    async with second_device() as screen, second_device() as phone:
        credentials = await teacher_login(client, screen, lesson)
        ok(await phone.post("/api/auth/login", json=credentials))
        await sign_and_lock(screen, lesson)
        assert ok(await screen.get("/api/auth/me"))["signing"]
        old = ok(await phone.get(path))
        ok(await phone.post(path + "/void", json=dict(version=old["version"], reason="課次選錯")))
        assert (await screen.get(REG + "/locked")).status_code == 401
        assert (await screen.get("/api/board")).status_code == 401
        assert (await phone.get(path + "/evidence")).status_code == 404
        ok(await screen.post("/api/auth/login", json=credentials))
        await sign_and_lock(screen, lesson)
        assert (await phone.post(path + "/void", json=dict(version=old["version"], reason="舊畫面"))).status_code == 409
        ok(await screen.post(REG + "/student", json=student_entry(ROSTER[0])))
        state = ok(await phone.get(path))
        saved = ok(await phone.put(roll, json=submit(lesson, state["version"], "present")))
        assert (await screen.get(REG + "/locked")).status_code == 401
        ok(await client.post(roll + "/review", json=dict(action="return", version=saved["version"], note="核實時段")))
        assert (await screen.get("/api/board")).status_code == 401
        ok(await phone.post(path + "/lock", json=dict(lesson_version=lesson["version"])))


async def test_school_requires_teacher_and_signatures_only_for_new_records(client, monkeypatch):
    old = await create(client, dict(SECOND, students=ROSTER[:2]))
    prior = submit(old, 0, "present", "present")
    draft = ok(await client.put(attendance(old), json=dict(prior, action="draft")))
    # Simulate the previous teaching_record structure in the fixture's private schema.
    with core.db() as c:
        assert c.execute("SELECT current_schema() AS s").fetchone()["s"].startswith("edu_api_test_")
        c.execute("ALTER TABLE teaching_record DROP COLUMN legacy_roll")
        attendance_module.init(c)
    monkeypatch.setattr(registration_module, "_official", lambda c: True)
    assert not ok(await client.get(registration(old)))["mandatory"]
    ok(await client.put(attendance(old), json=dict(prior, version=draft["version"])))
    new = await create(client, dict(SECOND, date="2026-04-14", students=ROSTER[:2]))
    assert ok(await client.get(registration(new)))["mandatory"]
    data = submit(new, 0, "present", "present")
    assert (await client.put(attendance(new), json=dict(data, action="draft"))).status_code == 403
    async with second_device() as device:
        await teacher_login(client, device, new)
        assert (await device.put(attendance(new), json=data)).status_code == 409
        draft = ok(await device.put(attendance(new), json=dict(data, action="draft")))
        with core.db() as c:
            attendance_module.init(c)
        assert ok(await device.get(registration(new)))["mandatory"]
        assert (await device.put(attendance(new), json=dict(data, version=draft["version"]))).status_code == 409
