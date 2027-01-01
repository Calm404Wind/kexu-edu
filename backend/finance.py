"""Intranet finance. Entries are append-only. No money is moved by these APIs."""
import re
from datetime import date
from decimal import Decimal

from fastapi import APIRouter
from psycopg.errors import UniqueViolation

from core import actor, audit, db, lock_write, require
from engine import ScheduleError

router = APIRouter(prefix="/api/finance")


def init(c):
    c.execute("""
    CREATE TABLE IF NOT EXISTS finance_contract (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        code text UNIQUE NOT NULL,
        student text NOT NULL,
        subject text NOT NULL,
        unit text NOT NULL CHECK(unit IN ('課時','小時','次','期')),
        qty numeric(12,3) NOT NULL CHECK(qty > 0),
        amount numeric(14,2) NOT NULL CHECK(amount > 0),
        note text NOT NULL,
        operator text NOT NULL,
        created timestamptz NOT NULL DEFAULT clock_timestamp()
    );
    CREATE TABLE IF NOT EXISTS finance_refund (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        account bigint NOT NULL REFERENCES finance_contract,
        qty numeric(12,3) NOT NULL CHECK(qty >= 0),
        amount numeric(14,2) NOT NULL CHECK(amount > 0),
        note text NOT NULL,
        applicant bigint NOT NULL,
        operator text NOT NULL,
        created timestamptz NOT NULL DEFAULT clock_timestamp(),
        status text NOT NULL DEFAULT 'pending'
            CHECK(status IN ('pending','approved','rejected','paid','reversed')),
        reviewer text, reviewed_at timestamptz, decision text
    );
    CREATE INDEX IF NOT EXISTS finance_hold ON finance_refund(account,status);
    CREATE TABLE IF NOT EXISTS finance_entry (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        kind text NOT NULL CHECK(kind IN ('receipt','usage','pay','refund')),
        account bigint REFERENCES finance_contract,
        lesson_id bigint REFERENCES lesson,
        person text NOT NULL,
        qty numeric(12,3) NOT NULL,
        amount numeric(14,2) NOT NULL,
        proof text UNIQUE,
        note text NOT NULL,
        refund_id bigint UNIQUE REFERENCES finance_refund,
        reversal_of bigint UNIQUE REFERENCES finance_entry,
        operator text NOT NULL,
        created timestamptz NOT NULL DEFAULT clock_timestamp(),
        CHECK ((kind = 'pay') = (account IS NULL)),
        CHECK ((kind IN ('usage','pay')) = (lesson_id IS NOT NULL)),
        CHECK ((kind = 'refund' AND reversal_of IS NULL) = (refund_id IS NOT NULL)),
        CHECK ((kind IN ('receipt','refund') AND reversal_of IS NULL) = (proof IS NOT NULL)),
        CHECK ((reversal_of IS NULL AND amount >= 0 AND qty >= 0)
            OR (reversal_of IS NOT NULL AND amount <= 0 AND qty <= 0))
    );
    CREATE INDEX IF NOT EXISTS finance_for_lesson ON finance_entry(lesson_id,person,kind);
    CREATE INDEX IF NOT EXISTS finance_for_contract ON finance_entry(account);
    CREATE INDEX IF NOT EXISTS finance_posted ON finance_entry(created);
    CREATE TABLE IF NOT EXISTS finance_batch (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        teacher text NOT NULL,
        month date NOT NULL,
        operator text NOT NULL,
        note text NOT NULL,
        created timestamptz NOT NULL DEFAULT clock_timestamp()
    );
    CREATE TABLE IF NOT EXISTS finance_settled (
        entry_id bigint PRIMARY KEY REFERENCES finance_entry,
        batch_id bigint NOT NULL REFERENCES finance_batch
    );
    CREATE OR REPLACE VIEW finance_active AS
        SELECT e.* FROM finance_entry e
        WHERE reversal_of IS NULL AND NOT EXISTS
        (SELECT 1 FROM finance_entry r WHERE r.reversal_of=e.id);
    CREATE OR REPLACE VIEW finance_balance AS
        SELECT a.*, s.received, s.credited, s.used, s.consumed, s.returned, s.refunded,
               h.held, h.reserved,
               s.received-s.consumed-s.refunded-h.reserved AS available,
               s.credited-s.used-s.returned-h.held AS remaining
        FROM finance_contract a
        CROSS JOIN LATERAL (
          SELECT coalesce(sum(amount) FILTER(WHERE kind='receipt'),0) received,
                 coalesce(sum(qty) FILTER(WHERE kind='receipt'),0) credited,
                 coalesce(sum(amount) FILTER(WHERE kind='usage'),0) consumed,
                 coalesce(sum(qty) FILTER(WHERE kind='usage'),0) used,
                 coalesce(sum(amount) FILTER(WHERE kind='refund'),0) refunded,
                 coalesce(sum(qty) FILTER(WHERE kind='refund'),0) returned
          FROM finance_entry e WHERE e.account=a.id
        ) s
        CROSS JOIN LATERAL (
          SELECT coalesce(sum(amount),0) reserved, coalesce(sum(qty),0) held
          FROM finance_refund r WHERE r.account=a.id AND r.status IN ('pending','approved')
        ) h;
    """)


def _text(data, key, label, required=True, limit=120):
    raw = data.get(key, "")
    if not isinstance(raw, str) or "\x00" in raw or len(raw.strip()) > limit:
        raise ScheduleError(f"{label}格式錯誤或超過 {limit} 字。")
    if required and not raw.strip():
        raise ScheduleError(f"請填寫{label}。")
    return raw.strip()


def _id(value):
    if type(value) is not int or not 0 < value < 2**63:
        raise ScheduleError("請確認所選的記錄。")
    return value


def _number(data, key, positive=False):
    qty = key == "qty"
    scale, length, label = (3, 9, "數量") if qty else (2, 12, "金額")
    raw = data.get(key)
    if type(raw) not in (str, int) or not re.fullmatch(
            rf"[0-9]{{1,{length}}}(?:\.[0-9]{{1,{scale}}})?", str(raw)):
        raise ScheduleError(f"{label}請填非負數字，最多 {scale} 位小數。")
    result = Decimal(raw)
    if positive and result == 0:
        raise ScheduleError(f"{label}必須大於零。")
    return result


def _month(raw):
    if not isinstance(raw, str) or not re.fullmatch(r"(?:19|20)[0-9]{2}-(?:0[1-9]|1[0-2])", raw):
        raise ScheduleError("月份格式為 YYYY-MM。")
    return date.fromisoformat(raw + "-01")


def _stale(message):
    # Only stale operations require closing the form. Correctable limits and
    # duplicate receipt numbers also return 409 but must preserve the input.
    return ScheduleError(message, 409, [{"kind": "finance_stale"}])


def _one(c, query, args, message="找不到記錄，請重新整理。", *, stale=False):
    row = c.execute(query, args).fetchone()
    if not row:
        if stale:
            raise _stale(message)
        raise ScheduleError(message, 409)
    return row


def _rows(c, query, args=()):
    # No conversion through a JSON float, including for report totals.
    return [{k: format(v, "f") if isinstance(v, Decimal) else v for k, v in r.items()}
            for r in c.execute(query, args)]


def _account(c, account):
    return _one(c, "SELECT * FROM finance_balance WHERE id=%s", (_id(account),), stale=True)


def _check_balance(c, account):
    b = _account(c, account)
    if b["credited"] > b["qty"] or b["received"] > b["amount"]:
        raise ScheduleError("累計收款或入賬數量超過合同上限。", 409)
    if b["remaining"] < 0 or b["available"] < 0:
        raise ScheduleError("可用金額或數量不足，請核對收款、消課和退費預留。", 409)


def _contract(c, data, user):
    code = _text(data, "code", "合同編號")
    student = _text(data, "student", "學生")
    _one(c, "SELECT 1 FROM resource WHERE kind='student' AND name=%s", (student,), "請選擇已登記學生。")
    subject = _text(data, "subject", "科目")
    if subject != "全科":
        _one(c, "SELECT 1 FROM resource WHERE kind='subject' AND name=%s", (subject,), "請選擇已登記科目。")
    unit = _text(data, "unit", "單位")
    if unit not in ("課時", "小時", "次", "期"):
        raise ScheduleError("請選擇計費單位。")
    return _one(c, """INSERT INTO finance_contract(code,student,subject,unit,qty,amount,note,operator)
                   VALUES(%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                (code, student, subject, unit, _number(data, "qty", True), _number(data, "amount", True),
                 _text(data, "note", "備註", False, 500), user["username"]))


def _entry(c, data, user, kind):
    note = _text(data, "note", "核定依據或備註", False, 500)
    lesson_id = proof = refund_id = account = None
    if kind == "refund":
        refund_id = _id(data.get("id"))
        req = _one(c, """UPDATE finance_refund SET status='paid' WHERE id=%s AND status='approved'
                         RETURNING account,qty,amount""", (refund_id,), "此申請未獲批准或已處理。", stale=True)
        account, qty, amount = req["account"], req["qty"], req["amount"]
    else:
        amount = _number(data, "amount", kind == "receipt")
        qty = _number(data, "qty")
        if (not amount or (not qty and kind != "receipt")) and not note:
            raise ScheduleError("金額或核定數量為零時，請填寫原因。")
        if kind != "pay":
            account = _id(data.get("account"))
    if account:
        a = _account(c, account)
        person = a["student"]
    if kind in ("receipt", "refund"):
        proof = _text(data, "proof", "唯一收付款憑證號")
    else:
        lesson_id = _id(data.get("lesson_id"))
        lesson = _one(c, """SELECT t.teacher,l.subject FROM teaching_record t JOIN lesson l ON l.id=t.lesson_id
            WHERE t.lesson_id=%s AND t.status='approved' AND l.cancelled_at IS NULL""",
            (lesson_id,), "須先完成實授與考勤審核。", stale=True)
        if kind == "pay":
            person = lesson["teacher"]
            if not person:
                raise ScheduleError("實授未記錄教師。")
        else:
            if a["subject"] not in ("全科", lesson["subject"]) or person != data.get("student"):
                raise ScheduleError("學生或科目與所選合同不符。")
            _one(c, """SELECT 1 FROM attendance a JOIN lesson_member m USING(lesson_id,student)
                WHERE lesson_id=%s AND student=%s AND m.replaced_by IS NULL
                AND a.status IN ('present','late','absent','leave','early')""",
                (lesson_id, person), "找不到該學生已確認的出勤記錄。", stale=True)
        if c.execute("""SELECT 1 FROM finance_active WHERE kind=%s AND lesson_id=%s
                AND (kind='pay' OR person=%s)""", (kind, lesson_id, person)).fetchone():
            raise _stale("這筆實授已核定，請勿重複入賬。")
    result = _one(c, """INSERT INTO finance_entry
            (kind,account,lesson_id,person,qty,amount,proof,note,refund_id,operator)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
            (kind, account, lesson_id, person, qty, amount, proof, note, refund_id, user["username"]))
    if account:
        _check_balance(c, account)
    return result


def _request(c, data, user):
    a = _account(c, data.get("account"))
    qty = _number(data, "qty")
    amount = _number(data, "amount", True)
    note = _text(data, "note", "退費原因", True, 500)
    # The same form can be resubmitted after a lost response. Check under
    # the shared write lock before creating a second reservation.
    if c.execute("""SELECT 1 FROM finance_refund WHERE account=%s AND qty=%s AND amount=%s
            AND note=%s AND status IN ('pending','approved')""",
            (a["id"], qty, amount, note)).fetchone():
        raise _stale("相同的退費申請已在審核或等待退款，請先核對申請進度。")
    row = _one(c, """INSERT INTO finance_refund(account,qty,amount,note,applicant,operator)
                     VALUES(%s,%s,%s,%s,%s,%s) RETURNING id""",
        (a["id"], qty, amount, note, user["id"], user["username"]))
    _check_balance(c, a["id"])
    return row


def _review(c, data, user, action):
    status = "approved" if action == "approve" else "rejected"
    return _one(c, """UPDATE finance_refund SET status=%s, reviewer=%s, reviewed_at=clock_timestamp(),
        decision=%s WHERE id=%s AND status='pending' AND applicant<>%s RETURNING id""",
        (status, user["username"], _text(data, "note", "審核意見", True, 500),
         _id(data.get("id")), user["id"]), "僅可審核他人提交且仍待審的申請。", stale=True)


def _reverse(c, data, user):
    entry = _one(c, """SELECT e.* FROM finance_active e LEFT JOIN finance_settled s ON e.id=s.entry_id
        WHERE e.id=%s AND s.entry_id IS NULL""", (_id(data.get("id")),),
        "找不到原單，或該筆流水已結算、已沖銷。", stale=True)
    row = _one(c, """INSERT INTO finance_entry(kind,account,lesson_id,person,qty,amount,note,reversal_of,operator)
        SELECT kind,account,lesson_id,person,-qty,-amount,%s,id,%s FROM finance_entry WHERE id=%s
        RETURNING id""", (_text(data, "note", "沖銷原因", True, 500), user["username"], entry["id"]))
    if entry["refund_id"]:
        c.execute("UPDATE finance_refund SET status='reversed' WHERE id=%s", (entry["refund_id"],))
    if entry["account"]:
        _check_balance(c, entry["account"])
    return row


def _settle(c, data, user):
    month, teacher = _month(data.get("month")), _text(data, "teacher", "教師")
    pending = _rows(c, """SELECT e.id FROM teaching_record t JOIN lesson l ON l.id=t.lesson_id
        LEFT JOIN finance_active e ON e.lesson_id=t.lesson_id AND e.kind='pay'
        LEFT JOIN finance_settled s ON s.entry_id=e.id
        WHERE t.teacher=%s AND t.status='approved' AND l.cancelled_at IS NULL
         AND t.actual_start>=%s AND t.actual_start<%s+interval '1 month'
         AND s.entry_id IS NULL ORDER BY e.id""", (teacher, month, month))
    ids = data.get("ids")
    if not isinstance(ids, list) or not ids or sorted(map(_id, ids)) != [p["id"] for p in pending]:
        raise _stale("本月待結課酬清單已變更，請核對該教師的實授與結算批次。")
    batch = _one(c, """INSERT INTO finance_batch(teacher,month,operator,note)
        VALUES(%s,%s,%s,%s) RETURNING id""",
        (teacher, month, user["username"], _text(data, "note", "結算憑據", True, 500)))
    c.execute("INSERT INTO finance_settled SELECT unnest(%s::bigint[]),%s", (ids, batch["id"]))
    return batch


_ACTIONS = {"contract": "建立合同", "receipt": "登記收款", "usage": "核定消課",
            "pay": "核定課酬", "request": "申請退費", "approve": "批准退費",
            "reject": "駁回退費", "refund": "登記退款", "reverse": "沖銷流水", "settle": "結算課酬"}


@router.post("/{action}")
def post(action: str, data: dict):
    if action not in _ACTIONS:
        raise ScheduleError("無此財務操作。", 404)
    if action in ("approve", "reject"):
        require("director")
    elif action in ("request", "contract"):
        require("finance", "academic")
    else:
        require("finance")
    user = actor()
    try:
        with db() as c:
            lock_write(c)
            if action in ("receipt", "usage", "pay", "refund"):
                result = _entry(c, data, user, action)
            elif action in ("approve", "reject"):
                result = _review(c, data, user, action)
            else:
                if action == "contract":
                    from admission_convert import check_contract_code
                    check_contract_code(c, _text(data, "code", "合同編號"))
                handler = {"request": _request, "contract": _contract, "reverse": _reverse, "settle": _settle}
                result = handler[action](c, data, user)
            audit(c, _ACTIONS[action], f"#{result['id']}")
            return result
    except UniqueViolation as exc:
        raise ScheduleError("合同編號、收付款憑證或流水已存在，請核對後再操作。", 409) from exc


@router.get("/board")
def board(month: str):
    user = require("finance", "director", "academic", "teacher")
    start = _month(month)
    teacher = user.get("teacher") if user["role"] == "teacher" else None
    if user["role"] == "teacher" and not teacher:
        raise ScheduleError("此賬號尚未綁定教師。", 403)
    result = {"month": month}
    with db() as c:
        # Keep account, posting and settlement totals on the same snapshot.
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        if not teacher:
            result["accounts"] = _rows(c, "SELECT * FROM finance_balance ORDER BY id DESC")
            result["refunds"] = _rows(c, """SELECT r.*,a.code,a.student,a.unit,e.id AS entry_id
                FROM finance_refund r JOIN finance_contract a ON r.account=a.id
                LEFT JOIN finance_entry e ON e.refund_id=r.id ORDER BY r.id DESC""")
            if user["role"] == "academic":
                return result
            result["usage"] = _rows(c, """SELECT t.lesson_id,t.teacher,t.actual_start,t.minutes,
                l.class_name,l.subject,l.kind,a.student,a.status,e.id,e.qty,e.amount,e.note,f.code,f.unit
                FROM teaching_record t JOIN lesson l ON l.id=t.lesson_id
                JOIN attendance a ON a.lesson_id=t.lesson_id
                JOIN lesson_member m ON m.lesson_id=a.lesson_id AND m.student=a.student
                LEFT JOIN finance_active e ON e.lesson_id=t.lesson_id AND e.kind='usage' AND e.person=a.student
                LEFT JOIN finance_contract f ON e.account=f.id
                WHERE t.status='approved' AND l.cancelled_at IS NULL AND m.replaced_by IS NULL
                AND a.status<>'pending' AND t.actual_start>=%s AND t.actual_start<%s+interval '1 month'
                ORDER BY t.actual_start,t.lesson_id,a.student""", (start, start))
            result["ledger"] = _rows(c, """SELECT e.*,f.code,f.unit,t.actual_start,r.id AS reversed_by,s.batch_id
                FROM finance_entry e LEFT JOIN finance_contract f ON e.account=f.id
                LEFT JOIN teaching_record t ON t.lesson_id=e.lesson_id
                LEFT JOIN finance_entry r ON r.reversal_of=e.id
                LEFT JOIN finance_settled s ON s.entry_id=e.id
                WHERE e.created>=%s AND e.created<%s+interval '1 month' ORDER BY e.id DESC""", (start, start))
            result["total"] = _rows(c, """SELECT
                coalesce(sum(amount) FILTER (WHERE kind='receipt'),0) received,
                coalesce(sum(amount) FILTER (WHERE kind='refund'),0) refunded,
                coalesce(sum(amount) FILTER (WHERE kind='usage'),0) consumed,
                coalesce(sum(amount) FILTER (WHERE kind='pay'),0) remuneration
                FROM finance_entry WHERE created>=%s AND created<%s+interval '1 month'""", (start, start))[0]
        result["pay"] = _rows(c, """SELECT t.lesson_id,t.teacher,t.actual_start,t.minutes,l.subject,
            l.class_name,l.kind,e.id,e.qty,e.amount,e.note,s.batch_id
            FROM teaching_record t JOIN lesson l ON l.id=t.lesson_id
            LEFT JOIN finance_active e ON e.lesson_id=t.lesson_id AND e.kind='pay'
            LEFT JOIN finance_settled s ON s.entry_id=e.id
            WHERE t.status='approved' AND l.cancelled_at IS NULL AND t.actual_start>=%s
            AND t.actual_start<%s+interval '1 month' AND (%s::text IS NULL OR t.teacher=%s)
            ORDER BY t.teacher,t.actual_start,t.lesson_id""", (start, start, teacher, teacher))
        result["batches"] = _rows(c, """SELECT b.id,b.teacher,b.created,count(*) AS count,
            sum(e.qty) AS qty,sum(e.amount) AS amount,
            CASE WHEN %s::text IS NULL THEN b.note END AS note
            FROM finance_batch b JOIN finance_settled s ON s.batch_id=b.id
            JOIN finance_entry e ON s.entry_id=e.id
            WHERE b.month=%s AND (%s::text IS NULL OR b.teacher=%s)
            GROUP BY b.id ORDER BY b.id DESC""", (teacher, start, teacher, teacher))
    return result
