"""Warehouse file versions and visibility in test_api's disposable PostgreSQL schema."""
import asyncio
from io import BytesIO
import json
from urllib.parse import quote
from uuid import uuid4

from openpyxl import Workbook
from PIL import Image
import pytest

from test_access import LOGIN, PASSWORD, provision, second_device
from test_api import anyio_backend, client, create, ok
from test_portal import sign_in
from warehouse_files import MAX_BYTES

pytestmark = pytest.mark.anyio
ITEMS = '/api/warehouse/items'
FILES = '/api/warehouse/files'
PDF = b'%PDF-1.7\nsample\n%%EOF'
SECOND = PDF.replace(b'sample', b'second')


async def item(client, kind='book'):
    return ok(await client.post(ITEMS, json=dict(
        title='教學範例', kind=kind, code='TEST-' + kind, edition='秋季', subject='數學', note='庫存私註')))


async def upload(client, row, body=PDF, **changes):
    meta = dict(item_id=row['id'], filename='數學 A.pdf', document='數學練習', note='內部紀錄') | changes
    return await client.post(FILES, content=body, headers={
        'Content-Type':'application/octet-stream',
        'X-Edu-File': quote(json.dumps(meta, ensure_ascii=False), safe=''),
    })


async def publish(device, file, shared=True):
    return await device.post(f"{FILES}/{file['id']}/share",
                             json=dict(shared=shared, revision=file['revision']))


def path(file):
    return f"{FILES}/{file['id']}"


async def versions(device, row):
    return ok(await device.get(FILES, params={'item_id':row['id']}))


async def test_version_history_and_release(client):
    row = await item(client)
    first = ok(await upload(client, row, shared=True))
    second = ok(await upload(client, row, SECOND, filename='第二版.pdf', previous=1))
    other = ok(await upload(client, row, document='閱讀說明', shared=True))
    assert (first['version'], second['version'], other['version']) == (1,2,1)
    assert [r['id'] for r in ok(await client.get(FILES))] == [other['id'], first['id']]
    assert (await upload(client, row, previous=1)).status_code == 409
    assert (await client.post(ITEMS, json=dict(row, edition='夏季'))).status_code == 409
    ok(await publish(client, second))
    assert (await publish(client, first)).status_code == 409
    assert [r['id'] for r in ok(await client.get(FILES))] == [other['id'], second['id']]
    history = await versions(client, row)
    assert [r['shared'] for r in history] == [True, True, False]
    assert history[1]['size'] == len(SECOND)
    original = await client.get(path(first))
    assert original.content == PDF
    assert original.headers['Content-Disposition'].startswith('attachment;')
    assert quote('數學 A.pdf') in original.headers['Content-Disposition']
    assert original.headers['X-Content-Type-Options'] == 'nosniff'
    assert '內部紀錄' not in (await client.get('/api/history')).text
    ok(await publish(client, history[1], False))
    assert len(ok(await client.get(FILES))) == 1


@pytest.mark.parametrize('role', ['teacher','mentor'])
async def test_teaching_staff_only_see_explicitly_shared_versions(client, role):
    row = await item(client, 'exam')
    first = ok(await upload(client, row, shared=True))
    second = ok(await upload(client, row, SECOND, shared=True))
    lesson = await create(client)
    _, login = await provision(client, role, group=lesson['group'], teacher=lesson['teacher'])
    async with second_device() as device:
        ok(await device.post(LOGIN, json=login))
        ok(await device.post(PASSWORD, json=dict(old=login['password'], password=uuid4().hex)))
        assert (await device.get('/api/warehouse')).status_code == 403
        assert (await device.get(FILES, params={'item_id':row['id']})).status_code == 403
        assert (await upload(device, row)).status_code == 403
        assert (await publish(device, second, False)).status_code == 403
        assert (await device.get(path(first))).status_code == 404
        assert (await device.get(path(second))).content == SECOND
        library = await device.get(FILES)
        entry, = ok(library)
        assert entry['version'] == 2 and entry['subject'] == '數學'
        assert not {'revision','operator','note','content'}.intersection(entry)
        for private in ('庫存私註','內部紀錄'):
            assert private not in library.text
        ok(await client.post(ITEMS, json=dict(row, archived=True)))
        assert ok(await device.get(FILES)) == []
        assert (await device.get(path(second))).status_code == 404
        assert (await client.get(path(second))).content == SECOND
        assert (await upload(client, row)).status_code == 409


async def test_warehouse_device_files_and_director_read_only(client):
    row = await item(client, 'device')
    async with second_device() as store, second_device() as view:
        await sign_in(client, store, 'store')
        await sign_in(client, view, 'director')
        first = ok(await upload(store, row))
        assert (await upload(store, row, shared=True)).status_code == 422
        assert (await publish(store, first)).status_code == 409
        assert (await view.get(path(first))).content == PDF
        assert len(await versions(view, row)) == 1
        assert (await upload(view, row)).status_code == 403
        assert (await publish(view, first)).status_code == 403


@pytest.mark.parametrize('role',['finance','editor','reception'])
async def test_other_roles_cannot_access_resources(client, role):
    row = await item(client)
    file = ok(await upload(client, row, shared=True))
    async with second_device() as device:
        assert (await device.get(path(file))).status_code == 401
        await sign_in(client, device, role)
        assert (await device.get(FILES)).status_code == 403
        assert (await device.get(path(file))).status_code == 403
        assert (await upload(device, row)).status_code == 403


async def test_formats_and_size_limits(client):
    row = await item(client, 'material')
    assert (await client.post(FILES, content=PDF)).status_code == 422
    for name, body in [('測試.exe', PDF), ('../測試.pdf', PDF), ('試題.pdf', b''),
                       ('試題.docx', PDF), ('測試.jpg', b'ordinary text')]:
        assert (await upload(client, row, body, filename=name)).status_code == 422
    assert (await upload(client, row, shared='false')).status_code == 422
    assert (await upload(client, row, b'a'*(MAX_BYTES+1))).status_code == 413
    assert not await versions(client, row)
    excel, png = BytesIO(), BytesIO()
    Workbook().save(excel)
    Image.new('RGB', (1,1), 'white').save(png, 'PNG')
    for filename, file in [('教材.xlsx', excel), ('圖.png', png)]:
        saved = ok(await upload(client, row, file.getvalue(), filename=filename))
        assert (await client.get(path(saved))).content == file.getvalue()


async def test_concurrent_updates_create_a_single_version(client):
    row = await item(client)
    results = await asyncio.gather(*(upload(client, row, previous=0, shared=True) for _ in range(2)))
    assert sorted(r.status_code for r in results) == [200,409]
    assert len(await versions(client, row)) == 1
