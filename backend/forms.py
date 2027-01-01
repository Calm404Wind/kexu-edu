"""Staged worksheet and paper intake. Only approved salaries may enter payroll drafts."""
import base64
import hashlib
import json
import re
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Request
from fastapi.responses import Response
from psycopg.types.json import Jsonb

import core
import form_files
import payroll
from engine import ScheduleError, _id, _text

router = APIRouter(prefix='/api/forms')


@router.post('/qr')
def paper_link(data:dict, request:Request):
    from io import BytesIO
    from urllib.parse import urlencode
    from finance import _month
    import qrcode
    kind = data.get('kind')
    authorize(kind)
    serial = _text(data.get('serial'),'紙本編號',64,True)
    _month(data.get('month'))
    query = urlencode(dict(tab='paper',serial=serial,kind=kind,month=data['month']))
    url = str(request.base_url) + '#/documents/forms?' + query
    stream = BytesIO()
    qrcode.make(url, box_size=6, border=4).save(stream,format='PNG')
    return {'image':'data:image/png;base64,' + base64.b64encode(stream.getvalue()).decode()}


def field(key, title, *aliases, required=False, number=False):
    return dict(key=key, title=title, aliases=list(aliases), required=required, number=number)


teacher = field('teacher','教師','教師姓名','教師代號','教师','老师','教师姓名','任課教師','姓名','员工姓名','老師',required=True)
units = field('units','課時','课时','課量','總課時','课时数','课时量','課時數','总课时',number=True)
note = field('note','備註','备注','說明','说明','差異原因')
day = field('date','日期','上課日期','考勤日期','收款日期',required=True)
student = field('student','學生代號','学号','學生編號','学生编号','姓名','学生姓名','學生姓名','學生',required=True)
kinds = {
    'salary': ('教師工資表', [
        teacher, field('base','底薪','基本工资','基本工資','基础工资',number=True), units,
        field('pay','課酬','课酬','课时费','課時費','課時工資','课时工资','授课费',number=True),
        field('bonus','獎金','奖金','全勤','全勤獎','全勤奖','绩效奖金',number=True),
        field('allowance','補貼','补贴','津貼','津贴','交通補貼',number=True),
        field('deduction','扣款','扣减','扣減','扣除','扣款合计',number=True),
        field('net','原表實發','實發','实发','实发金额','實發工資','实发工资','實發合計','實發金額',number=True), note]),
    'attendance': ('教師課時與考勤', [
        day, teacher, field('group','班級','班级','班別'),field('subject','科目','学科'),
        field('time','時段','时间','時間','起訖時間','上課時間'), units, field('status','出勤','考勤狀態','考勤'), note]),
    'receipt': ('收費憑證', [
        day,student,field('item','收費項目','项目','項目','收费项目',required=True),
        field('amount','金額','金额','实收','實收',required=True,number=True),
        field('proof','憑證編號','凭证号','收據號','收据号',required=True), note]),
    'grade': ('學生成績', [
        student,field('exam','考試','考次','考试',required=True), field('subject','科目','學科','学科',required=True),
        field('score','分數','分数','得分','成绩','成績',number=True),field('status','狀態','状态','缺考'),note]),
    'general': ('一般登記表', [
        field('date','日期'),field('name','姓名／對象','姓名','名称','名稱','對象','老師','学生姓名',required=True),
        field('item','項目','项目','事項','事项','內容',required=True),field('value','內容／數量','數量','数量','結果','值'),note])
}
financial = {'salary','receipt'}


def init(c):
    c.execute("""
        CREATE TABLE IF NOT EXISTS form_template (
          id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          kind text NOT NULL, title text NOT NULL, mapping jsonb NOT NULL,
          header int NOT NULL, sheet int NOT NULL, UNIQUE(kind,title));
        CREATE TABLE IF NOT EXISTS form_batch (
          id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          title text NOT NULL, kind text NOT NULL, month text NOT NULL,
          source text NOT NULL CHECK(source IN ('excel','manual','paper')),
          serial text NOT NULL, note text NOT NULL, filename text NOT NULL, content bytea,
          fingerprint text NOT NULL, mapping jsonb NOT NULL, header int NOT NULL, sheet int NOT NULL,
          rows jsonb NOT NULL, total text NOT NULL, status text NOT NULL DEFAULT 'draft'
              CHECK(status IN ('draft','review','approved','returned','imported','void')),
          version int NOT NULL DEFAULT 1, operator text NOT NULL, reviewer text NOT NULL DEFAULT '',
          review_note text NOT NULL DEFAULT '', updated timestamptz NOT NULL DEFAULT clock_timestamp(),
          created timestamptz NOT NULL DEFAULT clock_timestamp());
        CREATE INDEX IF NOT EXISTS form_batch_lookup ON form_batch (kind,month,status);
        CREATE UNIQUE INDEX IF NOT EXISTS form_serial ON form_batch(lower(serial))
            WHERE source='paper' AND status<>'void';
        CREATE TABLE IF NOT EXISTS form_event (
          batch_id bigint NOT NULL REFERENCES form_batch, version int NOT NULL,
          action text NOT NULL, operator text NOT NULL, note text NOT NULL,
          created timestamptz NOT NULL DEFAULT clock_timestamp(), PRIMARY KEY(batch_id,version));
    """)


def allowed():
    u = core.require('finance','director','academic')
    return [k for k in kinds if u['role'] != 'academic' or k not in financial]


def authorize(kind):
    if kind not in allowed():
        raise ScheduleError('表格類別不存在或沒有操作權限。',403)


def teachers(c):
    return [r['name'] for r in c.execute("SELECT name FROM resource WHERE kind='teacher' ORDER BY created")]


def layout(data, kind):
    mapping = data.get('mapping') or {}
    keys = {f['key'] for f in kinds[kind][1]}
    header, sheet = data.get('header',1),data.get('sheet',0)
    if (not isinstance(mapping,dict) or type(header) is not int or not 1 <= header <= 1000
            or type(sheet) is not int or not 0 <= sheet < 100):
        raise ScheduleError('請確認表頭行號與工作表。')
    selected = {}
    for key,col in mapping.items():
        if col in (None,'',-1):
            continue
        if key not in keys or type(col) is not int or not 0 <= col < 100:
            raise ScheduleError('請檢查欄位對應。')
        if col in selected.values():
            raise ScheduleError('同一個 Excel 欄位只能對應一個項目。')
        selected[key] = col
    return selected,header,sheet


@router.get('/meta')
def meta():
    visible = allowed()
    with core.db() as c:
        return dict(kinds=[dict(key=k,title=kinds[k][0],fields=kinds[k][1]) for k in visible],
                    teachers=teachers(c), templates=c.execute(
                        'SELECT * FROM form_template WHERE kind=ANY(%s) ORDER BY id DESC',(visible,)).fetchall())


@router.post('/template')
def template(data:dict):
    kind = data.get('kind')
    authorize(kind)
    title = _text(data.get('title'),'模板名稱',100,True)
    m,h,s = layout(data,kind)
    if any(f['required'] and f['key'] not in m for f in kinds[kind][1]):
        raise ScheduleError('請先對應所有必填欄位。')
    with core.db() as c:
        core.lock_write(c)
        row = c.execute("""INSERT INTO form_template(kind,title,mapping,header,sheet) VALUES(%s,%s,%s,%s,%s)
              ON CONFLICT(kind,title) DO UPDATE SET mapping=excluded.mapping,header=excluded.header,
              sheet=excluded.sheet RETURNING id""",(kind,title,Jsonb(m),h,s)).fetchone()
        core.audit(c,'儲存欄位模板',f"模板 #{row['id']}")
        return row


@router.post('/template/delete')
def remove_template(data:dict):
    visible = allowed()
    with core.db() as c:
        core.lock_write(c)
        r = c.execute('DELETE FROM form_template WHERE id=%s AND kind=ANY(%s) RETURNING id',
                      (_id(data.get('id')),visible)).fetchone()
        if not r:
            raise ScheduleError('找不到模板。',404)
        core.audit(c,'刪除欄位模板',f"模板 #{r['id']}")
        return r


@router.get('/sample')
def sample(kind:str):
    authorize(kind)
    return form_files.export_book(kind,kinds[kind][1],[])


@router.post('/parse')
def parse(data:dict):
    allowed()
    return form_files.parse_book(form_files.decode(data.get('file')), data.get('sheet',0))


def normalize_number(text, key):
    value = re.sub(r'^[￥¥]\s*','',text)
    if ',' in value and re.fullmatch(r'\d{1,3}(,\d{3})+(\.\d+)?',value):
        value = value.replace(',','')
    scale = 3 if key == 'units' else 2
    digits = 9 if key=='units' else 12
    if not re.fullmatch(rf'[0-9]{{1,{digits}}}(?:\.[0-9]{{1,{scale}}})?',value):
        raise ValueError
    n = Decimal(value)
    return f'{n:.{scale}f}'


def check(c, data, current=None):
    kind = data.get('kind')
    authorize(kind)
    month = data.get('month','')
    if not isinstance(month,str) or not re.fullmatch(r'(?:19|20)[0-9]{2}-(?:0[1-9]|1[0-2])',month):
        raise ScheduleError('請選擇所屬月份。')
    source = data.get('source')
    if source not in ('excel','manual','paper'):
        raise ScheduleError('請選擇表格來源。')
    serial = _text(data.get('serial'),'紙本編號',64) if source == 'paper' else ''
    raw = data.get('rows')
    if not isinstance(raw,list) or len(raw)>500:
        raise ScheduleError('每批限 500 筆，請拆分後儲存。')
    fields = kinds[kind][1]
    rows, errors, warnings = [], [], []
    names, seen = set(teachers(c)), {}
    total = Decimal(0)

    def alert(i,message,warning=False):
        (warnings if warning else errors).append(dict(row=i,message=message))

    if source == 'paper' and not serial:
        alert(0,'紙本補錄須填唯一紙本編號。')
    for index, item in enumerate(raw,1):
        if not isinstance(item,dict):
            raise ScheduleError('每一列必須使用欄位對應。')
        row = {}
        for f in fields:
            k = f['key']
            value = item.get(k)
            text = str(value) if type(value) in (int,float) else value
            text = _text(text,f"第 {index} 行{f['title']}",500 if k=='note' else 120)
            if re.search(r'[\x01-\x08\x0b\x0c\x0e-\x1f]',text):
                raise ScheduleError('請移除不可顯示的控制字元。')
            row[k] = text
        if not any(row.values()):
            continue
        rows.append(row)
        pos = len(rows)
        before = len(errors)
        for f in fields:
            k, label = f['key'],f['title']
            v = row[k]
            if not v:
                if f['required']:
                    alert(pos,'缺少'+label)
                continue
            if v in ('待核公式','錯誤值'):
                alert(pos,label+'有未核實的 Excel 值，請修正。')
            elif f['number']:
                try:
                    row[k] = normalize_number(v,k)
                except ValueError:
                    alert(pos,label+'須為非負數，課時最多三位小數，其他最多兩位。')
            elif k == 'date':
                try:
                    normalized = date.fromisoformat(v.replace('/','-')).isoformat()
                    row[k] = normalized
                    if normalized[:7] != month:
                        alert(pos,'日期不在所屬月份內。',True)
                except ValueError:
                    alert(pos,'日期應為 YYYY-MM-DD。')
        if row.get('teacher') and row['teacher'] not in names:
            alert(pos,'教師未匹配，請按「基礎資料」中的教師名稱核對。')
        if kind == 'salary':
            identity = row['teacher']
            nums = ('base','pay','bonus','allowance','deduction')
            if not any(row[k] for k in nums):
                alert(pos,'請填寫底薪、課酬或其他工資項目，只有月合計時請先歸檔核對。',True)
            if len(errors)==before:
                calc = sum(Decimal(row[k] or 0) for k in nums[:-1]) - Decimal(row['deduction'] or 0)
                total += calc
                if calc < 0:
                    alert(pos,'試算實發不可為負數。')
                if row['net'] and Decimal(row['net']) != calc:
                    alert(pos,f"試算 {calc:.2f} 與原表實發相差 {calc-Decimal(row['net']):+.2f} 元，請核對。",True)
        elif kind == 'receipt':
            identity = row['proof']
            if len(errors)==before:
                total += Decimal(row['amount'])
        elif kind == 'grade':
            identity = tuple(row[k] for k in ('student','exam','subject'))
            if not row['score'] and not row['status']:
                alert(pos,'分數空白，請核對缺考狀態。',True)
        else:
            identity = tuple(row.values())
        if identity and identity in seen:
            alert(pos,f"與本批第 {seen[identity]} 行重複。")
        seen[identity]=pos
    if not rows:
        alert(0,'請至少填寫一筆資料。')
    if rows:
        others = c.execute("""SELECT id,rows FROM form_batch WHERE kind=%s AND month=%s
            AND status<>'void' AND id<>%s""",(kind,month,current or 0)).fetchall()
        for other in others:
            if other['rows']==rows:
                alert(0,f"與批次 #{other['id']} 的資料完全相同，請勿重複提交。")
            elif kind in ('salary','receipt'):
                key = 'teacher' if kind=='salary' else 'proof'
                previous = {r[key] for r in other['rows']}
                for i,r in enumerate(rows,1):
                    if r[key] and r[key] in previous:
                        alert(i,f"與同月批次 #{other['id']} 的{'教師' if kind=='salary' else '收據編號'}重複，請核對。", kind=='salary')
    return dict(rows=rows,errors=errors,warnings=warnings,total=f'{total:.2f}')


@router.post('/preview')
def preview(data:dict):
    allowed()
    with core.db() as c:
        current = _id(data['id']) if data.get('id') else None
        return check(c,data,current)


SUMMARY = """id,title,kind,month,source,serial,note,filename,total,status,version,
             operator,reviewer,review_note,updated,created,jsonb_array_length(rows) AS count"""


def read(c,bid,version=None):
    record = c.execute(f"""SELECT {SUMMARY},content,header,sheet,mapping,rows,fingerprint
        FROM form_batch WHERE id=%s AND kind=ANY(%s)""",(_id(bid),allowed())).fetchone()
    if not record:
        raise ScheduleError('找不到有權查閱的批次。',404)
    if version is not None and record['version'] != _id(version,'版本'):
        raise ScheduleError('批次已變更，請重新整理後再操作。',409)
    return record


def detail(c,bid):
    data = read(c,bid)
    raw = data.pop('content')
    data.pop('fingerprint')
    data['attachment'] = ('data:image/jpeg;base64,'+base64.b64encode(raw).decode()
                          if raw and data['source']=='paper' else '')
    result = check(c,data,bid)
    data.update(errors=result['errors'], warnings=result['warnings'])
    data['events'] = c.execute("""SELECT version,action,operator,note,created
        FROM form_event WHERE batch_id=%s ORDER BY version""",(bid,)).fetchall()
    return data


def log(c,bid,action,note=''):
    c.execute("""INSERT INTO form_event(batch_id,version,action,operator,note)
        SELECT id,version,%s,%s,%s FROM form_batch WHERE id=%s""",
        (action,core.actor()['username'],note,bid))
    core.audit(c,action,f'表格批次 #{bid}')


@router.get('/history')
def history():
    visible = allowed()
    with core.db() as c:
        return {'items': c.execute(f"""SELECT {SUMMARY} FROM form_batch
              WHERE kind=ANY(%s) ORDER BY updated DESC""",(visible,)).fetchall()}


@router.get('/batch/{bid}')
def batch(bid:int):
    with core.db() as c:
        return detail(c,bid)


@router.get('/file/{bid}')
def attachment(bid:int):
    with core.db() as c:
        record = read(c,bid)
        if not record['content']:
            raise ScheduleError('此批次沒有附件。',404)
        is_image = record['source']=='paper'
        suffix = 'jpg' if is_image else 'xlsx'
        core.audit(c,'下載表格附件',f'表格批次 #{bid}')
        return Response(record['content'],media_type='image/jpeg' if is_image else form_files.XLSX,
                        headers={'Content-Disposition':f'attachment; filename="source-{bid}.{suffix}"'})


@router.get('/export/{bid}')
def download(bid:int):
    with core.db() as c:
        record=read(c,bid)
        core.audit(c,'匯出表格',f'表格批次 #{bid}')
        return form_files.export_book(record['kind'],kinds[record['kind']][1],record['rows'])


@router.post('/save')
def save(data:dict):
    kind = data.get('kind')
    authorize(kind)
    user = core.actor()
    source = data.get('source')
    title = _text(data.get('title'),'表格名稱',100,True)
    serial = _text(data.get('serial'),'紙本編號',64,True) if source=='paper' else ''
    note = _text(data.get('note'),'備註',500)
    mapping,h,s = layout(data,kind)
    filename, content, fingerprint = '',None,''
    if data.get('file'):
        content = form_files.decode(data['file'])
        if source=='paper':
            content = form_files.photo(content)
        elif source=='excel':
            form_files.parse_book(content,s)
        else:
            raise ScheduleError('只限 Excel 或紙本補錄上傳附件。')
        filename = _text(data.get('filename'),'附件名稱',255) or ('paper.jpg' if source=='paper' else 'book.xlsx')
        fingerprint = hashlib.sha256(content).hexdigest()
    with core.db() as c:
        core.lock_write(c)
        bid = _id(data['id']) if data.get('id') else None
        if bid:
            old = read(c,bid,_id(data.get('version'),'版本'))
            if old['status'] not in ('draft','returned') or old['source']!=source or old['kind']!=kind:
                raise ScheduleError('只可編輯相同來源和類別的草稿或退回批次。',409)
            if not content:
                filename,content,fingerprint = old['filename'],old['content'],old['fingerprint']
        if source=='excel' and not content:
            raise ScheduleError('請先選擇 Excel 工作簿。')
        if serial and c.execute("""SELECT 1 FROM form_batch WHERE source='paper' AND status<>'void'
               AND lower(serial)=lower(%s) AND id<>%s""",(serial,bid or 0)).fetchone():
            raise ScheduleError('這個紙本編號已經使用過，請到匯入歷史查看原批次。',409)
        result = check(c,data,bid)
        if not result['rows']:
            raise ScheduleError('請至少輸入一行。')
        if any(not e['row'] for e in result['errors']):
            raise ScheduleError(result['errors'][0]['message'],409)
        month = data['month']
        if fingerprint and c.execute("""SELECT 1 FROM form_batch WHERE fingerprint=%s AND kind=%s
            AND sheet=%s AND month=%s AND status<>'void' AND id<>%s AND mapping=%s""",
            (fingerprint,kind,s,month,bid or 0,Jsonb(mapping))).fetchone():
            raise ScheduleError('此來源已儲存，請到匯入歷史查看或更新原批次。',409)
        args = (title,month,serial,note,filename,content,fingerprint,Jsonb(mapping),h,s,
                Jsonb(result['rows']),result['total'],user['username'])
        if bid:
            c.execute("""UPDATE form_batch SET title=%s,month=%s,serial=%s,note=%s,filename=%s,
                content=%s,fingerprint=%s,mapping=%s,header=%s,sheet=%s,rows=%s,total=%s,operator=%s,
                version=version+1,status='draft',updated=clock_timestamp() WHERE id=%s""",(*args,bid))
        else:
            bid = c.execute("""INSERT INTO form_batch (title,month,serial,note,filename,content,
                fingerprint,mapping,header,sheet,rows,total,operator,kind,source)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                (*args,kind,source)).fetchone()['id']
        log(c,bid,'儲存表格草稿')
        return detail(c,bid)


transitions = {
    'submit': (('draft','returned'),'review','表格送審'),
    'approve': (('review',),'approved','核准表格'),
    'return': (('review',),'returned','退回表格'),
    'void': (('draft','returned','review','approved'),'void','作廢表格'),
    'import': (('approved',),'imported','轉入工資草稿')
}


@router.post('/action')
def action(data:dict):
    allowed()
    op = _text(data.get('action'),'操作',20,True)
    if op not in transitions:
        raise ScheduleError('沒有這項操作。')
    states,new_status,label = transitions[op]
    reason = _text(data.get('note'),'原因',500,op in ('return','void'))
    bid = _id(data.get('id'))
    user = core.actor()
    with core.db() as c:
        core.lock_write(c)
        record = read(c,bid,_id(data.get('version'),'版本'))
        if record['status'] not in states:
            raise ScheduleError('目前狀態不允許此操作。',409)
        review = op in ('approve','return','void')
        if op in ('approve','return') or (op=='void' and record['status'] in ('approved','review')):
            core.require('director')
        if op in ('submit','approve','import'):
            result = check(c,record,bid)
            if result['errors']:
                raise ScheduleError('請先修正表格。'+result['errors'][0]['message'])
        if op == 'import':
            core.require('finance')
            if record['kind']!='salary':
                raise ScheduleError('目前只有工資表可轉入工資草稿。')
            if any(not any(r[k] for k in ('base','pay','bonus','allowance','deduction')) for r in record['rows']):
                raise ScheduleError('缺少工資細項的歷史表只供歸檔，不會轉入工資草稿。')
            payroll.import_forms(c,user,record['month'],result['rows'],bid)
        c.execute("""UPDATE form_batch SET status=%s,version=version+1,updated=clock_timestamp(),
            reviewer=CASE WHEN %s THEN %s ELSE reviewer END,
            review_note=CASE WHEN %s THEN %s ELSE review_note END WHERE id=%s""",
            (new_status,review,user['username'],review,reason,bid))
        log(c,bid,label,reason)
        return detail(c,bid)


@router.get('/original/{bid}')
def refill(bid:int):
    with core.db() as c:
        record = read(c,bid)
        if check(c,record,bid)['errors']:
            raise ScheduleError('請先修正表格中的錯誤再回填。')
        result = form_files.refill(record,kinds[record['kind']][1])
        core.audit(c,'回填原表副本',f'表格批次 #{bid}')
        return result


@router.post('/ocr')
def recognize(data:dict):
    allowed()
    import paper_ocr
    image = form_files.photo(form_files.decode(data.get('file')))
    return {'lines':paper_ocr.recognize(image,data.get('lang','zh-Hans-CN'))}
