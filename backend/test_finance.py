"""Private PostgreSQL schemas only. No local configuration read by this test."""
import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.rows import dict_row

import attendance
import core
import engine
import finance as f


def login(role="finance", uid=1, teacher="甲"):
    core.current_user.set(dict(id=uid, username=f"user{uid}", role=role, teacher=teacher))


@pytest.fixture
def campus(monkeypatch):
    dsn = os.getenv("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("須提供 TEST_DATABASE_URL")
    schema = "finance_test_" + uuid4().hex
    identifier = sql.Identifier(schema)

    def connect():
        return psycopg.connect(dsn, row_factory=dict_row,
            options=f"-c search_path={schema} -c timezone=Asia/Shanghai -c statement_timeout=10000")

    monkeypatch.setattr(f, "db", connect)
    token = core.current_user.set(None)
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(identifier))
        try:
            with connect() as c:
                assert c.execute("SELECT current_schema() AS s").fetchone()["s"] == schema
                engine.init_db(c)
                attendance.init(c)
                f.init(c)
                f.init(c)
                c.execute("""
                    CREATE TABLE resource(kind text,name text);
                    CREATE TABLE activity(action text,detail text);
                    INSERT INTO resource VALUES('student','小文'),('student','小陳'),('subject','數學');
                    INSERT INTO lesson(slot,subject,kind,teacher,class_name) VALUES
                      ('[2026-04-01 10:00,2026-04-01 11:00)','數學','班課','甲','春季'),
                      ('[2026-04-02 10:00,2026-04-02 11:00)','數學','班課','乙','春季'),
                      ('[2026-04-03 10:00,2026-04-03 11:00)','數學','班課','甲','春季');
                    INSERT INTO lesson_member(lesson_id,student) SELECT id,'小文' FROM lesson;
                    INSERT INTO teaching_record(lesson_id,teacher,actual_start,actual_end,minutes,
                        status,saved_by,approved_at)
                       SELECT id,teacher,lower(slot),upper(slot),60,
                        CASE WHEN id=3 THEN 'submitted' ELSE 'approved' END,'teacher',
                        CASE WHEN id<>3 THEN now() END FROM lesson;
                    INSERT INTO attendance(lesson_id,student,status) SELECT id,'小文','present' FROM lesson;
                """)
                posted = c.execute("SELECT to_char(now(),'YYYY-MM') AS month").fetchone()["month"]
            login()
            yield posted
        finally:
            core.current_user.reset(token)
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(identifier))


def contract():
    return f.post("contract", dict(code="C1", student="小文", subject="數學", unit="課時",
                                   qty="3", amount="30.03"))["id"]


def payment(account):
    return f.post("receipt", dict(account=account, proof="R1", qty="3", amount="30.03"))["id"]


def expect_error(action, **data):
    with pytest.raises(engine.ScheduleError):
        f.post(action, data)


def test_usage_and_reversal(campus):
    account = contract()
    for amount in ("1.999", "0", "-1", "NaN", "Infinity", float("nan"), float("inf"), 0.1, None, True):
        expect_error("receipt", amount=amount, account=account, proof="R1", qty=1)
    receipt = payment(account)
    expect_error("receipt", amount=1, proof="R2", account=account, qty="0")
    use = dict(account=account, lesson_id=1, student="小文", qty="0.125", amount="10.01")
    expect_error("usage", **dict(use, lesson_id=3))
    expect_error("usage", **dict(use, student="小陳"))
    expect_error("usage", **dict(use, qty="3.001"))
    usage = f.post("usage", use)["id"]
    expect_error("usage", **use)
    expect_error("reverse", id=receipt, note="不足")
    expect_error("reverse", id=usage)
    balance = f.board("2026-04")["accounts"][0]
    assert balance["available"] == "20.02" and balance["remaining"] == "2.875"
    assert f.board("2026-04")["usage"][0]["id"] == usage
    reversal = f.post("reverse", dict(id=usage, note="更正"))["id"]
    expect_error("reverse", id=usage, note="重複")
    expect_error("reverse", id=reversal, note="重複")
    f.post("reverse", dict(id=receipt, note="更正"))
    expect_error("receipt", account=account, proof="R1", amount=1, qty=1)
    expect_error("usage", **use)
    f.post("usage", dict(use, qty=0, amount=0, note="試聽"))
    assert f.board(campus)["total"]["received"] == "0.00"


def test_reservation_review_and_payout(campus):
    account = contract()
    payment(account)
    request = dict(account=account, qty="2", amount="23.03", note="轉學")
    pending = f.post("request", request)
    expect_error("request", **request)
    assert f.board(campus)["accounts"][0]["available"] == "7.00"
    expect_error("usage", account=account, student="小文", lesson_id=1, amount=8, qty=1)
    expect_error("approve", **pending, note="本人")
    expect_error("refund", **pending, proof="P1")
    login("admin")
    expect_error("approve", **pending, note="本人")
    login("director", 2)
    f.post("reject", dict(**pending, note="資料不全"))
    assert f.board(campus)["accounts"][0]["available"] == "30.03"
    login("academic", 3)
    assert "pay" not in f.board(campus)
    pending = f.post("request", request)
    login("director", 2)
    f.post("approve", dict(**pending, note="已確認"))
    expect_error("reject", **pending, note="已批准")
    expect_error("refund", **pending, proof="P1")
    login()
    expect_error("refund", **pending, proof="R1")
    paid = f.post("refund", dict(**pending, amount=1, proof="P1"))
    expect_error("refund", **pending, proof="P2")
    assert f.board(campus)["total"]["refunded"] == "23.03"
    assert f.board(campus)["accounts"][0]["available"] == "7.00"
    f.post("reverse", dict(**paid, note="登記錯誤"))
    assert f.board(campus)["accounts"][0]["available"] == "30.03"


def test_settlement_and_scope(campus):
    pay = dict(lesson_id=1, amount="19.90", qty=1)
    expect_error("pay", **dict(pay, lesson_id=3))
    entry = f.post("pay", pay)
    expect_error("pay", **pay)
    batch = dict(teacher="甲", month="2026-04", ids=[entry["id"]], note="四月")
    expect_error("settle", **dict(batch, teacher="乙"))
    expect_error("settle", **dict(batch, ids=[entry["id"], entry["id"]]))
    settled = f.post("settle", batch)
    expect_error("settle", **batch)
    expect_error("reverse", **entry, note="已結算")
    login("teacher", 4)
    expect_error("pay", **dict(pay, lesson_id=2))
    board = f.board("2026-04")
    assert set(board) == {"month", "pay", "batches"}
    assert len(board["pay"]) == 1 and board["pay"][0]["batch_id"] == settled["id"]
    assert board["batches"][0]["amount"] == "19.90"
    login("mentor", 5)
    with pytest.raises(engine.ScheduleError):
        f.board("2026-04")


def test_competing_writes(campus):
    account = contract()
    payment(account)

    def write(uid):
        login("finance", uid)
        try:
            f.post("usage", dict(account=account, student="小文", lesson_id=1, amount="0.01", qty=1))
            return "ok"
        except engine.ScheduleError as exc:
            return exc.status

    with ThreadPoolExecutor(2) as pool:
        result = list(pool.map(write, [1, 2]))
    assert set(result) == {"ok", 409}
    assert f.board(campus)["accounts"][0]["remaining"] == "2.000"


def test_pending_refund_retries_and_receipt_reversal(campus):
    account = contract()
    receipt = payment(account)
    request = dict(account=account, amount="3.03", qty="0.5", note="部分退費")
    pending = f.post("request", request)
    expect_error("request", **dict(request, qty="0.500"))
    expect_error("reverse", id=receipt, note="仍有預留")
    login("director", 2)
    f.post("approve", dict(**pending, note="通過"))
    login()
    expect_error("request", **request)
    expect_error("reverse", id=receipt, note="已批准退費")
    data = f.board(campus)
    assert len(data["refunds"]) == 1
    assert data["accounts"][0]["available"] == "27.00"
    assert data["accounts"][0]["remaining"] == "2.500"


def test_prior_period_reversal_and_settlement_month(campus):
    account = contract()
    receipt = payment(account)
    with f.db() as c:
        c.execute("UPDATE finance_entry SET created='2001-12-31 23:59:59+08' WHERE id=%s", (receipt,))
    f.post("reverse", dict(id=receipt, note="本月更正"))
    then, now = f.board("2001-12"), f.board(campus)
    assert then["total"]["received"] == "30.03"
    assert now["total"]["received"] == "-30.03"
    assert then["ledger"][0]["reversed_by"] == now["ledger"][0]["id"]
    assert f.board("2002-01")["ledger"] == []
    pay = f.post("pay", dict(lesson_id=1, qty=1, amount=80))
    batch = dict(teacher="甲", month="2026-04", ids=[pay["id"]], note="本月核對")
    expect_error("settle", **dict(batch, month="2026-05"))
    f.post("settle", batch)
    assert f.board("2026-05")["batches"] == []
    assert f.board("2026-04")["batches"][0]["amount"] == "80.00"


def test_usage_cannot_duplicate_across_contracts(campus):
    first = contract()
    payment(first)
    second = f.post("contract", dict(code="C2", student="小文", subject="全科", unit="次",
                                     qty=3, amount="45"))["id"]
    f.post("receipt", dict(account=second, proof="R2", qty=3, amount=45))
    use = dict(lesson_id=1, student="小文", qty=1, amount=10)
    entry = f.post("usage", dict(use, account=first))
    expect_error("usage", **use, account=second)
    f.post("reverse", dict(**entry, note="改扣另一份合同"))
    f.post("usage", dict(use, account=second))
    accounts = {r["id"]: r["available"] for r in f.board(campus)["accounts"]}
    assert accounts == {first: "30.03", second: "35.00"}
