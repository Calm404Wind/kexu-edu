"""Set TEST_DATABASE_URL to a PostgreSQL 16 test database with btree_gist.

Each test runs in its own ephemeral schema, including the two-connection test.
"""
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.rows import dict_row

import engine as e


MON = "2026-04-13"
SAT = "2026-04-18"
PHYSICS = dict(date=SAT, start="16:10", end="18:10", teacher="甲", subject="物理",
               group="初三 A", room="R6", students=["學員 1", "學員 2"])
ENGLISH = dict(date=SAT, start="18:00", end="20:00", teacher="乙", subject="英語",
               group="初三 B", room="R7", students=["學員 3"])


@pytest.fixture
def database():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("須提供 TEST_DATABASE_URL")
    schema = "edu_test_" + uuid4().hex
    ident = sql.Identifier(schema)
    with psycopg.connect(dsn, autocommit=True, row_factory=dict_row) as admin:
        assert admin.execute("SELECT 1 FROM pg_extension WHERE extname='btree_gist'").fetchone()
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(ident))
        try:
            def connect():
                db = psycopg.connect(dsn, autocommit=True, row_factory=dict_row)
                db.execute(sql.SQL("SET search_path TO {}, public").format(ident))
                assert db.execute("SELECT current_schema() AS s").fetchone()["s"] == schema
                return db
            with connect() as db:
                e.init_db(db)
                assert db.execute("""
                    SELECT count(*) AS n FROM pg_tables WHERE schemaname=current_schema()
                    AND tablename IN ('lesson','lesson_member','teacher_rest','resource_booking')
                """).fetchone()["n"] == 4
                yield db, connect
        finally:
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(ident))


@pytest.mark.parametrize("key,reason", [("group", "班級"), ("teacher", "教師"),
                                       ("students", "學生"), ("room", "教室")])
def test_overlap(database, key, reason):
    db, _ = database
    with db.transaction():
        first = e.create_lesson(db, PHYSICS)
        with pytest.raises(e.ScheduleError) as exc:
            e.create_lesson(db, {**ENGLISH, key: PHYSICS[key]})
        assert exc.value.status == 409
        assert exc.value.conflicts[0]["minutes"] == 10
        assert exc.value.conflicts[0]["type"] == reason
        assert e.list_lessons(db, MON) == [first]
        e.create_lesson(db, dict(PHYSICS, start="18:10", end="19:10"))
        assert len(e.list_lessons(db, MON)) == 2
    assert not e.list_lessons(db, "2026-04-20")


def test_rests(database):
    db, _ = database
    data = dict(date=SAT, start="17:35", end="18:15", teacher=" 甲 ")
    rest = e.add_rest(db, data)
    assert e.list_rests(db, MON) == [rest]
    with pytest.raises(e.ScheduleError) as exc:
        e.create_lesson(db, PHYSICS)
    assert exc.value.conflicts[0]["type"] == "教師休息"
    assert exc.value.conflicts[0]["minutes"] == 35
    e.cancel_rest(db, rest["id"])
    e.create_lesson(db, PHYSICS)
    with pytest.raises(e.ScheduleError):
        e.add_rest(db, data)
    assert not e.list_rests(db, MON)


def test_transfer(database):
    db, _ = database
    parent = e.create_lesson(db, dict(PHYSICS, kind="自習", subject="自習",
                                      students=[f"學員 {n}" for n in range(1, 31)]))
    sub = dict(PHYSICS, kind="一對一", students=["學員 1"], group="", room="R1",
               origin_id=parent["id"])
    with pytest.raises(e.ScheduleError):
        e.create_lesson(db, sub)  # same teacher, original booking must survive
    assert e.list_lessons(db, MON) == [parent]
    sub["teacher"] = "乙"
    moved = e.create_lesson(db, sub)
    orig, child = e.list_lessons(db, MON)
    assert child == moved
    assert (len(orig["students"]), len(child["students"])) == (29, 1)
    assert orig["displaced"] == sub["students"]
    with pytest.raises(e.ScheduleError):
        e.cancel_lesson(db, orig["id"], orig["version"])
    with pytest.raises(e.ScheduleError):
        e.update_lesson(db, child["id"], {"version": 1, "start": "16:30"})
    with pytest.raises(e.ScheduleError):
        e.create_lesson(db, sub)
    e.cancel_lesson(db, child["id"], child["version"])
    assert e.list_lessons(db, MON) == [dict(parent, version=3)]
    with pytest.raises(e.ScheduleError):
        e.create_lesson(db, dict(ENGLISH, students=sub["students"]))


def test_edit(database):
    db, _ = database
    e.init_db(db)
    first = e.create_lesson(db, PHYSICS)
    second = e.create_lesson(db, ENGLISH)
    with pytest.raises(e.ScheduleError):
        e.update_lesson(db, second["id"], dict(version=1, room="R6"))
    assert e.list_lessons(db, MON) == [first, second]
    updated = e.update_lesson(db, second["id"], dict(version=1, room="R6", start="18:10"))
    assert updated == dict(second, version=2, room="R6", start="18:10")
    with pytest.raises(e.ScheduleError) as exc:
        e.cancel_lesson(db, second["id"], 1)
    assert exc.value.status == 409
    e.cancel_lesson(db, second["id"], 2)
    assert e.list_lessons(db, MON) == [first]
    e.create_lesson(db, dict(ENGLISH, students=[], teacher="", room=""))


def test_invalid_inputs(database):
    db, _ = database
    for patch in (dict(date="2026-02-30"), dict(end="16:10"), dict(start="4:30"),
                  dict(end="24:00"), dict(kind="一對一"), dict(subject=" "),
                  dict(students=["阿乙", " 阿乙 "]), dict(students="阿乙"),
                  dict(kind="一對二", origin_id=False)):
        with pytest.raises(e.ScheduleError) as exc:
            e.create_lesson(db, {**PHYSICS, **patch})
        assert exc.value.status == 422
    assert not e.list_lessons(db, MON)


def test_concurrent_room(database):
    db, connect = database
    barrier = Barrier(2)
    def attempt(data):
        with connect() as other:
            barrier.wait(timeout=10)
            try:
                e.create_lesson(other, data)
                return 201
            except e.ScheduleError as exc:
                return exc.status
    with ThreadPoolExecutor(max_workers=2) as pool:
        result = list(pool.map(attempt, [PHYSICS, dict(ENGLISH, room="R6")]))
    assert sorted(result) == [201, 409]
    assert len(e.list_lessons(db, MON)) == 1


def test_exclusion_constraint_guards_direct_sql(database):
    # Deliberately bypass the Python preflight; PostgreSQL must still reject it.
    db, _ = database
    e.create_lesson(db, PHYSICS)
    other = e.create_lesson(db, ENGLISH)
    with pytest.raises(psycopg.errors.ExclusionViolation):
        db.execute("""
            INSERT INTO resource_booking (resource_type, resource, slot, lesson_id)
            SELECT '教室','R6',slot,id FROM lesson WHERE id=%s
        """, (other["id"],))
    assert db.execute("SELECT count(*) AS n FROM resource_booking WHERE resource='R6'").fetchone()["n"] == 1
