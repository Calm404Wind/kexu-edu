"""Verify principal aggregates against admissions, outreach, classes and ledger."""
import json
from datetime import timedelta

import pytest

import core
from principal_admissions import summary
from test_access import REGISTRY, second_device
from test_admissions import API, CLASS, FINANCE, SUMMARY, advance, agreement, enrol, prepare_class, start, today
from test_api import anyio_backend, client, ok
from test_outreach import report
from test_portal import sign_in
from test_web_intake import SUBMIT, family, form

pytestmark = pytest.mark.anyio


def board(today, begin=None, end=None):
    with core.db() as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        data = summary(c, begin or today, end or today, today)
        json.dumps(data)
        return data['admissions'], data['outreach']


async def test_occurrence_dates_are_separate_from_first_inquiry_batch(client, today):
    earlier = today - timedelta(days=5)
    begin = today - timedelta(days=2)
    await prepare_class(client, today)
    row = await start(client, today, first_day=earlier.isoformat(), source='小红书')
    row = await advance(client, row, 'sign', 'signed', **agreement(earlier, amount='30.01'))
    row = await advance(client, row, 'sign', 'signed', **agreement(begin, 'B', amount='99.08'))
    await advance(client, row, 'enrol', 'enrolled', **enrol())
    prospect = await start(client, today, name='新考生', source='小紅書')
    await advance(client, prospect, 'sign', 'signed', **agreement(today, 'C', amount='1.23'))
    data, web = board(today, begin)
    assert data['previous'] == dict(count=1, signed=1, contracts=1, amount=3001, enrolled=0)
    assert data['current'] == dict(count=1, signed=1, contracts=2, amount=10031, enrolled=1)
    assert data['daily'] == [
        dict(day=begin.isoformat(), count=0, signed=0, contracts=1, amount=9908, enrolled=0),
        dict(day=(begin+timedelta(days=1)).isoformat(), count=0, signed=0, contracts=0, amount=0, enrolled=0),
        dict(day=today.isoformat(), count=1, signed=1, contracts=1, amount=123, enrolled=1),
    ]
    assert data['cohort'] == dict(count=1, signed=1, direct=1, retained=1, enrolled=0,
                                  followed=0, visited=0, closed=0, withdrawn=0, unverified=0, net=0)
    assert data['todo']['signed'] == 1
    assert web['cohort']['count'] == web['submitted'] == 0
    [channel] = web['channels']
    assert channel['source'] == '小紅書' and channel['count'] == 1
    prior, _ = board(today, earlier, earlier)
    assert prior['current']['enrolled'] == 0 and prior['cohort']['enrolled'] == 1
    assert prior['todo'] == data['todo']


async def test_combined_channels_include_manual_and_repeat_only_sources(client, family, today):
    payload = form(utm_source='xhs', note='私人資訊', exam_year=today.year)
    receipt = ok(await family.post(SUBMIT, json=payload))['receipt']
    [candidate] = ok(await client.get(API))['items']
    for _ in range(2):
        candidate = await advance(client, candidate, 'follow', 'following', note='跟進問題')
    for _ in range(2):
        candidate = await advance(client, candidate, 'visit', 'visited')
    ok(await family.post(SUBMIT, json=form(utm_source='wechat', exam_year=today.year)))
    ok(await family.post(SUBMIT, json=form(utm_source='douyin', exam_year=today.year, phone='00000000902')))
    manual = await start(client, today, name='手工錄入測試', source='小红书')
    await advance(client, manual, 'book', 'booked', appointment=today.isoformat()+'T11:00')
    private = await start(client, today, source='家長的私密聯絡資料')
    await advance(client, private, 'close', 'closed', note='暫不報讀')
    data, web = board(today)
    expected = await report(client, scope='all', start=today, end=today)
    first_web = await report(client, start=today, end=today)
    assert data['cohort'] == dict(**expected['total'], withdrawn=0, retained=0, unverified=0, net=0)
    assert web['cohort'] == dict(**first_web['total'], withdrawn=0, retained=0, unverified=0, net=0)
    assert data['todo'] == dict(**ok(await client.get(SUMMARY)), unread=3, review=1)
    assert (web['submitted'],web['repeat'],web['pending']) == (3,1,1)
    channels = {r['source']:r for r in web['channels']}
    assert set(channels) == {'小紅書','微信','抖音','其他'}
    assert channels['小紅書']['count'] == 2 and channels['小紅書']['submitted'] == 1
    assert channels['微信']['repeat'] == 1 and not channels['微信']['count']
    assert channels['抖音']['pending'] == 1 and not channels['抖音']['count']
    assert channels['其他']['closed'] == 1
    for value in (payload['phone'], payload['guardian'], payload['note'], receipt, private['source'], manual['name']):
        assert value not in str((data, web))


async def test_cash_and_withdrawals_follow_linked_contracts_and_current_rosters(client, family, today):
    await prepare_class(client, today)
    await prepare_class(client, today, group='其他班')
    ok(await family.post(SUBMIT, json=form(utm_source='xhs',exam_year=today.year)))
    [row] = ok(await client.get(API))['items']
    for code in ['A','B']:
        row = await advance(client, row, 'sign', 'signed', **agreement(today, code))
    row = await advance(client, row, 'enrol', 'enrolled', **enrol())
    detail = ok(await client.get(f"{API}/{row['id']}"))
    first, second = [r['finance_id'] for r in detail['contracts']]
    unrelated = ok(await client.post(FINANCE+'contract', json=agreement(today, 'C', student=row['student'])))['id']
    for account, amount in ((first, '50.15'), (second, '100.09'), (unrelated, '999.99')):
        ok(await client.post(FINANCE+'receipt', json=dict(account=account, proof=str(account), qty=1, amount=amount)))
    extra = ok(await client.post(FINANCE+'receipt', json=dict(account=first, proof='extra', qty=0, amount='12.55')))
    ok(await client.post(FINANCE+'reverse', json=dict(id=extra['id'],note='更正')))
    request = ok(await client.post(FINANCE+'request', json=dict(account=first, amount='5.17',qty=0,note='退差額')))
    async with second_device() as director:
        await sign_in(client, director, 'director')
        ok(await director.post(FINANCE+'approve', json=dict(id=request['id'],note='核對完成')))
    assert board(today)[0]['cohort']['net'] == 15024
    ok(await client.post(FINANCE+'refund', json=dict(id=request['id'],proof='RF')))
    data, web = board(today)
    assert data['cohort'] == web['cohort']
    assert data['cohort']['count'] == data['cohort']['signed'] == data['cohort']['retained'] == 1
    assert data['cohort']['net'] == web['channels'][0]['net'] == 14507
    assert data['cohort']['withdrawn'] == 0

    async def change(old, new):
        ok(await client.post(REGISTRY+'/enrol', json=dict(student=row['student'], from_group=old, to_group=new,
                                                           day=today.isoformat(), reason='測試班級異動')))
        return board(today)

    moved, _ = await change(CLASS, '其他班')
    assert moved['cohort']['withdrawn'] == 0
    dropped, messages = await change('其他班', '')
    for r in (dropped['cohort'], messages['cohort'], messages['channels'][0]):
        assert r['enrolled'] == r['withdrawn'] == 1
        assert r['retained'] == 0 and r['net'] == 14507
    back, _ = await change('', CLASS)
    assert back['cohort'] == data['cohort']


async def test_new_admission_does_not_erase_previous_exit_of_same_student(client, today):
    # All enrolment events happen on the same day. Only their order can
    # distinguish a previous withdrawal from the new cohort's later activity.
    earlier = today - timedelta(days=7)
    await prepare_class(client, today)
    old = await start(client, today, source='小紅書', first_day=earlier.isoformat())
    old = await advance(client, old, 'sign', 'signed', **agreement(today))
    old = await advance(client, old, 'enrol', 'enrolled', **enrol())
    change = dict(student=old['student'], from_group=CLASS, to_group='', day=today.isoformat(), reason='退出')
    ok(await client.post(REGISTRY+'/enrol', json=change))
    current = await start(client, today, source='微信', exam_year=today.year+1)
    current = await advance(client, current, 'sign', 'signed', **agreement(today, 'HT-B'))
    await advance(client, current, 'enrol', 'enrolled', **enrol(mode='existing'))
    prior, _ = board(today, earlier, earlier)
    latest, _ = board(today)
    all_cases, channels = board(today, earlier)
    assert prior['cohort']['withdrawn'] == 1 and not prior['cohort']['retained']
    assert latest['cohort']['withdrawn'] == 0 and latest['cohort']['retained'] == 1
    assert all_cases['cohort']['signed'] == 2 and all_cases['cohort']['retained'] == 1
    assert {r['source']:r['withdrawn'] for r in channels['channels']} == {'小紅書':1, '微信':0}
    ok(await client.post(REGISTRY+'/enrol', json=change))
    assert board(today, earlier)[0]['cohort']['withdrawn'] == 2
    # The second case's manual reinstatement only restores its own retention.
    ok(await client.post(REGISTRY+'/enrol', json=dict(change, from_group='', to_group=CLASS, reason='復讀')))
    assert board(today, earlier)[0]['cohort'] == all_cases['cohort']
    # Without a trustworthy boundary we must not guess which case to charge.
    with core.db() as c:
        c.execute("UPDATE enrolment_event SET reason='舊系統匯入' WHERE reason=%s", (f"招生轉入 #{old['id']}",))
    assert board(today, earlier)[0]['cohort']['withdrawn'] == 0
    assert board(today, earlier)[0]['cohort']['unverified'] == 2


async def test_leaving_one_of_two_groups_is_not_an_exit_between_cohorts(client, today):
    for group in (CLASS, '其他班'):
        await prepare_class(client, today, group=group)
    old = await start(client, today)
    old = await advance(client, old, 'sign', 'signed', **agreement(today))
    old = await advance(client, old, 'enrol', 'enrolled', **enrol())
    for source, target in [('', '其他班'), (CLASS, '')]:
        ok(await client.post(REGISTRY+'/enrol', json=dict(student=old['student'], from_group=source,
                            to_group=target, day=today.isoformat(), reason='調整班級')))
    current = await start(client, today, exam_year=today.year+1)
    current = await advance(client, current, 'sign', 'signed', **agreement(today, 'HT-B'))
    await advance(client, current, 'enrol', 'enrolled', **enrol(mode='existing'))
    assert board(today)[0]['cohort']['withdrawn'] == 0
