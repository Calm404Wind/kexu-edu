"""Monthly payroll drafts and approvals. Never post to the tuition/pay ledger."""
from decimal import Decimal
from io import BytesIO
import re

from fastapi import APIRouter, Response
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb

from core import require, db, audit, lock_write
from engine import ScheduleError
from finance import _month, _text, _rows, _one, _id

router = APIRouter(prefix="/api/payroll")


def init(c):
    c.execute("""
    CREATE TABLE IF NOT EXISTS payroll_profile (
        teacher text PRIMARY KEY,
        base numeric(14,2) NOT NULL, bonus numeric(14,2) NOT NULL,
        allowance numeric(14,2) NOT NULL, deduction numeric(14,2) NOT NULL,
        rate numeric(14,2) NOT NULL, note text NOT NULL,
        version bigint NOT NULL DEFAULT 1,
        operator text NOT NULL, updated timestamptz NOT NULL DEFAULT clock_timestamp()
    );
    CREATE TABLE IF NOT EXISTS payroll_slip (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        month date NOT NULL, teacher text NOT NULL, UNIQUE(month,teacher),
        qty numeric(12,3) NOT NULL, pay numeric(14,2) NOT NULL,
        base numeric(14,2) NOT NULL, bonus numeric(14,2) NOT NULL,
        allowance numeric(14,2) NOT NULL, deduction numeric(14,2) NOT NULL,
        expected numeric(14,2), adjustment numeric(15,2) NOT NULL DEFAULT 0,
        total numeric(16,2) GENERATED ALWAYS AS
            (base+pay+bonus+allowance-deduction+adjustment) STORED,
        note text NOT NULL, source text NOT NULL, source_id bigint,
        status text NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','review','approved','paid')),
        snapshot jsonb, submitter bigint, submitted_by text, submitted_at timestamptz,
        reviewed_by text, reviewed_at timestamptz, decision text,
        paid_by text, paid_at timestamptz, proof text,
        operator text NOT NULL, version bigint NOT NULL DEFAULT 1,
        created timestamptz NOT NULL DEFAULT clock_timestamp(),
        updated timestamptz NOT NULL DEFAULT clock_timestamp(),
        CHECK (status = 'draft' OR total >= 0),
        CHECK ((status = 'paid') = (proof IS NOT NULL)),
        UNIQUE(teacher, proof)
    );
    CREATE TABLE IF NOT EXISTS payroll_adjustment (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        origin_id bigint NOT NULL REFERENCES payroll_slip,
        slip_id bigint NOT NULL REFERENCES payroll_slip,
        amount numeric(14,2) NOT NULL CHECK(amount<>0),
        note text NOT NULL, operator text NOT NULL,
        created timestamptz NOT NULL DEFAULT clock_timestamp(),
        UNIQUE (origin_id,slip_id,amount,note)
    );
    """)


def _teacher(c, data):
    teacher = _text(data, "teacher", "教師")
    _one(c, "SELECT 1 FROM resource WHERE kind='teacher' AND name=%s",
         (teacher,), "請先核對教師名稱或建立教師檔案。")
    return teacher


def _amount(data, key):
    raw = data.get(key)
    qty = key == "qty"
    digits, scale = (9, 3) if qty else (12, 2)
    sign = "-?" if key == "amount" else ""
    if type(raw) not in (int, str) or not re.fullmatch(
            rf"{sign}[0-9]{{1,{digits}}}(?:\.[0-9]{{1,{scale}}})?", str(raw)):
        raise ScheduleError("課時須為非負數，最多三位小數。" if qty else
                            "金額最多兩位小數，只有跨月調整能填負數。")
    return Decimal(raw)


def _fixed(data):
    return tuple(_amount(data, field) for field in ("base", "bonus", "allowance", "deduction"))


def _stale(message):
    return ScheduleError(message, 409, [{"kind": "payroll_stale"}])


def _check_version(data, current):
    version = data.get("version", 0)
    if type(version) is not int or version != (current["version"] if current else 0):
        raise _stale("資料已更新或已有該月工資，請重新整理後核對。")


def _profile(c, data, user):
    teacher = _teacher(c, data)
    old = c.execute("SELECT version FROM payroll_profile WHERE teacher=%s", (teacher,)).fetchone()
    _check_version(data, old)
    return _one(c, """
        INSERT INTO payroll_profile(teacher,base,bonus,allowance,deduction,rate,note,operator)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s)
        ON CONFLICT (teacher) DO UPDATE SET base=excluded.base,bonus=excluded.bonus,
            allowance=excluded.allowance,deduction=excluded.deduction,rate=excluded.rate,
            note=excluded.note,operator=excluded.operator,updated=clock_timestamp(),
            version=payroll_profile.version+1 RETURNING version""",
        (teacher, *_fixed(data), _amount(data, "rate"),
         _text(data, "note", "備註", False, 500), user["username"]))


def _sources(c, month, teacher=None):
    # Include both settled and unsettled active entries once, by actual teaching
    # date. A later reversal/re-entry must also invalidate an outstanding review.
    return _rows(c, """
        SELECT t.teacher,count(*) AS count,count(*) FILTER(WHERE e.id IS NULL) AS pending,
            coalesce(sum(e.qty),0.000) AS qty,coalesce(sum(e.amount),0.00) AS pay,
            array_agg(t.lesson_id ORDER BY t.lesson_id) AS lesson_ids,
            array_agg(e.id ORDER BY t.lesson_id) AS entry_ids
        FROM teaching_record t JOIN lesson l ON l.id=t.lesson_id
        LEFT JOIN finance_active e ON e.kind='pay' AND e.lesson_id=t.lesson_id
        WHERE t.status='approved' AND l.cancelled_at IS NULL AND t.teacher<>''
            AND t.actual_start>=%s AND t.actual_start<%s+interval '1 month'
            AND (%s::text IS NULL OR t.teacher=%s)
        GROUP BY t.teacher ORDER BY t.teacher""", (month, month, teacher, teacher))


def _save_row(c, month, row, user, source="手動", source_id=None):
    teacher = _teacher(c, row)
    current = c.execute("SELECT id,status,version FROM payroll_slip WHERE teacher=%s AND month=%s",
                        (teacher, month)).fetchone()
    _check_version(row, current)
    expected = None if row.get("expected") in (None, "") else _amount(row, "expected")
    fields = (_amount(row, "qty"), _amount(row, "pay"), *_fixed(row), expected,
              _text(row, "note", "差異說明", False, 500), user["username"])
    if current:
        if current["status"] != "draft":
            raise _stale("只能修改草稿，已審批工資請另建調整記錄。")
        c.execute("""UPDATE payroll_slip SET qty=%s,pay=%s,base=%s,bonus=%s,allowance=%s,
            deduction=%s,expected=%s,note=%s,operator=%s,version=version+1,
            updated=clock_timestamp() WHERE id=%s""", (*fields, current["id"]))
        return current["id"]
    return _one(c, """INSERT INTO payroll_slip(teacher,month,qty,pay,base,bonus,allowance,
        deduction,expected,note,operator,source,source_id)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
        (teacher, month, *fields, source, source_id))["id"]


def _save_batch(c, month, rows, user, source="手動", source_id=None):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 1000:
        raise ScheduleError("每次請儲存 1 至 1000 筆教師工資。")
    seen, ids = set(), []
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise ScheduleError("每列工資都需要對應一位教師。")
        teacher = _text(row, "teacher", "教師")
        if teacher in seen:
            raise ScheduleError(f"第 {index} 筆教師重複，請先核對。", 409)
        seen.add(teacher)
        try:
            ids.append(_save_row(c, month, row, user, source, source_id))
        except ScheduleError as exc:
            # Single-slip edits also use the batch path. Preserve the stale
            # marker so the editor cannot resubmit an obsolete version.
            raise ScheduleError(f"第 {index} 筆：{exc.message}", exc.status, exc.conflicts) from exc
    return {"count": len(ids), "ids": ids}


def import_forms(c, user, month, rows, batch_id):
    """Called inside the forms transaction, after its shared write lock."""
    require("finance")
    converted = []
    components = ("base", "pay", "allowance", "bonus", "deduction")
    for index, row in enumerate(rows, 1):
        if all(row.get(key) in (None, "") for key in components):
            raise ScheduleError(f"第 {index} 筆缺少工資明細，請保留為歷史表格或補齊後再轉入。")
        item = {key: row.get(key) if row.get(key) not in (None, "") else "0"
                for key in components}
        converted.append(dict(item, teacher=row.get("teacher"), version=0, qty=row.get("units") or "0",
                              expected=row.get("net"), note=row.get("note") or ""))
    result = _save_batch(c, _month(month), converted, user, "表格中心", _id(batch_id))
    audit(c, "工資表匯入", f"來源 #{batch_id} · {result['count']} 筆")
    return result


def _generate(c, month, user, only=None):
    existing = {r["teacher"] for r in c.execute(
        "SELECT teacher FROM payroll_slip WHERE month=%s", (month,))}
    profiles = {r["teacher"]: r for r in _rows(c, "SELECT * FROM payroll_profile")}
    sources = {r["teacher"]: r for r in _sources(c, month, only)}
    names = {only} if only else profiles.keys() | sources.keys()
    ids = []
    for teacher in sorted(names - existing):
        data = {key: profiles.get(teacher, {}).get(key, "0")
                for key in ("base", "bonus", "allowance", "deduction")}
        src = sources.get(teacher, {})
        data.update(teacher=teacher, qty=src.get("qty", "0"), pay=src.get("pay", "0"))
        ids.append(_save_row(c, month, data, user, "補調" if only else "系統生成"))
    return {"count": len(ids), "ids": ids}


def _adjust(c, data, user, row):
    target = _month(data.get("month"))
    if target <= row["month"]:
        raise ScheduleError("請選擇原工資月份之後的調整月份。")
    amount = _amount(data, "amount")
    if not amount:
        raise ScheduleError("請填非零調整金額。")
    note = _text(data, "note", "調整原因", True, 500)
    _generate(c, target, user, row["teacher"])
    target_row = _one(c, """UPDATE payroll_slip SET adjustment=adjustment+%s,
        version=version+1,operator=%s,updated=clock_timestamp()
        WHERE teacher=%s AND month=%s AND status='draft'
        AND abs(adjustment+%s)<10000000000000 RETURNING id""",
        (amount, user["username"], row["teacher"], target, amount),
        "調整月份已送審、已鎖定或調整超出範圍。")
    c.execute("""INSERT INTO payroll_adjustment(origin_id,slip_id,amount,note,operator)
        VALUES(%s,%s,%s,%s,%s)""", (row["id"], target_row["id"], amount, note, user["username"]))
    c.execute("UPDATE payroll_slip SET version=version+1,updated=clock_timestamp() WHERE id=%s",
              (row["id"],))
    return {"id": row["id"], "slip_id": target_row["id"]}


def _process(c, action, data, user):
    row = _one(c, "SELECT * FROM payroll_slip WHERE id=%s", (_id(data.get("id")),))
    _check_version(data, row)
    allowed = {"submit": ("draft",), "approve": ("review",), "reject": ("review",),
               "paid": ("approved",), "adjust": ("approved", "paid")}
    if row["status"] not in allowed[action]:
        raise _stale("工資狀態已變更，無法執行此操作。")
    if action == "adjust":
        return _adjust(c, data, user, row)
    if action == "submit":
        if row["total"] < 0:
            raise ScheduleError("實發金額不可為負，請先核對扣減與調整。")
        snapshot = _sources(c, row["month"], row["teacher"])
        reference = snapshot[0] if snapshot else dict(qty="0", pay="0", pending=0)
        if (reference["pending"] or row["qty"] != Decimal(reference["qty"]) or
                row["pay"] != Decimal(reference["pay"]) or row["expected"] not in (None, row["total"])):
            if not row["note"]:
                raise ScheduleError("實授待核、課酬或原表實發有差異，請填寫原因後再提交。", 409)
        c.execute("""UPDATE payroll_slip SET status='review', submitter=%s,submitted_by=%s,
            submitted_at=clock_timestamp(),snapshot=%s,reviewed_by=NULL,reviewed_at=NULL,
            decision=NULL WHERE id=%s""", (user["id"], user["username"], Jsonb(snapshot), row["id"]))
    elif action in ("approve", "reject"):
        approve = action == "approve"
        if approve and user["id"] == row["submitter"]:
            raise ScheduleError("請由另一位校長或管理員審批。", 403)
        if approve and row["snapshot"] != _sources(c, row["month"], row["teacher"]):
            raise _stale("送審後實授或課酬已變動，請退回草稿重新核對。")
        decision = _text(data, "note", "退回原因" if not approve else "審核意見", not approve, 500)
        c.execute("""UPDATE payroll_slip SET status=%s,reviewed_by=%s,
            reviewed_at=clock_timestamp(),decision=%s WHERE id=%s""",
            ("approved" if approve else "draft", user["username"], decision, row["id"]))
    else:
        proof = _text(data, "proof", "發薪憑證號", True, 120)
        c.execute("""UPDATE payroll_slip SET status='paid',proof=%s,paid_by=%s,
            paid_at=clock_timestamp() WHERE id=%s""", (proof, user["username"], row["id"]))
    return _one(c, """UPDATE payroll_slip SET version=version+1,updated=clock_timestamp()
        WHERE id=%s RETURNING id,version,status""", (row["id"],))


_ACTIONS = {"profile": "更新薪資檔案", "save": "儲存工資草稿", "generate": "生成工資草稿",
            "submit": "提交工資覆核", "approve": "核准工資", "reject": "退回工資",
            "paid": "登記發薪", "adjust": "工資跨月調整"}


@router.post("/{action}")
def post(action: str, data: dict):
    if action not in _ACTIONS:
        raise ScheduleError("找不到工資操作。", 404)
    user = require("director") if action in ("approve", "reject") else require("finance")
    try:
        with db() as c:
            lock_write(c)
            if action == "profile":
                result = _profile(c, data, user)
            elif action == "save":
                result = _save_batch(c, _month(data.get("month")), data.get("rows"), user)
            elif action == "generate":
                result = _generate(c, _month(data.get("month")), user)
            else:
                result = _process(c, action, data, user)
            detail = f"#{result['id']}" if "id" in result else f"{result.get('count', 1)} 筆"
            audit(c, _ACTIONS[action], detail)
            return result
    except UniqueViolation as exc:
        raise ScheduleError("此教師的工資、調整單或發薪憑證已登記，請勿重複操作。", 409) from exc


@router.get("/board")
def board(month: str):
    user = require("finance", "director", "teacher")
    start = _month(month)
    result = dict(month=month, teachers=[], profiles=[], rows=[], sources=[], adjustments=[])
    with db() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        if user["role"] == "teacher":
            teacher = user.get("teacher")
            if not teacher:
                raise ScheduleError("此帳號尚未綁定教師。", 403)
            result["teachers"] = [teacher]
            result["rows"] = _rows(c, """SELECT id,teacher,to_char(month,'YYYY-MM') AS month,
                qty,pay,base,bonus,allowance,deduction,adjustment,total,status,paid_at
                FROM payroll_slip WHERE month=%s AND teacher=%s AND status IN ('approved','paid')""",
                (start, teacher))
            return result
        result["teachers"] = [r["name"] for r in c.execute(
            "SELECT name FROM resource WHERE kind='teacher' ORDER BY name")]
        result["profiles"] = _rows(c, "SELECT * FROM payroll_profile ORDER BY teacher")
        result["rows"] = _rows(c, """SELECT * FROM payroll_slip
            WHERE month=%s ORDER BY teacher""", (start,))
        for row in result["rows"]:
            row["month"] = month
            row.pop("snapshot")
            row.pop("submitter")
        result["sources"] = _sources(c, start)
        result["adjustments"] = _rows(c, """
            SELECT a.*,t.teacher,to_char(t.month,'YYYY-MM') AS month,
                to_char(o.month,'YYYY-MM') AS origin_month
            FROM payroll_adjustment a JOIN payroll_slip o ON o.id=a.origin_id
            JOIN payroll_slip t ON t.id=a.slip_id
            WHERE o.month=%s OR t.month=%s ORDER BY a.id DESC""", (start, start))
    return result


_STATUS = {"draft": "草稿", "review": "待覆核", "approved": "已核准", "paid": "已發薪"}


@router.get("/export")
def export(month: str):
    result = board(month)
    fields = [("month", "工資月份"), ("teacher", "教師"), ("base", "底薪"), ("qty", "課時"),
              ("pay", "課酬"), ("bonus", "獎金"), ("allowance", "津貼"), ("deduction", "扣減"),
              ("adjustment", "跨月調整"), ("total", "實發"), ("status", "狀態")]
    if require("finance", "director", "teacher")["role"] != "teacher":
        fields += [("expected", "原表實發"), ("note", "差異說明"), ("source", "來源"),
                   ("source_id", "來源批次"), ("proof", "發薪憑證號")]
    book = Workbook()
    sheet = book.active
    sheet.title = month + " 工資"
    sheet.freeze_panes = "C2"
    for i, (field, label) in enumerate(fields, 1):
        sheet.column_dimensions[get_column_letter(i)].width = 36 if field in ("proof", "note") else 16
        cell = sheet.cell(1, i, label)
        cell.font = Font(color="FFFFFF", bold=True)
        cell.fill = PatternFill("solid", fgColor="2451C5")
    for line, row in enumerate(result["rows"], 2):
        for i, (field, _) in enumerate(fields, 1):
            value = row[field]
            if value is None:
                continue
            cell = sheet.cell(line, i)
            if field in ("qty", "base", "pay", "bonus", "allowance", "deduction",
                         "total", "adjustment", "expected"):
                cell.value = Decimal(value)
                cell.number_format = "#,##0.000" if field == "qty" else "#,##0.00"
            else:
                # User text may start with '='. Keep it literal on opening the workbook.
                text = _STATUS[value] if field == "status" else str(value)
                cell.value = re.sub(r"[\x00-\x08\x0b-\x0c\x0e-\x1f]", "", text)
                cell.data_type = "s"
    sheet.auto_filter.ref = sheet.dimensions
    buffer = BytesIO()
    book.save(buffer)
    with db() as c:
        audit(c, "匯出工資", f"{month} · {len(result['rows'])} 筆")
    return Response(buffer.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="payroll-{month}.xlsx"'})
