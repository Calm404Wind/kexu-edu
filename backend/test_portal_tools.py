"""Exercise the optional portal tools without a database, outside requests or school files."""
from dataclasses import replace
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import pytest

import core
import main
import portal_tools as tools
from engine import ScheduleError


@pytest.fixture
def tool_folder():
    with TemporaryDirectory(prefix='edu-portal-tools-') as directory:
        yield Path(directory).resolve()


@pytest.fixture
def packages(tool_folder, monkeypatch):
    monkeypatch.setattr(tools, 'ROOT', tool_folder)
    monkeypatch.setenv('EDU_DB', 'edu_trial_portal')
    monkeypatch.delenv('EDU_PORTAL_TOOLS', raising=False)
    monkeypatch.delenv('EDU_LAN_IP', raising=False)
    monkeypatch.setattr(tools, '_desk_running', lambda: False)
    token = core.current_user.set({'role': 'admin'})

    def write(key, text):
        path = tool_folder / tools.TOOLS[key].source
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        return path

    yield write
    core.current_user.reset(token)


@pytest.mark.parametrize('role,expected', [
    ('reception', {'checklist', 'plan', 'programs', 'calculator'}),
    ('academic', {'checklist', 'plan', 'programs', 'calculator', 'questions', 'cards', 'cards-guide'}),
    ('teacher', {'questions', 'cards', 'cards-guide'}),
    ('editor', {'calculator', 'plan', 'programs', 'calendar', 'community', 'website'}),
    ('director', set(tools.TOOLS)),
    ('store', set()), ('mentor', set()), ('finance', set()),
])
def test_filtered_catalog_and_direct_links(packages, role, expected):
    core.current_user.set({'role': role})
    items = tools.list_tools()
    assert {tool['id'] for tool in items} == expected
    assert all(not tool['available'] and not tool['href'] and tool['description'] for tool in items)
    for key in set(tools.TOOLS) - expected:
        with pytest.raises(ScheduleError) as error:
            tools.open_tool(key)
        assert error.value.status == 403


def test_document_rendering_and_opt_in(packages, monkeypatch):
    packages('plan', '# 示範\n|節次|安排|\n|---|---|\n|第一節|**核對**|\n<script>bad()</script>')
    monkeypatch.setenv('EDU_DB', 'edu_school')
    assert not any(info['available'] for info in tools.list_tools())
    with pytest.raises(ScheduleError) as error:
        tools.open_tool('plan')
    assert error.value.status == 403
    monkeypatch.setenv('EDU_PORTAL_TOOLS', '1')
    text = tools.open_tool('plan').body.decode()
    assert '<strong>核對</strong>' in text and '<table>' in text
    assert '<script>' not in text and '&lt;script&gt;' in text
    assert [info['id'] for info in tools.list_tools() if info['available']] == ['plan']
    with pytest.raises(ScheduleError) as error:
        tools.open_tool('../plan')
    assert error.value.status == 404


def test_sample_classes_do_not_run_cms(packages):
    sample = {'year': '2027', 'times': ['09:00'], 'programs': [
        {'name': 'sample<img>', 'term': '九月', 'who': '高考', 'desc': '範例', 'id': 's1',
         'cap': 20, 'enabled': True, 'rows': ['@1|乙|丙|丁|戊']},
        {'name': 'unreleased', 'enabled': False},
    ]}
    packages('programs', 'export default ' + json.dumps(sample) + ';')
    body = tools.open_tool('programs').body.decode()
    assert '選科 1' in body and 'sample&lt;img&gt;' in body and 'unreleased' not in body
    packages('programs', 'export default alert("bad")')
    assert not any(item['available'] for item in tools.list_tools())


def test_external_links_are_restricted(packages, monkeypatch):
    valid = 'https://example.opencraft1.chatgpt.site/admin.html'
    packages('website', f'<a href="{valid}">管理</a>')
    assert tools.open_tool('website').headers['location'] == valid
    packages('website', '<a href="https://example.org/admin.html">管理</a>')
    with pytest.raises(ScheduleError):
        tools.open_tool('website')
    monkeypatch.setattr(tools, '_desk_running', lambda: True)
    assert tools.open_tool('community').headers['location'] == 'http://127.0.0.1:18763/'
    monkeypatch.setenv('EDU_LAN_IP', '192.168.1.99')
    monkeypatch.setattr(tools, '_desk_running', lambda: pytest.fail('LAN request must not ping the desk'))
    with pytest.raises(ScheduleError) as error:
        tools.open_tool('community')
    assert error.value.status == 403


def test_calendar_is_sorted_escaped_and_independent_of_desk(packages):
    core.current_user.set({'role': 'editor'})
    posts = [
        dict(at='2027-02-03T21:10', platform='X', id='X02', route='高考', title='<img src="bad">'),
        dict(at='2027-02-03T12:30', platform='D', id='D01', route='中考', title='範例', body='private'),
        dict(at='2027-02-04T08:20', platform='V', id='V03', route='高考', title='計劃'),
    ]
    packages('calendar', json.dumps(posts))
    links = {t['id']: t for t in tools.list_tools()}
    assert links['calendar']['group'] == 'publicity' and not links['calendar']['external']
    assert links['calendar']['available'] and not links['community']['available']
    body = tools.open_tool('calendar').body.decode()
    assert body.index('D01') < body.index('X02') < body.index('V03')
    assert all(text in body for text in ['抖音', '小紅書', '微信視頻號', '未同步正式排期', '2027-02-03 12:30'])
    assert 'private' not in body and '<img' not in body and '&lt;img' in body
    posts[0]['at'] = 'invalid'
    packages('calendar', json.dumps(posts))
    with pytest.raises(ScheduleError) as error:
        tools.open_tool('calendar')
    assert error.value.status == 503


@pytest.fixture
def anyio_backend():
    return 'asyncio'


@pytest.mark.anyio
async def test_authenticated_offline_page_and_hash_policy(packages, monkeypatch):
    html = '<script>console.log(1)</script><script>console.log(2)</script>'
    packages('cards', html)
    pinned = replace(tools.TOOLS['cards'], digest=hashlib.sha256(html.encode()).hexdigest())
    monkeypatch.setitem(tools.TOOLS, 'cards', pinned)
    monkeypatch.setattr(main.auth, 'identify', lambda req: None)
    transport = httpx.ASGITransport(app=main.app)
    async with httpx.AsyncClient(transport=transport, base_url='http://127.0.0.1:8793') as c:
        url = '/api/portal/tools/cards'
        assert (await c.get(url)).status_code == 401
        user = dict(role='teacher', must_change=False)
        monkeypatch.setattr(main.auth, 'identify', lambda req: user)
        links = (await c.get('/api/portal/tools')).json()
        assert [t['href'] for t in links if t['available']] == [url]
        page = await c.get(url)
        assert page.status_code == 200 and page.text == html
        policy = page.headers['Content-Security-Policy']
        assert policy.count("'sha256-") == 2 and "connect-src 'none'" in policy
        assert "script-src 'unsafe-inline'" not in policy and page.headers['Cache-Control'] == 'no-store'
        packages('cards', html + '<script>unexpected()</script>')
        assert (await c.get(url)).status_code == 409
        user['role'] = 'reception'
        assert (await c.get(url)).status_code == 403
