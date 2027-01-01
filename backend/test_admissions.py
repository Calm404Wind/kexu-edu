"""Admissions through finance, running only in test_api's disposable PostgreSQL schema."""
import asyncio
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

import main
from test_access import LOGIN, PASSWORD, REGISTRY, provision, second_device
from test_api import LESSON, anyio_backend, board, client, create, ok
from test_portal import sign_in


pytestmark = pytest.mark.anyio
API = "/api/admissions"
SUMMARY = API + "/summary/today"
CLASS = "中考全科 A 班"
FINANCE = "/api/finance/"


@pytest.fixture
def today(client):
    with main.core.db() as conn:
        return conn.execute("SELECT current_date AS day").fetchone()["day"]


def inquiry(today, **changes):
    return dict(name="示例考生甲", exam_year=today.year, track="中考", program="中考全科班",
                guardian="示例家長甲", relation="母親", phone="13000000001", source="官網",
                owner="manager", consent=True, first_day=today.isoformat(),
                next_day=today.isoformat(), note="想了解中考班型") | changes


def agreement(today, code="HT-A", **changes):
    return dict(code=code, subject="全科", unit="期", qty="1", amount="8200.50",
                day=today.isoformat(), note="已線下簽署") | changes


def enrol(student="S0001", group=CLASS, mode="new", sync=False):
    return dict(student=student, class_name=group, mode=mode, grade="初三", sync=sync)


async def prepare_class(client, day, group=CLASS, capacity=10):
    ok(await client.post(REGISTRY + "/class", json=dict(
        class_name=group, year=str(day.year), term="秋季學期", course="中考全科班",
        starts=(day - timedelta(days=20)).isoformat(), ends=(day + timedelta(days=180)).isoformat(),
        capacity=capacity)))


async def people(client):
    return ok(await client.get(REGISTRY))["people"]


async def finance(client, today):
    return ok(await client.get(FINANCE + "board", params={"month": today.strftime("%Y-%m")}))


async def start(client, today, **changes):
    return ok(await client.post(API, json=inquiry(today, **changes)))["item"]


async def post(client, row, action, **fields):
    return await client.post(f"{API}/{row['id']}/{action}", json=dict(version=row["version"], **fields))


async def advance(client, row, action, stage, **fields):
    after = ok(await post(client, row, action, **fields))["item"]
    assert after["id"] == row["id"] and after["version"] == row["version"] + 1
    assert after["stage"] == stage
    return after


async def signed(client, today, code="HT-A", **changes):
    row = await start(client, today, **changes)
    return await advance(client, row, "sign", "signed", **agreement(today, code))


async def test_reception_to_academic_to_finance(client, today):
    await prepare_class(client, today)
    async with second_device() as desk, second_device() as office, second_device() as cashier:
        credentials = await sign_in(client, desk, "reception")
        await sign_in(client, office, "academic")
        await sign_in(client, cashier, "finance")
        row = await start(desk, today, owner=credentials["username"])
        assert row["stage"] == "new"
        assert ok(await client.get(SUMMARY))["due"] == 1
        row = await advance(desk, row, "follow", "following", day=today.isoformat(), note="已確認可到訪",
                            owner="academic_test", consent=True, next_day=None)
        assert row["owner"] == "academic_test" and ok(await client.get(SUMMARY))["due"] == 0
        row = await advance(desk, row, "book", "booked", appointment=today.isoformat() + "T17:00", note="約在前台")
        assert ok(await client.get(SUMMARY))["visits"] == 1
        assert (await post(desk, row, "visit", day=today.isoformat(), owner="finance_test")).status_code == 422
        assert ok(await client.get(SUMMARY))["visits"] == 1
        row = await advance(desk, row, "visit", "visited", day=today.isoformat(), note="到校了解課程",
                            owner="manager")
        assert row["owner"] == "manager"
        assert ok(await client.get(SUMMARY))["visits"] == 0
        assert (await post(desk, row, "sign", **agreement(today))).status_code == 403
        row = await advance(office, row, "sign", "signed", **agreement(today))
        assert ok(await client.get(SUMMARY))["signed"] == 1
        assert not await people(client) and not (await finance(cashier, today))["accounts"]
        assert (await post(desk, row, "enrol", **enrol())).status_code == 403
        enrolled = await advance(office, row, "enrol", "enrolled", **enrol())
        assert ok(await client.get(SUMMARY))["signed"] == 0
        assert (await post(office, row, "enrol", **enrol())).status_code == 409
        assert (await post(office, enrolled, "enrol", **enrol())).status_code == 409
        detail = ok(await office.get(f"{API}/{row['id']}"))
        assert len(detail["contracts"]) == 1 and len(detail["events"]) == 6
        assert "轉交負責人 manager" in next(e["note"] for e in detail["events"] if e["kind"] == "visit")
        assert detail["item"]["student"] == "S0001" and detail["item"]["class_name"] == CLASS
        registry = ok(await office.get(REGISTRY))
        student, = registry["people"]
        assert student["name"] == "S0001" and student["real_name"] == row["name"]
        assert student["guardian"] == row["guardian"] and student["phone"] == row["phone"]
        assert student["groups"] == [CLASS] and len(registry["events"]) == 1
        state = await finance(cashier, today)
        account, = state["accounts"]
        assert (account["student"], account["code"]) == ("S0001", "HT-A")
        assert Decimal(account["amount"]) == Decimal("8200.50")
        assert Decimal(account["received"]) == 0 and not state["ledger"]
        assert Decimal(state["total"]["received"]) == 0
        ok(await cashier.post(FINANCE + "receipt", json=dict(
            account=account["id"], proof="RC-001", amount="8200.50", qty=1)))
        assert Decimal((await finance(cashier, today))["total"]["received"]) == Decimal("8200.50")
        for path in (API, f"{API}/{row['id']}"):
            visible = await desk.get(path)
            data = ok(visible)
            if path == API:
                assert not data["classes"] and not data["students"] and not data["subjects"]
            else:
                assert not data["contracts"]
            for private in ("S0001", CLASS, "HT-A", "8200.50", "已線下簽署"):
                assert private not in visible.text
        assert row["phone"] not in (await client.get("/api/history")).text


@pytest.mark.parametrize("role", ["mentor", "teacher", "finance", "editor", "store"])
async def test_denied_roles_cannot_read_or_change_admissions(client, today, role):
    row = await start(client, today)
    lesson = await create(client)
    _, login = await provision(client, role, group=lesson["group"], teacher=lesson["teacher"])
    async with second_device() as device:
        ok(await device.post(LOGIN, json=login))
        ok(await device.post(PASSWORD, json=dict(old=login["password"], password=uuid4().hex)))
        for path in (API, SUMMARY, f"{API}/{row['id']}"):
            result = await device.get(path)
            assert result.status_code == 403 and row["phone"] not in result.text
        assert (await device.post(API, json=inquiry(today))).status_code == 403
        assert (await post(device, row, "close", note="無權變更")).status_code == 403


async def test_anonymous_and_director_permissions(client, today):
    row = await signed(client, today)
    async with second_device() as viewer:
        assert (await viewer.get(API)).status_code == 401
        assert (await viewer.get(f"{API}/{row['id']}")).status_code == 401
        await sign_in(client, viewer, "director")
        assert ok(await viewer.get(f"{API}/{row['id']}"))["contracts"]
        assert len(ok(await viewer.get(API))["items"]) == 1
        assert (await viewer.post(API, json=inquiry(today, name="示例乙"))).status_code == 403
        for action in ("edit", "follow", "book", "visit", "close", "reopen", "sign", "enrol"):
            assert (await post(viewer, row, action)).status_code == 403


async def test_consent_history_and_stale_updates(client, today):
    invalid = [dict(name="  "), dict(exam_year=False), dict(track="未知"),
               dict(first_day=(today + timedelta(days=1)).isoformat()), dict(consent=False)]
    for change in invalid:
        assert (await client.post(API, json=inquiry(today, **change))).status_code == 422
    row = await start(client, today, consent=False, next_day=None)
    assert ok(await client.get(SUMMARY))["due"] == 0
    correction = inquiry(today, guardian="示例家長乙")
    edited = await advance(client, row, "edit", "new", **correction)
    assert edited["guardian"] == correction["guardian"]
    assert (await post(client, row, "edit", **inquiry(today))).status_code == 409
    closed = await advance(client, edited, "close", "closed", note="家長暫緩")
    assert ok(await client.get(SUMMARY))["due"] == 0
    assert (await post(client, closed, "sign", **agreement(today))).status_code == 409
    reopened = ok(await post(client, closed, "reopen", note="家長再次來電"))
    assert reopened["item"]["stage"] == "following"
    assert len(reopened["events"]) == 4
    assert (await post(client, reopened["item"], "enrol", **enrol())).status_code == 409
    assert not await people(client)


async def test_reschedule_and_consent_withdrawal_keep_the_visit_and_clear_reminders(client, today):
    row = await start(client, today)
    tomorrow = (today + timedelta(days=1)).isoformat() + "T17:00"
    row = await advance(client, row, "book", "booked", appointment=tomorrow)
    assert ok(await client.get(SUMMARY)) == dict(due=1, visits=0, signed=0)
    row = await advance(client, row, "book", "booked", appointment=today.isoformat() + "T17:00")
    withdrawal = dict(day=today.isoformat(), note="家長要求停止主動回訪", consent=False)
    assert (await post(client, row, "follow", next_day=today.isoformat(), **withdrawal)).status_code == 422
    row = await advance(client, row, "follow", "booked", next_day=None, **withdrawal)
    assert ok(await client.get(SUMMARY)) == dict(due=0, visits=1, signed=0)
    row = await advance(client, row, "visit", "visited", day=today.isoformat())
    assert (await post(client, row, "book", appointment=tomorrow)).status_code == 422
    row = await advance(client, row, "close", "closed", note="家長暫緩")
    row = await advance(client, row, "reopen", "visited", note="家長再次來電")
    assert row["visit_day"] == today.isoformat() and not row["consent"]
    assert ok(await client.get(SUMMARY)) == dict(due=0, visits=0, signed=0)


async def test_duplicate_warning_does_not_merge_siblings_or_different_cohorts(client, today):
    data = inquiry(today)
    attempts = await asyncio.gather(*(client.post(API, json=data) for _ in range(2)))
    assert sorted(r.status_code for r in attempts) == [200, 409]
    conflict = next(r for r in attempts if r.status_code == 409)
    assert conflict.json()["conflicts"]
    await start(client, today, name="示例考生乙")
    await start(client, today, exam_year=today.year + 1)
    await start(client, today, duplicate_reason="核實為同名同屆的不同考生")
    assert len(ok(await client.get(API))["items"]) == 4


async def test_direct_signing_multiple_contracts_and_reserved_codes(client, today):
    await prepare_class(client, today)
    ok(await client.post(REGISTRY + "/person", json=dict(name="S-OTHER", real_name="乙", new=True)))
    row = await start(client, today)
    invalid = [dict(qty=0), dict(amount="1.234"), dict(unit="其他"), dict(code=" "),
               dict(day=(today + timedelta(days=1)).isoformat()),
               dict(day=(today - timedelta(days=1)).isoformat())]
    for change in invalid:
        result = await post(client, row, "sign", **dict(agreement(today), **change))
        assert result.status_code == 422, result.text
    row = await advance(client, row, "sign", "signed", **agreement(today))
    assert (await post(client, row, "edit", name="改名")).status_code == 409
    assert (await post(client, row, "sign", **agreement(today))).status_code == 409
    other = await start(client, today, name="示例考生乙")
    assert (await post(client, other, "sign", **agreement(today))).status_code == 409
    manual = dict(agreement(today), student="S-OTHER")
    assert (await client.post(FINANCE + "contract", json=manual)).status_code == 409
    ok(await client.post(FINANCE + "contract", json=dict(manual, code="MANUAL")))
    assert (await post(client, row, "sign", **agreement(today, "MANUAL"))).status_code == 409
    row = await advance(client, row, "sign", "signed", **agreement(today, "HT-B", amount="700.01"))
    assert ok(await client.get(SUMMARY))["signed"] == 1
    await advance(client, row, "enrol", "enrolled", **enrol())
    state = await finance(client, today)
    assert {a["code"] for a in state["accounts"] if a["student"] == "S0001"} == {"HT-A", "HT-B"}
    assert not state["ledger"]
    assert len(ok(await client.get(REGISTRY))["events"]) == 1


async def test_capacity_race_rolls_back_the_losing_student_and_all_contracts(client, today):
    await prepare_class(client, today, capacity=1)
    first = await signed(client, today)
    second = await signed(client, today, "HT-B", name="示例考生乙")
    attempts = await asyncio.gather(post(client, first, "enrol", **enrol("A")),
                                    post(client, second, "enrol", **enrol("B")))
    assert sorted(r.status_code for r in attempts) == [200, 409]
    winner = next(i for i, result in enumerate(attempts) if result.is_success)
    student = ("A", "B")[winner]
    registry = ok(await client.get(REGISTRY))
    assert len(registry["people"]) == len(registry["events"]) == 1
    assert registry["people"][0]["name"] == student
    current = await board(client)
    assert current["rosters"][CLASS] == current["resources"]["student"] == [student]
    account, = (await finance(client, today))["accounts"]
    assert account["student"] == student and account["code"] == ("HT-A", "HT-B")[winner]
    pending = (second, first)[winner]
    detail = ok(await client.get(f"{API}/{pending['id']}"))
    assert detail["item"] == pending and len(detail["contracts"]) == 1
    assert ok(await client.get(SUMMARY))["signed"] == 1
    await prepare_class(client, today, capacity=2)
    await advance(client, pending, "enrol", "enrolled", **enrol(("B", "A")[winner]))
    assert len((await finance(client, today))["accounts"]) == 2


async def test_link_existing_student_keeps_original_profile_and_prevents_second_conversion(client, today):
    await prepare_class(client, today)
    await prepare_class(client, today, "中考全科 B 班")
    row = await signed(client, today)
    for code, person in (("EXISTING", row["name"]), ("WRONG", "示例考生丙")):
        ok(await client.post(REGISTRY + "/person", json=dict(
            name=code, real_name=person, grade="原始年級", guardian="原監護人", note="保留原資料", new=True)))
    before = next(p for p in await people(client) if p["name"] == "EXISTING")
    for payload in (enrol("EXISTING"), enrol("MISSING", mode="existing"), enrol("WRONG", mode="existing")):
        assert (await post(client, row, "enrol", **payload)).status_code == 409
    assert not (await finance(client, today))["accounts"]
    await advance(client, row, "enrol", "enrolled", **enrol("EXISTING", mode="existing"))
    after = next(p for p in await people(client) if p["name"] == "EXISTING")
    assert after == dict(before, groups=[CLASS])
    second = await signed(client, today, "HT-B", duplicate_reason="再核對同名考生")
    result = await post(client, second, "enrol", **enrol("EXISTING", "中考全科 B 班", "existing"))
    assert result.status_code == 409
    assert len((await finance(client, today))["accounts"]) == 1
    assert len(ok(await client.get(REGISTRY))["events"]) == 1


async def test_confirm_distinct_student_with_same_name_and_double_submission(client, today):
    await prepare_class(client, today)
    row = await signed(client, today)
    ok(await client.post(REGISTRY + "/person", json=dict(name="S-OLD", real_name=row["name"], new=True)))
    old_student, = await people(client)
    payload = enrol("S-NEW")
    assert (await post(client, row, "enrol", **payload)).status_code == 409
    assert not (await finance(client, today))["accounts"]
    results = await asyncio.gather(*(post(client, row, "enrol", **payload, confirm_new=True) for _ in range(2)))
    assert sorted(r.status_code for r in results) == [200, 409]
    registry = ok(await client.get(REGISTRY))
    assert len(registry["people"]) == 2 and old_student in registry["people"]
    assert len(registry["events"]) == 1
    assert (await board(client))["rosters"][CLASS] == ["S-NEW"]
    account, = (await finance(client, today))["accounts"]
    assert account["student"] == "S-NEW"


async def test_sync_only_unstarted_regular_classes(client, today):
    await prepare_class(client, today)
    row = await signed(client, today)
    next_week = today + timedelta(days=7 - today.weekday())
    last_week = next_week - timedelta(days=14)
    lesson = dict(LESSON, group=CLASS, kind="班課", students=[], date=next_week.isoformat())
    await create(client, dict(lesson, date=last_week.isoformat()))
    await create(client, lesson)
    await create(client, dict(lesson, start="16:00", end="17:00", students=["S-OLD"], kind="一對一"))
    await advance(client, row, "enrol", "enrolled", **enrol(sync=True))
    assert (await board(client, last_week.isoformat()))["lessons"][0]["students"] == []
    current = await board(client, next_week.isoformat())
    students = {lesson["kind"]: lesson["students"] for lesson in current["lessons"]}
    assert students == {"班課": ["S0001"], "一對一": ["S-OLD"]}


async def test_lesson_conflict_rolls_back_earlier_sync_and_can_retry_without_sync(client, today):
    await prepare_class(client, today)
    row = await signed(client, today)
    ok(await client.post(REGISTRY + "/person", json=dict(name="S0001", real_name=row["name"], new=True)))
    monday = (today + timedelta(days=7 - today.weekday())).isoformat()
    lesson = dict(LESSON, group=CLASS, kind="班課", students=[], date=monday)
    await create(client, lesson)
    later = dict(lesson, start="16:00", end="17:00")
    await create(client, later)
    await create(client, dict(later, group="其他班", room="其他教室", teacher="其他教師", students=["S0001"]))
    before = await board(client, monday)
    response = await post(client, row, "enrol", **enrol(mode="existing", sync=True))
    assert response.status_code == 409
    assert await board(client, monday) == before
    assert not ok(await client.get(REGISTRY))["events"]
    assert not (await finance(client, today))["accounts"]
    assert ok(await client.get(f"{API}/{row['id']}"))["item"] == row
    await advance(client, row, "enrol", "enrolled", **enrol(mode="existing"))
    after = await board(client, monday)
    assert after["lessons"] == before["lessons"] and after["rosters"][CLASS] == ["S0001"]
