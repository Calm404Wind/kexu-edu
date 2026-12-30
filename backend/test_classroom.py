"""教室設備設定、授權與不同課型的拍照政策。"""
from uuid import uuid4

import pytest

import classroom
import core
from test_access import LOGIN, PASSWORD, provision, second_device
from test_api import LESSON, ROSTER, anyio_backend, client, create, ok

pytestmark = pytest.mark.anyio
URL = "/api/classrooms"
ROOM = dict(room=LESSON["room"], size="small", has_board=False, has_camera=False, version=0)


def requires_photo(lesson):
    with core.db() as c:
        return classroom.photo_policy(c, lesson)[0]


async def test_room_photo_policy(client):
    lesson = await create(client)
    assert requires_photo(lesson)
    single = dict(lesson, kind="一對一", students=ROSTER[:1])
    assert not requires_photo(single)
    assert not requires_photo(dict(single, kind="個別調課"))
    assert requires_photo(dict(lesson, kind="個別調課", students=ROSTER[:2]))
    assert requires_photo(dict(lesson, students=ROSTER[:1]))  # 班課只剩一人仍是班課

    small = ok(await client.put(URL, json=ROOM))
    assert small == dict(ROOM, version=1)
    assert not requires_photo(lesson)
    assert not requires_photo(dict(lesson, kind="一對二", students=ROSTER[:2]))

    equipped = ok(await client.put(URL, json=dict(small, has_board=True, has_camera=True)))
    assert requires_photo(lesson)
    assert requires_photo(dict(lesson, kind="一對二", students=ROSTER[:2]))
    assert not requires_photo(single)
    no_camera = ok(await client.put(URL, json=dict(equipped, has_camera=False)))
    assert requires_photo(lesson)
    large = ok(await client.put(URL, json=dict(no_camera, size="large", has_board=False)))
    assert requires_photo(lesson)
    assert not requires_photo(single)
    assert ok(await client.get(URL)) == [large]
    assert (await client.put(URL, json=no_camera)).status_code == 409
    assert ok(await client.get(URL)) == [large]
    assert "設定教室設備" in (await client.get("/api/history")).text


async def test_room_setting_validation_and_access(client):
    assert (await client.put(URL, json=ROOM)).status_code == 404
    await create(client)
    for change in (dict(size=""), dict(has_camera=1), dict(has_board="false"), dict(room="")):
        assert (await client.put(URL, json=dict(ROOM, **change))).status_code == 422
    assert (await client.put(URL, json=dict(ROOM, version=False))).status_code == 409
    assert ok(await client.get(URL)) == []
    for role, status in (("teacher", 403), ("academic", 200)):
        attrs = {"teacher": LESSON["teacher"]} if role == "teacher" else {}
        _, credentials = await provision(client, role, **attrs)
        async with second_device() as device:
            ok(await device.post(LOGIN, json=credentials))
            ok(await device.post(PASSWORD, json=dict(old=credentials["password"], password=uuid4().hex)))
            assert (await device.get(URL)).status_code == status
            assert (await device.put(URL, json=ROOM)).status_code == status
