"""Read the three school workbooks. Never execute formulas, save files or read linked data.

The letter + page ordinal identifies the original layout, not a person's name.
Only the A02 base week and visible, in-year B grade schedules are candidates.
Teacher and personal snapshots are strictly read-only cross-checks.
"""

from dataclasses import dataclass
from pathlib import Path
import posixpath
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile


FILES = {
    "A": ("2025年初三复读班课程表.xlsx", 10),
    "B": ("2026年春季课程表.xlsx", 39),
    "C": ("26届复读班成绩(3).xlsx", 3),
}
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
DAYS = {"周" + day: n for n, day in enumerate("一二三四五六日", 1)}
SUBJECTS = {
    "语文": "語文", "英语": "英語", "数学": "數學", "物理": "物理", "化学": "化學",
    "政治": "政治", "地理": "地理", "历史": "歷史", "生物": "生物", "自习": "自習",
    "日语": "日語", "奥数": "奧數", "体育": "體育", "科学": "科學",
}
GRADES = {1: "小一", 3: "小三", 4: "小四", 5: "小五", 6: "小六", 9: "初二", 11: "初三", 13: "高一"}
A_NAMES = ["新版常規週", "原班常規週", "個人調整", "歷史班表", "歷史 B 班",
           "五一特別週", "寒假週六考試", "考試時段", "一模考試", "二模考試"]


@dataclass
class Sheet:
    code: str
    name: str
    cells: dict
    hidden: list
    merges: list
    formulas: int
    rows: int
    visible: bool

    def get(self, addr):
        return self.cells.get(addr, "")


def _text(node):
    return "".join(e.text or "" for e in node.iter(NS + "t")).strip()


def _sheets(folder, prefix):
    filename, expected = FILES[prefix]
    with ZipFile(Path(folder) / filename) as book:
        if sum(item.file_size for item in book.infolist()) > 50_000_000:
            raise ValueError(f"{prefix} 工作簿超出此版匯入器的處理大小")
        wb = ET.fromstring(book.read("xl/workbook.xml"))
        relations = ET.fromstring(book.read("xl/_rels/workbook.xml.rels"))
        rel = {r.get("Id"): r.get("Target") for r in relations if r.get("TargetMode") != "External"}
        sheets = wb.find(NS + "sheets")
        if sheets is None or len(sheets) != expected:
            raise ValueError(f"{prefix} 工作表數量異動，先覆核匯入版型")
        ss = []
        if "xl/sharedStrings.xml" in book.namelist():
            ss = [_text(n) for n in ET.fromstring(book.read("xl/sharedStrings.xml")).iter(NS + "si")]
        for i, entry in enumerate(sheets, 1):
            part = posixpath.normpath(posixpath.join("xl", rel[entry.attrib[REL]])).lstrip("/")
            if not part.startswith("xl/worksheets/"):
                raise ValueError("工作表關聯不正確")
            data = ET.fromstring(book.read(part))
            cells = {}
            formulas = 0
            for c in data.iter(NS + "c"):
                value = c.findtext(NS + "v")
                if c.get("t") == "s" and value is not None:
                    value = ss[int(value)]
                if c.get("t") == "inlineStr":
                    value = _text(c)
                # Includes followers of shared formulas with empty <f/> content.
                if c.find(NS + "f") is not None:
                    formulas += 1
                if value:
                    cells[c.attrib["r"]] = value.strip()
            rows = list(data.iter(NS + "row"))
            hidden = [int(r.get("r")) for r in rows if r.get("hidden") in {"true", "1"}]
            merged = [r.get("ref") for r in data.iter(NS + "mergeCell")]
            yield Sheet(f"{prefix}{i:02}", entry.get("name").strip(), cells, hidden, merged,
                        formulas, max((int(r.get("r")) for r in rows), default=0),
                        entry.get("state", "visible") == "visible")


def _slot(raw):
    match = re.fullmatch(r"\s*(\d{1,2})[:：](\d\d)\s*[-—－~～]\s*(\d{1,2})[:：](\d\d)\s*", raw)
    if not match:
        return None
    h, m, hh, mm = map(int, match.groups())
    if max(h, hh) > 23 or max(m, mm) > 59 or (h, m) >= (hh, mm):
        return None
    return f"{h:02d}:{m:02d}", f"{hh:02d}:{mm:02d}"


def _mins(t):
    h, m = t.split(":")
    return int(h) * 60 + int(m)


def _subject(value):
    # Never pass the text of a student schedule cell to the UI.
    return next((v for key, v in SUBJECTS.items() if key in value), "")


def _category(s):
    n = int(s.code[1:])
    if s.code.startswith("A"):
        return A_NAMES[n-1], ("基礎週模板" if n == 2 else "與 A02 逐格比對" if n == 3
                             else "考試安排，未匯成常規課" if n > 6 else "其他版本，未採用")
    if s.code.startswith("C"):
        year = re.search(r"(\d{2})届", s.get("A1"))
        return "成績表", (year[1] + " 屆" if year else "待核屆別") + "，僅盤點結構，沒有匯入成績"
    if n <= 14:
        return "年級課表", (GRADES[n] + "春季候選課次" if n in GRADES else "假期或其他版本，未採用")
    return ("教師課表", "唯讀對照，不重建課次") if n <= 28 else ("個人課表", "匿名對照，不重建課次")


def _teacher(s):
    # Use teacher worksheet title only. Do not infer a teacher from a student title.
    return re.sub(r"\s*\(\d+\)$", "", s.name).strip().replace("老师", "老師")


def _reference(s, teacher=""):
    """Teacher tab: common time down B. Personal tab: time above each subject."""
    n = int(s.code[1:])
    top = 3 if n <= 30 or n in (35, 36) else 2
    for col in "ABCDEFGHIJK":
        day = DAYS.get(s.get(f"{col}{top}"))
        if not day:
            continue
        adjacent = chr(ord(col) + 1)
        for r in range(top + 1, min(s.rows, 32) + 1):
            if r in s.hidden:
                continue
            addr = f"{col}{r}"
            value = s.get(addr)
            if not value or _slot(value):
                continue
            times = _slot(s.get(f"B{r}")) if n <= 30 else _slot(s.get(f"{col}{r-1}"))
            if not times:
                continue
            if n <= 30 and r + 1 not in s.hidden and not _slot(s.get(f"B{r+1}")):
                # Some sheets split class and subject over stacked rows.
                value += " " + s.get(f"{col}{r+1}")
            subject = _subject(value)
            if not subject and "复读班" in value and teacher:
                subject = "復讀班"
            if not subject:
                continue
            room = ""
            if teacher and "教室" in s.get(f"{adjacent}{top}"):
                number = s.get(f"{adjacent}{r}")
                if re.fullmatch(r"[1-9]\d{0,2}", number):
                    room = f"{number} 號教室"
            hint = re.search(r"初[一二三]|高[一二三]|[一二三四五六]年级|复读班", value)
            label = (hint[0].replace("年级", "年級").replace("复读", "復讀") if hint else "") if teacher else "個人課"
            yield dict(day=day, start=times[0], end=times[1], subject=subject,
                       teacher=teacher, room=room, source=f"{s.code}!{addr}", note=label)


def _full_week(base, personal, changes, issues):
    for col in "CDEFGHI":
        day = DAYS[base.get(col + "2")]
        for r in [3,4,5,6,7,8,10,11,12,13,16,17,18,19]:
            if r in base.hidden:
                continue
            # A02 C19:G19 is a merged weekday study period, not a Monday-only period.
            addr = f"{col}{r}"
            merged = r == 19 and col in "DEFG" and "C19:G19" in base.merges
            value = base.get("C19" if merged else addr)
            if not value:
                continue
            source = f"A02!{addr}"
            times = _slot(base.get(f"B{r}"))
            subject = _subject(value)
            if not times or not subject:
                issues.append(dict(source=source, reason="時間或科目格式不明，未建立"))
                continue
            kind = ("早讀" if r == 3 else "自習" if r in {8, 19} or subject == "自習"
                    else "晚輔" if r >= 16 else "班課")
            item = dict(day=day, start=times[0], end=times[1], subject=subject, kind=kind,
                        teacher="", room="", group="初三復讀班", source=source,
                        note="自習按 C19:G19 合併格展開" if r == 19 else
                             "原表標註晚自習" if r >= 16 else "原表標註午自習" if r == 8 else "")
            replacement = personal.get(addr)
            if replacement and replacement != value and personal.visible and r not in personal.hidden:
                if (personal.get(col + "2") == base.get(col + "2")
                        and _slot(personal.get(f"B{r}")) == times and _subject(replacement)):
                    changes.append(dict(item, subject=_subject(replacement), source=f"A03!{addr}",
                                        note=f"個人調課，原班為{subject}"))
                else:
                    issues.append(dict(source=f"A03!{addr}", reason="個人版時段或科目不符，請核實"))
            yield item


def _regular(s, teachers, references, issues):
    n = int(s.code[1:])
    grade = GRADES[n]
    title = s.get("A1")
    expected = grade[1] + "年级" if grade.startswith("小") else grade
    if expected not in title or "2026" not in title or "春季" not in title:
        issues.append(dict(source=s.code + "!A1", reason="頁序、年份或年級改變，未建立課次"))
        return
    groups = {}
    for m in s.merges:
        span = re.fullmatch(r"B(\d+):B(\d+)", m)
        if span and re.fullmatch(r"[A-Z]\d*班", s.get("B" + span[1])):
            for r in range(int(span[1]), int(span[2])+1):
                groups[r] = " " + s.get("B" + span[1]).replace("班", " 班")
    # Grade schedules follow B=time,C=Sat,D=Sun or C=time,D=Sat,E=time,F=Sun.
    time_col = ""
    layout = {}
    for col in "BCDEFG":
        key = s.get(col + "2")
        if key == "时间":
            time_col = col
        elif key in DAYS and time_col:
            layout[col] = (time_col, DAYS[key])
    for row in range(3, s.rows+1):
        if row in s.hidden:
            continue
        for col, (tc, day) in layout.items():
            addr = f"{col}{row}"
            value = s.get(addr)
            if not value or value == "储备":
                continue
            source = f"{s.code}!{addr}"
            slot = _slot(s.get(f"{tc}{row}"))
            subject = _subject(value)
            if not subject or not slot or (groups and row not in groups):
                issues.append(dict(source=source, reason="班別、時間或科目不完整，未建立"))
                continue
            start, end = slot
            group = grade + groups.get(row, " 班")
            teacher, room, note = "", "", ""
            text = re.search(r"[（(](.+?)[）)]", value)
            if text:
                alias = text[1].replace("老师", "").strip()
                candidates = [t for t in teachers if t.startswith(alias)]
                if len(candidates) == 1:
                    teacher = candidates[0]
                    note = "任課簡稱按教師表唯一前綴配對，待核"
                else:
                    note = "教師簡稱不唯一或多人授課，待核"
            if teacher:
                matching = [p for p in references
                            if p["teacher"] == teacher and p["day"] == day and p["start"] == start
                            and p["end"] == end and p["subject"] == subject and p["note"] == grade]
                if len(matching) == 1 and matching[0]["room"]:
                    room = matching[0]["room"]
                    note += "；教室對照 " + matching[0]["source"]
            yield dict(day=day, start=start, end=end, subject=subject, kind="班課",
                       teacher=teacher, room=room, group=group, source=source, note=note)


def _flag(s):
    alerts = []
    def flag(cell, reason):
        alerts.append(dict(source=f"{s.code}!{cell}", reason=reason))
    if s.hidden:
        flag(f"{min(s.hidden)}:{max(s.hidden)}", "隱藏行保留待核，未排入有效名單")
    if not s.visible:
        flag("A1", "整張表已隱藏，僅保留盤點")
    if s.code == "A02":
        if "2026" in s.get("A1"):
            flag("A1", "檔名為 2025，頁內標題為 2026。此處只採用原班週模板")
        if any("休息" in s.get(c+"20") for c in "CDEFGHI"):
            flag("C20:I20", "教師休息只寫上午或下午，未提供準確起止時間，未自動鎖定時段")
    elif s.code == "B02" and "老师" in s.get("A1"):
        flag("A1", "年級頁的標題是教師假期課表，未建立課次")
    elif s.code == "B07" and "初一" in s.name and "初三" in s.get("A1"):
        flag("A1", "表名初一、頁內標題初三，核實後再採用")
    elif s.code == "B10" and any(s.get(c).endswith(("01", "11")) for c in ("C11","C12")):
        flag("C11:C12", "假期課程結束時間疑似自動填滿偏移，未採用")
    elif s.code == "B14" and "2025" in s.get("A1"):
        flag("A1", "2026 春季工作簿含 2025 年標題，未採用")
    elif s.code == "B24" and "." in s.get("E12"):
        flag("E12", "時刻用點號分隔，保留人工核對")
    elif s.code == "B34" and s.get("F2") == s.get("G2") == s.get("H2") == "周五":
        flag("F2:H2", "同頁三欄均為週五，請確認日期與版本")
    return alerts


def parse(folder: str) -> dict:
    """Read fixed-layout workbooks from a trusted local folder into JSON-compatible records."""
    sheets = {s.code: s for prefix in FILES for s in _sheets(folder, prefix)}
    if (not sheets["A02"].visible or "原" not in sheets["A02"].name
            or any(sheets["A02"].get(c+"2") not in DAYS for c in "CDEFGHI")
            or not all("老师" in sheets[f"B{i}"].name for i in range(15,29))):
        raise ValueError("工作表版型或頁序已改變，請先核實")
    result = {k: [] for k in ("sheets","lessons","changes","issues","teachers","rooms","rests","details")}
    issues, details, teachers = result["issues"], result["details"], result["teachers"]
    for code, s in sheets.items():
        category, remark = _category(s)
        issues.extend(_flag(s))
        if code[0] == "B" and s.visible and int(code[1:]) >= 15:
            teacher = _teacher(s) if int(code[1:]) <= 28 else ""
            if teacher and teacher not in teachers:
                teachers.append(teacher)
            records = list(_reference(s, teacher))
            details.extend(records)
            remark += f"。識別 {len(records)} 個可核對時段" if records else "。缺少可直接識別的對應時段"
        if not s.visible:
            remark = "隱藏工作表，未採用"
        result["sheets"].append(dict(code=code, book=FILES[code[0]][0], category=category,
                                     rows=s.rows, hidden=s.hidden, merges=len(s.merges),
                                     formulas=s.formulas, remark=remark))
    # A room number may be visible even when the corresponding subject is blank or unclear.
    numbers = set()
    for i in range(15, 29):
        s = sheets[f"B{i}"]
        if s.visible:
            for addr, value in s.cells.items():
                if ("教室" in s.get(addr[0] + "3") and re.fullmatch(r"[A-Z]\d+", addr)
                        and int(addr[1:]) not in s.hidden and re.fullmatch(r"[1-9]\d{0,2}", value)):
                    numbers.add(int(value))
    result["rooms"] = [f"{number} 號教室" for number in sorted(numbers)]
    result["lessons"].extend(_full_week(sheets["A02"], sheets["A03"], result["changes"], issues))
    for n in GRADES:
        s = sheets[f"B{n:02}"]
        if not s.visible:
            continue
        items = list(_regular(s, teachers, details, issues))
        for i, item in enumerate(items):
            for prior in items[:i]:
                if item["group"] != prior["group"] or item["day"] != prior["day"]:
                    continue
                minutes = _mins(min(item["end"], prior["end"])) - _mins(max(item["start"], prior["start"]))
                if minutes > 0:
                    issues.append(dict(source=prior["source"] + ":" + item["source"].split("!")[1],
                                       reason=f"{item['group']} {prior['subject']} 與 {item['subject']} 重疊 {minutes} 分鐘"))
        result["lessons"].extend(items)
    first = next((d for d in details if d["source"] == "B15!H10"), None)
    second = next((d for d in details if d["source"] == "B21!H10"), None)
    if (first and second and first["room"] and first["room"] == second["room"]
            and first["day"] == second["day"] and first["start"] == second["start"]):
        issues.append(dict(source="B15!H10:I10", reason=f"與 B21!H10:I10 同時使用 {first['room']}，請確認是否合班"))
    return result
