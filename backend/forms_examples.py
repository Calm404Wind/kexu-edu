"""Generate a pair of fictitious payroll fixtures for the local preview."""
import os
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from PIL import Image, ImageDraw, ImageFont


def build(folder: Path, month: str) -> tuple[Path, Path]:
    folder.mkdir(parents=True, exist_ok=True)
    excel, paper = folder / '薪資匯入範例.xlsx', folder / '紙本補錄範例.png'
    fields = ('教師', '底薪', '課時', '課酬', '獎金', '補貼', '扣款', '原表實發', '備註')
    lin = ('林老師', 3500, 2, 300, 200, 150, 50, 4100, '虛構資料，僅供測試')
    zhou = ('周老師', 3000, 1, 150, 200, 100, 50, 3400, '紙本補錄測試')
    navy, teal, grid = '18334F', '12665F', 'BED0DB'
    book = Workbook()
    sheet = book.active
    sheet.title = '教師工資表'
    sheet.sheet_view.showGridLines = False
    sheet.freeze_panes = 'B4'
    for n, title, bg, fg, size in (
        (1, '課序    /    教師工資表                                      ' + month, navy, 'FFFFFF', 17),
        (2, '薪資匯入範例     ·     虛構資料，僅供測試     /     人民幣元', 'EAF3F6', navy, 11),
    ):
        sheet.merge_cells(start_row=n, end_row=n, start_column=1, end_column=len(fields))
        cell = sheet.cell(n, 1, title)
        cell.fill = PatternFill('solid', fgColor=bg)
        cell.font = Font(name='Microsoft JhengHei', size=size, bold=n == 1, color=fg)
        cell.alignment = Alignment(horizontal='left', vertical='center', indent=1)
    for col, (label, value) in enumerate(zip(fields, lin), 1):
        sheet.column_dimensions[get_column_letter(col)].width = (16, 15, 10, 14, 13, 13, 13, 18, 30)[col - 1]
        for row, text in ((3, label), (4, value)):
            cell = sheet.cell(row, col, text)
            cell.font = Font(name='Microsoft JhengHei', size=12, bold=row == 3 or col in (1, 8),
                             color='FFFFFF' if row == 3 else (teal if col == 8 else navy))
            cell.fill = PatternFill('solid', fgColor=teal if row == 3 else ('E3F4EF' if col == 8 else 'F8FBFD'))
            cell.alignment = Alignment(horizontal='center', vertical='center')
            cell.border = Border(bottom=Side(style='thin', color=grid))
            if row == 4 and col in (2, 4, 5, 6, 7, 8):
                cell.number_format = '#,##0.00'
    for i, height in enumerate((47, 32, 31, 42), 1):
        sheet.row_dimensions[i].height = height
    sheet.page_setup.orientation = 'landscape'
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.fitToWidth = sheet.page_setup.fitToHeight = 1
    sheet.print_options.horizontalCentered = True
    sheet.print_area = 'A1:I4'
    book.save(excel)
    book.close()

    fonts = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts'
    page = Image.new('RGB', (1320, 1080), 'white')
    canvas = ImageDraw.Draw(page)

    def text(x, y, value, size=42, bold=False, color=navy, right=False):
        font = ImageFont.truetype(str(fonts / ('msjhbd.ttc' if bold else 'msjh.ttc')), size)
        canvas.text((x, y), str(value), font=font, fill='#' + color, anchor='rm' if right else 'lm')

    canvas.rectangle((64, 60, 78, 146), fill='#' + teal)
    text(112, 102, '課序    /    教師工資表', 57, True)
    text(1256, 102, month, 56, True, teal, True)
    text(64, 215, '單號    DEMO-' + month.replace('-', '') + '-02', 35)
    text(1256, 215, '金額單位    人民幣元', 35, right=True)
    for i, (title, value) in enumerate(zip(fields, zhou)):
        x, y = 64 + (i % 2) * 596, 284 + (i // 2) * 122
        end = 1256 if i == 8 else x + 596
        canvas.rectangle((x, y, end, y + 122), fill='#E3F4EF' if i == 7 else 'white',
                         outline='#' + grid, width=2)
        canvas.rectangle((x + 2, y + 2, x + 214, y + 120), fill='#EAF3F6')
        text(x + 26, y + 60, title, 39, True)
        text(end - 32 if i < 8 else x + 250, y + 60, value, 49 if i < 8 else 42,
             i == 7, teal if i == 7 else navy, i < 8)
    text(64, 975, '虛構資料，僅供測試', 37, True, teal)
    text(1256, 975, '覆核簽名    ________________', 35, right=True)
    page.save(paper)
    return excel, paper


if __name__ == '__main__':
    from datetime import date
    import tempfile
    import shutil
    from core import HOME
    dest = HOME/'forms-preview'/'dist'
    with tempfile.TemporaryDirectory() as temp:
        excel,paper = build(Path(temp),date.today().strftime('%Y-%m'))
        shutil.copyfile(excel, dest/'example.xlsx')
        shutil.copyfile(paper, dest/'example.png')
