"""Class exams. Freeze roster and marking instructions, keep every approved revision."""
import base64
import io
import re
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from zipfile import ZipFile

from fastapi import APIRouter
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from psycopg.types.json import Jsonb

from core import db, audit, actor, require, lock_write
from engine import ScheduleError, _text

router = APIRouter(prefix="/api/grades")
READERS = ("academic", "director", "mentor", "teacher")
STAFF = ("academic", "director", "admin")
SCORE = re.compile(r"([0-9]{1,4}(?:\.[0-9]{1,2})?)(?:\s*[A-Ea-e][+-]?)?\s*[↑↓↗↘]?")


def init(c):
    c.execute("""
        CREATE TABLE IF NOT EXISTS grade_exam (
          id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          name text NOT NULL, class_name text NOT NULL, day date NOT NULL,
          students text[] NOT NULL, items jsonb NOT NULL, ranking text NOT NULL,
          scores jsonb NOT NULL DEFAULT '{}',
          state text NOT NULL DEFAULT 'draft' CHECK(state IN ('draft','review','published')),
          revision integer NOT NULL DEFAULT 1, version integer NOT NULL DEFAULT 1,
          reason text NOT NULL DEFAULT '', approved_by text NOT NULL DEFAULT '',
          UNIQUE(class_name,day,name)
        );
        CREATE TABLE IF NOT EXISTS grade_release (
          exam_id bigint NOT NULL REFERENCES grade_exam(id),
          version integer NOT NULL, snapshot jsonb NOT NULL,
          approved_at timestamptz NOT NULL DEFAULT now(),
          PRIMARY KEY(exam_id,version)
        )
    """)


def _assigned(c):
    return {(r["class_name"], r["subject"], r["teacher"]) for r in c.execute("""
        SELECT DISTINCT class_name, subject, teacher FROM lesson
        WHERE published AND cancelled_at IS NULL AND teacher<>'' AND class_name<>''
          AND kind NOT IN ('個別調課','一對一','一對二','一對三')
    """)}


def _visible(exam, user, assignments):
    role = user["role"]
    if role in STAFF:
        return exam["items"]
    if role == "mentor" and user.get("group") == exam["class_name"] and exam["state"] == "published":
        return exam["items"]
    if role == "teacher" and user.get("teacher"):
        return [x for x in exam["items"] if x["teacher"] == user["teacher"]
                and (exam["class_name"], x["subject"], x["teacher"]) in assignments]
    return []


def _meta(exam):
    return {key: exam[key] for key in ("id", "name", "class_name", "day", "state", "version", "revision")}


def _current(c, exam_id, version=None, expected=None):
    user = actor()
    if not 0 < exam_id < 2**63 or (version is not None and not 0 < version < 2**31):
        raise ScheduleError("考試或版本編號錯誤。")
    if version is not None or user["role"] == "mentor":
        r = c.execute("""
            SELECT snapshot FROM grade_release WHERE exam_id=%s AND (%s::int IS NULL OR version=%s)
            ORDER BY version DESC LIMIT 1
        """, (exam_id, version, version)).fetchone()
        exam = r and r["snapshot"]
    else:
        exam = c.execute("SELECT * FROM grade_exam WHERE id=%s", (exam_id,)).fetchone()
    items = _visible(exam, user, _assigned(c) if user["role"] == "teacher" else set()) if exam else []
    if not items:
        raise ScheduleError("沒有此考試或無權查看。", 404)
    if expected is not None:
        if type(expected.get("revision")) is not int or expected["revision"] != exam["revision"]:
            raise ScheduleError("資料已有更新，請重新載入後再操作。", 409)
        if exam["state"] != "draft" and expected.get("action") not in ("approve", "return", "reopen"):
            raise ScheduleError("只有草稿可修改。", 409)
    return exam, items


@router.get("")
def index():
    require(*READERS)
    user = actor()
    with db() as c:
        assigned = _assigned(c) if user["role"] in ("admin", "academic", "teacher") else set()
        if user["role"] == "mentor":
            exams = (r["snapshot"] for r in c.execute("""
                SELECT DISTINCT ON (exam_id) snapshot FROM grade_release
                WHERE snapshot->>'class_name'=%s ORDER BY exam_id,version DESC
            """, (user.get("group"),)))
        else:
            exams = c.execute("""
                SELECT id,name,class_name,day::text AS day,state,version,revision,items FROM grade_exam
            """)
        rows = [_meta(e) for e in exams if _visible(e, user, assigned)]
        rows.sort(key=lambda r: (r["day"], r["id"]), reverse=True)
        return {"exams": rows, "assignments": sorted(assigned) if user["role"] in ("admin", "academic") else []}


def _positive(value, limit, digits, label):
    if not re.fullmatch(r"[0-9]{1,4}(?:\.[0-9]{1," + str(digits) + "})?", str(value)):
        raise ScheduleError(f"{label}應為正數，最多 {digits} 位小數。")
    n = Decimal(str(value))
    if not 0 < n <= limit:
        raise ScheduleError(f"{label}須大於 0 且不超過 {limit}。")
    return format(n.normalize(), "f")


def _instructions(c, group, data):
    assigned = _assigned(c)
    values = data.get("items")
    if not isinstance(values, list) or not 1 <= len(values) <= 30:
        raise ScheduleError("每場考試可設定 1 至 30 個分項。")
    items = []
    for v in values:
        if not isinstance(v, dict):
            raise ScheduleError("計分項格式錯誤。")
        subject = _text(v.get("subject"), "科目", required=True)
        label = _text(v.get("label"), "分項名稱", 40, required=True)
        teacher = _text(v.get("teacher"), "授課教師")
        if teacher and (group, subject, teacher) not in assigned:
            raise ScheduleError(f"{label} 的教師沒有該班該科已發布的有效班課。")
        if any(i["label"] == label for i in items):
            raise ScheduleError("分項名稱不可重複，請區分筆試、聽力等欄位。")
        factor = _positive(v.get("factor"), 100, 4, "折算係數")
        mode = v.get("mode")
        if mode not in ("raw", "scaled") or (mode == "scaled" and factor != "1"):
            raise ScheduleError("請選擇原始分或已折算分，已折算分的係數須為 1。")
        items.append({"id": str(len(items)+1), "subject": subject, "teacher": teacher, "label": label,
                      "maximum": _positive(v.get("maximum"), 9999, 2, "錄入滿分"),
                      "factor": factor, "mode": mode, "a": v.get("a") is True, "b": v.get("b") is True})
    if data.get("ranking") not in ("none", "competition", "dense"):
        raise ScheduleError("請選擇排名方式。")
    if data["ranking"] != "none" and not any(x["a"] or x["b"] for x in items):
        raise ScheduleError("啟用排名之前，請明確選擇計入 A 或 B 的分項。")
    return items


@router.post("")
def create(data: dict):
    require("academic")
    group = _text(data.get("class_name"), "班級", required=True)
    name = _text(data.get("name"), "考試名稱", 60, required=True)
    try:
        day = date.fromisoformat(data.get("day"))
    except (ValueError, TypeError) as exc:
        raise ScheduleError("請填寫考試日期。") from exc
    with db() as c:
        lock_write(c)
        roster = c.execute("SELECT students FROM home_group WHERE class_name=%s", (group,)).fetchone()
        if not roster or not roster["students"]:
            raise ScheduleError("請先在基礎資料維護該班的學生名單。")
        items = _instructions(c, group, data)
        exam = c.execute("""
            INSERT INTO grade_exam(name,class_name,day,students,items,ranking)
            VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING *
        """, (name, group, day, roster["students"], Jsonb(items), data["ranking"])).fetchone()
        if not exam:
            raise ScheduleError("同班同日已有同名考試。", 409)
        audit(c, "建立考試", f"#{exam['id']} {group} {name}，{len(items)} 項")
        return _meta(exam)


def _parse(value, item, student):
    raw = str(value).strip() if value is not None else ""
    if raw in ("", "缺考"):
        return raw, None
    match = SCORE.fullmatch(raw) if len(raw) <= 30 else None
    if not match or Decimal(match[1]) > Decimal(item["maximum"]):
        raise ScheduleError(f"「{student}」{item['label']} 請填 0 至 {item['maximum']} 的分數"
                            "（最多兩位小數）或缺考。倍率與成績請分開填寫。")
    return raw, Decimal(match[1]) * Decimal(item["factor"])


def _round(value):
    return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _summary(exam, items):
    rows = []
    for student in exam["students"]:
        saved = exam["scores"].get(student, {})
        values = {i["id"]: saved.get(i["id"], "") for i in items}
        rows.append({"student": student, "values": values,
                     "missing": sum(1 for v in values.values() if not v)})
    totals = []
    if actor()["role"] != "teacher":
        for key in ("a", "b"):
            fields = [x for x in items if x[key]]
            if not fields:
                continue
            maximum = sum(Decimal(x["maximum"]) * Decimal(x["factor"]) for x in fields)
            totals.append({"key": key, "maximum": _round(maximum)})
            for row in rows:
                points = [_parse(row["values"][x["id"]], x, row["student"])[1] for x in fields]
                row[key] = None if None in points else _round(sum(points))
            if exam["ranking"] == "none":
                continue
            ordered = sorted((row for row in rows if row[key] is not None),
                             key=lambda row: row[key], reverse=True)
            rank, previous = 0, None
            for position, row in enumerate(ordered, 1):
                if row[key] != previous:
                    rank = position if exam["ranking"] == "competition" else rank+1
                row[key + "_rank"] = rank
                previous = row[key]
    return rows, totals


def _detail(c, exam, items, historical=False):
    rows, totals = _summary(exam, items)
    role = actor()["role"]
    editable = exam["state"] == "draft" and role in ("admin", "academic", "teacher") and not historical
    versions = []
    if role in STAFF:
        versions = c.execute("""
            SELECT version,to_char(approved_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI') AS at,
                snapshot->>'approved_by' AS approver
            FROM grade_release WHERE exam_id=%s ORDER BY version DESC
        """, (exam["id"],)).fetchall()
    return dict(**_meta(exam), items=items, rows=rows, totals=totals, editable=editable,
                ranking=exam["ranking"] if role != "teacher" else "none",
                reason=exam["reason"] if role in STAFF else "", approved_by=exam["approved_by"],
                versions=versions, historical=historical)


@router.get("/trend")
def trend(student: str, class_name: str):
    require(*READERS)
    name = _text(student, "學生", required=True)
    user = actor()
    result = []
    with db() as c:
        assigned = _assigned(c) if user["role"] == "teacher" else set()
        snapshots = c.execute("""
            SELECT DISTINCT ON (exam_id) snapshot FROM grade_release
            WHERE snapshot->>'class_name'=%s ORDER BY exam_id,version DESC
        """, (class_name,))
        for record in snapshots:
            exam = record["snapshot"]
            items = _visible(exam, user, assigned)
            if not items or name not in exam["students"]:
                continue
            rows, totals = _summary(exam, items)
            row = next(r for r in rows if r["student"] == name)
            fields = []
            for item in items:
                raw, num = _parse(row["values"][item["id"]], item, name)
                fields.append({"label": item["label"], "subject": item["subject"], "raw": raw,
                               "maximum": item["maximum"], "mode": item["mode"],
                               "factor": item["factor"], "value": _round(num) if num is not None else None})
            for total in totals:
                key = total["key"]
                labels = [f"{i['label']} × {i['factor']}" for i in items if i[key]]
                fields.append({"label": f"{key.upper()} 總分", "subject": "、".join(labels),
                               "value": row[key], "maximum": total["maximum"], "mode": "total",
                               "rank": row.get(key+"_rank")})
            result.append(dict(**_meta(exam), fields=fields))
    result.sort(key=lambda r: (r["day"], r["id"]))
    return {"history": result}


@router.get("/{exam_id}")
def detail(exam_id: int, version: int | None = None):
    require(*READERS)
    if version is not None:
        require("academic", "director")
    with db() as c:
        return _detail(c, *_current(c, exam_id, version), historical=version is not None)


def _merge(exam, items, rows):
    if not isinstance(rows, list) or not rows or len(rows) > len(exam["students"]):
        raise ScheduleError("請檢查成績列數。")
    allowed = {item["id"]: item for item in items}
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("values"), dict):
            raise ScheduleError("請檢查成績資料格式。")
        name = _text(row.get("student"), "學生", required=True)
        if name not in exam["students"] or name in seen:
            raise ScheduleError(f"「{name}」不在考試名單中或重複出現。")
        seen.add(name)
        for key, value in row["values"].items():
            if key not in allowed:
                raise ScheduleError("您沒有此分項的錄入權限。", 403)
            raw, _ = _parse(value, allowed[key], name)
            exam["scores"].setdefault(name, {})[key] = raw


def _draft(c, exam_id, data):
    exam, items = _current(c, exam_id, expected=data)
    if exam["state"] != "draft":
        raise ScheduleError("只有草稿可修改。", 409)
    return exam, items


@router.post("/{exam_id}/save")
def save(exam_id: int, data: dict):
    require("academic", "teacher")
    with db() as c:
        lock_write(c)
        exam, items = _draft(c, exam_id, data)
        _merge(exam, items, data.get("rows"))
        c.execute("UPDATE grade_exam SET scores=%s,revision=revision+1 WHERE id=%s",
                  (Jsonb(exam["scores"]), exam_id))
        exam["revision"] += 1
        audit(c, "儲存成績", f"#{exam_id} 第 {exam['version']} 版，{len(data['rows'])} 名學生")
        return _detail(c, exam, items)


# Draft edits to assignments and scoring policy may retain marks, never relabel existing marks.
@router.post("/{exam_id}/rules")
def rules(exam_id: int, data: dict):
    require("academic")
    with db() as c:
        lock_write(c)
        exam, _ = _draft(c, exam_id, data)
        items = _instructions(c, exam["class_name"], data)
        if any(any(row.values()) for row in exam["scores"].values()) or exam["version"] > 1:
            def labels(fields):
                return [(x["subject"], x["label"]) for x in fields]
            if labels(exam["items"]) != labels(items):
                raise ScheduleError("錄入或發布後不可改動科目及欄位順序，請建立另一場考試。")
            for name, values in exam["scores"].items():
                for item in items:
                    _parse(values.get(item["id"]), item, name)
        else:
            exam["scores"] = {}
        c.execute("""UPDATE grade_exam SET items=%s,ranking=%s,scores=%s,revision=revision+1
                     WHERE id=%s""", (Jsonb(items), data["ranking"], Jsonb(exam["scores"]), exam_id))
        audit(c, "更新計分規則", f"#{exam_id} 第 {exam['version']} 版")
        return _detail(c, *_current(c, exam_id))


ACTIONS = {
    "submit": ("draft", "review", "academic", "提交成績"),
    "approve": ("review", "published", "director", "核准發布"),
    "return": ("review", "draft", "director", "退回修正"),
    "reopen": ("published", "draft", "academic", "開啟修訂"),
}


@router.post("/{exam_id}/action")
def action(exam_id: int, data: dict):
    code = data.get("action")
    if not isinstance(code, str) or code not in ACTIONS:
        raise ScheduleError("未知操作。")
    old, new, role, label = ACTIONS[code]
    require(role)
    reason = _text(data.get("reason"), "原因", 200, required=code in ("return", "reopen"))
    with db() as c:
        lock_write(c)
        exam, items = _current(c, exam_id, expected=data)
        if exam["state"] != old:
            raise ScheduleError("考試狀態已改變，請重新載入。", 409)
        if code in ("submit", "approve"):
            missing = sum(r["missing"] for r in _summary(exam, items)[0])
            if missing:
                raise ScheduleError(f"尚有 {missing} 格未錄入，缺席請明確填寫「缺考」。")
        approved = actor()["display_name"] if code == "approve" else ""
        exam = c.execute("""
            UPDATE grade_exam SET state=%s,version=version+%s,revision=revision+1,reason=%s,approved_by=%s
            WHERE id=%s RETURNING *
        """, (new, int(code == "reopen"), reason or exam["reason"], approved, exam_id)).fetchone()
        if code == "approve":
            snapshot = dict(exam, day=exam["day"].isoformat())
            c.execute("INSERT INTO grade_release(exam_id,version,snapshot) VALUES(%s,%s,%s)",
                      (exam_id, exam["version"], Jsonb(snapshot)))
        audit(c, label, f"#{exam_id} 第 {exam['version']} 版 {reason}".strip())
        return _detail(c, exam, items)


def _title(exam, items):
    keys = ",".join(x["id"] for x in items)
    return (f"#{exam['id']} v{exam['version']}.{exam['revision']} [{keys}] "
            f"{exam['day']}  {exam['class_name']} · {exam['name']}")


def _header(items):
    return ["學生"] + [item["label"] for item in items]


def _append(ws, values):
    ws.append(values)
    for cell in ws[ws.max_row]:
        # Names or labels beginning with '=' are always literal text.
        if isinstance(cell.value, str):
            cell.data_type = "s"


def _style(ws):
    ws.freeze_panes = "B3"
    for i, cell in enumerate(ws[2], 1):
        ws.column_dimensions[get_column_letter(i)].width = min(50, max(18, len(str(cell.value))*2+5))
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="3157AC")
    ws["A1"].font = Font(bold=True, color="254476", size=13)
    ws.row_dimensions[1].height = 25
    ws.row_dimensions[2].height = 22


@router.get("/{exam_id}/export")
def export(exam_id: int, template: bool = False, version: int | None = None):
    require(*READERS)
    if version is not None:
        require("academic", "director")
    with db() as c:
        exam, items = _current(c, exam_id, version)
        detail = _detail(c, exam, items, historical=version is not None)
        if template and not detail["editable"]:
            raise ScheduleError("只有草稿可下載空白模板。", 403)
        book = Workbook()
        ws = book.active
        ws.title = "成績"
        title = _title(exam, items)
        _append(ws, [title])
        _append(ws, _header(items))
        for row in detail["rows"]:
            values = [row["values"][i["id"]] for i in items]
            values = [float(v) if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", v) else v for v in values]
            _append(ws, [row["student"]] + ([""]*len(items) if template else values))
        _style(ws)
        rules_ws = book.create_sheet("計分說明")
        _append(rules_ws, ["只在「成績」表填寫分數或缺考，請勿改動標題、欄位、學生姓名或使用公式。"])
        _append(rules_ws, ["分項", "科目", "錄入滿分", "分制", "折算係數", "計入 A", "計入 B"])
        for item in items:
            _append(rules_ws, [item["label"], item["subject"], float(item["maximum"]),
                              "原始分" if item["mode"] == "raw" else "已折算分", float(item["factor"]),
                              "是" if item["a"] else "否", "是" if item["b"] else "否"])
        _style(rules_ws)
        if detail["totals"] and not template:
            summary = book.create_sheet("班級彙總")
            _append(summary, [title + (" 已發布" if exam["state"] == "published" else " 試算，未發布")])
            cols = {"student": "學生"}
            for total in detail["totals"]:
                k = total["key"]
                cols[k] = f"{k.upper()} 總分／{total['maximum']}"
                if detail["ranking"] != "none":
                    cols[k + "_rank"] = k.upper() + " 班排名"
            _append(summary, list(cols.values()))
            for row in detail["rows"]:
                _append(summary, [row.get(k) for k in cols])
            _style(summary)
        buf = io.BytesIO()
        book.save(buf)
        audit(c, "下載成績模板" if template else "匯出成績", f"#{exam_id} 第 {exam['version']} 版")
        return {"file": base64.b64encode(buf.getvalue()).decode("ascii")}


def _read_xlsx(encoded, exam, items):
    if not isinstance(encoded, str) or len(encoded) > 4_000_000:
        raise ScheduleError("請選擇小於 3 MB 的 .xlsx 檔。")
    try:
        buf = io.BytesIO(base64.b64decode(encoded, validate=True))
        with ZipFile(buf) as z:
            files = z.infolist()
            if (len(files) > 100 or sum(f.file_size for f in files) > 10_000_000
                    or any(f.filename.lower().endswith(".bin") for f in files)):
                raise ScheduleError("試算表過大或含巨集，請使用本場模板。")
        book = load_workbook(buf, read_only=True, data_only=False, keep_links=False)
        try:
            if "成績" not in book.sheetnames:
                raise ScheduleError("找不到「成績」分頁，請下載本場模板。")
            sheet = book["成績"]
            columns = len(items)+1
            count = len(exam["students"])+2
            if (sheet.max_row or 0) > count or (sheet.max_column or 0) > columns:
                raise ScheduleError("請勿在模板增加欄位或學生。")
            sheet.reset_dimensions()
            rows = []
            for index, cells in enumerate(sheet.iter_rows(), 1):
                if index > count or len(cells) > columns:
                    raise ScheduleError("模板大小不符。")
                if any(cell.data_type in ("f", "e") for cell in cells):
                    raise ScheduleError(f"第 {index} 列含公式或錯誤值，請貼上為值。")
                vals = [cell.value for cell in cells] + [None]*(columns-len(cells))
                if index == 1:
                    if vals[0] != _title(exam, items):
                        raise ScheduleError("模板版本或授權欄位不符，請重新下載最新模板。")
                elif index == 2:
                    if vals != _header(items):
                        raise ScheduleError("模板欄名或順序不符。")
                else:
                    # Empty cells preserve existing marks, including other teachers' work.
                    rows.append({"student": vals[0],
                                 "values": {x["id"]: v for x, v in zip(items, vals[1:]) if v is not None}})
            if len(rows) != len(exam["students"]):
                raise ScheduleError("模板學生人數不符，請保留完整名單。")
            return rows
        finally:
            book.close()
    except ScheduleError:
        raise
    except Exception as exc:
        raise ScheduleError("無法讀取此檔案，請使用未加密的本場 .xlsx 模板。") from exc


@router.post("/{exam_id}/import")
def preview(exam_id: int, data: dict):
    require("academic", "teacher")
    with db() as c:
        exam, items = _draft(c, exam_id, data)
        _merge(exam, items, _read_xlsx(data.get("file"), exam, items))
        return _detail(c, exam, items)

