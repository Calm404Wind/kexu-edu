"""Single-school staff accounts. Session secrets never go into the activity log."""
import hashlib, os, re, secrets, threading
from fastapi import APIRouter, Response, Request
from pwdlib import PasswordHash
from engine import ScheduleError, _text, _id
import core
from core import lock_write, require, actor, audit

router = APIRouter(prefix='/api/auth')
school_roles = {'admin','director','academic','mentor','teacher','finance'}
portal_roles = {'reception','store','editor'}
roles = school_roles | portal_roles
pwd = PasswordHash.recommended()
dummy = pwd.hash(secrets.token_hex(16))
slots = threading.BoundedSemaphore(3)
columns = 'u.id,u.username,u.display_name,u.role,u.teacher,u.class_name AS "group",u.must_change,u.active'
lan = bool(os.getenv('EDU_LAN_IP'))
cookie = "__Host-edu" if lan else "edu_session"
cookie_path = "/"
if not lan and os.getenv("EDU_DB") == "edu_trial_forms":
    cookie = "edu_forms_trial"
if core.portal_preview():
    if lan:
        raise RuntimeError('統一入口測試版只限本機使用。')
    cookie = "edu_portal_trial"
    cookie_path = "/api"

def init(c):
    c.execute("""
    CREATE TABLE IF NOT EXISTS staff_account(
      id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
      username text UNIQUE NOT NULL, display_name text NOT NULL, role text NOT NULL,
      teacher text NOT NULL DEFAULT '', class_name text NOT NULL DEFAULT '',
      secret text NOT NULL, active boolean NOT NULL DEFAULT true,
      must_change boolean NOT NULL DEFAULT true);
    CREATE TABLE IF NOT EXISTS staff_session(
      token text PRIMARY KEY, uid bigint REFERENCES staff_account ON DELETE CASCADE,
      until_at timestamptz NOT NULL);
    ALTER TABLE staff_session ADD COLUMN IF NOT EXISTS signing_id bigint;
    CREATE TABLE IF NOT EXISTS login_failure(
      username text NOT NULL, ip text NOT NULL, at_time timestamptz DEFAULT now());
    CREATE INDEX IF NOT EXISTS recent_failed ON login_failure(at_time);
    """)

def username(data):
    name = _text(data.get('username'),'登入帳號',40,True).lower()
    if not re.fullmatch(r'[\w.-]{3,40}',name):
        raise ScheduleError('帳號請用 3 至 40 個文字、數字、點、連字號或底線。')
    return name

def password(data, key='password', new=True):
    val=data.get(key)
    if not isinstance(val,str) or not 1<=len(val)<=128 or (new and len(val.strip())<12):
        raise ScheduleError('新密碼須為 12 至 128 字。' if new else '請填寫密碼。')
    return val

def key(req):
    return hashlib.sha256(req.cookies.get(cookie,'').encode()).hexdigest()

def identify(req):
    if not req.cookies.get(cookie):
        return
    with core.db() as c:
        return c.execute(f"""SELECT {columns},s.signing_id FROM staff_session s JOIN staff_account u ON s.uid=u.id
                        WHERE s.token=%s AND u.active AND s.until_at > now()""",(key(req),)).fetchone()

def login_session(c,res,uid):
    token=secrets.token_urlsafe(40)
    c.execute('DELETE FROM staff_session WHERE until_at<=now()')
    c.execute("INSERT INTO staff_session(token,uid,until_at) VALUES(%s,%s,now()+interval '8 hours')",
              (hashlib.sha256(token.encode()).hexdigest(),uid))
    res.set_cookie(cookie,token,httponly=True,secure=lan,samesite='strict',max_age=28800,path=cookie_path)
    return c.execute(f"SELECT {columns} FROM staff_account u WHERE id=%s",(uid,)).fetchone()

@router.get('/me')
def me():
    user=core.current_user.get()
    if user and user.get("signing_id"):
        return dict(user=None,setup=False,lan=lan,school=os.getenv("EDU_DB")=="edu_school",
                    portal_preview=core.portal_preview(),signing=True)
    with core.db() as c:
        setup=not lan and not c.execute('SELECT 1 FROM staff_account LIMIT 1').fetchone()
        return dict(user=user,setup=setup,lan=lan,school=c.info.dbname=='edu_school',
                    portal_preview=core.portal_preview())

@router.post('/setup')
def setup(data:dict,res:Response,request:Request):
    if lan or request.client.host not in ('127.0.0.1','::1'):
        raise ScheduleError('請在主機本機建立管理員。',403)
    with core.db() as c:
        lock_write(c)
        if c.execute("SELECT 1 FROM staff_account").fetchone():
            raise ScheduleError('已完成初始化，請登入。',409)
        name=username(data)
        uid=c.execute("""INSERT INTO staff_account(username,display_name,role,secret,must_change)
            VALUES(%s,%s,'admin',%s,false) RETURNING id""",
            (name,_text(data.get('display_name'),'姓名',40) or '系統管理員',pwd.hash(password(data)))).fetchone()['id']
        audit(c,'本機初始化',name)
        return login_session(c,res,uid)

@router.post('/login')
def login(data:dict,res:Response,request:Request):
    name=username(data)
    ip=request.client.host
    with slots,core.db() as c:
        c.execute("DELETE FROM login_failure WHERE at_time < now()-interval '15 minutes'")
        f=c.execute("""SELECT count(*) FILTER(WHERE username=%s) AS attempts,
                  count(*) FILTER(WHERE ip=%s) AS from_ip FROM login_failure""",(name,ip)).fetchone()
        if f['attempts']>=6 or f['from_ip']>=24:
            raise ScheduleError('嘗試次數過多，請在 15 分鐘後再試。',429)
        u=c.execute('SELECT id,secret FROM staff_account WHERE username=%s AND active FOR SHARE',(name,)).fetchone()
        if pwd.verify(password(data,new=False),u['secret'] if u else dummy) and u:
            c.execute('DELETE FROM login_failure WHERE username=%s',(name,))
            audit(c,'職員登入',name)
            return login_session(c,res,u['id'])
        c.execute('INSERT INTO login_failure(username,ip) VALUES(%s,%s)',(name,ip))
    raise ScheduleError('帳號或密碼不正確，或此帳號已停用。',401)

@router.post('/logout')
def logout(request:Request,res:Response):
    with core.db() as c:
        c.execute("DELETE FROM staff_session WHERE token=%s",(key(request),))
    res.delete_cookie(cookie,path=cookie_path,secure=lan,httponly=True,samesite='strict')
    return {'ok':True}

@router.post('/password')
def change_password(data:dict,res:Response):
    u=actor()
    with slots,core.db() as c:
        lock_write(c)
        prev=c.execute('SELECT secret FROM staff_account WHERE id=%s AND active FOR UPDATE',(u['id'],)).fetchone()
        old=password(data,'old',False)
        new=password(data)
        if not prev or not pwd.verify(old,prev['secret']):
            raise ScheduleError('原密碼不正確。')
        if old==new:
            raise ScheduleError('請使用不同的新密碼。')
        c.execute('UPDATE staff_account SET secret=%s,must_change=false WHERE id=%s',(pwd.hash(new),u['id']))
        c.execute('DELETE FROM staff_session WHERE uid=%s',(u['id'],))
        audit(c,'更換密碼','已登出其他裝置')
        return login_session(c,res,u['id'])

@router.get('/accounts')
def accounts():
    require()
    with core.db() as c:
        return c.execute(f'SELECT {columns} FROM staff_account u ORDER BY id').fetchall()

@router.post('/accounts')
def account(data:dict):
    me=require()
    name=username(data)
    display=_text(data.get('display_name'),'姓名',40,True)
    role=_text(data.get('role'),'職務',20,True)
    if role not in roles:raise ScheduleError('無效的職務。')
    active=data.get('active',True)
    if type(active)!=bool:raise ScheduleError('狀態不正確。')
    group=_text(data.get('group'),'負責班級',required=True) if role=='mentor' else ''
    teacher=_text(data.get('teacher'),'任課教師',required=True) if role=='teacher' else ''
    uid=data.get('id')
    with core.db() as c:
        lock_write(c)
        for k,v in [('group',group),('teacher',teacher)]:
            if v and not c.execute('SELECT 1 FROM resource WHERE kind=%s AND name=%s',(k,v)).fetchone():
                raise ScheduleError('請選擇已登記的班級或教師。')
        fields=(display,role,teacher,group,active)
        if uid is not None:
            if _id(uid)==me['id']:raise ScheduleError('不可停用或調整本人的職務，請使用修改密碼。')
            if not c.execute("""UPDATE staff_account SET display_name=%s,role=%s,teacher=%s,class_name=%s,active=%s
                             WHERE id=%s AND username=%s RETURNING id""",(*fields,uid,name)).fetchone():
                raise ScheduleError('找不到帳號。',404)
            if data.get('password'):
                c.execute('UPDATE staff_account SET secret=%s,must_change=true WHERE id=%s',(pwd.hash(password(data)),uid))
            c.execute('DELETE FROM staff_session WHERE uid=%s',(uid,))
        else:
            if c.execute("SELECT 1 FROM staff_account WHERE username=%s",(name,)).fetchone():
                raise ScheduleError('帳號已使用。',409)
            c.execute("""INSERT INTO staff_account(display_name,role,teacher,class_name,active,username,secret)
                      VALUES(%s,%s,%s,%s,%s,%s,%s)""",(*fields,name,pwd.hash(password(data))))
        c.execute("DELETE FROM login_failure WHERE username=%s",(name,))
        audit(c,'更新帳號' if uid else '建立帳號',f"{name} · {role} · "+('啟用' if active else '停用'))
        return {'ok':True}

