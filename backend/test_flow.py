"""Cross-module HTTP flows. test_api.client runs the app in a disposable schema."""
from uuid import uuid4

import pytest

from test_api import (LESSON, MON, ROSTER, SECOND, anyio_backend, board, cancel,
                      client, create, ok, transfer)

pytestmark = pytest.mark.anyio
MONTH = MON[:7]
FINANCE = "/api/finance/"


async def _login(client, role, passwords):
    ok(await client.post("/api/auth/logout"))
    data = dict(username=role, password=passwords[role])
    user = ok(await client.post("/api/auth/login", json=data))
    assert user["role"] == role
    if user["must_change"]:
        assert (await client.get("/api/board")).status_code == 403
        new = uuid4().hex
        ok(await client.post("/api/auth/password", json=dict(old=passwords[role], password=new)))
        passwords[role] = new


async def _accounts(client, roles):
    passwords = {role: uuid4().hex for role in roles}
    for role, pwd in passwords.items():
        ok(await client.post("/api/auth/accounts", json=dict(
            username=role, role=role, display_name=role, teacher=SECOND["teacher"], password=pwd,
        )))
    return passwords


async def _finance(client):
    return ok(await client.get(FINANCE + "board", params={"month": MONTH}))


async def test_lesson_roll_review_usage_payroll(client):
    """Follow three real staff sessions and assert both role and status boundaries."""
    lesson = await create(client, dict(SECOND, students=ROSTER[:2]))
    lid = lesson["id"]
    endpoint = f"/api/attendance/lesson/{lid}"
    passwords = await _accounts(client, ["teacher", "academic", "finance"])
    account = ok(await client.post(FINANCE + "contract", json=dict(
        code="C1", student=ROSTER[0], subject=lesson["subject"], unit="課時", qty=3,
        amount="300.03")))["id"]
    ok(await client.post(FINANCE + "receipt", json=dict(
        account=account, amount="300.03", qty=3, proof="R1")))
    usage = dict(account=account, lesson_id=lid, student=ROSTER[0], amount="100.01", qty="1.25")
    pay = dict(lesson_id=lid, amount="75.50", qty="1.50")
    await _login(client, "teacher", passwords)
    roll = ok(await client.get(endpoint))
    assert [r["student"] for r in roll["marks"]] == ROSTER[:2]
    body = dict(start="15:08", end="16:03", progress="課文朗讀",
                lesson_version=lesson["version"], version=0, action="draft",
                marks=[dict(student=ROSTER[0], status="late"), dict(student=ROSTER[1], status="present")])
    draft = ok(await client.put(endpoint, json=body))
    assert draft["status"] == "draft"
    body.update(action="submit", version=draft["version"])
    submitted = ok(await client.put(endpoint, json=body))
    assert submitted["status"] == "submitted"
    assert submitted["minutes"] == 55
    review = dict(action="approve", version=submitted["version"])
    assert (await client.post(endpoint + "/review", json=review)).status_code == 403
    assert not (await _finance(client))["pay"]
    await _login(client, "finance", passwords)
    assert (await client.get(endpoint)).status_code == 403
    assert (await client.post(FINANCE + "usage", json=usage)).status_code == 409
    assert (await client.post(FINANCE + "pay", json=pay)).status_code == 409
    await _login(client, "academic", passwords)
    checked = ok(await client.post(endpoint + "/review", json=review))
    assert checked["status"] == "approved"
    assert (await client.put(endpoint, json=dict(body, version=checked["version"]))).status_code == 409
    assert (await client.post(endpoint + "/review", json=review)).status_code == 409
    assert (await cancel(client, lesson)).status_code == 409
    assert (await client.put(f"/api/lessons/{lid}", json=dict(
        version=lesson["version"], teacher="其他教師"))).status_code == 409
    assert (await client.post("/api/lessons", json=dict(
        SECOND, origin_id=lid, kind="一對一", subject="數學", group="", students=ROSTER[:1],
        teacher="其他教師", room="其他教室"))).status_code == 409
    assert (await board(client))["lessons"] == [lesson]
    assert (await client.post(FINANCE + "usage", json=usage)).status_code == 403
    await _login(client, "finance", passwords)
    ready = await _finance(client)
    assert len(ready["usage"]) == 2
    assert ready["usage"][0]["actual_start"] == MON + "T15:08:00"
    assert ready["usage"][0]["status"] == "late"
    assert ready["pay"][0]["minutes"] == 55
    ok(await client.post(FINANCE + "usage", json=usage))
    assert (await client.post(FINANCE + "usage", json=usage)).status_code == 409
    pay_id = ok(await client.post(FINANCE + "pay", json=pay))["id"]
    settle = dict(teacher=lesson["teacher"], month=MONTH, ids=[pay_id], note="四月核對")
    batch_id = ok(await client.post(FINANCE + "settle", json=settle))["id"]
    assert (await client.post(FINANCE + "settle", json=settle)).status_code == 409
    assert (await client.post(FINANCE + "reverse", json=dict(id=pay_id, note="誤填"))).status_code == 409
    final = await _finance(client)
    assert final["accounts"][0]["available"] == "200.02"
    assert final["accounts"][0]["remaining"] == "1.750"
    assert final["usage"][1]["id"] is None
    assert final["batches"][0]["amount"] == "75.50"
    await _login(client, "teacher", passwords)
    own = await _finance(client)
    assert set(own) == {"month", "pay", "batches"}
    assert own["pay"][0]["batch_id"] == batch_id
    assert not own["batches"][0]["note"]


async def test_approved_parent_cannot_restore_transferred_student(client):
    parent = await create(client, dict(LESSON, students=ROSTER[:2]))
    moved = await transfer(client, parent)
    active = (await board(client))["lessons"][0]
    assert active["students"] == [ROSTER[1]]
    endpoint = f"/api/attendance/lesson/{active['id']}"
    saved = ok(await client.put(endpoint, json=dict(
        action="submit", start="14:00", end="14:55", version=0, lesson_version=active["version"],
        progress="自習", marks=[dict(student=ROSTER[1], status="present")])))
    ok(await client.post(endpoint + "/review", json=dict(action="approve", version=saved["version"])))
    assert (await cancel(client, moved)).status_code == 409
    assert (await board(client))["lessons"] == [active, moved]
    assert [r["student"] for r in (await _finance(client))["usage"]] == [ROSTER[1]]


async def test_refund_changes_director_queue_and_reserves_balance(client):
    lesson = await create(client, dict(SECOND, students=ROSTER[:1]))
    passwords = await _accounts(client, ["director", "finance"])
    account = ok(await client.post(FINANCE + "contract", json=dict(
        code="C-9", student=ROSTER[0], subject=lesson["subject"], unit="次", qty="5",
        amount="500.05")))["id"]
    ok(await client.post(FINANCE + "receipt", json=dict(
        account=account, amount="500.05", qty="5", proof="receipt-9")))
    request = ok(await client.post(FINANCE + "request", json=dict(
        account=account, amount="100.01", qty="1", note="退一期")))
    assert (await board(client))["stats"]["refunds"] == 1
    review = dict(**request, note="已核對合同")
    assert (await client.post(FINANCE + "approve", json=review)).status_code == 409
    await _login(client, "director", passwords)
    reserved = (await _finance(client))["accounts"][0]
    assert reserved["available"] == "400.04" and reserved["reserved"] == "100.01"
    assert (await board(client))["stats"]["refunds"] == 1
    ok(await client.post(FINANCE + "approve", json=review))
    assert (await board(client))["stats"]["refunds"] == 0
    refund = dict(**request, proof="refund-9")
    assert (await client.post(FINANCE + "refund", json=refund)).status_code == 403
    await _login(client, "finance", passwords)
    paid = ok(await client.post(FINANCE + "refund", json=refund))
    assert (await client.post(FINANCE + "refund", json=refund)).status_code == 409
    final = await _finance(client)
    assert final["refunds"][0]["entry_id"] == paid["id"]
    assert final["accounts"][0]["refunded"] == "100.01"
    assert final["accounts"][0]["available"] == "400.04"

async def test_drafts_occupy_slots_until_released_together(client):
    parent=await create(client,dict(LESSON,published=False))
    assert not parent['published']
    assert (await client.post('/api/lessons',json=LESSON)).status_code==409
    child=await transfer(client,parent)
    assert not child['published']
    assert (await client.get(f"/api/attendance/lesson/{parent['id']}")).status_code==403
    assert not ok(await client.get('/api/attendance/week?monday='+MON))['lessons']
    items=(await board(client))['lessons']
    for bad in ([parent,child],items[:1],items[1:]):
        assert (await client.post('/api/publish',json={'items':bad})).status_code==409
    assert ok(await client.post('/api/publish',json={'items':items}))['count']==2
    assert all(x['published'] for x in (await board(client))['lessons'])
    assert len(ok(await client.get('/api/attendance/week?monday='+MON))['lessons'])==2
    assert (await client.post('/api/publish',json={'items':items})).status_code==409

