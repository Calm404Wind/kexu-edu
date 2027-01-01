"""Versioned warehouse documents. Only the selected edition of each document is shared."""
from io import BytesIO
import json
import re
from urllib.parse import quote, unquote
from zipfile import BadZipFile, ZipFile

from fastapi import APIRouter, Request, Response
from starlette.concurrency import run_in_threadpool

import core
import engine as E

router = APIRouter()
WRITERS = ('store', 'academic')
READERS = (*WRITERS, 'director')
LIBRARY = (*READERS, 'teacher', 'mentor')
MAX_BYTES = 15 * 1024 * 1024
OFFICE = {'docx': 'word/document.xml', 'xlsx': 'xl/workbook.xml', 'pptx': 'ppt/presentation.xml'}
VISIBLE = "f.shared AND NOT i.archived AND i.kind <> 'device'"


def init(c):
    # Store each original once, in the same database backup as the catalogue.
    c.execute("""
        CREATE TABLE IF NOT EXISTS warehouse_file(
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            item_id bigint NOT NULL REFERENCES warehouse_item(id),
            document text NOT NULL, filename text NOT NULL,
            version int NOT NULL CHECK(version>0),
            note text NOT NULL, operator text NOT NULL,
            shared boolean NOT NULL DEFAULT false, revision int NOT NULL DEFAULT 1,
            created timestamptz NOT NULL DEFAULT clock_timestamp(),
            content bytea NOT NULL CHECK(octet_length(content) BETWEEN 1 AND 15728640),
            UNIQUE(item_id,document,version)
        );
        CREATE UNIQUE INDEX IF NOT EXISTS warehouse_file_shared
            ON warehouse_file(item_id,document) WHERE shared;
    """)


def _valid_content(filename, body):
    ext = filename.rsplit('.', 1)[-1].lower()
    if ext == 'pdf':
        return body.startswith(b'%PDF-') and body.rstrip().endswith(b'%%EOF')
    if ext == 'png':
        return body.startswith(b'\x89PNG\r\n\x1a\n') and body.endswith(b'IEND\xaeB\x60\x82')
    if ext in ('jpg', 'jpeg'):
        return body.startswith(b'\xff\xd8\xff') and body.endswith(b'\xff\xd9')
    if ext in OFFICE and body.startswith(b'PK\x03\x04'):
        try:
            with ZipFile(BytesIO(body)) as z:
                names = set(z.namelist())
                return (OFFICE[ext] in names and '[Content_Types].xml' in names
                        and not any(name.lower().endswith('vbaproject.bin') for name in names)
                        and len(names) <= 10000 and sum(f.file_size for f in z.infolist()) <= 256 * 1024**2)
        except (BadZipFile, UnicodeError):
            return False
    return False


def _share_choice(data):
    value = data.get('shared', False)
    if type(value) is not bool:
        raise E.ScheduleError('請確認分享範圍。')
    return value


def _unshare_others(c, item_id, document):
    c.execute("""UPDATE warehouse_file SET shared=false,revision=revision+1
                 WHERE item_id=%s AND document=%s AND shared""", (item_id, document))


def save_file(c, data, body):
    user = core.require(*WRITERS)
    item_id = E._id(data.get('item_id'), '物品編號')
    filename = E._text(data.get('filename'), '檔名', 160, True)
    if (filename.startswith('.') or '.' not in filename
            or re.search(r'[\x00-\x1f<>:"/\\|?*\u202a-\u202e\u2066-\u2069]', filename)):
        raise E.ScheduleError('請使用一般檔名，不含路徑或特殊控制字。')
    document = E._text(data.get('document', filename.rsplit('.', 1)[0]), '文件名稱', 160, True)
    note = E._text(data.get('note'), '版本備註', 300)
    shared = _share_choice(data)
    if len(body) > MAX_BYTES:
        raise E.ScheduleError('單一附件上限為 15 MB。', 413)
    if not _valid_content(filename, body):
        raise E.ScheduleError('請上傳格式正確的 PDF、PNG、JPG、DOCX、PPTX 或 XLSX。')
    core.lock_write(c)
    item = c.execute("SELECT kind,archived FROM warehouse_item WHERE id=%s", (item_id,)).fetchone()
    if not item or item['archived']:
        raise E.ScheduleError('請選擇仍在使用的物品。', 409)
    if shared and item['kind'] == 'device':
        raise E.ScheduleError('設備附件僅限倉庫查閱。')
    latest = c.execute("""SELECT coalesce(max(version),0) AS v FROM warehouse_file
                          WHERE item_id=%s AND document=%s""", (item_id, document)).fetchone()['v']
    if 'previous' in data and (type(data['previous']) is not int or data['previous'] != latest):
        raise E.ScheduleError('這份文件已有新版本，請重新整理後再上傳。', 409)
    if shared:
        _unshare_others(c, item_id, document)
    row = c.execute("""INSERT INTO warehouse_file(item_id,document,filename,version,note,shared,operator,content)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id,version,shared,revision""",
                    (item_id, document, filename, latest+1, note, shared, user['username'], body)).fetchone()
    core.audit(c, '上傳倉庫附件', f"物品 #{item_id} · 附件 #{row['id']} · " + ('教師可見' if shared else '僅倉庫'))
    return row


def _store(meta, body):
    with core.db() as c:
        return save_file(c, meta, body)


@router.post('/files')
async def upload(request: Request):
    core.require(*WRITERS)
    try:
        raw = request.headers.get('x-edu-file', '')
        if len(raw) > 8192:
            raise ValueError
        data = json.loads(unquote(raw, errors='strict'))
        if not isinstance(data, dict):
            raise ValueError
        json.dumps(data, ensure_ascii=False).encode()
    except (ValueError, RecursionError):
        raise E.ScheduleError('請核對附件資訊。') from None
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_BYTES:
            raise E.ScheduleError('單一附件上限為 15 MB。', 413)
        body.extend(chunk)
    return await run_in_threadpool(_store, data, bytes(body))


@router.get('/files')
def listing(item_id: int | None = None):
    core.require(*(READERS if item_id is not None else LIBRARY))
    common = """SELECT f.id,f.item_id,f.document,f.filename,f.version,f.created,
                       octet_length(f.content) AS size"""
    join = " FROM warehouse_file f JOIN warehouse_item i ON i.id=f.item_id "
    with core.db() as c:
        if item_id is not None:
            return c.execute(common + ",f.note,f.operator,f.shared,f.revision" + join +
                             "WHERE i.id=%s ORDER BY f.id DESC", (E._id(item_id),)).fetchall()
        return c.execute(common + ",i.title,i.kind,i.edition,i.subject,i.code" + join +
                         "WHERE " + VISIBLE + " ORDER BY f.id DESC").fetchall()


@router.post('/files/{file_id}/share')
def share(file_id: int, data: dict):
    core.require(*WRITERS)
    shared = _share_choice(data)
    if 'shared' not in data:
        raise E.ScheduleError('請確認分享範圍。')
    with core.db() as c:
        core.lock_write(c)
        row = c.execute("""SELECT f.item_id,f.document,f.revision,f.shared,i.kind,i.archived
                           FROM warehouse_file f JOIN warehouse_item i ON i.id=f.item_id
                           WHERE f.id=%s""", (E._id(file_id),)).fetchone()
        if not row or row['revision'] != E._id(data.get('revision')):
            raise E.ScheduleError('附件狀態已更新，請重新整理。', 409)
        if shared and (row['archived'] or row['kind'] == 'device'):
            raise E.ScheduleError('停用物品與設備附件不能分享。', 409)
        if shared == row['shared']:
            return {'ok': True}
        if shared:
            _unshare_others(c, row['item_id'], row['document'])
        c.execute("UPDATE warehouse_file SET shared=%s,revision=revision+1 WHERE id=%s", (shared, file_id))
        core.audit(c, '分享教學附件' if shared else '取消分享教學附件', f'附件 #{file_id}')
        return {'ok': True}


@router.get('/files/{file_id}')
def download(file_id: int):
    user = core.require(*LIBRARY)
    restricted = user['role'] in ('teacher', 'mentor')
    with core.db() as c:
        row = c.execute("""SELECT f.filename,f.content FROM warehouse_file f
                           JOIN warehouse_item i ON i.id=f.item_id WHERE f.id=%s""" +
                        (' AND ' + VISIBLE if restricted else ''), (E._id(file_id),)).fetchone()
        if not row:
            raise E.ScheduleError('附件不存在或已停止分享。', 404)
        return Response(row['content'], media_type='application/octet-stream',
                        headers={'Content-Disposition': "attachment; filename*=UTF-8''" + quote(row['filename'], safe='')})
