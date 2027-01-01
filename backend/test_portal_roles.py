"""V2.0 staff access using test_api's isolated PostgreSQL schema."""
from uuid import uuid4

import httpx
import pytest

import main
from test_access import ACCOUNTS, LOGIN, PASSWORD, provision, second_device
from test_api import anyio_backend, client, create, ok

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize("role", ["reception", "store", "editor"])
async def test_portal_role_boundaries(client, role):
    lesson = await create(client)
    account, credentials = await provision(client, role, group="甲班", teacher="甲師")
    assert account["group"] == account["teacher"] == ""
    async with second_device() as device:
        assert ok(await device.post(LOGIN, json=credentials))["must_change"]
        assert (await device.get("/api/portal")).status_code == 403
        password = uuid4().hex
        changed = ok(await device.post(PASSWORD, json=dict(old=credentials["password"], password=password)))
        assert not changed["must_change"] and changed["role"] == role
        assert ok(await device.get("/api/auth/me"))["user"]["role"] == role

        portal = ok(await device.get("/api/portal"))
        assert "school" in portal and "tools" in portal
        assert not {"lessons", "resources", "rosters", "stats"}.intersection(portal)
        assert (await device.put("/api/portal/school", json=portal["school"])).status_code == 403
        rooms = await device.get("/api/portal/rooms")
        if role == "store":
            assert [r["room"] for r in ok(rooms)] == [lesson["room"]]
        else:
            assert rooms.status_code == 403

        for path in (
            "board", "registry", "registry/xlsx?export=true", "source", "history", "auth/accounts",
            "backup", "attendance/week", "grades", "finance/board", "forms/meta", "forms/history",
            "payroll/board", "payroll/export", "classrooms", f"registration/{lesson['id']}/evidence",
        ):
            assert (await device.get("/api/" + path)).status_code == 403, path
        for path in ("resources", "lessons", "registry/class", "forms/save", "auth/accounts", "backup"):
            assert (await device.post("/api/" + path, json={})).status_code == 403, path

        ok(await device.post("/api/auth/logout"))
        assert (await device.get("/api/portal")).status_code == 401
        ok(await device.post(LOGIN, json=dict(credentials, password=password)))
        ok(await client.post(ACCOUNTS, json=dict(account, active=False)))
        assert (await device.get("/api/portal")).status_code == 401


async def test_reassign_staff_to_portal_revokes_sessions_and_binding(client):
    lesson = await create(client)
    teacher, credentials = await provision(client, "teacher", teacher=lesson["teacher"])
    async with second_device() as device:
        ok(await device.post(LOGIN, json=credentials))
        password = uuid4().hex
        ok(await device.post(PASSWORD, json=dict(old=credentials["password"], password=password)))
        ok(await device.get("/api/board"))
        ok(await client.post(ACCOUNTS, json=dict(teacher, role="reception")))
        assert (await device.get("/api/board")).status_code == 401
        after = ok(await device.post(LOGIN, json=dict(credentials, password=password)))
        assert after["role"] == "reception" and not after["teacher"] and not after["group"]
        ok(await device.get("/api/portal"))
        assert (await device.get("/api/board")).status_code == 403


async def test_no_demo_sign_in_on_regular_installation(client):
    health = ok(await client.get("/api/health"))
    assert health["version"] == "2.0" and not health.get("portal_preview")
    async with second_device() as guest:
        result = await guest.post("/api/portal/try", json={"role": "admin"})
        assert result.status_code == 401
        assert ok(await guest.get("/api/auth/me"))["user"] is None
    assert (await client.post("/api/portal/try", json={"role": "admin"})).status_code == 403


async def test_preview_only_accepts_local_clients(monkeypatch):
    monkeypatch.setenv("EDU_DB", "edu_trial_portal")
    transport = httpx.ASGITransport(app=main.app, client=("192.0.2.10", 35412))
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8793") as remote:
        for path in ("/", "/api/health", "/api/auth/me"):
            assert (await remote.get(path)).status_code == 403
