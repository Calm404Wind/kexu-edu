"""Exercise the FastAPI routes in-process with a private PostgreSQL schema.

Run with TEST_DATABASE_URL set to a test DB that already has btree_gist.
The test client does not contact a running web server or use local.env.
"""
import os
from uuid import uuid4

import httpx
import psycopg
import pytest
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

import main


MON, NEXT, LATER = "2026-04-13", "2026-04-20", "2026-04-27"
pytestmark = pytest.mark.anyio
CLASS = "測試班 A"
ROSTER = [f"學員 {n:02d}" for n in range(1, 31)]
LESSON = dict(date=MON, start="14:00", end="14:55", subject="自習", kind="自習",
              group=CLASS, teacher="示例甲", room="測試教室 A", students=ROSTER)
SECOND = dict(LESSON, start="15:05", end="16:00", subject="語文", kind="班課")


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client(monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("須提供 TEST_DATABASE_URL")
    schema = "edu_api_test_" + uuid4().hex
    ident = sql.Identifier(schema)
    with psycopg.connect(dsn, autocommit=True) as admin:
        assert admin.execute("SELECT 1 FROM pg_extension WHERE extname='btree_gist'").fetchone()
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(ident))
        try:
            # Set the path at connection creation. The board route's first
            # statement explicitly starts a read-only repeatable-read snapshot.
            def isolated_db():
                return psycopg.connect(
                    dsn, row_factory=dict_row, connect_timeout=5,
                    options=f"-c search_path={schema} -c timezone=Asia/Shanghai -c statement_timeout=10000",
                )

            monkeypatch.setenv("EDU_DAILY","0")
            for mod in (main,main.core,main.grades,main.finance,main.attendance,main.payroll):
                monkeypatch.setattr(mod, "db", isolated_db)
            async with main.lifespan(main.app):
                with isolated_db() as conn:
                    assert conn.execute("SELECT current_schema() AS s").fetchone()["s"] == schema
                    installed = conn.execute(
                        "SELECT tablename FROM pg_tables WHERE schemaname=current_schema()"
                    ).fetchall()
                    assert {"lesson", "lesson_member", "resource_booking", "teacher_rest",
                            "resource", "home_group", "pending", "activity", "source_snapshot"} <= {
                                row["tablename"] for row in installed
                            }
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=main.app),
                    base_url="http://127.0.0.1:8790",
                    headers={"X-Edu": "local", "Origin": "http://127.0.0.1:8790"},
                ) as http:
                    assert (await http.get("/api/board")).status_code==401
                    ok(await http.post("/api/auth/setup",json={"username":"manager","password":uuid4().hex}))
                    with isolated_db() as c:
                        c.execute("DELETE FROM activity")
                    yield http
        finally:
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(ident))


def ok(response):
    assert response.is_success, response.text
    return response.json()


async def board(client, monday=MON):
    return ok(await client.get("/api/board", params={"monday": monday}))


async def create(client, entry=LESSON):
    return ok(await client.post("/api/lessons", json=entry))


async def transfer(client, parent):
    return await create(client, dict(
        LESSON, kind="一對一", subject="物理", group="", origin_id=parent["id"],
        teacher="示例乙", room="測試教室 B", students=[ROSTER[0]],
    ))


async def cancel(client, item):
    return await client.delete(f"/api/lessons/{item['id']}", params={"version": item["version"]})


async def test_create_edit_and_optimistic_version(client):
    assert ok(await client.get("/api/health"))["status"] == "ok"
    ok(await client.post("/api/resources", json=dict(kind="group", name=CLASS, students=ROSTER)))
    original = await create(client)
    assert original["source"] == "手動排課"
    updated = ok(await client.put(f"/api/lessons/{original['id']}", json={
        "version": original["version"], "teacher": "示例丙", "start": "14:05",
        "room": "測試教室 C", "note": "示例更正", "source": "不得改寫原始來源",
    }))
    assert updated["version"] == original["version"] + 1
    assert updated["source"] == original["source"]
    assert (await cancel(client, original)).status_code == 409
    state = await board(client)
    assert state["lessons"] == [updated]
    assert state["rosters"][CLASS] == ROSTER
    assert "示例丙" in state["resources"]["teacher"]
    assert "測試教室 C" in state["resources"]["room"]
    assert set(state["resources"]["student"]) == set(ROSTER)
    ok(await cancel(client, updated))
    assert not (await board(client))["lessons"]
    assert len(ok(await client.get("/api/history"))) == 4


async def test_transfer_cancel_restore(client):
    before = await create(client)
    moved = await transfer(client, before)
    parent, child = (await board(client))["lessons"]
    assert child == moved
    assert child["origin_id"] == before["id"]
    assert parent["students"] == ROSTER[1:]
    assert parent["displaced"] == child["students"] == ROSTER[:1]
    assert (await cancel(client, parent)).status_code == 409
    assert ok(await cancel(client, child))["restored"] == ROSTER[:1]
    restored, = (await board(client))["lessons"]
    assert restored["students"] == ROSTER
    assert restored["displaced"] == []
    assert restored["version"] > parent["version"]


async def test_copy_class_with_and_without_changes(client):
    first = await create(client)
    await create(client, dict(SECOND, date="2026-04-19"))
    await transfer(client, first)
    await create(client, dict(
        SECOND, group="測試班 B", students=["學員 31"], teacher="測試丁", room="測試教室 D",
    ))
    request = {"from": MON, "to": NEXT, "group": CLASS, "changes": True}
    assert ok(await client.post("/api/copy", json=request)) == {"count": 2, "changes": 1}
    parent, tutor, regular = (await board(client, NEXT))["lessons"]
    assert parent["date"] == tutor["date"] == NEXT
    assert regular["date"] == "2026-04-26"
    assert tutor["origin_id"] == parent["id"] != first["id"]
    assert parent["students"] == ROSTER[1:]
    assert tutor["students"] == ROSTER[:1]
    assert regular["students"] == ROSTER
    request.update(to=LATER, changes=False)
    assert ok(await client.post("/api/copy", json=request)) == {"count": 2, "changes": 0}
    following = (await board(client, LATER))["lessons"]
    assert [x["students"] for x in following] == [ROSTER, ROSTER]
    assert [x["date"] for x in following] == [LATER, "2026-05-03"]
    ok(await cancel(client, tutor))
    assert (await board(client, NEXT))["lessons"][0]["students"] == ROSTER
    assert (await board(client))["lessons"][0]["displaced"] == ROSTER[:1]


async def test_copy_rolls_back_entire_week_when_tutorial_blocked(client):
    original = await create(client)
    await create(client, SECOND)
    child = await transfer(client, original)
    block = ok(await client.post("/api/rests", json=dict(
        teacher=child["teacher"], date=NEXT, start="14:45", end="16:00", reason="教師會議",
    )))
    before = await board(client, NEXT)
    history = ok(await client.get("/api/history"))
    request = {"from": MON, "to": NEXT, "group": CLASS, "changes": True}
    error = await client.post("/api/copy", json=request)
    assert error.status_code == 409
    conflict = error.json()["conflicts"][0]
    assert conflict["type"] == "教師休息" and conflict["minutes"] == 10
    assert not before["lessons"]
    assert await board(client, NEXT) == before
    assert ok(await client.get("/api/history")) == history
    ok(await client.delete(f"/api/rests/{block['id']}"))
    assert ok(await client.post("/api/copy", json=request))["count"] == 2
    assert len((await board(client, NEXT))["lessons"]) == 3


async def test_pending_item_resolved_only_after_success(client):
    await create(client)
    with main.db() as db:
        pid = db.execute("INSERT INTO pending(data, reason) VALUES (%s, %s) RETURNING id",
                         (Jsonb({"source": "B11!D7"}), "測試衝突")).fetchone()["id"]
    entry = dict(LESSON, pending_id=pid, subject="測試科目")
    assert (await client.post("/api/lessons", json=entry)).status_code == 409
    state = await board(client)
    assert state["pending"] == 1 and len(state["lessons"]) == 1
    assert "測試科目" not in state["resources"]["subject"]
    entry.update(start="14:55", end="15:50")
    assert (await create(client, entry))["source"] == "B11!D7"
    assert (await board(client))["pending"] == 0
    assert not ok(await client.get("/api/source"))["pending"]
    assert (await client.post("/api/lessons", json=entry)).status_code == 409


async def test_local_write_guards(client):
    for headers in ({"X-Edu": ""}, {"Origin": "https://example.org"},
                    {"Sec-Fetch-Site": "cross-site"}):
        assert (await client.post("/api/lessons", json=LESSON, headers=headers)).status_code == 403
    assert not (await board(client))["lessons"]
    assert not ok(await client.get("/api/history"))
