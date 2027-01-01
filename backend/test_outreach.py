"""First touch attribution and role boundaries on test_api's disposable schema."""
from datetime import timedelta
from io import BytesIO
from urllib.parse import parse_qs, urlsplit

import pytest
from PIL import Image

import core
import outreach
from test_access import second_device
from test_admissions import API, advance, agreement, enrol, post, prepare_class, start, today
from test_api import anyio_backend, client, ok
from test_portal import sign_in
from test_web_intake import INBOX, SUBMIT, family, form

pytestmark = pytest.mark.anyio
REPORT = '/api/outreach/report'
QR = '/api/outreach/qr'


async def report(device, **filters):
    return ok(await device.get(REPORT, params=filters))


async def test_first_channel_gets_one_conversion_through_enrolment(client, family, today):
    await prepare_class(client, today)
    payload = form(utm_source='xhs', utm_campaign='春季', utm_content='海報A',
                   exam_year=today.year, consent=True)
    ok(await family.post(SUBMIT, json=payload))
    [row] = ok(await client.get(API))['items']
    assert (await post(client, row, 'edit', source='其他')).status_code == 409
    assert (await post(client, row, 'web', note='偽造官網諮詢')).status_code == 404
    for note in ('回覆課程問題','邀約到訪'):
        row = await advance(client, row, 'follow', 'following', note=note)
    row = await advance(client, row, 'book', 'booked', appointment=today.isoformat()+'T17:00')
    for _ in range(2):
        row = await advance(client, row, 'visit', 'visited')
    row = await advance(client, row, 'sign', 'signed', **agreement(today))
    row = await advance(client, row, 'enrol', 'enrolled', **enrol())
    # A later message from another channel belongs in the inbox, never in that channel's funnel.
    ok(await family.post(SUBMIT, json=form(utm_source='wechat', exam_year=today.year)))
    ok(await family.post(SUBMIT, json=form(utm_source='douyin', exam_year=today.year, phone='00000000402')))
    data = await report(client)
    assert data['inbox'] == dict(submitted=3, repeat=1, pending=1)
    assert {r['source']:(r['submitted'],r['repeat'],r['pending']) for r in data['received']} == {
        '小紅書':(1,0,0), '微信':(1,1,0), '抖音':(1,0,1)}
    assert data['total'] == dict(count=1, followed=1, visited=1, signed=1, enrolled=1, closed=0, direct=0)
    assert data['rows'] == [dict(label='小紅書',source='小紅書',campaign='',content='',**data['total'])]
    assert (await report(client, scope='all'))['total'] == data['total']
    revisit = await report(client, source='wechat')
    assert revisit['inbox'] == dict(submitted=1, repeat=1, pending=0) and not revisit['rows']
    assert revisit['received'] == [dict(source='微信',**revisit['inbox'])]
    [group] = (await report(client, by='content'))['rows']
    assert (group['source'],group['campaign'],group['content']) == ('小紅書','春季','海報A')
    detail = ok(await client.get(f"{API}/{row['id']}"))
    assert detail['item']['stage']=='enrolled'
    assert [w['source'] for w in detail['web']] == ['微信','小紅書']


async def test_manual_referrals_dates_and_breakdowns(client, family, today):
    earlier = today - timedelta(days=14)
    await start(client, today, name='測試甲', phone='00000000421', first_day=earlier.isoformat(),
                source='小红书')
    # A previously registered caller can leave a message, without changing the original attribution.
    ok(await family.post(SUBMIT, json=form(name='測試甲', phone='00000000421',
                                          exam_year=today.year, utm_source='wechat')))
    for source, key, name in [('xhs','junior','測試乙'), ('xhs','senior','測試丙'),
                              ('douyin','junior','測試丁')]:
        ok(await family.post(SUBMIT, json=form(name=name, program_id=key, utm_source=source,
                                              utm_campaign='春招', utm_content='短片')))
    items = {x['name']:x for x in ok(await client.get(API))['items']}
    await advance(client, items['測試乙'], 'sign', 'signed', **agreement(today))
    await advance(client, items['測試丁'], 'close', 'closed', note='本次不報讀')
    data = await report(client)
    assert data['inbox'] == dict(submitted=4, repeat=1, pending=0)
    assert data['total'] == dict(count=3, followed=0, visited=0, signed=1, enrolled=0, closed=1, direct=1)
    assert (await report(client, scope='all', source='xhs'))['total']['count']==3
    assert (await report(client, scope='all', program_id='junior'))['total']['count']==3
    assert (await report(client, scope='all', start=earlier, end=earlier))['total']['count']==1
    assert (await report(client, scope='all', start=today, end=today))['total']['count']==3
    assert (await report(client, end=earlier))['inbox']['submitted']==0
    assert not (await report(client, start=today + timedelta(days=1)))['rows']
    assert (await report(client, track='高考'))['total']['count']==1
    assert (await report(client, source='xhs', track='中考'))['total']['signed']==1
    programs = (await report(client, by='program'))['rows']
    assert {g['label']:g['count'] for g in programs} == {'中考全科班':2,'夏考精讲小班':1}
    for by in ('campaign','content'):
        groups = (await report(client, by=by))['rows']
        assert {(g['source'],g['campaign'],g['count']) for g in groups} == {('小紅書','春招',2),('抖音','春招',1)}
    weeks = (await report(client, by='week', scope='all'))['rows']
    monday = today - timedelta(days=today.weekday())
    assert [w['label'] for w in weeks]==[monday.isoformat(), (monday-timedelta(days=14)).isoformat()]
    for filters in (dict(start=today, end=earlier),dict(start='bad-date'),dict(by='phone'),
                    dict(scope='any'),dict(track='其他'),dict(source='invalid'),dict(program_id='?')):
        assert (await client.get(REPORT, params=filters)).status_code==422


async def test_editor_sees_aggregates_without_free_text_or_admissions_access(client, family, today):
    manual = await start(client, today, source='私下聯絡林家長', program='某考生專屬班')
    payload = form(utm_source='xhs', note='獨有的留言', questions=['獨有的問題'])
    receipt = ok(await family.post(SUBMIT, json=payload))['receipt']
    assert (await family.get(REPORT)).status_code==(await family.get(QR)).status_code==401
    async with second_device() as editor, second_device() as finance:
        await sign_in(client, editor, 'editor')
        await sign_in(client, finance, 'finance')
        for by in ('source','program','campaign','content','week'):
            result = await report(editor, scope='all', by=by)
            assert result['total']['count']==2
            for private in (manual['source'], manual['program'], payload['phone'], payload['guardian'],
                            payload['name'],payload['note'],payload['questions'][0],receipt,payload['request_id']):
                assert private not in str(result)
        for path in (API, INBOX):
            assert (await editor.get(path)).status_code==403
        assert (await finance.get(REPORT)).status_code==(await finance.get(QR)).status_code==403


async def test_local_qr_and_public_configuration(client, family, monkeypatch):
    captured = []
    make = outreach.qrcode.make

    def record_target(url, **kwargs):
        captured.append(urlsplit(url))
        return make(url, **kwargs)

    monkeypatch.setattr(outreach.qrcode, 'make', record_target)
    config = ok(await family.get('/family/config'))
    assert config['available'] and set(config)=={'available','channels','programs','exam_year'}
    async with second_device() as editor:
        await sign_in(client, editor, 'editor')
        params = {'utm_source':'xhs', 'utm_campaign':'春季 報讀', 'utm_content':'海報-1', 'class':'junior'}
        image = await editor.get(QR,params=params)
        assert image.status_code==200 and image.headers['content-type']=='image/png'
        with Image.open(BytesIO(image.content)) as png:
            assert png.format=='PNG' and png.width==png.height and png.width>100
            png.verify()
        [target] = captured
        assert (target.scheme,target.netloc,target.path)==('http','127.0.0.1:8793','/family/consult.html')
        assert parse_qs(target.query)=={k:[v] for k,v in params.items()}
        assert (await editor.get(QR, params=dict(landing='home'))).status_code==200
        assert captured[-1].path=='/family/'
        for invalid in (dict(landing='external'), dict(utm_source='madeup'), {'class':'unknown'},
                        dict(utm_campaign='https://example.org'), dict(utm_content='00000000401')):
            assert (await editor.get(QR, params=invalid)).status_code==422
        monkeypatch.setattr(core, 'portal_preview', lambda: False)
        assert (await editor.get(QR)).status_code==(await family.get('/family/config')).status_code==404
        assert not (await report(editor))['available']
