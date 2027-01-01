"""Exercise the monthly payroll workflow on the disposable finance test schema."""
from io import BytesIO

import pytest
from openpyxl import load_workbook

import core
import finance
import payroll as p
from engine import ScheduleError
from test_finance import campus, login

MONTH = "2026-04"
ZERO = dict(base="0", pay="0", bonus="0", allowance="0", deduction="0", qty="0")


@pytest.fixture
def ready(campus, monkeypatch):
    monkeypatch.setattr(p, "db", finance.db)
    with p.db() as c:
        p.init(c)
        p.init(c)
        c.execute("INSERT INTO resource VALUES('teacher','甲'),('teacher','乙')")
    return MONTH


def slip(teacher="甲", month=MONTH):
    return next(r for r in p.board(month)["rows"] if r["teacher"] == teacher)


def action(name, row, **kwargs):
    return p.post(name, dict(id=row["id"], version=row["version"], **kwargs))


def save(*rows):
    return p.post("save", {"month": MONTH, "rows": list(rows)})


def test_generate_and_lock(ready):
    payment = finance.post("pay", dict(lesson_id=1, amount="12.45", qty="1.25"))
    finance.post("settle", dict(teacher="甲", month=MONTH, ids=[payment["id"]], note="核定"))
    base = dict(ZERO, teacher="甲", base="10.10", bonus="6.30", rate="25")
    p.post("profile", base)
    with pytest.raises(ScheduleError):
        p.post("profile", base)
    assert p.post("generate", dict(month=MONTH))["count"] == 2
    assert p.post("generate", dict(month=MONTH))["count"] == 0
    row = slip()
    assert (row["total"], row["pay"], row["qty"]) == ("28.85", "12.45", "1.250")
    action("submit", row)
    with pytest.raises(ScheduleError):
        save(row)
    with pytest.raises(ScheduleError):
        action("submit", slip("乙"))
    login("admin")
    with pytest.raises(ScheduleError):
        action("approve", slip())
    login("director", 2)
    action("approve", slip())
    login()
    with pytest.raises(ScheduleError):
        save(slip())
    action("paid", slip(), proof="=SUM(A1:A2)")
    with pytest.raises(ScheduleError):
        action("paid", slip(), proof="duplicate")
    old = slip()
    action("adjust", old, month="2026-05", amount="-1.24", note="原單多發")
    assert slip()["total"] == "28.85"
    assert slip(month="2026-05")["total"] == "15.16"
    assert len(p.board("2026-05")["adjustments"]) == 1
    with pytest.raises(ScheduleError):
        action("adjust", old, month="2026-05", amount="-1.24", note="原單多發")
    assert len(finance.board(MONTH)["pay"]) == 2
    sheet = load_workbook(BytesIO(p.export(MONTH).body)).active
    proof = next(cell for row in sheet for cell in row if cell.value == "=SUM(A1:A2)")
    assert proof.data_type == "s"
    login("teacher", 3, "甲")
    own = p.board(MONTH)
    assert not own["profiles"] and not own["sources"] and not own["adjustments"]
    assert len(own["rows"]) == 1 and "proof" not in own["rows"][0]
    assert load_workbook(BytesIO(p.export(MONTH).body)).active.max_row == 2
    assert not p.board("2026-05")["rows"]
    login("teacher", 4, "乙")
    assert not p.board(MONTH)["rows"]
    with pytest.raises(ScheduleError):
        action("adjust", old, month="2026-05", amount="100", note="未獲授權")
    login("academic", 5)
    with pytest.raises(ScheduleError):
        p.export(MONTH)


def test_forms_reconciliation_and_stale_review(ready):
    data = dict(teacher="甲", units="2", pay="150.01", net="149.09", deduction="1")
    with pytest.raises(ScheduleError), p.db() as c:
        core.lock_write(c)
        p.import_forms(c, core.actor(), MONTH, [dict(teacher="甲", net="150")], 31)
    with p.db() as c:
        core.lock_write(c)
        assert p.import_forms(c, core.actor(), MONTH, [data], 32)["count"] == 1
    with pytest.raises(ScheduleError), p.db() as c:
        core.lock_write(c)
        p.import_forms(c, core.actor(), MONTH, [dict(data, teacher="乙"), data], 33)
    assert len(p.board(MONTH)["rows"]) == 1
    original = slip()
    assert original["source_id"] == 32 and original["total"] == "149.01"
    with pytest.raises(ScheduleError):
        action("submit", original)
    save(dict(original, note="待核定，按紙本核算"))
    action("submit", slip())
    finance.post("pay", dict(lesson_id=1, amount="150.01", qty=2))
    login("director", 2)
    with pytest.raises(ScheduleError):
        action("approve", slip())
    action("reject", slip(), note="核對明細")
    assert slip()["status"] == "draft"
    login()
    save(dict(slip(), expected="149.01", note=""))
    action("submit", slip())
    login("director", 2)
    action("approve", slip())
    assert slip()["status"] == "approved"


def test_validation_atomicity(ready):
    first = dict(ZERO, teacher="甲")
    for bad in (dict(first, teacher="缺"), first, dict(first, teacher="乙", base="0.123"),
                dict(first, teacher="乙", qty="-1"), dict(first, teacher="乙", pay=True)):
        with pytest.raises(ScheduleError):
            save(first, bad)
        assert not p.board(MONTH)["rows"]
    save(dict(first, deduction="1", note="核對"))
    with pytest.raises(ScheduleError):
        action("submit", slip())
