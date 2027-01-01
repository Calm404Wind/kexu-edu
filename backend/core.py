"""Shared request identity, database connections and transactional activity log."""
import os
import re
from contextvars import ContextVar
from pathlib import Path
import psycopg
from psycopg.rows import dict_row
from engine import ScheduleError

HOME = Path(os.environ.get("LOCALAPPDATA",Path.home())) / "EduTimetableDev"
current_user = ContextVar("current_user", default=None)

PREVIEWS = {
    'edu_trial_forms': ('edu_forms_preview', 'forms-preview.env'),
    'edu_trial_portal': ('edu_portal_preview', 'portal-preview.env'),
}
_portal_pool = None

def portal_preview():
    return os.getenv("EDU_DB") == 'edu_trial_portal'

def _db_options(name):
    if not re.fullmatch(r'timetable|edu_school|edu_trial_[a-z0-9_]{1,36}', name):
        raise RuntimeError('無效的資料庫設定。')
    user, env_file = PREVIEWS.get(name, ('edu_staff', 'school.env') if name == 'edu_school' else ('edu', 'local.env'))
    pwd = (HOME / env_file).read_text(encoding='utf-8-sig').strip().split('=',1)[1]
    return dict(host='127.0.0.1', port=55463, user=user, password=pwd,
                dbname=name, row_factory=dict_row, connect_timeout=5,
                options='-c timezone=Asia/Shanghai -c statement_timeout=30000')

def open_portal_pool():
    """Only the trial portal's web lifespan owns a pool, never provisioning scripts."""
    global _portal_pool
    from psycopg_pool import ConnectionPool
    pool = ConnectionPool(
        kwargs=_db_options('edu_trial_portal'), open=False,
        min_size=2, max_size=16, max_idle=60, timeout=5,
        check=ConnectionPool.check_connection,
    )
    try:
        pool.open(wait=True, timeout=5)
    except BaseException:
        pool.close()
        raise
    _portal_pool = pool

def close_portal_pool():
    global _portal_pool
    pool, _portal_pool = _portal_pool, None
    if pool is not None:
        pool.close()

def db():
    name = os.getenv("EDU_DB","timetable")
    pool = _portal_pool
    if pool is not None and name == 'edu_trial_portal':
        # The context commits or rolls back before returning the connection.
        return pool.connection()
    return psycopg.connect(**_db_options(name))

def lock_write(c):
    c.execute('SELECT pg_advisory_xact_lock(159423,1)')

def actor():
    user = current_user.get()
    if not user:
        raise ScheduleError("請先登入。",401)
    return user

def require(*roles):
    user = actor()
    if user['role'] != 'admin' and user['role'] not in roles:
        raise ScheduleError("這項操作需要其他職務權限。",403)
    return user

def audit(c, action, detail):
    user = current_user.get()
    tag = f"〔{user['username']}〕 " if user else ""
    c.execute("INSERT INTO activity(action,detail) VALUES(%s,%s)",(action,tag+str(detail)))

