"""Shared staff workspace. Keep the preview sign-in separate from school accounts."""
import os
import re
from fastapi import APIRouter, Request, Response

import auth
import core
import engine as E
import portal_tools

router = APIRouter(prefix='/api/portal')
router.include_router(portal_tools.router)

# Each optional loopback site has its own host-only login cookie. Keep this
# opt-in isolated from the LAN service, the school database and other previews.
desk_hosts = ()
if core.portal_preview() and not auth.lan and os.getenv('EDU_PORT') == '8793':
    desk_hosts = tuple(f'kexu-{i:03}.localhost' for i in range(
        1, 1 + min(256, max(0, int(os.getenv('EDU_PREVIEW_DESKS', '0'))))))


def init(c):
    c.execute("""
        CREATE TABLE IF NOT EXISTS portal_school (
            id int PRIMARY KEY CHECK(id=1), name text NOT NULL,
            school_year text NOT NULL DEFAULT '', term text NOT NULL DEFAULT '',
            notice text NOT NULL DEFAULT '', version int NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS portal_favorites (
            uid bigint PRIMARY KEY REFERENCES staff_account ON DELETE CASCADE,
            pages text[] NOT NULL
        );
        CREATE TABLE IF NOT EXISTS portal_task (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            uid bigint NOT NULL REFERENCES staff_account ON DELETE CASCADE,
            body text NOT NULL, done boolean NOT NULL DEFAULT false
        );
        CREATE INDEX IF NOT EXISTS portal_tasks_by_user ON portal_task(uid, id);
    """)
    if core.portal_preview():
        c.execute("""INSERT INTO portal_school(id,name,school_year,term,notice)
            VALUES (1,'浩博教育','2026–2027','秋季學期','本機測試環境，請使用虛構資料。')
            ON CONFLICT DO NOTHING""")
    else:
        c.execute("INSERT INTO portal_school(id,name) VALUES (1,'課序') ON CONFLICT DO NOTHING")


@router.post('/try')
def try_role(data: dict, request: Request, res: Response):
    """Use only original, unchanged demo credentials in this isolated loopback service."""
    if (not core.portal_preview() or auth.lan or os.getenv('EDU_PORT') != '8793'
            or request.client.host != '127.0.0.1' or request.url.port != 8793
            or request.url.hostname not in ('127.0.0.1', 'localhost', *desk_hosts)
            or request.headers.get('origin') != f'http://{request.url.hostname}:8793'
            or auth.cookie != 'edu_portal_trial'):
        raise E.ScheduleError('僅限本機獨立試用。', 403)
    if core.current_user.get():
        raise E.ScheduleError('請先登出目前帳號。', 403)
    from portal_preview import ACCOUNTS, SAMPLES
    roles = {details[1]: name for name, details in ACCOUNTS.items()}
    role = E._text(data.get('role'), '職務', 16, True)
    username = roles.get(role)
    unavailable = E.ScheduleError('此試用帳號已調整或不可用，請改用帳號登入。', 403)
    if not username:
        raise unavailable
    try:
        lines = (SAMPLES/'測試帳號.txt').read_text(encoding='utf-8-sig').splitlines()
    except OSError:
        raise unavailable from None
    sample = next((v[2] for v in map(str.split, lines) if len(v) == 3 and v[1] == username), None)
    with auth.slots, core.db() as c:
        if not sample or c.info.dbname != 'edu_trial_portal' or c.info.user != 'edu_portal_preview':
            raise unavailable
        account = c.execute("""SELECT id,secret FROM staff_account WHERE username=%s AND role=%s
                             AND active AND NOT must_change FOR SHARE""", (username,role)).fetchone()
        if not account or not auth.pwd.verify(sample,account['secret']):
            raise unavailable
        core.audit(c,'試用職務登入',username)
        return auth.login_session(c,res,account['id'])


def school(c):
    return c.execute('SELECT name,school_year,term,notice,version FROM portal_school WHERE id=1').fetchone()


@router.get('')
def overview():
    u = core.actor()
    with core.db() as c:
        favorites = c.execute('SELECT pages FROM portal_favorites WHERE uid=%s', (u['id'],)).fetchone()
        tasks = c.execute('SELECT id,body,done FROM portal_task WHERE uid=%s ORDER BY done,id DESC',
                          (u['id'],)).fetchall()
        result = dict(school=school(c), favorites=favorites['pages'] if favorites else None, tasks=tasks)
    result['tools'] = portal_tools.list_tools()
    return result


@router.put('/school')
def change_school(data: dict):
    core.require()
    values = [E._text(data.get(key), label, limit, key=='name')
              for key,label,limit in [('name','機構名稱',40),('school_year','學年',24),
                                      ('term','學期',24),('notice','校內公告',180)]]
    if any('\n' in v or '\r' in v for v in values[:3]):
        raise E.ScheduleError('機構名稱、學年與學期請各填一行。')
    with core.db() as c:
        core.lock_write(c)
        if not c.execute("""UPDATE portal_school SET name=%s,school_year=%s,term=%s,notice=%s,
                           version=version+1 WHERE id=1 AND version=%s RETURNING id""",
                         (*values,E._id(data.get('version')))).fetchone():
            raise E.ScheduleError('已有其他人更新，請重新載入後核對。',409)
        core.audit(c, '更新機構資料', values[0])
        return school(c)


@router.put('/favorites')
def set_favorites(data: dict):
    uid = core.actor()['id']
    keys = data.get('pages')
    # Only page keys, never links or credentials. The UI intersects them with the user's current menu.
    if keys is not None and (not isinstance(keys,list) or len(keys)>6 or
            not all(isinstance(k,str) and re.fullmatch('[a-z][a-z0-9-]{0,39}',k) for k in keys)
            or len(set(keys)) != len(keys)):
        raise E.ScheduleError('請選擇最多六項不同的常用功能。')
    with core.db() as c:
        if keys is None:
            c.execute('DELETE FROM portal_favorites WHERE uid=%s',(uid,))
        else:
            c.execute("""INSERT INTO portal_favorites(uid,pages) VALUES(%s,%s)
                ON CONFLICT(uid) DO UPDATE SET pages=excluded.pages""",(uid,keys))
    return {'favorites':keys}


@router.post('/tasks')
def task(data: dict):
    uid = core.actor()['id']
    with core.db() as c:
        core.lock_write(c)
        if 'id' not in data:
            body = E._text(data.get('body'),'待辦事項',100,True)
            if c.execute('SELECT count(*) AS n FROM portal_task WHERE uid=%s',(uid,)).fetchone()['n']>=100:
                raise E.ScheduleError('已達 100 條個人待辦，請移除不再需要的項目。')
            return c.execute('INSERT INTO portal_task(uid,body) VALUES(%s,%s) RETURNING id,body,done',
                             (uid,body)).fetchone()
        ident = E._id(data['id'])
        if data.get('remove') is True:
            row = c.execute('DELETE FROM portal_task WHERE uid=%s AND id=%s RETURNING id',(uid,ident)).fetchone()
        elif type(data.get('done')) is bool:
            row = c.execute('UPDATE portal_task SET done=%s WHERE uid=%s AND id=%s RETURNING id,body,done',
                            (data['done'],uid,ident)).fetchone()
        else:
            raise E.ScheduleError('請確認待辦狀態。')
        if not row:
            raise E.ScheduleError('找不到此項待辦。',404)
        return row


@router.get('/rooms')
def equipment():
    core.require('academic','director','store')
    with core.db() as c:
        return c.execute("""SELECT r.name AS room,s.size,s.has_board,s.has_camera FROM resource r
            LEFT JOIN room_setting s ON s.room=r.name WHERE r.kind='room' ORDER BY r.name""").fetchall()
