"""Read bounded xlsx and photo uploads. No template code or formula is executed."""
import base64
import binascii
from datetime import date, time
from io import BytesIO
from zipfile import ZipFile

from defusedxml import ElementTree
from fastapi.responses import Response
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from PIL import Image, ImageOps

from engine import ScheduleError

XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
LIMIT = 5 * 1024 * 1024


def decode(value):
    if not isinstance(value, str) or not value:
        raise ScheduleError('請選取附件。')
    try:
        raw = base64.b64decode(value.split(',', 1)[-1], validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ScheduleError('無法讀取附件。') from exc
    if not 0 < len(raw) <= LIMIT:
        raise ScheduleError('附件大小須在 5 MB 以內。')
    return raw


def photo(raw):
    try:
        with Image.open(BytesIO(raw), formats=['JPEG','PNG','WEBP']) as image:
            if image.width * image.height > 25_000_000 or getattr(image, 'is_animated', False):
                raise ValueError()
            image = ImageOps.exif_transpose(image)
            image.thumbnail((3500, 3500))
            result = BytesIO()
            if 'A' in image.getbands() or 'transparency' in image.info:
                rgba = image.convert('RGBA')
                image = Image.new('RGB', rgba.size, 'white')
                image.paste(rgba, mask=rgba.getchannel('A'))
            image.convert('RGB').save(result, 'JPEG', quality=92)
        return result.getvalue()
    except Exception as exc:
        raise ScheduleError('請使用 2,500 萬像素內的 JPG、PNG 或 WebP 靜態照片。') from exc


def as_text(value):
    if value is None:
        return ''
    if isinstance(value, (date, time)):
        return value.isoformat().replace('T00:00:00','')
    return str(value).strip()


def parse_book(raw, sheet):
    """Keep row numbers intact. Never propagate merged amounts down rows."""
    if type(sheet) is not int or not 0 <= sheet < 100:
        raise ScheduleError('請選擇有效的工作表。')
    try:
        with ZipFile(BytesIO(raw)) as archive:
            parts = archive.infolist()
            if len(parts) > 600 or sum(p.file_size for p in parts) > 32_000_000:
                raise ScheduleError('解壓後檔案過大，請將要匯入的工作表另存到新活頁簿。')
            if any(p.filename.lower().endswith('vbaproject.bin') or
                   p.filename.lower().startswith(('xl/embeddings/', 'xl/activex/')) for p in parts):
                raise ScheduleError('不支援含巨集或嵌入物件的活頁簿。')
            wb = load_workbook(BytesIO(raw), data_only=True, read_only=True, keep_links=False)
            try:
                pages = wb.worksheets
                if not 0 <= sheet < len(pages) <= 100:
                    raise ScheduleError('請選取有效的工作表，每個檔案最多 100 張。')
                ws = pages[sheet]
                notices = []
                if ws.sheet_state != 'visible':
                    notices.append('目前工作表原本已隱藏，請確認是否仍在使用。')
                xml = archive.read(ws._worksheet_path)
                if len(xml) > 12_000_000:
                    raise ScheduleError('請移除多餘的空白格式或拆分工作表。')
                root = ElementTree.fromstring(xml)
                merged = [
                    m.get('ref') for m in root.findall('.//{*}mergeCell')]
                hidden = [r.get('r','') for r in root.findall('.//{*}row') if r.get('hidden') in ('1','true')]
                if hidden:
                    notices.append('包含隱藏列 ' + '、'.join(hidden[:12]) + '，請確認是否保留。')
                if any(i.get('hidden') in ('1','true') for i in root.findall('.//{*}col')):
                    notices.append('包含隱藏欄，請確認欄位對應。')
                formulas = [i for i in root.findall('.//{*}c') if i.find('{*}f') is not None]
                missing = [i.get('r') for i in formulas if i.findtext('{*}v') in (None,'')]
                if formulas:
                    notices.append(f'共 {len(formulas)} 個公式，僅讀取 Excel 已儲存的計算結果，請核對。')
                missing_set = set(missing)
                if missing:
                    notices.append('公式缺少快取值，請在 Excel 重算後儲存或手動更正。')
                if merged:
                    notices.append('包含合併儲存格，只保留左上方數值。請核對多行標題與空白欄位。')
                ws.reset_dimensions()
                rows, size = [], 0
                for row in ws.iter_rows():
                    if len(rows) >= 1000 or len(row) > 100:
                        raise ScheduleError('每張表限 1,000 行、100 欄，請先拆分。')
                    values = ['待核公式' if getattr(v, 'coordinate', '') in missing_set else
                              '錯誤值' if v.data_type == 'e' else as_text(v.value) for v in row]
                    size += sum(map(len, values))
                    if size > 2_000_000:
                        raise ScheduleError('工作表文字過多，請先拆分。')
                    rows.append(values)
                width = max(map(len, rows), default=0)
                if not width:
                    notices.append('此工作表沒有資料，請改選其他工作表。')
                return dict(sheets=[w.title for w in pages], sheet=sheet,
                            rows=[row + ['']*(width-len(row)) for row in rows], warnings=notices)
            finally:
                wb.close()
    except ScheduleError:
        raise
    except Exception as exc:
        raise ScheduleError('無法讀取檔案。請將舊表另存為未加密的 .xlsx 檔案。') from exc


def export_book(kind, fields, rows):
    wb = Workbook()
    ws = wb.active
    ws.title = kind
    ws.freeze_panes = 'B2'
    ws.sheet_view.showGridLines = False
    for col, field in enumerate(fields, 1):
        cell = ws.cell(1, col, field['title'])
        cell.fill = PatternFill('solid', fgColor='204C75')
        cell.font = Font(name='Microsoft JhengHei', color='FFFFFF', bold=True)
        ws.column_dimensions[get_column_letter(col)].width = 34 if field['key']=='note' else 19
        for n, row in enumerate(rows, 2):
            value = row.get(field['key'], '')
            cell = ws.cell(n, col)
            if value and field['number']:
                try:
                    cell.value = float(value) if value.replace('.', '', 1).isdigit() else value
                except (TypeError, ValueError):
                    cell.value = value
            else:
                cell.value = value
            # Treat all imported text as literals (including leading '=').
            if isinstance(cell.value, str):
                cell.data_type = 's'
            elif field['number']:
                cell.number_format = '#,##0.00#'
    ws.row_dimensions[1].height = 24
    ws.auto_filter.ref = ws.dimensions
    stream = BytesIO()
    wb.save(stream)
    return Response(stream.getvalue(), media_type=XLSX,
                    headers={'Content-Disposition':f'attachment; filename="kexu-{kind}.xlsx"'})


def refill(record,fields):
    """Populate a separate copy only where original rows still match, never write formulas."""
    from openpyxl.cell.cell import MergedCell
    from decimal import Decimal
    raw = record['content']
    mapping = record['mapping']
    if record['source']!='excel' or not raw or not mapping:
        raise ScheduleError('請使用保留來源及欄位對應的 Excel 批次。')
    page, header = record['sheet'],record['header']
    values = parse_book(raw,page)['rows']
    data = [(n,row) for n,row in enumerate(values[header:],header+1)
            if any(row[col] for col in mapping.values() if col<len(row))]
    anchor = {'salary':'teacher','attendance':'teacher','grade':'student',
              'receipt':'proof','general':'name'}[record['kind']]
    if (len(data)!=len(record['rows']) or anchor not in mapping or
        any(mapping[anchor]>=len(line) or row[anchor]!=line[mapping[anchor]]
            for (_,line),row in zip(data,record['rows']))):
        raise ScheduleError('行數、順序或識別欄已變更，為避免錯位，請改用標準匯出。')
    try:
        # Reject unsupported constructs instead of silently changing protected source material.
        with ZipFile(BytesIO(raw)) as archive:
            if any(i.startswith(('xl/externalLinks/','xl/pivotTables/','xl/drawings/','xl/media/'))
                   for i in archive.namelist()):
                raise ScheduleError('來源含連結、圖片或樞紐分析表，請改用標準匯出。')
            for part in archive.namelist():
                if part.startswith('xl/worksheets/') and part.endswith('.xml'):
                    from openpyxl.utils.cell import range_boundaries
                    cells=0
                    for r in ElementTree.fromstring(archive.read(part)).findall('.//{*}mergeCell'):
                        x,y,z,w = range_boundaries(r.get('ref'))
                        cells += (z-x+1)*(w-y+1)
                        if cells>100000:
                            raise ScheduleError('合併範圍太大，請改用標準匯出。')
        wb = load_workbook(BytesIO(raw), keep_links=False)
        ws = wb.worksheets[page]
        if ws.protection.sheet:
            raise ScheduleError('工作表受保護，請改用標準匯出。')
        for (index,line),row in zip(data,record['rows']):
            for field in fields:
                key = field['key']
                if key not in mapping:
                    continue
                col = mapping[key]
                cell = ws.cell(index, col + 1)
                value = row[key]
                if value == line[col] or cell.data_type=='f':
                    continue
                if isinstance(cell,MergedCell):
                    raise ScheduleError('修改位置位於合併儲存格中，請改用標準匯出。')
                if not value:
                    cell.value = None
                elif field['number']:
                    cell.value = Decimal(value)
                else:
                    cell.value = value
                    cell.data_type='s'
        wb.calculation.fullCalcOnLoad = True
        out = BytesIO()
        wb.save(out)
    except ScheduleError:
        raise
    except Exception as exc:
        raise ScheduleError('此活頁簿無法安全回填，請使用標準匯出。') from exc
    return Response(out.getvalue(),media_type=XLSX,headers={
        'Content-Disposition':f'attachment; filename="kexu-filled-{record["id"]}.xlsx"'})
