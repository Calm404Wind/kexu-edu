"""Exercise family submissions and staff reconciliation on disposable schemas only."""
import asyncio
from uuid import uuid4

import pytest

import core
import engine as E
import outreach_config
import web_intake
from test_access import second_device
from test_api import anyio_backend, client, ok
from test_portal import sign_in

pytestmark = pytest.mark.anyio
SUBMIT = '/family/submit'
INBOX = '/api/admissions/web/inbox'
SUMMARY = '/api/admissions/web/summary'


@pytest.fixture
async def family(client, monkeypatch):
    # The client fixture already installed its isolated connection factory.
    monkeypatch.setattr(core, 'portal_preview', lambda: True)
    monkeypatch.setenv('EDU_PORT', '8793')
    monkeypatch.delenv('EDU_LAN_IP', raising=False)
    monkeypatch.setattr(outreach_config, 'programs', lambda: [
        dict(id='junior', name='中考全科班', track='中考'),
        dict(id='senior', name='夏考精讲小班', track='高考'),
    ])
    async with second_device() as device:
        yield device


def form(**kwargs):
    return dict(dict(request_id=str(uuid4()), name='測試小林', guardian='林家長', phone='00000000401',
                     program_id='junior', exam_year=2028, privacy=True, website=''), **kwargs)


def resolve(row):
    return f"/api/admissions/web/{row['id']}/resolve"


async def test_first_inquiry_and_network_retries(client, family):
    async with second_device() as desk:
        credentials = await sign_in(client, desk, 'reception')
        payload = form(utm_source='xhs', utm_campaign='2028 春季', utm_content='海報-A',
                       declared_source='wechat', subjects='物理', questions=['怎樣報名？'], note='請說明課程週期',
                       source='假渠道', owner='manager', stage='signed', track='高考', case_id=99)
        a, b = await asyncio.gather(*(family.post(SUBMIT, json=payload) for _ in range(2)))
        receipt = ok(a)
        assert receipt == ok(b) and set(receipt) == {'ok', 'receipt'} and receipt['ok']
        assert (await family.post(SUBMIT, json=dict(payload, name='另一位'))).status_code == 409
        assert ok(await desk.get(SUMMARY)) == {'unread': 1, 'review': 0}
        inbox = ok(await desk.get(INBOX))
        assert inbox['channels']['wechat'] == '微信'
        [row] = inbox['items']
        assert row['receipt'] == receipt['receipt'] and 'request_id' not in row
        assert row['status'] == 'new' and row['first_case'] and not row['handled']
        assert row['utm_source'] == 'xhs' and row['declared_source'] == 'wechat'
        assert row['questions'] == payload['questions'] and row['subjects'] == '物理'
        with core.db() as c:
            [case] = c.execute('SELECT *, current_date AS today FROM admission_case').fetchall()
            assert case['id'] == row['case_id'] and case['owner'] == credentials['username']
            assert case['source'] == '小紅書' and case['stage'] == 'new'
            assert case['track'] == '中考' and case['program'] == '中考全科班'
            assert case['first_day'] == case['today'] and not case['consent']
            [event] = c.execute('SELECT * FROM admission_event').fetchall()
            assert event['operator'] == '官網' and event['kind'] == 'create'
            assert payload['note'] in event['note']
            logs = str(c.execute('SELECT detail FROM activity').fetchall())
            assert all(payload[key] not in logs for key in ('phone','guardian','name','note'))
        ok(await desk.post(resolve(row), json={'action':'read'}))
        assert ok(await client.get(SUMMARY)) == {'unread': 0, 'review': 0}
        assert ok(await family.post(SUBMIT, json=payload)) == receipt
        assert ok(await client.get(INBOX))['items'][0]['handled_by'] == credentials['username']


async def test_returning_family_separate_siblings_and_cohorts(client, family):
    first = ok(await family.post(SUBMIT, json=form(declared_source='parent', consent=True)))
    [row] = ok(await client.get(INBOX))['items']
    ok(await client.post(resolve(row), json={'action':'read'}))
    with core.db() as c:
        c.execute("UPDATE admission_case SET stage='closed'")
    payload = form(name='測 試小林', guardian='其他家長', phone='000 0000-0401',
                   utm_source='douyin', consent=False, note='想再了解一下')
    second = ok(await family.post(SUBMIT, json=payload))
    assert set(first) == set(second) and first != second
    assert ok(await client.get(SUMMARY)) == {'unread': 1, 'review': 0}
    repeat, original = ok(await client.get(INBOX))['items']
    assert repeat['case_id'] == original['case_id'] and repeat['source'] == '抖音'
    assert repeat['status'] == 'repeat' and not repeat['first_case'] and original['handled']
    with core.db() as c:
        [case] = c.execute('SELECT * FROM admission_case').fetchall()
        assert case['source'] == '家長介紹' and case['phone'] == '00000000401'
        assert case['guardian'] == '林家長' and case['stage'] == 'closed' and case['consent']
        assert case['owner'] == 'manager' and case['version'] == 2
        [event] = c.execute("SELECT * FROM admission_event WHERE kind='web'").fetchall()
        assert event['operator'] == '官網' and payload['note'] in event['note']
    for payload in [form(name='測試小林二', utm_source='unlisted', declared_source='xhs'),
                    form(exam_year=2029, utm_source='website', utm_campaign='招生', declared_source='xhs'),
                    form(program_id='senior')]:
        ok(await family.post(SUBMIT, json=payload))
    items = ok(await client.get(INBOX))['items']
    assert [x['source'] for x in items[:3]] == ['官網','官網','未知']
    assert len({x['case_id'] for x in items}) == 4 and all(x['case_id'] for x in items)


async def test_same_name_mismatch_needs_staff_decision(client, family):
    for payload in [form(), form(name='測試小梁'), form(phone='00000000402'), form(phone='00000000403')]:
        ok(await family.post(SUBMIT, json=payload))
    assert ok(await client.get(SUMMARY)) == {'unread':4, 'review':2}
    link, new, other, original = ok(await client.get(INBOX))['items']
    assert link['case_ids'] == new['case_ids'] == [original['case_id']]
    assert link['case_id'] is None and link['status'] == 'review'
    assert (await client.post(resolve(link), json={'action':'read'})).status_code == 422
    assert (await client.post(resolve(link), json=dict(action='link',case_id=other['case_id']))).status_code == 409
    result = await asyncio.gather(*(client.post(resolve(link), json=dict(action='link',
                                    case_id=original['case_id'])) for _ in range(2)))
    assert sorted(r.status_code for r in result) == [200,409]
    assert (await client.post(resolve(new), json={'action':'new'})).status_code == 422
    with core.db() as c:
        day = c.execute("""UPDATE web_inquiry SET created=created-interval '1 day'
                WHERE id=%s RETURNING created::date AS day""", (new['id'],)).fetchone()['day']
    fresh = ok(await client.post(resolve(new), json=dict(action='new',reason='不同考生')))
    assert fresh['case_id'] != original['case_id']
    link, new, *_ = ok(await client.get(INBOX))['items']
    assert link['handled'] and link['case_id'] == original['case_id'] and link['status']=='repeat'
    assert new['handled'] and new['first_case'] and new['status']=='new'
    assert ok(await client.get(SUMMARY)) == {'unread':2, 'review':0}
    with core.db() as c:
        assert c.execute('SELECT first_day FROM admission_case WHERE id=%s',
                         (fresh['case_id'],)).fetchone()['first_day'] == day
        assert c.execute("SELECT count(*) AS n FROM admission_event WHERE kind='web'").fetchone()['n']==1
        # Two different files may list the same contact. An exact phone match is then ambiguous.
        c.execute("UPDATE admission_case SET phone='00000000401' WHERE id=%s", (fresh['case_id'],))
    ok(await family.post(SUBMIT, json=form()))
    check = ok(await client.get(INBOX))['items'][0]
    assert check['status'] == 'review' and set(check['case_ids']) == {fresh['case_id'],original['case_id']}


async def test_public_validation_and_local_guards(client, family, monkeypatch):
    for invalid in (dict(name=''), dict(guardian=None), dict(privacy=1), dict(consent='yes'),
                    dict(website='https://invalid'), dict(exam_year=2100), dict(program_id='other'),
                    dict(phone='123456'), dict(phone='00000000401x'), dict(request_id='guess'),
                    dict(note='文'*351), dict(questions=['題']*11), dict(questions=['題'*121]),
                    dict(utm_campaign='https://example.org'), dict(utm_content='00000000401')):
        response = await family.post(SUBMIT, json=form(**invalid))
        assert response.status_code == 422 and set(response.json()) == {'message'}
    assert (await family.post(SUBMIT, json=form(),headers={'X-Edu':''})).status_code == 403
    assert (await family.post(SUBMIT, json=form(note='a'*17000))).status_code == 413
    assert (await family.get(INBOX)).status_code == (await family.get(SUMMARY)).status_code == 401
    monkeypatch.setenv('EDU_PORT','8790')
    assert (await family.post(SUBMIT, json=form())).status_code == 404
    monkeypatch.setenv('EDU_PORT','8793')
    monkeypatch.setattr(core, 'portal_preview', lambda: False)
    assert (await family.post(SUBMIT, json=form())).status_code == 404
    assert not ok(await client.get(INBOX))['items']


async def test_limits_allow_safe_retries_and_staff_permissions(client, family, monkeypatch):
    monkeypatch.setattr(web_intake, 'MAX_PER_PHONE', 2)
    monkeypatch.setattr(web_intake, 'MAX_PER_MINUTE', 3)
    payload = form()
    receipt = ok(await family.post(SUBMIT, json=payload))
    ok(await family.post(SUBMIT, json=form()))
    assert (await family.post(SUBMIT, json=form(phone='000-0000-0401'))).status_code == 429
    ok(await family.post(SUBMIT, json=form(phone='00000000402')))
    assert (await family.post(SUBMIT, json=form(phone='00000000403'))).status_code == 429
    assert ok(await family.post(SUBMIT, json=payload)) == receipt
    async with second_device() as director, second_device() as editor:
        await sign_in(client, director, 'director')
        await sign_in(client, editor, 'editor')
        items = ok(await director.get(INBOX))['items']
        assert len(items) == 3 and ok(await director.get(SUMMARY))['review'] == 1
        assert (await director.post(resolve(items[-1]), json=dict(action='read'))).status_code == 403
        assert (await editor.get(INBOX)).status_code == (await editor.get(SUMMARY)).status_code == 403


async def test_rollback_retry_and_assignment_when_reception_inactive(client, family, monkeypatch):
    async with second_device() as desk, second_device() as office:
        await sign_in(client, desk, 'reception')
        credentials = await sign_in(client, office, 'academic')
        with core.db() as c:
            c.execute("UPDATE staff_account SET active=false WHERE role='reception'")
        payload = form(questions=['題'*120]*10, note='備'*350)
        audit = core.audit

        def fail_after_insertion(c, action, detail):
            if action == '官網收件':
                raise E.ScheduleError('測試寫入失敗', 503)
            audit(c, action, detail)

        with monkeypatch.context() as patch:
            patch.setattr(core, 'audit', fail_after_insertion)
            assert (await family.post(SUBMIT, json=payload)).status_code == 503
        assert not ok(await office.get(INBOX))['items']
        assert not ok(await office.get('/api/admissions'))['items']
        ok(await family.post(SUBMIT, json=payload))
        [row] = ok(await office.get(INBOX))['items']
        assert row['questions'] == payload['questions'] and row['note'] == payload['note']
        [case] = ok(await office.get('/api/admissions'))['items']
        assert case['owner'] == credentials['username'] and len(case['note']) <= 1000
        ok(await office.post(resolve(row), json=dict(action='read')))
