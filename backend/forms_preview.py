"""Set up the dedicated loopback-only trial. Never copy school records or logins."""
import os
from datetime import date
import secrets
from psycopg import sql
import core
import forms_examples

TRIAL = 'edu_trial_forms'
ROLE = 'edu_forms_preview'
DATA = core.HOME / 'forms-preview' / 'samples'


def provision(trial=TRIAL):
    account, setting = core.PREVIEWS[trial]
    user, name = sql.Identifier(account), sql.Identifier(trial)
    os.environ['EDU_DB']='timetable'
    path = core.HOME/setting
    with core.db() as conn:
        conn.autocommit = True
        conn.execute('SELECT pg_advisory_lock(159423,7)')
        database = conn.execute('SELECT pg_get_userbyid(datdba) AS owner FROM pg_database WHERE datname=%s',
                                (trial,)).fetchone()
        role = conn.execute("""SELECT rolcanlogin AND NOT rolsuper AND NOT rolcreaterole AND NOT rolcreatedb
             AND NOT rolreplication AND NOT rolbypassrls AND NOT EXISTS (
               SELECT FROM pg_auth_members WHERE member=pg_roles.oid
             ) AS restricted FROM pg_roles WHERE rolname=%s""",(account,)).fetchone()
        if (database and (database['owner']!=account or not role)) or (role and (not role['restricted'] or not path.is_file())):
            raise RuntimeError('測試庫擁有者或設定不符，已停止。')
        if not path.is_file():
            with path.open('x',encoding='utf8') as file:
                file.write('PG_PASS='+secrets.token_urlsafe(36))
        if not role:
            secret=path.read_text(encoding='utf8').split('=',1)[1].strip()
            conn.execute(sql.SQL('CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}')
                         .format(user,sql.Literal(secret)))
        if not database:
            conn.execute(sql.SQL('CREATE DATABASE {} OWNER {}').format(name,user))
        conn.execute(sql.SQL('REVOKE CONNECT ON DATABASE {} FROM PUBLIC').format(name))
        conn.execute(sql.SQL('GRANT CONNECT ON DATABASE {} TO {}').format(name,user))
    os.environ['EDU_DB']=trial


def seed():
    import main
    import auth
    main.init()
    DATA.mkdir(parents=True,exist_ok=True)
    with core.db() as c:
        if c.info.dbname!=TRIAL or c.info.user!=ROLE:
            raise RuntimeError('不是獨立表格測試庫。')
        core.lock_write(c)
        if c.execute('SELECT 1 FROM staff_account LIMIT 1').fetchone():
            return
        month = date.today().strftime('%Y-%m')
        forms_examples.build(DATA,month)
        text = ['課序　表格中心與工資管理 · 本機測試專用','http://127.0.0.1:8792/#/documents/forms',
                '僅使用虛構資料，測試帳號與正式環境不同。','']
        for teacher in ('林老師','周老師','陳老師','吳老師','張老師','李老師'):
            main.register(c,'teacher',teacher)
        for username, label, role, teacher in (
            ('demo', '測試管理員', 'admin', ''),
            ('review', '測試校長', 'director', ''),
            ('finance', '測試財務', 'finance', ''),
            ('teacher', '測試教師', 'teacher', '林老師'),
            ('office', '測試教務', 'academic', ''),
        ):
            password = secrets.token_urlsafe(12)
            c.execute("""INSERT INTO staff_account (username,display_name,role,teacher,secret,must_change)
                VALUES(%s,%s,%s,%s,%s,false)""",(username,label,role,teacher,auth.pwd.hash(password)))
            text.append(f'{label}    {username}    {password}')
        text += ['', '由 demo 提交工資後，請登出並由 review 核准，再以 demo 或 finance 登記發薪。',
                f'請用 {month} 測試範例。林老師 2 課時 300 元，周老師 1 課時 150 元。']
        for who,day,qty in [('林老師',1,2),('周老師',2,1)]:
            x=dict(date=f'{month}-{day:02}',start='10:00',end='12:00' if qty==2 else '11:00',
                   group='示例班',subject='數學',teacher=who,room='示例教室',students=['學員甲'])
            main.remember(c,x)
            lid=main.E.create_lesson(c,x)['id']
            c.execute('UPDATE lesson SET published=true WHERE id=%s',(lid,))
            c.execute("""INSERT INTO teaching_record(lesson_id,teacher,actual_start,actual_end,minutes,
                        status,saved_by,approved_at,reviewed_by)
                     SELECT id,teacher,lower(slot),upper(slot),%s,'approved','demo',now(),'review'
                     FROM lesson WHERE id=%s""",(qty*60,lid))
            c.execute("INSERT INTO attendance(lesson_id,student,status) VALUES(%s,'學員甲','present')",(lid,))
            c.execute("""INSERT INTO finance_entry(kind,lesson_id,person,qty,amount,note,operator)
                      VALUES('pay',%s,%s,%s,%s,'範例課酬','demo')""",(lid,who,qty,qty*150))
        core.audit(c,'初始化測試庫','僅使用虛構資料')
        (DATA/'測試帳號.txt').write_text('\n'.join(text),encoding='utf-8-sig')


if __name__=='__main__':
    for key in ['EDU_LAN_IP','EDU_ALLOW_NET','EDU_HOST']:
        os.environ.pop(key,None)
    os.environ.update(EDU_PORT='8792',EDU_DAILY='0')
    provision()
    seed()
