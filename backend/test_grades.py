"""Exercise the grades router in an isolated schema, never against public."""
import base64
import io
import os
from uuid import uuid4

import psycopg
import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from psycopg import sql
from psycopg.rows import dict_row

import core
import grades
from engine import ScheduleError


def config(ranking="competition"):
    return dict(name="期中", day="2026-04-15", class_name="甲班", ranking=ranking, items=[
        dict(subject="化學", label="實驗", maximum="100", mode="raw", factor="0.9",
             teacher="陳", a=True, b=False),
        dict(subject="外語", label="聽力", maximum="50", mode="scaled", factor="1",
             teacher="林", a=True, b=True)])


@pytest.fixture
def case(monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("須提供 TEST_DATABASE_URL")
    schema = "grades_test_" + uuid4().hex
    ident = sql.Identifier(schema)
    with psycopg.connect(dsn, autocommit=True) as root:
        root.execute(sql.SQL("CREATE SCHEMA {}").format(ident))
        try:
            def isolated():
                return psycopg.connect(dsn, row_factory=dict_row, options=f"-c search_path={schema}")
            monkeypatch.setattr(grades, "db", isolated)
            with isolated() as c:
                assert c.execute("SELECT current_schema() AS s").fetchone()["s"] == schema
                c.execute("""
                    CREATE TABLE activity (action text,detail text);
                    CREATE TABLE lesson(class_name text,subject text,teacher text,kind text,
                                        cancelled_at timestamptz,published boolean NOT NULL DEFAULT true);
                    INSERT INTO lesson VALUES
                        ('甲班','化學','陳','班課',NULL),('甲班','外語','林','班課',NULL),
                        ('乙班','化學','王','班課',NULL),('甲班','化學','李','一對二',NULL);
                    CREATE TABLE home_group(class_name text,students text[]);
                    INSERT INTO home_group VALUES ('甲班', ARRAY['一','二','三','=四'])
                """)
                grades.init(c)
                grades.init(c)
            user = {"role": "academic", "username": "testing", "display_name": "測試", "id": 123}
            app = FastAPI()
            app.include_router(grades.router)

            @app.middleware("http")
            async def identity(request, call_next):
                token = core.current_user.set(user)
                try:
                    return await call_next(request)
                finally:
                    core.current_user.reset(token)

            @app.exception_handler(ScheduleError)
            async def error(request, problem):
                return JSONResponse({"detail": problem.message}, status_code=problem.status)

            with TestClient(app, base_url="http://testserver/api/grades") as client:
                user["role"] = "academic"
                yield client, user
        finally:
            root.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(ident))


def fill(client, revision=1):
    return client.post("1/save", json={"revision": revision, "rows": [
        {"student": name, "values": {"1": a, "2": b}}
        for name, a, b in zip(["一", "二", "三", "=四"], ["80A+↑", 80, 0, "缺考"], [42, 42, 33, 42])
    ]})


def test_scope_and_validation(case):
    client, user = case
    for teacher in ("李", "王", "林"):
        data = config()
        data["items"][0]["teacher"] = teacher
        assert client.post("", json=data).status_code == 422
    data = config()
    data["items"][1]["factor"] = "0.9"
    assert client.post("", json=data).status_code == 422
    assert client.post("", json=config()).status_code == 200
    assert client.post("", json=config()).status_code == 409
    user.update(role="teacher", teacher="王")
    assert not client.get("").json()["exams"]
    assert client.get("1").status_code == 404
    user["teacher"] = "陳"
    assert len(client.get("1").json()["items"]) == 1
    assert fill(client).status_code == 403
    for value in ("0.9/58.5B+", "=2+3", -1, "01.0001", 101):
        data = {"revision": 1, "rows": [{"student": "一", "values": {"1": value}}]}
        assert client.post("1/save", json=data).status_code == 422
    data["rows"][0]["values"]["1"] = "98A+↑"
    response = client.post("1/save", json=data).json()
    assert response["rows"][0]["values"] == {"1": "98A+↑"}
    assert not response["totals"]
    assert client.post("1/save", json=data).status_code == 409
    with grades.db() as c:
        c.execute("UPDATE lesson SET cancelled_at=now() WHERE teacher='陳'")
    assert client.get("1/export").status_code == 404
    user.update(role="finance")
    assert client.get("").status_code == 403


def test_teacher_requires_published_assignment_for_same_class_and_subject(case):
    client, user = case
    with grades.db() as c:
        c.execute("""
            UPDATE lesson SET published=false WHERE teacher='陳';
            INSERT INTO lesson VALUES ('甲班','物理','陳','班課',NULL),('乙班','化學','陳','班課',NULL)
        """)
    assert ["甲班", "化學", "陳"] not in client.get("").json()["assignments"]
    assert client.post("", json=config()).status_code == 422
    with grades.db() as c:
        c.execute("UPDATE lesson SET published=true")
    assert client.post("", json=config()).status_code == 200
    user.update(role="teacher", teacher="未安排")
    assert client.get("").json() == {"exams": [], "assignments": []}
    assert client.get("1").status_code == 404
    user["teacher"] = "陳"
    assert [x["subject"] for x in client.get("1").json()["items"]] == ["化學"]
    with grades.db() as c:
        c.execute("UPDATE lesson SET published=false WHERE teacher='陳' AND class_name='甲班' AND subject='化學'")
    assert not client.get("").json()["exams"]
    assert client.get("1").status_code == 404
    assert client.get("1/export").status_code == 404
    assert fill(client).status_code == 404
    user["teacher"] = "林"
    assert [x["subject"] for x in client.get("1").json()["items"]] == ["外語"]


def test_release_and_revisions(case):
    client, user = case
    client.post("", json=config())
    assert client.post("1/action", json=dict(action="submit", revision=1)).status_code == 422
    marks = fill(client).json()
    assert [r["a"] for r in marks["rows"]] == [114, 114, 33, None]
    assert [r.get("a_rank") for r in marks["rows"]] == [1, 1, 3, None]
    assert marks["rows"][3]["b_rank"] == 1
    changed = client.post("1/rules", json=dict(config("dense"), revision=2)).json()
    assert changed["rows"][2]["a_rank"] == 2
    assert client.post("1/action", json=dict(action="submit", revision=3)).status_code == 200
    assert fill(client, 4).status_code == 409
    assert client.post("1/action", json=dict(action="approve", revision=4)).status_code == 403
    user.update(role="mentor", group="甲班")
    assert not client.get("").json()["exams"]
    user["role"] = "director"
    assert client.post("1/action", json=dict(action="return", revision=4)).status_code == 422
    assert client.post("1/action", json=dict(action="return", revision=4, reason="核對缺考")).status_code == 200
    user["role"] = "academic"
    assert client.post("1/action", json=dict(action="submit", revision=5)).status_code == 200
    user["role"] = "director"
    v1 = client.post("1/action", json=dict(action="approve", revision=6)).json()
    assert v1["versions"][0]["version"] == 1
    user.update(role="mentor", group="乙班")
    assert client.get("1").status_code == 404
    params = dict(class_name="甲班", student="一")
    assert not client.get("trend", params=params).json()["history"]
    user.update(role="academic")
    assert client.post("1/action", json=dict(action="reopen", revision=7, reason="補登")).status_code == 200
    assert client.post("1/save", json={"revision": 8, "rows": [
        {"student": "一", "values": {"1": 50}}]}).status_code == 200
    assert client.get("1?version=1").json()["rows"][0]["a"] == 114
    user.update(role="mentor", group="甲班")
    assert client.get("1").json()["rows"][0]["a"] == 114
    user.update(role="admin")
    client.post("1/action", json=dict(action="submit", revision=9))
    assert client.post("1/action", json=dict(action="approve", revision=10)).status_code == 200
    history = client.get("trend", params=params).json()["history"]
    assert len(history) == 1 and history[0]["version"] == 2
    assert history[0]["fields"][0]["value"] == 45
    user.update(role="teacher", teacher="林")
    fields = client.get("trend", params=params).json()["history"][0]["fields"]
    assert len(fields) == 1 and fields[0]["subject"] == "外語"
    with grades.db() as c:
        c.execute("UPDATE lesson SET published=false WHERE teacher='林'")
    assert client.get("trend", params=params).json()["history"] == []


def test_excel_preview(case):
    client, user = case
    client.post("", json=config("none"))
    saved = fill(client).json()
    assert "a_rank" not in saved["rows"][0]
    user.update(role="teacher", teacher="陳")
    template = client.get("1/export?template=true").json()["file"]
    book = load_workbook(io.BytesIO(base64.b64decode(template)))
    assert book.sheetnames == ["成績", "計分說明"]
    assert book.active["A6"].data_type == "s"
    assert book.active.max_column == 2

    def upload(value):
        book.active["B3"] = value
        data = io.BytesIO()
        book.save(data)
        return client.post("1/import", json={"file": base64.b64encode(data.getvalue()).decode(), "revision": 2})
    assert upload("=1+1").status_code == 422
    assert upload(150).status_code == 422
    result = upload(53).json()
    assert result["rows"][0]["values"]["1"] == "53"
    assert result["rows"][1]["values"]["1"] == "80"
    assert client.get("1").json()["rows"][0]["values"]["1"] == "80A+↑"
    book.active["A4"] = "一"
    assert upload(73).status_code == 422
    user["role"] = "admin"
    assert client.post("1/import", json={"revision": 2, "file": template}).status_code == 422
    exported = client.get("1/export").json()["file"]
    assert client.post("1/import", json={"revision": 2, "file": exported}).status_code == 200
