"""Read-only, role-limited reporting over the same snapshot as the operational pages."""
from datetime import date, timedelta

import pytest

import principal_finance
from test_api import client, anyio_backend, ok
from test_access import second_device
from test_admissions import today, start
from test_portal import sign_in

pytestmark = pytest.mark.anyio
PATH = '/api/principal/overview'


async def test_director_snapshot_and_permissions(client, today, monkeypatch):
    await start(client, today, source='只在接待可見', guardian='測試家長資料', note='測試個人資料')
    default = ok(await client.get(PATH))
    assert default['period']['start'] == str(today - timedelta(days=13))
    assert default['period']['end'] == str(today)
    assert default['admissions']['current']['count'] == 1
    assert default['admissions']['cohort']['count'] == 1
    assert default['outreach']['channels'][0]['source']=='其他'
    assert default['finance']['net']==default['education']['students']==default['warehouse']['items']==0
    for private in ('只在接待可見','測試個人資料','測試家長資料','示例考生甲','13000000001','manager'):
        assert private not in str(default)
    original = principal_finance.summary
    def verify(c,*args):
        assert c.execute('SHOW transaction_read_only').fetchone()['transaction_read_only']=='on'
        assert c.execute('SHOW transaction_isolation').fetchone()['transaction_isolation']=='repeatable read'
        return original(c,*args)
    monkeypatch.setattr(principal_finance,'summary',verify)
    async with second_device() as director:
        assert (await director.get(PATH)).status_code == 401
        await sign_in(client,director,'director')
        reply = await director.get(PATH)
        assert reply.headers['cache-control']=='no-store'
        assert ok(reply)['admissions']==default['admissions']
    for role in ('academic','finance','reception','editor','store'):
        async with second_device() as other:
            await sign_in(client,other,role)
            assert (await other.get(PATH)).status_code==403


async def test_dates_and_matching_source_reports(client,today):
    yesterday = today-timedelta(days=1)
    await start(client, today)
    await start(client, yesterday, name='前期示例')
    params = dict(start=str(today),end=str(today))
    data = ok(await client.get(PATH, params=params))
    assert data['period']['previous_start']==data['period']['previous_end']==str(yesterday)
    assert data['admissions']['current']['count']==data['admissions']['previous']['count']==1
    campaign = ok(await client.get('/api/outreach/report',params=dict(scope='all',**params)))
    assert all(data['admissions']['cohort'][k]==v for k,v in campaign['total'].items())
    assert data['outreach']['submitted']==campaign['inbox']['submitted']
    leap = ok(await client.get(PATH,params={'start':'2024-02-29','end':'2024-03-01'}))
    assert leap['period']['days']==2 and leap['period']['previous_start']=='2024-02-27'
    for module in ('finance','admissions'):
        assert [row['day'] for row in leap[module]['daily']]==['2024-02-29','2024-03-01']
    for invalid in [dict(start=today),dict(end=today),dict(start='2025-02-29',end=today),
                    dict(start=today,end=yesterday),dict(start=today,end=today+timedelta(days=1)),
                    dict(start=date.min,end=today)]:
        assert (await client.get(PATH,params=invalid)).status_code==422
