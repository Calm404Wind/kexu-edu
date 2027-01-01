"""Shared school profile and private workspace state, in test_api's disposable schema."""
import asyncio
from uuid import uuid4

import pytest

import main
from test_access import LOGIN, PASSWORD, provision, second_device
from test_api import anyio_backend, client, ok, create, board, LESSON

pytestmark = pytest.mark.anyio
HOME = "/api/portal"
FAVORITES = HOME + "/favorites"
TASKS = HOME + "/tasks"
SCHOOL = HOME + "/school"


async def test_only_published_finished_classes_are_due(client):
    from datetime import timedelta
    with main.core.db() as c:
        day = c.execute('SELECT current_date AS d').fetchone()['d']
    monday = day - timedelta(days=day.weekday())
    prev = (monday - timedelta(days=7)).isoformat()
    following = (monday + timedelta(days=7)).isoformat()
    await create(client, dict(LESSON,date=prev,published=True))
    await create(client, dict(LESSON,date=prev,start='16:00',end='17:00',published=False))
    await create(client, dict(LESSON,date=following,published=True))
    assert (await board(client,prev))['stats']['due'] == 1
    assert (await board(client,following))['stats']['due'] == 0


async def workspace(device):
    return ok(await device.get(HOME))


async def sign_in(admin, device, role):
    _, login = await provision(admin, role)
    ok(await device.post(LOGIN, json=login))
    changed = dict(login, password=uuid4().hex)
    ok(await device.post(PASSWORD, json={"old": login["password"], "password": changed["password"]}))
    return changed


async def test_workspace_needs_sign_in_and_first_password_change(client):
    _, login = await provision(client, "editor")
    async with second_device() as device:
        for status in (401, 403):
            if status == 403:
                assert ok(await device.post(LOGIN, json=login))["must_change"]
            assert (await device.get(HOME)).status_code == status
            assert (await device.post(TASKS, json={"body": "確認稿件"})).status_code == status
            assert (await device.put(FAVORITES, json={"pages": ["publicity"]})).status_code == status
            assert (await device.put(SCHOOL, json={"name": "變更名稱"})).status_code == status
        ok(await device.post(PASSWORD, json={"old": login["password"], "password": uuid4().hex}))
        state = await workspace(device)
        assert state["tasks"] == [] and state["favorites"] is None


async def test_favorites_order_validation_clear_and_reset(client):
    assert (await workspace(client))["favorites"] is None
    pages = ["week", "registry", "finance-tuition", "forms", "rooms", "research"]
    for selected in (pages, pages[::-1]):
        assert ok(await client.put(FAVORITES, json={"pages": selected})) == {"favorites": selected}
        assert (await workspace(client))["favorites"] == selected
    for invalid in (pages + ["grades"], ["week", "week"], ["https://example.org"], ["bad key"],
                    ["a" * 41], ["week", 2], "week"):
        assert (await client.put(FAVORITES, json={"pages": invalid})).status_code == 422
    assert (await workspace(client))["favorites"] == pages[::-1]
    # Choosing no shortcuts is distinct from returning to the role's defaults.
    for selected in ([], None):
        ok(await client.put(FAVORITES, json={"pages": selected}))
        assert (await workspace(client))["favorites"] == selected


async def test_tasks_sort_complete_reopen_and_remove(client):
    for invalid in ("  ", "題" * 101, 1, None):
        assert (await client.post(TASKS, json={"body": invalid})).status_code == 422
    first = ok(await client.post(TASKS, json={"body": "  核對排課  "}))
    second = ok(await client.post(TASKS, json={"body": "題" * 100}))
    assert first["body"] == "核對排課" and first["done"] is False
    assert (await workspace(client))["tasks"] == [second, first]
    ident = second["id"]
    for invalid in ({"id": ident}, {"id": ident, "done": 1}, {"id": True, "remove": True}):
        assert (await client.post(TASKS, json=invalid)).status_code == 422
    completed = dict(second, done=True)
    for _ in range(2):
        assert ok(await client.post(TASKS, json={"id": ident, "done": True})) == completed
    assert (await workspace(client))["tasks"] == [first, completed]
    assert ok(await client.post(TASKS, json={"id": ident, "done": False})) == second
    assert (await workspace(client))["tasks"] == [second, first]
    remove = {"id": ident, "remove": True}
    assert ok(await client.post(TASKS, json=remove)) == {"id": ident}
    assert (await client.post(TASKS, json=remove)).status_code == 404
    assert (await workspace(client))["tasks"] == [first]


async def test_personal_state_follows_staff_account_and_never_another_user(client):
    owner = ok(await client.post(TASKS, json={"body": "覆核當月工資"}))
    ok(await client.put(FAVORITES, json={"pages": ["payroll"]}))
    async with second_device() as editor:
        login = await sign_in(client, editor, "editor")
        state = await workspace(editor)
        assert state["tasks"] == [] and state["favorites"] is None
        for operation in ({"done": True}, {"remove": True}):
            response = await editor.post(TASKS, json=dict(operation, id=owner["id"]))
            assert response.status_code == 404 and owner["body"] not in response.text
        personal = ok(await editor.post(TASKS, json={"body": "核對稿件標題"}))
        ok(await editor.put(FAVORITES, json={"pages": ["publicity"]}))
        # The administrator manages accounts but cannot change another user's personal tasks.
        assert (await client.post(TASKS, json={"id": personal["id"], "remove": True})).status_code == 404
        ok(await editor.post("/api/auth/logout"))
    async with second_device() as new_session:
        ok(await new_session.post(LOGIN, json=login))
        state = await workspace(new_session)
        assert state["tasks"] == [personal] and state["favorites"] == ["publicity"]
    state = await workspace(client)
    assert state["tasks"] == [owner] and state["favorites"] == ["payroll"]
    history = (await client.get("/api/history")).text
    assert owner["body"] not in history and personal["body"] not in history


async def test_task_limit_is_per_staff_and_recovers_after_removal(client):
    uid = ok(await client.get("/api/auth/me"))["user"]["id"]
    with main.db() as c:
        c.execute("""INSERT INTO portal_task(uid,body)
                     SELECT %s,'事項 ' || seq FROM generate_series(1,99) AS seq""", (uid,))
    last = ok(await client.post(TASKS, json={"body": "最後一項"}))
    assert (await client.post(TASKS, json={"body": "超量"})).status_code == 422
    async with second_device() as worker:
        await sign_in(client, worker, "store")
        item = ok(await worker.post(TASKS, json={"body": "盤點一體機"}))
        assert (await workspace(worker))["tasks"] == [item]
    ok(await client.post(TASKS, json={"id": last["id"], "remove": True}))
    ok(await client.post(TASKS, json={"body": "可重新新增"}))
    assert len((await workspace(client))["tasks"]) == 100


async def test_school_shared_read_only_for_director_with_validated_admin_updates(client):
    before = (await workspace(client))["school"]
    change = dict(before, name="  測試校區  ", school_year="2027–2028", term="秋季學期", notice="週五開會")
    for invalid in ({"name": " "}, {"name": "甲\n乙"}, {"term": "甲\r乙"}, {"school_year": "年" * 25},
                    {"notice": "文" * 181}, {"version": False}):
        assert (await client.put(SCHOOL, json={**change, **invalid})).status_code == 422
    assert (await workspace(client))["school"] == before
    async with second_device() as director:
        await sign_in(client, director, "director")
        assert (await director.put(SCHOOL, json=change)).status_code == 403
        updated = ok(await client.put(SCHOOL, json=change))
        assert updated == dict(change, name="測試校區", version=before["version"] + 1)
        assert (await workspace(director))["school"] == updated
    events = [event for event in ok(await client.get("/api/history")) if event["action"] == "更新機構資料"]
    assert len(events) == 1 and updated["name"] in events[0]["detail"]


async def test_two_admins_conflicting_edits_reload_and_retry(client):
    async with second_device() as colleague:
        await sign_in(client, colleague, "admin")
        original = (await workspace(client))["school"]
        assert (await workspace(colleague))["school"] == original
        admins = [client, colleague]
        changes = [{"name": "新校名"}, {"notice": "下週開學"}]
        responses = await asyncio.gather(*(
            device.put(SCHOOL, json={**original, **change}) for device, change in zip(admins, changes)
        ))
        assert sorted(response.status_code for response in responses) == [200, 409]
        winner = next(i for i, response in enumerate(responses) if response.status_code == 200)
        loser = 1 - winner
        saved = ok(responses[winner])
        assert saved == {**original, **changes[winner], "version": original["version"] + 1}
        reloaded = (await workspace(admins[loser]))["school"]
        assert reloaded == saved
        retried = ok(await admins[loser].put(SCHOOL, json={**reloaded, **changes[loser]}))
        assert retried == {**original, **changes[0], **changes[1], "version": original["version"] + 2}
        assert (await workspace(admins[winner]))["school"] == retried
    events = [event for event in ok(await client.get("/api/history")) if event["action"] == "更新機構資料"]
    assert len(events) == 2
