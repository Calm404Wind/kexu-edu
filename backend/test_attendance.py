"""Integration tests against an isolated schema with the production identity and audit helpers."""
import os
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.rows import dict_row

import attendance as A
import core
import engine as E

MON = "2026-04-13"


def login(role, **kwargs):
    core.current_user.set(dict(username=role, role=role, **kwargs))


@pytest.fixture
def lesson(monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("需提供 TEST_DATABASE_URL")
    schema = "edu_att_test_" + uuid4().hex
    ident = sql.Identifier(schema)
    token = core.current_user.set(None)
    with psycopg.connect(dsn, autocommit=True) as admin:
        assert admin.execute("SELECT 1 FROM pg_extension WHERE extname='btree_gist'").fetchone()
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(ident))
        try:
            def connect():
                return psycopg.connect(dsn, row_factory=dict_row,
                                       options=f"-c search_path={schema} -c timezone=Asia/Shanghai")
            monkeypatch.setattr(A, "db", connect)
            with connect() as c:
                assert c.execute("SELECT current_schema() AS s").fetchone()["s"] == schema
                E.init_db(c)
                c.execute("""
                    CREATE TABLE resource(kind text,name text);
                    INSERT INTO resource VALUES('student','甲'),('student','丙'),('student','丁');
                    CREATE TABLE home_group(class_name text,students text[]);
                    INSERT INTO home_group VALUES('一班',ARRAY['甲','丙']),('二班',ARRAY['丁']);
                    CREATE TABLE activity(action text,detail text);
                """)
                A.init(c)
                A.init(c)
                row = E.create_lesson(c, dict(group="一班",teacher="乙",date=MON,start="09:00",
                                      end="10:00",students=["甲","丙"],subject="物理"))
            login("academic")
            yield row["id"]
        finally:
            core.current_user.reset(token)
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(ident))


def entry(**values):
    args = dict(lesson_version=1,version=0,action="submit",start="09:05",end="10:00",
                marks=[dict(student="甲",status="present"),dict(student="丙",status="absent")],
                progress="電場分析")
    return {**args, **values}


def test_roll_review_and_lock(lesson):
    login("teacher", teacher="乙")
    assert len(A.get_roll(lesson)["marks"]) == 2
    assert A.save_roll(lesson, entry(action="draft"))["version"] == 1
    with pytest.raises(E.ScheduleError, match="變動"):
        A.save_roll(lesson, entry())
    with A.db() as c, pytest.raises(E.ScheduleError, match="已有點名"):
        A.guard_lesson(c, lesson)
    assert A.save_roll(lesson, entry(version=1))["minutes"] == 55
    with pytest.raises(E.ScheduleError, match="職務"):
        A.review(lesson, dict(version=2,action="approve"))
    login("academic")
    assert A.review(lesson, dict(version=2,action="return",note="請覆核時間"))["status"] == "draft"
    assert A.save_roll(lesson, entry(version=3))["status"] == "submitted"
    with pytest.raises(E.ScheduleError, match="缺勤"):
        A.review(lesson, dict(version=4,action="approve"))
    assert A.week(MON)["stats"]["missing"] == 1
    login("mentor", group="一班")
    A.follow(dict(lesson_id=lesson,student="丙",result="已聯繫家長"))
    assert A.week(MON)["stats"]["missing"] == 0
    login("teacher", teacher="乙")
    scoped = A.week(MON)
    assert scoped["missing"][0]["result"] == "已完成跟進"
    assert not scoped["missing"][0]["by_user"]
    assert {p["student"]:p["absent"] for p in scoped["pupils"]} == {"丙":1,"甲":0}
    login("academic")
    assert A.review(lesson, dict(version=4,action="approve"))["status"] == "approved"
    login("admin")
    with pytest.raises(E.ScheduleError):
        A.review(lesson, dict(version=5,action="return",note="不能退回"))
    with pytest.raises(E.ScheduleError):
        A.save_roll(lesson, entry(version=5))
    with A.db() as c:
        assert c.execute("SELECT count(*) AS n FROM activity").fetchone()["n"] == 6
        record = c.execute("SELECT * FROM teaching_record").fetchone()
        assert record["teacher"] == "乙" and record["approved_at"]


def test_permissions_and_invalid_marks(lesson):
    for u in [dict(role="teacher",teacher="甲"),dict(role="mentor",group="二班")]:
        login(**u)
        assert not A.week(MON)["lessons"]
        with pytest.raises(E.ScheduleError, match="無權"):
            A.get_roll(lesson)
    login("finance")
    with pytest.raises(E.ScheduleError):
        A.week(MON)
    login("director")
    assert A.week(MON)["stats"]["unmarked"] == 2
    with pytest.raises(E.ScheduleError):
        A.save_roll(lesson, entry())
    login("teacher",teacher="乙")
    for change in [dict(lesson_version=2),dict(marks=[]),dict(progress=""),
                   dict(marks=[dict(student="甲",status="present")]*2),
                   dict(marks=[dict(student="甲",status="pending"),dict(student="丙",status="absent")])]:
        with pytest.raises(E.ScheduleError):
            A.save_roll(lesson, entry(**change))
    assert not A.get_roll(lesson)["record"]


def test_leave_workflow(lesson):
    data = dict(student="甲",starts=MON+"T08:30",ends=MON+"T10:00",reason="事假")
    login("mentor",group="一班")
    leave = A.leave(data)["id"]
    with pytest.raises(E.ScheduleError, match="重疊"):
        A.leave(data)
    with pytest.raises(E.ScheduleError):
        A.decide_leave(leave,dict(action="approve"))
    login("academic")
    marks = entry()["marks"]
    marks[0]["status"] = "leave"
    with pytest.raises(E.ScheduleError, match="已核准"):
        A.save_roll(lesson, entry(marks=marks))
    A.decide_leave(leave,dict(action="approve"))
    assert A.week(MON)["leaves"][0]["status"] == "approved"
    login("teacher", teacher="乙")
    assert not A.week(MON)["leaves"]
    assert {m["student"]:m["status"] for m in A.get_roll(lesson)["marks"]}["甲"] == "leave"
    with pytest.raises(E.ScheduleError, match="備註"):
        A.save_roll(lesson,entry())
    login("mentor",group="一班")
    A.decide_leave(leave,dict(action="return",returned_at=MON+"T09:00"))
    assert all(m["status"]=="pending" for m in A.get_roll(lesson)["marks"])


def test_campus(lesson):
    login("mentor",group="一班")
    event = dict(student="甲",direction="in",stamp=MON+"T07:30")
    with pytest.raises(E.ScheduleError, match="本班"):
        A.campus({**event,"student":"丁"})
    A.campus(event)
    with pytest.raises(E.ScheduleError, match="已有"):
        A.campus(event)
    with pytest.raises(E.ScheduleError, match="連續"):
        A.campus({**event,"stamp":MON+"T08:30"})
    A.campus({**event,"direction":"out","stamp":MON+"T14:30"})
    assert len(A.week(MON)["events"]) == 2
    login("mentor",group="二班")
    assert not A.week(MON)["events"]

