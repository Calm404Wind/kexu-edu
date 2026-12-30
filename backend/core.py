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

def db():
    name = os.getenv("EDU_DB","timetable")
    school=name=='edu_school'
    pwd = (HOME / ('school.env' if school else 'local.env')).read_text(encoding='utf-8-sig').strip().split('=',1)[1]
    if not re.fullmatch(r'timetable|edu_school|edu_trial_[a-z0-9_]{1,36}', name):
        raise RuntimeError('無效的資料庫設定。')
    return psycopg.connect(host='127.0.0.1', port=55463, user='edu_staff' if school else 'edu', password=pwd,
                           dbname=name, row_factory=dict_row, connect_timeout=5,
                           options='-c timezone=Asia/Shanghai -c statement_timeout=30000')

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

