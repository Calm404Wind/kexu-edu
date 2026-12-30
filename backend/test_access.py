"""Session, role boundary and registry workflows on test_api's isolated PostgreSQL schema."""
import base64
import io
from datetime import date, timedelta
from uuid import uuid4

import httpx
import pytest
from openpyxl import load_workbook

import main
from test_api import LESSON, MON, anyio_backend, board, client, create, ok

pytestmark = pytest.mark.anyio
ACCOUNTS = "/api/auth/accounts"
LOGIN = "/api/auth/login"
PASSWORD = "/api/auth/password"
REGISTRY = "/api/registry"


def second_device():
    # Same in-process app and patched connection factory. No network calls.
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=main.app),
        base_url="http://127.0.0.1:8790",
        headers={"X-Edu": "local", "Origin": "http://127.0.0.1:8790"},
    )


async def provision(admin, role, **attrs):
    fields = dict(username=role + "_test", display_name="測試職員", role=role, **attrs)
    temp = uuid4().hex
    ok(await admin.post(ACCOUNTS, json=dict(fields, password=temp)))
    accounts = ok(await admin.get(ACCOUNTS))
    row = next(r for r in accounts if r["username"] == fields["username"])
    assert "secret" not in row and "password" not in row and row["must_change"]
    return row, {"username": fields["username"], "password": temp}


async def test_first_login_logout_and_deactivation(client):
    manager = ok(await client.get("/api/auth/me"))
    assert not manager["setup"] and manager["user"]["role"] == "admin"
    attempt = dict(username="another", password=uuid4().hex)
    assert (await client.post("/api/auth/setup", json=attempt)).status_code == 409
    me = manager["user"]
    assert (await client.post(ACCOUNTS, json=dict(me, active=False))).status_code == 422
    for role in ("teacher", "mentor"):
        bad = dict(attempt, role=role, display_name="未綁定資料")
        assert (await client.post(ACCOUNTS, json=bad)).status_code == 422
    account, credentials = await provision(client, "academic")
    duplicate = dict(credentials, role="academic", display_name="同一帳號")
    assert (await client.post(ACCOUNTS, json=duplicate)).status_code == 409
    async with second_device() as employee, second_device() as other:
        assert ok(await employee.post(LOGIN, json=credentials))["must_change"]
        ok(await other.post(LOGIN, json=credentials))
        assert ok(await employee.get("/api/auth/me"))["user"]["must_change"]
        assert (await employee.get("/api/board")).status_code == 403
        assert (await employee.get(REGISTRY)).status_code == 403
        temporary = credentials["password"]
        for bad in ("short", temporary):
            assert (await employee.post(PASSWORD, json=dict(old=temporary, password=bad))).status_code == 422
        changed = uuid4().hex
        updated = ok(await employee.post(PASSWORD, json=dict(old=temporary, password=changed)))
        assert not updated["must_change"]
        assert (await other.get("/api/board")).status_code == 401
        assert (await employee.get(ACCOUNTS)).status_code == 403
        ok(await employee.get("/api/board"))
        ok(await employee.post("/api/auth/logout"))
        assert ok(await employee.get("/api/auth/me"))["user"] is None
        assert (await employee.get("/api/board")).status_code == 401
        assert (await employee.post(LOGIN, json=credentials)).status_code == 401
        credentials["password"] = changed
        ok(await employee.post(LOGIN, json=credentials))
        ok(await client.post(ACCOUNTS, json=dict(account, active=False)))
        assert (await employee.get("/api/board")).status_code == 401
        assert (await employee.post(LOGIN, json=credentials)).status_code == 401
        reset = uuid4().hex
        ok(await client.post(ACCOUNTS, json=dict(account, active=True, password=reset)))
        assert ok(await employee.post(LOGIN, json=dict(credentials, password=reset)))["must_change"]
        assert (await employee.get(REGISTRY)).status_code == 403
    log = (await client.get("/api/history")).text
    assert all(value not in log for value in (temporary, changed, reset))


@pytest.mark.parametrize("role", ["teacher", "mentor", "academic", "director", "finance"])
async def test_staff_data_scope(client, role):
    for name, members in (("甲班", ["學員甲", "兼讀生"]), ("乙班", ["學員乙", "兼讀生"])):
        ok(await client.post("/api/resources", json=dict(kind="group", name=name, students=members)))
        ok(await client.post(REGISTRY + "/class", json=dict(class_name=name, year="2026",
            starts="2026-01-01", ends="2026-12-31", capacity=20)))
    await create(client, dict(LESSON, group="甲班", students=["學員甲", "兼讀生"], teacher="甲師"))
    await create(client, dict(LESSON, group="乙班", students=["學員乙", "兼讀生"], teacher="乙師",
                              start="16:00", end="16:55", subject="物理", room="乙教室"))
    attrs = {"teacher": {"teacher": "甲師"}, "mentor": {"group": "甲班"}}.get(role, {})
    _, credentials = await provision(client, role, **attrs)
    async with second_device() as device:
        ok(await device.post(LOGIN, json=credentials))
        ok(await device.post(PASSWORD, json=dict(old=credentials["password"], password=uuid4().hex)))
        state = await board(device, MON)
        listing = await device.get(REGISTRY)
        assert (await device.get(ACCOUNTS)).status_code == 403
        assert (await device.get("/api/history")).status_code == (200 if role == "director" else 403)
        assert (await device.get(REGISTRY + "/xlsx?export=true")).status_code == (
            200 if role in ("academic", "director") else 403)
        if role != "academic":
            assert (await device.post(REGISTRY + "/person", json={"name": "新學員"})).status_code == 403
            assert (await device.post("/api/lessons", json=LESSON)).status_code == 403
        if role in ("mentor", "teacher"):
            assert [x["group"] for x in state["lessons"]] == ["甲班"]
            assert state["resources"]["teacher"] == ["甲師"]
            assert state["resources"]["group"] == ["甲班"]
            assert set(state["resources"]["student"]) == {"學員甲", "兼讀生"}
            assert "乙教室" not in state["resources"]["room"]
        if role == "mentor":
            assert set(state["rosters"]) == {"甲班"}
            visible = ok(listing)
            assert {r["name"] for r in visible["people"]} == {"學員甲", "兼讀生"}
            assert all(r["groups"] == ["甲班"] for r in visible["people"])
            assert [c["class_name"] for c in visible["classes"]] == ["甲班"]
            assert not visible["events"]
        elif role in ("teacher", "finance"):
            assert listing.status_code == 403 and not state["rosters"]
            if role == "finance":
                assert not state["lessons"] and not state["resources"]["group"]
                assert (await device.get("/api/grades")).status_code == 403
        else:
            assert len(state["lessons"]) == 2
            assert len(ok(listing)["classes"]) == 2


def as_xlsx(response):
    encoded = ok(response)["file"]
    return load_workbook(io.BytesIO(base64.b64decode(encoded)), data_only=False)


def encode(wb):
    buf = io.BytesIO()
    wb.save(buf)
    return base64.b64encode(buf.getvalue()).decode("ascii")


async def test_registry_import_transfer_and_export(client):
    template = as_xlsx(await client.get(REGISTRY + "/xlsx"))
    ws = template.active
    assert ws.max_row == 1 and ws["A1"].value == "學生代號"
    ws.append(["S01", "學員甲", "初三", "2026", "一班", "監護甲", "父親", "0123456789", "走讀"])
    ws.append(["S02", "學員乙", "初三", "2026", "一班", "監護乙", "母親", "0123456780", "住宿"])
    source = {"file": encode(template)}
    preview = ok(await client.post(REGISTRY + "/import", json=source))
    assert [r["name"] for r in preview["rows"]] == ["S01", "S02"]
    assert not ok(await client.get(REGISTRY))["people"]
    assert not (await board(client))["rosters"]
    applied = dict(source, apply=True)
    assert ok(await client.post(REGISTRY + "/import", json=applied)) == preview
    assert (await client.post(REGISTRY + "/import", json=applied)).status_code == 409
    assert (await board(client))["rosters"] == {"一班": ["S01", "S02"]}
    ok(await client.post(REGISTRY + "/class", json=dict(class_name="二班", year="2026",
        starts="2026-01-01", ends="2026-12-31", capacity=1)))
    move = dict(student="S01", from_group="一班", to_group="二班", reason="更改時段",
                day=date.today().isoformat())
    future = dict(move, day=(date.today() + timedelta(days=1)).isoformat())
    assert (await client.post(REGISTRY + "/enrol", json=future)).status_code == 422
    ok(await client.post(REGISTRY + "/enrol", json=move))
    assert (await client.post(REGISTRY + "/enrol", json=dict(move, student="S02"))).status_code == 409
    # A full target must roll back changes to the source roster as well.
    assert (await board(client))["rosters"] == {"一班": ["S02"], "二班": ["S01"]}
    leave = dict(move, from_group="二班", to_group="", reason="結業")
    ok(await client.post(REGISTRY + "/enrol", json=leave))
    assert (await board(client))["rosters"] == {"一班": ["S02"], "二班": []}
    journal = ok(await client.get(REGISTRY))["events"]
    assert len(journal) == 4
    assert [(e["from_group"], e["to_group"]) for e in journal[:2]] == [("二班", ""), ("一班", "二班")]
    exported = as_xlsx(await client.get(REGISTRY + "/xlsx?export=true"))
    rows = {row[0]: row for row in exported.active.iter_rows(min_row=2, values_only=True)}
    assert set(rows) == {"S01", "S02"}
    assert not rows["S01"][4] and rows["S02"][4] == "一班"
    assert rows["S01"][7] == "0123456789"


async def test_registry_import_invalid_sheet_has_no_partial_write(client):
    template = as_xlsx(await client.get(REGISTRY + "/xlsx"))
    ws = template.active
    ws.append(["S01", "學員甲", "", "", "甲班"])
    ws.append(["S02", "=1+1"])
    invalid = dict(file=encode(template), apply=True)
    assert (await client.post(REGISTRY + "/import", json=invalid)).status_code == 422
    ws["B3"] = "學員乙"
    ws["A3"] = "S01"
    duplicate = dict(file=encode(template), apply=True)
    assert (await client.post(REGISTRY + "/import", json=duplicate)).status_code == 409
    assert not ok(await client.get(REGISTRY))["people"]
    assert not (await board(client))["rosters"]


async def test_enrol_sync_releases_old_slot_before_entering_target_class(client):
    today = date.today()
    monday = (today + timedelta(days=14 - today.weekday())).isoformat()
    # The target class was timetabled first and meets at the same time as the original.
    for group, teacher, students in [("新班", "乙師", ["S03"]), ("原班", "甲師", ["S01", "S02"])]:
        ok(await client.post("/api/resources", json=dict(kind="group", name=group, students=students)))
        await create(client, dict(LESSON, group=group, teacher=teacher, room=group + "教室",
                                  date=monday, students=students))
    move = dict(student="S01", from_group="原班", to_group="新班", day=today.isoformat(),
                reason="調整班別", sync=True)
    assert ok(await client.post(REGISTRY + "/enrol", json=move))["updated"] == 2
    state = await board(client, monday)
    booked = {l["group"]: sorted(l["students"]) for l in state["lessons"]}
    assert booked == {"原班": ["S02"], "新班": ["S01", "S03"]}
    assert booked == {g: sorted(ids) for g, ids in state["rosters"].items()}
