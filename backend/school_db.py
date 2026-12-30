"""Provision an empty operational database alongside the existing trial. Never reset either."""
import os
import secrets
from psycopg import sql
import core

def provision():
    # Use the compose administrator only to verify or create the dedicated database and role.
    os.environ['EDU_DB']='timetable'
    path=core.HOME/'school.env'
    with core.db() as c:
        c.autocommit=True
        c.execute("SELECT pg_advisory_lock(159423,3)")
        owner=c.execute("""SELECT pg_get_userbyid(datdba) AS name FROM pg_database
                           WHERE datname='edu_school'""").fetchone()
        exists=c.execute("""SELECT rolcanlogin AND NOT rolsuper AND NOT rolcreaterole AND
                    NOT rolcreatedb AND NOT rolreplication AS restricted FROM pg_roles
                    WHERE rolname='edu_staff'""").fetchone()
        if owner and owner['name']!='edu_staff':
            raise RuntimeError("已有其他同名資料庫，未進行更動。")
        if exists and (not path.is_file() or not exists['restricted']):
            raise RuntimeError("請核對原本的正式庫帳號和 school.env，未重設密碼。")
        if not path.is_file():
            with path.open('x',encoding='utf8') as f:
                f.write('PG_PASS='+secrets.token_urlsafe(36))
        if not exists:
            secret=path.read_text(encoding='utf8').strip().split('=',1)[1]
            c.execute(sql.SQL("CREATE ROLE edu_staff LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}").format(sql.Literal(secret)))
        if not owner:
            c.execute("CREATE DATABASE edu_school OWNER edu_staff")
    os.environ['EDU_DB']='edu_school'
    with core.db() as c:
        if c.info.user!='edu_staff' or c.info.dbname!='edu_school':
            raise RuntimeError('正式庫連線設定不符。')
        c.execute('REVOKE CONNECT ON DATABASE edu_school FROM PUBLIC')
        c.execute('GRANT CONNECT ON DATABASE edu_school TO edu_staff')
    print('School database is ready.')

if __name__=='__main__':
    provision()

