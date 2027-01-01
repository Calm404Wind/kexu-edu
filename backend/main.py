"""School staff service. Local host by default, optional scoped HTTPS listener."""
import os
import re
import sys
from datetime import date, timedelta
from pathlib import Path
from contextlib import asynccontextmanager
from typing import Literal

import psycopg
import asyncio, ipaddress, logging
from starlette.concurrency import run_in_threadpool
from contextlib import suppress
import core, auth, registry, attendance, grades, finance, backup, classroom, registration
import forms, payroll, portal, admissions, warehouse
import family_site, web_intake, outreach, outreach_config
import principal
from core import HOME, db, audit, lock_write, require, actor
from psycopg.types.json import Jsonb
from fastapi import FastAPI, Request, Body
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
import engine as E


DIST = HOME / ("portal-preview" if core.portal_preview() else
               "forms-preview" if os.getenv("EDU_DB") == "edu_trial_forms" else "frontend") / "dist"
BASE = "2026-04-13"
NAMES = {"group":"班級", "student":"學生", "teacher":"教師", "room":"教室", "subject":"科目"}
def init():
    with db() as c:
        E.init_db(c)
        c.execute("""
        CREATE TABLE IF NOT EXISTS resource (
          kind text NOT NULL, name text NOT NULL, created bigint GENERATED ALWAYS AS IDENTITY,
          PRIMARY KEY(kind,name));
        CREATE TABLE IF NOT EXISTS home_group (
          class_name text PRIMARY KEY, students text[] NOT NULL DEFAULT '{}');
        CREATE TABLE IF NOT EXISTS source_snapshot (
          id integer PRIMARY KEY CHECK (id=1), data jsonb NOT NULL, created timestamptz DEFAULT now());
        CREATE TABLE IF NOT EXISTS pending (
          id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          data jsonb NOT NULL, reason text NOT NULL, resolved bigint REFERENCES lesson(id));
        CREATE TABLE IF NOT EXISTS activity (
          id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, action text NOT NULL, detail text NOT NULL,
          created timestamptz NOT NULL DEFAULT clock_timestamp());
        """)

        for module in (auth,registry,attendance,grades,finance,classroom,payroll,forms,portal,admissions,warehouse,web_intake):
            module.init(c)

def register(c,kind,name):
    if kind not in NAMES or not isinstance(name,str) or not (0<len(name.strip())<=120) or '\x00' in name or '\n' in name:
        raise E.ScheduleError("請確認類型，並輸入 1 至 120 字的名稱。")
    c.execute("INSERT INTO resource(kind,name) VALUES(%s,%s) ON CONFLICT DO NOTHING",(kind,name.strip()))

def remember(c,x):
    for k in ('teacher','room','group','subject'):
        if x.get(k):register(c,k,x[k])
    if x.get('students'):
        c.execute("INSERT INTO resource(kind,name) SELECT 'student',n FROM unnest(%s::text[]) AS n ON CONFLICT DO NOTHING",(x['students'],))

def when(day):
    return (date.fromisoformat(BASE)+timedelta(days=day-1)).isoformat()

def label(x):
    return f"{x['date']}  {x['start']}–{x['end']}　{x.get('group') or x.get('kind','')}　{x.get('subject') or x.get('teacher','')}"

def seed(folder):
    from school_excel import parse
    snapshot = parse(folder)
    demo = '初三復讀班'
    names = [f'學員 {i:02}' for i in range(1,31)]
    mapping = dict(zip(['語文','數學','英語','物理','化學','自習'],['林','陳','許','周','楊','沈']))
    sample_teacher = lambda sub: '示例·'+mapping.get(sub,sub)+'老師'
    sample_room = '示例·301 教室'
    with db() as c:
        c.execute('SELECT pg_advisory_xact_lock(159423,1)')
        if c.execute("SELECT 1 FROM source_snapshot UNION ALL SELECT 1 FROM lesson LIMIT 1").fetchone():
            raise RuntimeError('已有試排或課次，未覆蓋資料。')
        for k in ['teachers','rooms']:
            for n in snapshot[k]:register(c,k[:-1],n)
        c.execute("INSERT INTO home_group VALUES(%s,%s)",(demo,names))
        done = {}
        for raw in snapshot['lessons']:
            x = dict(raw,date=when(raw['day']))
            if x['group']==demo:
                x.update(teacher=sample_teacher(x['subject']), room=sample_room, students=names,
                         note="原表只有作息與科目。授課教師、教室、名單及日期為試排。")
            remember(c,x)
            try:
                result=E.create_lesson(c,x)
            except E.ScheduleError as e:
                if e.status!=409:raise
                c.execute('INSERT INTO pending(data,reason) VALUES(%s,%s)',(Jsonb(x),e.message))
            else:
                done[(x['group'],x['day'],x['start'])]=result['id']
        for raw in snapshot['changes']:
            x = dict(raw,date=when(raw['day']),origin_id=done[(demo,raw['day'],raw['start'])],group="",
                     kind='個別調課',students=[names[0]],teacher=sample_teacher(raw['subject']),
                     room='示例·302 教室',note=raw['note']+'。此處用學員 01 演示，授課安排均為試排。')
            remember(c,E.create_lesson(c,x))
        snapshot['base']=BASE
        snapshot['placed']=len(done)
        c.execute('INSERT INTO source_snapshot(id,data) VALUES(1,%s)',(Jsonb(snapshot),))
        audit(c,'建立試排',f"從 {len(snapshot['sheets'])} 張工作表建立 {len(done)} 節基礎課與 {len(snapshot['changes'])} 次個人調課。")
        print('Imported:',len(done),'changes:',len(snapshot['changes']),'pending:',len(snapshot['lessons'])-len(done))

async def daily():
    while True:
        try:
            await run_in_threadpool(backup.snapshot,'daily')
        except Exception:
            logging.exception("資料備份失敗")
        await asyncio.sleep(1800)

@asynccontextmanager
async def lifespan(_):
    init()
    if core.portal_preview():
        try:
            await run_in_threadpool(core.open_portal_pool)
            yield
        finally:
            await run_in_threadpool(core.close_portal_pool)
        return
    run=(not auth.lan and os.getenv("EDU_DAILY")=="1" and os.getenv("EDU_DB","timetable") in ("timetable","edu_school"))
    task=asyncio.create_task(daily()) if run else None
    try:
        yield
    finally:
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

app=FastAPI(version="2.0", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
if auth.lan:
    allowed_net=ipaddress.IPv4Network(os.environ['EDU_ALLOW_NET'])
    allowed_hosts=[os.environ['EDU_LAN_IP']]
    if os.getenv('EDU_HOST'):
        allowed_hosts.append(os.environ['EDU_HOST'])
    origins={'https://'+host+':8791' for host in allowed_hosts}
else:
    allowed_hosts=['127.0.0.1','localhost', *portal.desk_hosts]
    ports=('8793',) if core.portal_preview() else ('8790','5179',os.getenv('EDU_PORT','8790'))
    origins={'http://'+host+':'+port for host in allowed_hosts for port in ports}
app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts)
for module in (auth,registry,attendance,grades,finance,backup,classroom,registration,payroll,forms,portal,
               web_intake,outreach,family_site,admissions,warehouse,principal):
    app.include_router(module.router)

@app.middleware("http")
async def local(req:Request,call_next):
    path=req.url.path
    family = path=='/family' or path.startswith('/family/')
    if family and not outreach_config.local_only():
        return JSONResponse({'message':'家長諮詢入口僅在本機獨立試用站開放。'},404)
    if core.portal_preview() and (not req.client or req.client.host not in ('127.0.0.1','::1')):
        return JSONResponse({"message":"統一入口測試版只限本機使用。"},403)
    if auth.lan and (req.url.scheme!='https' or ipaddress.ip_address(req.client.host) not in allowed_net):
        return JSONResponse({"message":"請使用指定的校內網絡。"},403)
    if req.method not in ('GET','HEAD'):
        if portal.desk_hosts and req.headers.get('origin') != f'http://{req.url.hostname}:8793':
            return JSONResponse({'message':'請從目前工作站操作。'},403)
        if req.headers.get('origin') not in origins|{None} or req.headers.get('x-edu')!='local' or req.headers.get('sec-fetch-site')=='cross-site':
            return JSONResponse({"message":"請從本系統頁面操作。"},403)
        max_bytes = 15 * 1024 * 1024 if req.url.path=='/api/warehouse/files' else 10_000_000
        if family:
            max_bytes = 16 * 1024
            if path!='/family/submit' or req.method!='POST':
                return JSONResponse({'message':'提交地址有误。'},405)
            if req.headers.get('content-type','').split(';')[0].strip().lower()!='application/json':
                return JSONResponse({'message':'请使用咨询表提交。'},415)
            if not req.headers.get('content-length','').isdigit():
                return JSONResponse({'message':'请重新提交咨询表。'},411)
        if int(req.headers.get('content-length') or '0')>max_bytes:
            return JSONResponse({"message":"請縮小上傳檔案。"},413)
    user=None
    if path.startswith('/api/') and path not in ('/api/health','/api/auth/login','/api/auth/logout','/api/auth/setup'):
        try:
            user=await run_in_threadpool(auth.identify,req)
        except psycopg.OperationalError:
            return JSONResponse({'message':'資料庫暫時未連線。'},503)
        if user and user.get("signing_id") and (req.method,path) not in registration.SIGNING_ROUTES:
            return JSONResponse({"message":"此裝置正在學生簽寫模式，請先由老師解鎖。","signing":True},403)
        preview_login = core.portal_preview() and req.method=='POST' and path=='/api/portal/try'
        if path!='/api/auth/me' and not preview_login:
            if not user:
                return JSONResponse({"message":"登入已逾時，請重新登入。"},401)
            if user['must_change'] and path!='/api/auth/password':
                return JSONResponse({"message":"請先更換臨時密碼。"},403)
            # Portal-only accounts have no implicit access to legacy school APIs.
            # The portal itself authorizes individual resources by role.
            if user['role'] not in auth.school_roles and path!='/api/auth/password':
                is_portal = path==portal.router.prefix or path.startswith(portal.router.prefix+'/')
                is_intake = user['role']=='reception' and (
                    path==admissions.router.prefix or path.startswith(admissions.router.prefix+'/'))
                is_warehouse = user['role']=='store' and (
                    path==warehouse.router.prefix or path.startswith(warehouse.router.prefix+'/'))
                is_report = user['role'] in ('reception','editor') and path in (
                    '/api/outreach/report','/api/outreach/qr')
                if user['role'] not in auth.portal_roles or not (is_portal or is_intake or is_warehouse or is_report):
                    return JSONResponse({"message":"這項操作需要其他職務權限。"},403)
    token=core.current_user.set(user)
    try:
        res=await call_next(req)
    finally:
        core.current_user.reset(token)
    res.headers.update({'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer',
                        'X-Frame-Options':'DENY'})
    # Only content-hashed Vite bundles can be reused between preview reloads.
    if (core.portal_preview() and req.method in ('GET', 'HEAD') and res.status_code in (200, 304)
            and re.fullmatch(r'/assets/[\w.-]+-[\w-]{8}\.(?:css|js)', path)):
        res.headers['Cache-Control'] = 'private, max-age=31536000, immutable'
    # Bundled tools supply their own script-hash policies.
    if not path.startswith('/api/portal/tools/') or 'Content-Security-Policy' not in res.headers:
        res.headers['Content-Security-Policy'] = ("default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                                  "img-src 'self' data:; frame-ancestors 'none'; "
                                                  "base-uri 'self'; form-action 'self'")
    return res

@app.exception_handler(E.ScheduleError)
def fail(req,e):
    if req.url.path.startswith('/family/'):
        # Admission conflict details are intended for authorised staff only.
        text = '暂时无法接收咨询，请稍后重试。' if e.conflicts else e.message
        return JSONResponse({'message':text}, e.status, headers={'Cache-Control':'no-store'})
    return JSONResponse({'message':e.message,'conflicts':e.conflicts},e.status)
@app.exception_handler(psycopg.OperationalError)
def offline(req,e):
    return JSONResponse({'message':'資料庫暫時未連線，請確認 Docker 和本機服務。'},503)

@app.get('/api/health')
def health():
    with db() as c:
        c.execute('SELECT 1 FROM resource LIMIT 1')
    result = {'app':'edu-local','status':'ok','school':os.getenv('EDU_DB')=='edu_school',
              'registration':1,'version':app.version,'admissions':1,'warehouse':1}
    if core.portal_preview():
        result['portal_preview'] = True
        result['outreach'] = 1
        result['principal'] = 1
    if os.getenv('EDU_DB') == 'edu_trial_forms':
        result['forms_preview'] = True
    return result

@app.get('/api/board')
def board(monday:str=BASE):
    with db() as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        resources={k:[] for k in NAMES}
        for item in c.execute('SELECT kind,name FROM resource ORDER BY created'):
            resources[item['kind']].append(item['name'])
        groups={r['class_name']:r['students'] for r in c.execute("SELECT * FROM home_group")}
        u=actor()
        role=u['role']
        lessons=E.list_lessons(c,monday)
        rests=E.list_rests(c,monday)
        if role in ('mentor','teacher'):
            lessons=[x for x in lessons if x['published']]
            own=role=='teacher'
            lessons=[x for x in lessons if (x['teacher']==u['teacher'] if own else x['group']==u['group'])]
            rests=[x for x in rests if own and x['teacher']==u['teacher']]
            groups={} if own else {u['group']:groups.get(u['group'],[])}
            for k in ('group','teacher','room','subject'):
                visible={r[k] for r in lessons}
                if (k=='group' and not own) or (k=='teacher' and own):visible.add(u[k])
                resources[k]=[n for n in resources[k] if n in visible]
            pupils={n for x in lessons for n in x['students']} | set(groups.get(u['group'],[]))
            resources['student']=[n for n in resources['student'] if n in pupils]
        elif role=='finance':
            lessons,rests,groups=[],[],{}
            resources['room']=resources['group']=[]
        todo=role in ('admin','academic','director')
        pending=c.execute("SELECT COUNT(*) AS n FROM pending WHERE resolved IS NULL").fetchone()['n'] if role in ('admin','academic') else 0
        stats={r['status']:r['n'] for r in c.execute("""SELECT status,count(*) AS n FROM teaching_record
               WHERE lesson_id=ANY(%s::bigint[]) GROUP BY status""",([x['id'] for x in lessons],))}
        stats['due']=c.execute("""SELECT count(*) AS n FROM lesson l
               LEFT JOIN teaching_record r ON l.id=r.lesson_id
               WHERE l.id=ANY(%s::bigint[]) AND l.published AND upper(l.slot)<=localtimestamp
                 AND (r.status IS NULL OR r.status='draft')""",([x['id'] for x in lessons],)).fetchone()['n']
        if todo:stats['exams']=c.execute("SELECT COUNT(*) AS n FROM grade_exam WHERE state='review'").fetchone()['n']
        if role in ('finance','director','admin'):
            stats['refunds']=c.execute("SELECT COUNT(*) AS n FROM finance_refund WHERE status='pending'").fetchone()['n']
        return dict(lessons=lessons,rests=rests,resources=resources,rosters=groups,base=BASE,pending=pending,stats=stats)

@app.get('/api/source')
def source():
    require('academic')
    with db() as c:
        r=c.execute('SELECT data FROM source_snapshot').fetchone()
        snapshot=r['data'] if r else dict(sheets=[],issues=[],changes=[],details=[],placed=0,lessons=[])
        snapshot['pending']=c.execute('SELECT * FROM pending WHERE resolved IS NULL ORDER BY id').fetchall()
        return snapshot

@app.get('/api/history')
def history():
    require('director')
    with db() as c:
        return c.execute("""SELECT action,detail,to_char(created,'YYYY-MM-DD HH24:MI:SS') AS stamp
                            FROM activity ORDER BY id DESC LIMIT 250""").fetchall()

@app.post('/api/resources')
def resources(data:dict):
    require('academic')
    with db() as c:
        lock_write(c)
        typ=data.get('kind')
        name=E._text(data.get('name'),'名稱',required=True)
        register(c,typ,name)
        if typ=='group' and 'students' in data:
            vals=data['students']
            if not isinstance(vals,list) or len(vals)>1000: raise E.ScheduleError("請確認學生名單。")
            vals=[E._text(i,'學生',required=True) for i in vals]
            if len(set(vals))!=len(vals):raise E.ScheduleError("名單內有重複學生。")
            for i in vals:register(c,'student',i)
            registry.set_roster(c,name,vals)
        audit(c,'更新資料',NAMES[typ]+'　'+name)
        return {'name':name}

def schedule(c,data,published):
    if type(published)!=bool:
        raise E.ScheduleError('請確認課次發布狀態。')
    item=E.create_lesson(c,data)
    if not published:
        c.execute('UPDATE lesson SET published=false WHERE id=%s',(item['id'],))
        item['published']=False
    return item

@app.post('/api/publish')
def publish(data:dict):
    require('academic')
    expected=data.get('items')
    if not isinstance(expected,list) or not 1<=len(expected)<=3000:
        raise E.ScheduleError('請選取要發布的草稿課次。')
    versions={}
    for item in expected:
        if not isinstance(item,dict):raise E.ScheduleError('請重新載入草稿清單。')
        versions[E._id(item.get('id'))]=E._id(item.get('version'))
    with db() as c:
        lock_write(c)
        items=c.execute("""SELECT id,version,origin_id FROM lesson WHERE cancelled_at IS NULL
             AND NOT published AND (id=ANY(%s) OR origin_id=ANY(%s))""",(list(versions),list(versions))).fetchall()
        if {r['id']:r['version'] for r in items}!=versions or any(
                r['origin_id'] and r['origin_id'] not in versions for r in items):
            raise E.ScheduleError('課次已有變更，請重新整理並連同原課及個別調課一起發布。',409)
        c.execute('UPDATE lesson SET published=true,version=version+1 WHERE id=ANY(%s)',(list(versions),))
        audit(c,'發布課表',f"{len(items)} 節 · "+'、'.join(map(str,versions)))
        return dict(count=len(items))

@app.post('/api/lessons')
def create(data:dict):
    require('academic')
    with db() as c:
        lock_write(c)
        if data.get('origin_id') is not None:
            attendance.guard_lesson(c,E._id(data['origin_id']))
        pid=data.pop('pending_id',None)
        data['source']='手動排課'
        if pid is not None:
            row=c.execute("SELECT data FROM pending WHERE id=%s AND resolved IS NULL FOR UPDATE",(E._id(pid),)).fetchone()
            if not row:raise E.ScheduleError('這筆待排項目已處理。',409)
            data['source']=row['data']['source']
        if data.get('origin_id'):
            published=E._lesson(c,data['origin_id'])['published']
        else:
            published=data.get('published',c.info.dbname!='edu_school')
        item=schedule(c,data,published)
        remember(c,item)
        if pid is not None:c.execute('UPDATE pending SET resolved=%s WHERE id=%s',(item['id'],pid))
        audit(c,'安排調課' if item['origin_id'] else '新增課次',label(item))
        return item

@app.put('/api/lessons/{lid}')
def edit(lid:int,data:dict):
    require('academic')
    with db() as c:
        lock_write(c)
        attendance.guard_lesson(c,E._id(lid))
        item=E.update_lesson(c,lid,data)
        remember(c,item)
        audit(c,'修改課次',label(item))
        return item

@app.delete('/api/lessons/{lid}')
def cancel(lid:int,version:int):
    require('academic')
    with db() as c:
        lock_write(c)
        attendance.guard_lesson(c,E._id(lid))
        old=E._lesson(c,lid)
        if old['origin_id']:attendance.guard_lesson(c,old['origin_id'])
        result=E.cancel_lesson(c,lid,version)
        audit(c,'取消課次',label(old)+('，已恢復原名單' if old['origin_id'] else ''))
        return result

@app.post('/api/rests')
def rest(data:dict):
    require('academic')
    with db() as c:
        r=E.add_rest(c,data)
        register(c,'teacher',r['teacher'])
        audit(c,'新增禁排',label(r))
        return r

@app.delete('/api/rests/{rid}')
def unshift(rid:int):
    require('academic')
    with db() as c:
        r=E.cancel_rest(c,rid)
        audit(c,'解除禁排',f'時段 #{rid}')
        return r

@app.post('/api/copy')
def copy_week(data:dict):
    require('academic')
    old,new=E._week(data.get('from'))[0],E._week(data.get('to'))[0]
    group=E._text(data.get('group'),'班級',required=True)
    if old==new:raise E.ScheduleError('請選擇其他週。')
    with db() as c:
        c.execute('SELECT pg_advisory_xact_lock(159423,1)')
        items=E.list_lessons(c,old.isoformat())
        parents=[x for x in items if x['group']==group and not x['origin_id']]
        remap={}
        if not parents:raise E.ScheduleError('這週沒有可複製的班級課次。')
        release=data.get('published',c.info.dbname!='edu_school')
        def duplicate(x,oid=None):
            return schedule(c,dict(x,students=x['students']+x['displaced'],origin_id=oid,
                source='複製自 '+x['date']+' #'+str(x['id']),
                date=(date.fromisoformat(x['date'])+(new-old)).isoformat()),release)
        for item in parents:remap[item['id']]=duplicate(item)['id']
        adjusted=[i for i in items if i['origin_id'] in remap] if data.get('changes') else []
        for item in adjusted:duplicate(item,remap[item['origin_id']])
        audit(c,'複製課表',f'{group}　{old} → {new}，{len(parents)} 節，含 {len(adjusted)} 項調課')
        return {'count':len(parents),'changes':len(adjusted)}

if portal.desk_hosts:
    from preview_desks import DeskTimings, desk_links
    app.add_middleware(DeskTimings, hosts=portal.desk_hosts)

    @app.get('/workstations', include_in_schema=False)
    def workstations():
        return desk_links(portal.desk_hosts)

app.mount('/',StaticFiles(directory=str(DIST),html=True,check_dir=False),name='ui')
if __name__=='__main__':
    init()
    if len(sys.argv)==3 and sys.argv[1]=='--import':
        seed(sys.argv[2])

