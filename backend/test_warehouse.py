"""Exercise warehouse endpoints in test_api's disposable PostgreSQL schema."""
import asyncio
from uuid import uuid4

import pytest

import warehouse
from test_access import LOGIN, PASSWORD, provision, second_device
from test_admissions import CLASS, advance, enrol, prepare_class, signed, today
from test_api import ROSTER, anyio_backend, client, create, ok
from test_portal import sign_in

pytestmark = pytest.mark.anyio
API = '/api/warehouse'
ITEMS, MOVE, PLAN, ROSTER_URL, ISSUE, SUMMARY = [API + '/' + part for part in
                                              ('items','move','plan','roster','issue','summary')]


async def new_item(http, code='BOOK-01', **extra):
    data = dict(kind='book', code=code, title='數學講義', edition='上冊', subject='數學') | extra
    return ok(await http.post(ITEMS, json=data))


def movement(item, kind, qty=1, **extra):
    return dict(item_id=item['id'], version=item['version'], kind=kind, qty=qty, **extra)


async def move(http, item, *args, **kwargs):
    return ok(await http.post(MOVE, json=movement(item, *args, **kwargs)))


async def state(http):
    return ok(await http.get(API))


async def group(http, members, name=CLASS):
    ok(await http.post('/api/resources', json=dict(kind='group', name=name, students=members)))


async def plan(http, item, name=CLASS, count=1):
    ok(await http.post(PLAN, json=dict(item_id=item['id'], class_name=name, per_student=count)))


async def roster(http, item, name=CLASS):
    return ok(await http.get(ROSTER_URL, params=dict(item_id=item['id'], class_name=name)))


async def issue_sheet(http, item, name=CLASS):
    sheet = await roster(http, item, name)
    return dict(sheet, students=[p['student'] for p in sheet['students'] if p['pending']],
                class_name=name, item_id=item['id'])


async def test_movement_extra_is_historical_and_validated_before_batch_debit(client):
    item = await new_item(client, extra={'資產分類': '教材'})
    item = await move(client, item, 'in', 2)
    supplier = {'供應商': '示例書局', '採購序號': 7}
    item = await move(client, item, 'in', 4, extra=supplier)
    await group(client, ROSTER[:3])
    await plan(client, item)
    sheet = await issue_sheet(client, item)
    before = await state(client)
    assert [m['extra'] for m in before['moves']] == [supplier, {}]
    invalid = movement(item, 'out', recipient='學科組', extra={'部門': []})
    assert (await client.post(MOVE, json=invalid)).status_code == 422
    for bad in (None, {'': '空標題'}, {'領用地點': '字'*501}, {str(i): i for i in range(41)}):
        assert (await client.post(ISSUE, json=dict(sheet, extra=bad))).status_code == 422
    assert await state(client) == before

    handover = {'簽收單': 'P-008', '代領': True, '箱號': 2}
    issued = ok(await client.post(ISSUE, json=dict(sheet, extra=handover)))
    original = (await state(client))['moves'][0]
    await move(client, issued, 'return', ref_id=original['id'], extra={'退回原因': '換書'})
    # Repeated app startup must leave previous entries, including the original issue, intact.
    with warehouse.core.db() as conn:
        warehouse.init(conn)
    after = await state(client)
    assert after['items'][0]['extra'] == {'資產分類': '教材'}
    assert [m['extra'] for m in after['moves']] == [{'退回原因':'換書'}, *([handover]*3), supplier, {}]
    assert after['moves'][0]['ref_id'] == original['id']
    assert after['items'][0]['quantity'] == 4


async def test_22_books_return_and_reissue(client):
    item = await move(client, await new_item(client, minimum=9), 'in', 30)
    await group(client, ROSTER[:22])
    await plan(client, item)
    sheet = await issue_sheet(client, item)
    assert len(sheet['students']) == 22
    # The same sheet can reach the server twice. Only one transaction may debit stock.
    results = await asyncio.gather(client.post(ISSUE, json=sheet), client.post(ISSUE, json=sheet))
    assert sorted(r.status_code for r in results) == [200,409]
    issued = next(ok(r) for r in results if r.status_code == 200)
    assert issued['qty'] == 22 and issued['balance'] == 8
    assert ok(await client.get(SUMMARY)) == dict(pending=0,low=1,loans=0)
    rows = (await state(client))['moves']
    assert len(rows) == 23
    assert [r['balance'] for r in rows] == list(range(8,31))
    assert all(r['batch'] == issued['batch'] and r['remaining']==1 for r in rows[:-1])
    original = rows[0]
    returned = await move(client, issued, 'return', ref_id=original['id'], recipient='不可改領用人')
    assert returned['balance'] == 9
    after = await state(client)
    assert after['items'][0]['quantity'] == 9
    assert after['moves'][1]['remaining'] == 0
    assert after['moves'][0]['recipient'] == original['recipient']
    assert after['moves'][0]['student'] == original['student']
    assert after['plans'][0].items() >= dict(students=22,need=22,issued=21,pending=1).items()
    assert ok(await client.get(SUMMARY)) == dict(pending=1,low=0,loans=0)
    double = movement(returned, 'return', ref_id=original['id'])
    assert (await client.post(MOVE, json=double)).status_code == 409
    sheet = await issue_sheet(client, item)
    assert sheet['students'] == [original['student']]
    assert ok(await client.post(ISSUE, json=sheet))['balance'] == 8


async def test_assignment_from_admissions_and_transfer(client, today):
    await prepare_class(client, today)
    item = await move(client, await new_item(client), 'in', 10)
    await plan(client, item)
    assert (await roster(client, item))['students'] == []
    row = await signed(client, today)
    assert not (await roster(client, item))['students']
    await advance(client, row, 'enrol', 'enrolled', **enrol())
    student, = (await roster(client, item))['students']
    assert student == dict(name=row['name'], student='S0001', issued=0, pending=1, other_classes=[])
    assert ok(await client.post(ISSUE, json=await issue_sheet(client, item)))['qty'] == 1

    await group(client, ['S0002'], '乙班')
    await plan(client, item, '乙班')
    ok(await client.post('/api/registry/enrol', json=dict(
        student='S0001', from_group=CLASS, to_group='乙班', day=today.isoformat(), reason='測試轉班')))
    assert (await roster(client, item))['students'] == []
    moved = await roster(client, item, '乙班')
    assert moved['students'][1] == dict(student='S0001', name=row['name'], issued=1, pending=0, other_classes=[CLASS])
    sheet = await issue_sheet(client, item, '乙班')
    assert sheet['students'] == ['S0002']
    assert (await client.post(ISSUE, json=dict(sheet,students=['S0002','S0001']))).status_code == 409
    assert (await state(client))['items'][0]['quantity'] == 9
    await plan(client, item, '乙班', 2)
    sheet = await issue_sheet(client, item, '乙班')
    assert ok(await client.post(ISSUE, json=sheet))['qty'] == 3
    newer = await new_item(client, code='BOOK-02', edition='修訂版')
    await plan(client, newer, '乙班')
    assert (await roster(client, newer, '乙班'))['students'][1]['pending'] == 1


async def test_stale_sheet_and_understock_are_atomic(client):
    item = await move(client, await new_item(client), 'in', 3)
    await group(client, ['甲'])
    await plan(client, item)
    first = await issue_sheet(client, item)
    await group(client, ['甲','乙'])
    assert (await client.post(ISSUE, json=first)).status_code == 409
    assert (await client.post(PLAN, json=dict(item_id=item['id'], class_name=CLASS,
                                              per_student=3, expected_per_student=0))).status_code == 409
    second = await issue_sheet(client, item)
    await plan(client, item, count=2)
    assert (await client.post(ISSUE, json=second)).status_code == 409
    third = await issue_sheet(client, item)
    for members, status in (([],422), (['甲','甲'],422), (['甲','丙'],409), (['甲','乙'],409)):
        assert (await client.post(ISSUE, json=dict(third,students=members))).status_code == status
    current = await state(client)
    assert current['plans'][0]['pending'] == 4
    assert len(current['moves']) == 1 and current['items'][0]['quantity'] == 3
    one = ok(await client.post(ISSUE, json=dict(third, students=['甲'])))
    assert one['qty'] == 2
    source = (await state(client))['moves'][0]
    part = await move(client, one, 'return', ref_id=source['id'])
    assert (await roster(client, item))['students'][0]['pending'] == 1
    await plan(client, item, count=0)
    assert not (await state(client))['plans']
    assert (await client.post(ISSUE, json=dict(third, version=part["version"]))).status_code == 409


async def test_equipment_and_room_link(client):
    data = dict(code='D1', title='測試儀器', kind='device', room='實驗室')
    assert (await client.post(ITEMS, json=data)).status_code == 409
    ok(await client.post('/api/resources', json=dict(kind='room',name='實驗室')))
    item = await move(client, ok(await client.post(ITEMS, json=data)), 'in')
    assert (await client.post(MOVE, json=movement(item,'out',recipient='測試員'))).status_code == 422
    loan = await move(client, item, 'loan', recipient='測試員')
    assert loan['balance'] == 0
    assert ok(await client.get(SUMMARY))['loans'] == 1
    for bad in (movement(loan,'loan',recipient='其他人'), movement(loan,'in'), movement(loan,'count',note='盤點')):
        assert (await client.post(MOVE, json=bad)).status_code == 409
    assert (await client.post(ITEMS, json=dict(loan,archived=True))).status_code == 409
    returned = await move(client, loan, 'back', ref_id=loan['move_id'])
    assert returned['balance'] == 1
    other = await move(client, returned, 'loan', recipient='測試員乙')
    assert (await client.post(MOVE, json=movement(other,'back',ref_id=loan['move_id']))).status_code == 409
    await move(client, other, 'back', ref_id=other['move_id'])
    records = await state(client)
    assert records['items'][0]['room'] in records['rooms']
    assert records['items'][0]['quantity'] == 1 and records['items'][0]['loaned'] == 0


async def test_receipt_partial_returns_and_counts(client):
    item = await move(client, await new_item(client, kind='exam'), 'in', 10)
    assert (await client.post(MOVE, json=movement(item, 'count', 0))).status_code == 422
    assert (await client.post(MOVE, json=movement(item, 'out', 2))).status_code == 422
    assert (await client.post(MOVE, json=movement(item, 'loan', recipient='組長'))).status_code == 422
    issued = await move(client, item, 'out', 7, recipient='年級組')
    assert (await client.post(MOVE, json=movement(item,'in'))).status_code == 409
    partial = await move(client, issued, 'return', 3, ref_id=issued['move_id'])
    assert partial['balance'] == 6
    another = await new_item(client, code='A2', kind='material')
    for bad in (movement(partial,'return',5,ref_id=issued['move_id']),
                movement(another,'return',1,ref_id=issued['move_id']),
                movement(partial,'return',1,ref_id=partial['move_id'])):
        assert (await client.post(MOVE, json=bad)).status_code == 409
    assert (await state(client))['moves'][1]['remaining'] == 4
    counted = await move(client, partial, 'count', 5, note='清點差異')
    assert counted['balance'] == 5 and (await state(client))['moves'][0]['delta'] == -1
    assert (await move(client, counted, 'count', 0, note='盤虧'))['balance'] == 0


async def test_catalogue_field_flexibility_history_and_archiving(client):
    custom = {'教材來源': '校本', '採購批次': 'A-1', '已審核': False, '預留份數': 3}
    item = await new_item(client, kind='material', extra=custom)
    for fields, status in (
        (dict(code='book-01',kind='book',title='重複'),409),
        (dict(item,extra={'': '未設定'}),422),
        (dict(item,extra={'年級': ['初三']}),422),
        (dict(item,minimum=True),422),
        (dict(item,archived='false'),422),
        (dict(item,quantity=-1,kind='unknown'),422),
    ):
        assert (await client.post(ITEMS, json=fields)).status_code == status
    edited = ok(await client.post(ITEMS, json=dict(item,subject='跨科',quantity=99,loaned=1)))
    actual, = (await state(client))['items']
    assert actual['subject'] == '跨科' and not (actual['quantity'] or actual['loaned'])
    assert actual['extra'] == custom
    assert (await client.post(ITEMS, json=dict(item,archived=True))).status_code == 409
    await group(client, [])
    await plan(client, edited)
    assert (await client.post(ITEMS, json=dict(edited,archived=True))).status_code == 409
    await plan(client, edited, count=0)
    received = await move(client, edited, 'in')
    assert (await client.post(ITEMS, json=dict(received,archived=True))).status_code == 409
    used = await move(client, received, 'out', recipient='辦公室')
    for fields in (dict(edition='第二版'),dict(kind='exam'),dict(code='NEW'),dict(unit='冊')):
        assert (await client.post(ITEMS, json=used|fields)).status_code == 409
    archived = ok(await client.post(ITEMS, json=dict(used,archived=True)))
    assert (await client.post(MOVE, json=movement(archived, 'in'))).status_code == 409
    assert (await client.post(PLAN, json=dict(item_id=used['id'],class_name=CLASS,per_student=1))).status_code == 409
    active = ok(await client.post(ITEMS, json=dict(archived,archived=False)))
    assert (await move(client, active,'return',ref_id=used['move_id']))['balance'] == 1


async def test_store_only_sees_distribution_details_and_director_read_only(client, today):
    await prepare_class(client,today)
    row = await signed(client,today)
    await advance(client,row,'enrol','enrolled',**enrol())
    async with second_device() as store, second_device() as office, second_device() as director:
        assert (await store.get(API)).status_code == 401
        await sign_in(client,store,'store')
        await sign_in(client,office,'academic')
        await sign_in(client,director,'director')
        item = await move(store, await new_item(office), 'in', 5)
        await plan(office,item)
        sheet = await issue_sheet(store,item)
        ok(await store.post(ISSUE,json=sheet))
        assert (await store.get('/api/registry')).status_code == 403
        assert (await store.get('/api/admissions')).status_code == 403
        for user in (store,director):
            assert ok(await user.get(SUMMARY))['pending'] == 0
            visible = str(await roster(user,item)) + str(await state(user))
            assert row['name'] in visible
            for secret in (row['phone'],row['guardian'],'HT-A','guardian','relation','grade'):
                assert secret not in visible
        for path in (ITEMS, MOVE, ISSUE, PLAN):
            assert (await director.post(path,json={})).status_code == 403


@pytest.mark.parametrize('role', ['reception','editor','finance','mentor','teacher'])
async def test_staff_without_warehouse_access_cannot_read_ledger_or_roster(client,role):
    lesson = await create(client)
    _, login = await provision(client, role, group=lesson['group'], teacher=lesson['teacher'])
    async with second_device() as device:
        ok(await device.post(LOGIN,json=login))
        ok(await device.post(PASSWORD,json=dict(old=login['password'],password=uuid4().hex)))
        for path in (API,SUMMARY,ROSTER_URL):
            assert (await device.get(path,params=dict(item_id=1,class_name=CLASS))).status_code == 403
        for path in (ITEMS,MOVE,PLAN,ISSUE):
            assert (await device.post(path,json={})).status_code == 403
