"""Role-filtered, read-only links to optional companion projects.

The companion files live beside the checkout and are never copied to dist.
Only the two reviewed, pinned, offline pages may run JavaScript.
"""
import base64
from dataclasses import dataclass
from datetime import datetime
import hashlib
from html import escape
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import re

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, RedirectResponse

import core
from engine import ScheduleError

router = APIRouter(prefix='/tools')
ROOT = Path(__file__).resolve().parents[2]
ADMISSIONS = '中山復讀招生方案_20270101'
WEBSITE = '浩博教育_官網後臺_班型與課表版'
CARDS = '課堂舉卡試用'
ADMIT = {'admin', 'director', 'academic', 'reception'}
EDIT = {'admin', 'director', 'editor'}
TEACH = {'admin', 'director', 'academic', 'teacher'}


@dataclass(frozen=True)
class Tool:
    group: str
    title: str
    description: str
    roles: set[str]
    source: str = ''
    digest: str = ''


TOOLS = {
    'calculator': Tool('admissions', '招生容量與渠道週報', '離線測算，示例可清空。關閉前請匯出 JSON。',
                       ADMIT | EDIT, f'{ADMISSIONS}/成效與招生測算.html',
                       '271c2e84dbf57fda43c7f9095937b3594da5144f2aee8b14773bbccd92bb802d'),
    'checklist': Tool('admissions', '接待核對單', '中高考接待說明及家長核對範本。', ADMIT,
                      f'{ADMISSIONS}/接待說明片及核對單.md'),
    'plan': Tool('admissions', '招生運營方案', '接待排班、渠道安排與週報口徑。', ADMIT | EDIT,
                 f'{ADMISSIONS}/招生運營方案.md'),
    'programs': Tool('publicity', '官網班型預覽', '本機初始樣稿，未連接校內實際課表。', ADMIT | EDIT,
                     f'{WEBSITE}/後台程式/cms/seed.mjs'),
    'website': Tool('publicity', '官網雲端後台', '私人站點，另需官網帳號及相應權限。', EDIT,
                    f'{WEBSITE}/浩博教育_官網後台操作手冊.html'),
    'calendar': Tool('publicity', '社區排期範例', '三平台稿件與時間表，唯讀範例，未同步正式排期。', EDIT,
                     '社區帳號管理_20270101/seed.json'),
    'community': Tool('publicity', '社區帳號工作台', '本機單人排期與審稿，獨立運行。', EDIT),
    'questions': Tool('research', '題庫試跑規格', '掃描教材切題、核對答案與分類的試跑說明。', TEACH,
                      'DeepSeek-Harness-題庫試跑.md'),
    'cards': Tool('research', '課堂舉卡試掃', '以樣卡試掃及匯出 CSV，不寫入正式考勤。', TEACH,
                  f'{CARDS}/試掃.html',
                  '51b3aa7937a752babdb2991d7ffe1b0bf3b15eaaf948a9b663cd7155f629a9a6'),
    'cards-guide': Tool('research', '課堂舉卡指南', '紙卡試用與課中答題的操作步驟。', TEACH,
                        f'{CARDS}/試用與內網接入.md'),
}


def _desk_running():
    # A fixed loopback endpoint, no redirects, cookies, proxy or session token.
    http = HTTPConnection('127.0.0.1', 18763, timeout=0.35)
    try:
        http.request('GET', '/ping')
        with http.getresponse() as response:
            return response.status == 200 and response.read(32) == b'zs-desk-v1'
    except (HTTPException, OSError):
        return False
    finally:
        http.close()


def _load(key, tool):
    enabled = os.getenv('EDU_PORTAL_TOOLS', '1' if core.portal_preview() else '0')
    if enabled != '1':
        raise ScheduleError('本環境未啟用配套工具，請聯絡管理員或使用本機 V2.0 測試版。', 403)
    if key == 'community':
        if os.getenv('EDU_LAN_IP'):
            raise ScheduleError('單人工作台限主機使用，請在主機開啟本機入口。', 403)
        if not _desk_running():
            raise ScheduleError('請在「社區帳號管理」資料夾執行 Start.cmd，再重新整理入口。', 503)
        return 'http://127.0.0.1:18763/', ''
    # Paths come solely from the fixed registry. Do not follow links or junctions.
    path = ROOT / tool.source
    try:
        if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size > 1_000_000:
            raise ValueError
        source = path.read_text(encoding='utf-8-sig')
        if not source.strip():
            raise ValueError
        if tool.digest and hashlib.sha256(source.encode()).hexdigest() != tool.digest:
            raise ScheduleError('試用頁版本有變，請先使用原版或請管理員核對新版。', 409)
        if key == 'website':
            links = re.findall(r'href="(https://[a-z0-9-]+\.opencraft1\.chatgpt\.site/admin\.html)"', source)
            if len(links) != 1:
                raise ValueError
            return links[0], ''
        if key == 'programs':
            source = _programs(source)
        if key == 'calendar':
            source = _calendar(source)
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, OverflowError):
        package = tool.source.split('/')[0]
        raise ScheduleError(f'無法載入，請確認「{package}」原件與課序專案放在同一層。', 503) from None
    return '/api/portal/tools/' + key, source


@router.get('')
def list_tools():
    role = core.actor()['role']
    links = []
    for key, tool in TOOLS.items():
        if role not in tool.roles:
            continue
        try:
            href, _ = _load(key, tool)
            description = tool.description
        except ScheduleError as exc:
            href, description = '', exc.message
        links.append(dict(id=key, group=tool.group, title=tool.title, description=description,
                          href=href, available=bool(href), external=key in ('website', 'community')))
    return links


def _offline_page(source):
    # Preserve offline functions without allowing inline code elsewhere in the portal.
    scripts = re.findall(r'<script>(.*?)</script>', source, re.DOTALL)
    hashes = [base64.b64encode(hashlib.sha256(s.encode()).digest()).decode() for s in scripts]
    allowed = ' '.join(f"'sha256-{digest}'" for digest in hashes)
    policy = (f"default-src 'none'; script-src {allowed}; style-src 'unsafe-inline'; "
              "img-src data: blob:; media-src blob:; connect-src 'none'; base-uri 'none'; "
              "form-action 'none'; frame-ancestors 'none'")
    return HTMLResponse(source, headers={'Content-Security-Policy': policy})


def _table(rows):
    def row(cells, tag):
        return '<tr>' + ''.join(f'<{tag}>{cell}</{tag}>' for cell in cells) + '</tr>'
    body = ''.join(row(cells, 'td') for cells in rows[1:])
    return f'<div class="scroll"><table><thead>{row(rows[0], "th")}</thead><tbody>{body}</tbody></table></div>'


def _calendar(source):
    # Only the original schedule template, never the live editorial database.
    channels = {'D': '抖音', 'X': '小紅書', 'V': '微信視頻號'}
    posts = json.loads(source)
    if not isinstance(posts, list) or not posts:
        raise ValueError
    rows = [['日期與時間', '平台', '稿號', '方向', '標題']]
    for post in sorted(posts, key=lambda p: (p['at'], p['id'])):
        when = datetime.strptime(post['at'], '%Y-%m-%dT%H:%M')
        if when.isoformat(timespec='minutes') != post['at']:
            raise ValueError
        rows.append([when.strftime('%Y-%m-%d %H:%M'), channels[post['platform']],
                     escape(post['id']), escape(post['route']), escape(post['title'])])
    intro = (f'<p>共 {len(posts)} 份稿件 · 北京時間</p>'
             '<p>此頁僅供查看初始範例，未同步正式排期、審稿及發佈狀態。'
             '實際安排請以社區帳號工作台為準。</p>')
    return intro + _table(rows)


def _programs(source):
    # Read the shipped data literal as JSON. Never execute CMS code or load drafts.
    data = json.loads(source.strip().removeprefix('export default').removesuffix(';'))
    parts = [f'<p>{escape(data["year"])} 學年 · 官網初始範例，未同步雲端編輯和實際名額。</p>']
    for item in data['programs']:
        if item.get('enabled') is not True:
            continue
        parts.append(f'<h2>{escape(item["name"])}</h2><p>{escape(item["term"])} · '
                     f'每班 {int(item["cap"])} 人 · 班型編號 {escape(item["id"])}</p>')
        parts.append(f'<p>{escape(item["who"])}</p><p>{escape(item["desc"])}</p>')
        rows = [['時段', '週一', '週二', '週三', '週四', '週五']]
        for slot, line in zip(data['times'], item['rows'], strict=True):
            row = [escape(re.sub(r'^@([123])$', r'選科 \1', c)) for c in line.split('|')]
            if len(row) != 5:
                raise ValueError
            rows.append([escape(slot), *row])
        parts.append(_table(rows))
    if len(parts) == 1:
        raise ValueError
    return ''.join(parts)


def _document(source):
    # Restricted markup only. No file links, raw HTML, images or embedded scripts.
    parts, rows = [], []
    for line in source.splitlines() + ['']:
        text = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', escape(line.strip()))
        text = re.sub(r'\*\*([^*]+)\*\*', r'<strong>\1</strong>', text)
        text = re.sub(r'\x60([^\x60]+)\x60', r'<code>\1</code>', text)
        if text.startswith('|') and text.endswith('|'):
            if not re.fullmatch(r'[-| :]+', text):
                rows.append([v.strip() for v in text[1:-1].split('|')])
            continue
        if rows:
            parts.append(_table(rows))
            rows = []
        if not text:
            continue
        if heading := re.match(r'^(#{1,4}) (.+)', text):
            level = min(len(heading[1]) + 1, 4)
            parts.append(f'<h{level}>{heading[2]}</h{level}>')
        else:
            parts.append('<p>' + ('• ' + text[2:] if text.startswith('- ') else text) + '</p>')
    return ''.join(parts)


@router.get('/{key}')
def open_tool(key: str):
    tool = TOOLS.get(key)
    if not tool:
        raise ScheduleError('找不到此工具。', 404)
    core.require(*tool.roles)
    href, source = _load(key, tool)
    if key in ('website', 'community'):
        return RedirectResponse(href)
    if tool.digest:
        return _offline_page(source)
    body = source if key in ('programs', 'calendar') else _document(source)
    return HTMLResponse(f"""<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{tool.title} · 課序</title>
<style>
body{{font:16px/1.8 system-ui,"Microsoft JhengHei",sans-serif;color:#183533;margin:0 auto;
      max-width:960px;padding:32px 5% 64px;overflow-wrap:anywhere}}
h1,h2,h3,h4{{line-height:1.45;margin:1.4em 0 .5em}}h1{{margin-top:.5em}}p{{margin:.55em 0}}
small,h2{{color:#126458}}.scroll{{overflow:auto;margin:1em 0}}table{{font-size:15px;width:100%;
border-collapse:collapse}}td,th{{padding:.5em .8em;border:1px solid #c8d9d7;text-align:left;
vertical-align:top;min-width:4em}}th{{background:#e4f4ee}}td:first-child{{min-width:6em}}
tr{{break-inside:avoid}}@media print{{body{{font-size:11pt;padding:0}}.scroll{{overflow:visible}}
table{{font-size:9pt}}td,th{{min-width:0;padding:.3em}}}}
</style></head><body><small>課序 V2.0　／　內部參考 · 唯讀</small><h1>{tool.title}</h1>
{body}</body></html>""")
