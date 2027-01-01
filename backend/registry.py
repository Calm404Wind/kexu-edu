"""People, dated enrolment journal and bulk onboarding. Keep each scheduled roster as a snapshot."""
import base64, io, zipfile, re
from datetime import date
from fastapi import APIRouter
from openpyxl import Workbook, load_workbook
from openpyxl.styles import PatternFill,Font
from openpyxl.utils import get_column_letter
import core, engine as E, school_year

router=APIRouter(prefix='/api/registry')
HEAD=['學生代號','姓名','年級','學年','班級','監護人','關係','聯絡電話','備註']
FIELDS=['name','real_name','grade','year','group','guardian','relation','phone','note']

def init(c):
    c.execute("""
    CREATE TABLE IF NOT EXISTS person_profile (
        kind text NOT NULL, name text NOT NULL, real_name text NOT NULL DEFAULT '',
        grade text NOT NULL DEFAULT '', year text NOT NULL DEFAULT '',
        guardian text NOT NULL DEFAULT '', relation text NOT NULL DEFAULT '',
        phone text NOT NULL DEFAULT '', note text NOT NULL DEFAULT '',
        version int NOT NULL DEFAULT 1, PRIMARY KEY(kind,name),
        FOREIGN KEY(kind,name) REFERENCES resource(kind,name));
    CREATE TABLE IF NOT EXISTS enrolment_event (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, student text NOT NULL,
        from_group text NOT NULL, to_group text NOT NULL,
        day date NOT NULL, reason text NOT NULL, operator text NOT NULL,
        recorded timestamptz DEFAULT now(), CHECK(from_group<>to_group));
    CREATE TABLE IF NOT EXISTS class_profile (
        class_name text PRIMARY KEY, year text NOT NULL, term text NOT NULL,
        starts date NOT NULL, ends date NOT NULL CHECK(ends>=starts),
        course text NOT NULL, advisor text NOT NULL, capacity integer NOT NULL CHECK(capacity>=0));
    """)

def add(c, kind, name):
    c.execute("INSERT INTO resource(kind,name) VALUES (%s,%s) ON CONFLICT DO NOTHING",(kind,name))

def log_change(c,student,old,new,day,reason):
    c.execute("""INSERT INTO enrolment_event(student,from_group,to_group,day,reason,operator)
            VALUES(%s,%s,%s,%s,%s,%s)""",(student,old,new,day,reason,core.actor()['username']))

def roster(c,group):
    row=c.execute('SELECT students FROM home_group WHERE class_name=%s',(group,)).fetchone()
    return row['students'] if row else []

def set_roster(c,group,members,log=True):
    cap=c.execute('SELECT capacity FROM class_profile WHERE class_name=%s',(group,)).fetchone()
    if cap and cap['capacity'] and len(members)>cap['capacity']:
        raise E.ScheduleError('名單超出「'+group+'」的人數上限。',409)
    if log:
        old=set(roster(c,group))
        now=set(members)
        for n in old^now:
            log_change(c,n,group if n in old else '',group if n in now else '',date.today(),'更新預設名單')
    c.execute("""INSERT INTO home_group VALUES(%s,%s) ON CONFLICT(class_name)
                 DO UPDATE SET students=excluded.students""",(group,members))

def clean(x):
    if not isinstance(x,dict):raise E.ScheduleError('請核對資料。')
    d={k:E._text(x.get(k),h,500 if k=='note' else 120,k=='name') for k,h in zip(FIELDS,HEAD)}
    if re.search(r'[,，、;；\r\n]',d['name']):raise E.ScheduleError('代號不可包含名單分隔符號。')
    return d

def save_person(c,x,kind,version):
    if kind not in ('student','teacher'):raise E.ScheduleError('類別不正確。')
    if kind=='teacher':
        x.update(guardian='',relation='')
    add(c,kind,x['name'])
    fields=(kind,x['name'],x['real_name'],x['grade'],x['year'],x['guardian'],x['relation'],x['phone'],x['note'])
    if not c.execute("""INSERT INTO person_profile(kind,name,real_name,grade,year,guardian,relation,phone,note)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT(kind,name) DO UPDATE SET real_name=excluded.real_name,
                grade=excluded.grade,year=excluded.year,guardian=excluded.guardian,
                relation=excluded.relation,phone=excluded.phone,note=excluded.note,version=person_profile.version+1
                WHERE person_profile.version=%s RETURNING version""",(*fields,version)).fetchone():
        raise E.ScheduleError('檔案已有變動，請重新載入。',409)

def members(c,role):
    args=[]
    clause=''
    if role['role']=='mentor':
        clause=" AND r.kind='student' AND r.name=ANY(ARRAY(SELECT unnest(students) FROM home_group WHERE class_name=%s))"
        args=[role['group']]
    rows=c.execute("""SELECT r.name,r.kind,coalesce(p.version,0) AS version,p.real_name,p.grade,p.year,
         p.guardian,p.relation,p.phone,p.note,
         ARRAY(SELECT class_name FROM home_group WHERE r.kind='student' AND r.name=ANY(students) ORDER BY class_name) AS groups
         FROM resource r LEFT JOIN person_profile p USING(kind,name)
         WHERE r.kind IN ('student','teacher')"""+clause+" ORDER BY r.created",args).fetchall()
    if role['role']=='mentor':
        for row in rows:
            row['groups']=[role['group']]
    return rows

@router.get('')
def index():
    u=core.require('academic','director','mentor')
    with core.db() as c:
        mentor=u['role']=='mentor'
        classes=c.execute("SELECT * FROM class_profile WHERE NOT %s OR class_name=%s",(mentor,u['group'])).fetchall()
        for profile in classes:
            profile.update(school_year.class_cohort(profile))
        people=members(c,u)
        for row in people:
            row['exam_year']=school_year.exam_year(row['year'])
        return dict(people=people,classes=classes,
            events=[] if mentor else c.execute("SELECT * FROM enrolment_event ORDER BY id DESC LIMIT 1000").fetchall())

@router.post('/person')
def person(data:dict):
    core.require('academic')
    d=clean(data)
    with core.db() as c:
        core.lock_write(c)
        kind=data.get('kind','student')
        if data.get('new') and c.execute("SELECT 1 FROM resource WHERE kind=%s AND name=%s",(kind,d['name'])).fetchone():
            raise E.ScheduleError('代號已存在，請另取代號或從名單開啟編輯。',409)
        save_person(c,d,kind,data.get('version',0))
        core.audit(c,'更新學員檔案' if kind=='student' else '更新教師檔案',d['name'])
        return dict(name=d['name'])

@router.post('/class')
def save_class(data:dict):
    core.require('academic')
    g=E._text(data.get('class_name'),'班級',required=True)
    year,term,course,advisor=[E._text(data.get(k),h,120,k=='year') for k,h in
                              zip(('year','term','course','advisor'),('學年','學期','課程','班主任'))]
    starts,ends=E._date(data.get('starts')),E._date(data.get('ends'))
    cap=data.get('capacity') or 0
    if type(cap)!=int or not 0<=cap<=1000 or starts>ends:raise E.ScheduleError('請確認學期日期和人數上限。')
    with core.db() as c:
        core.lock_write(c)
        if cap and len(roster(c,g))>cap:raise E.ScheduleError('上限低於現有人數。',409)
        add(c,'group',g)
        c.execute("""INSERT INTO class_profile VALUES(%s,%s,%s,%s,%s,%s,%s,%s)
                  ON CONFLICT(class_name) DO UPDATE SET year=excluded.year,term=excluded.term,
                  starts=excluded.starts,ends=excluded.ends,course=excluded.course,advisor=excluded.advisor,
                  capacity=excluded.capacity""",(g,year,term,starts,ends,course,advisor,cap))
        core.audit(c,'更新開班設定',g)
        return dict(ok=True)

def change(c,name,old,new,day,reason):
    if old==new:raise E.ScheduleError('請選擇不同班級。')
    if day>date.today():raise E.ScheduleError('名單即時生效，請在生效當日辦理。')
    for kind,key in [('student',name),('group',old),('group',new)]:
        if key and not c.execute('SELECT 1 FROM resource WHERE kind=%s AND name=%s',(kind,key)).fetchone():
            raise E.ScheduleError('請先建立學生和班級資料。')
    if old:
        prev=roster(c,old)
        if name not in prev:raise E.ScheduleError('學生已不在原班。',409)
        set_roster(c,old,[n for n in prev if n!=name],False)
    if new:
        current=roster(c,new)
        if name in current:raise E.ScheduleError('學生已在目標班級。',409)
        set_roster(c,new,current+[name],False)
    log_change(c,name,old,new,day,reason)

def _check_transfer(c,student,old,new,data,note):
    if not new:
        return  # Withdrawal must always be possible, including for legacy classes.
    profiles=c.execute("""SELECT class_name,year,course FROM class_profile
        WHERE class_name IN (%s,%s) OR class_name IN
        (SELECT class_name FROM home_group WHERE %s=ANY(students))""",(new,old,student)).fetchall()
    cohorts={p['class_name']:school_year.class_cohort(p) for p in profiles}
    target=cohorts.pop(new,{})
    sources=[cohorts.get(old,{})] if old else list(cohorts.values())
    if target.get('exam_year') and not any(s.get('exam_year') for s in sources):
        student_row=c.execute("SELECT year FROM person_profile WHERE kind='student' AND name=%s",(student,)).fetchone()
        if student_row:
            sources.append(dict(exam_year=school_year.exam_year(student_row['year'])))
    for key,label in [('exam_year','學年'),('track','考試類別')]:
        values={s[key] for s in sources if s.get(key)}
        if values and target.get(key) and target[key] not in values:
            if old:
                raise E.ScheduleError(f'{label}不符，不能直接轉班。跨屆或轉讀其他考試請另行報讀。',409)
            if data.get('confirm_cohort') is not True or not note:
                raise E.ScheduleError(f'{label}與原有資料不同，請確認另行報讀並填寫原因。',409)

@router.post('/enrol')
def enrol(data:dict):
    core.require('academic')
    n=E._text(data.get('student'),'學生',required=True)
    old,new=[E._text(data.get(k),'班級') for k in ('from_group','to_group')]
    day=E._date(data.get('day'))
    note=E._text(data.get('reason'),'原因',500,required=bool(old))
    with core.db() as c:
        core.lock_write(c)
        _check_transfer(c,n,old,new,data,note)
        change(c,n,old,new,day,note)
        updated=0
        if data.get('sync') is True:
            # Release all former bookings before adding any overlapping target lessons.
            for row in c.execute("""SELECT id FROM lesson WHERE class_name=ANY(%s) AND cancelled_at IS NULL
                AND lower(slot)>=greatest(now()::timestamp,%s::date::timestamp)
                AND kind NOT IN ('一對一','一對二','一對三','個別調課')
                ORDER BY (class_name=%s) DESC,id""",([g for g in (old,new) if g],day,old)).fetchall():
                item=E._lesson(c,row['id'])
                people=item['students']
                if (item['group']==old)==(n in people):
                    import attendance
                    attendance.guard_lesson(c,row['id'])
                    after=people+[n] if item['group']==new else [x for x in people if x!=n]
                    E.update_lesson(c,item['id'],dict(version=item['version'],students=after))
                    updated+=1
                elif n in item['displaced']:
                    raise E.ScheduleError('該學生已有個別調課，請核對後再同步。',409)
        core.audit(c,'轉班' if old and new else '退班' if old else '報讀',f"{n}　{old} → {new}，同步 {updated} 節")
        return dict(updated=updated)


@router.get('/xlsx')
def workbook(export:bool=False):
    u=core.require('academic','director')
    wb=Workbook()
    ws=wb.active
    ws.title='學生名冊'
    ws.append(HEAD)
    for i,cell in enumerate(ws[1],1):
        cell.fill=PatternFill('solid',fgColor='2E56AF')
        cell.font=Font(bold=True,color='FFFFFF')
        ws.column_dimensions[get_column_letter(i)].width=20
        ws.column_dimensions[get_column_letter(i)].number_format='@'
    ws.freeze_panes='A2'
    if export:
        with core.db() as c:
            for r in members(c,u):
                if r['kind']!='student':continue
                r['group']='、'.join(r['groups'])
                ws.append([r[k] for k in FIELDS])
                for cell in ws[ws.max_row]:cell.data_type='s'
            core.audit(c,'匯出學生名冊',str(ws.max_row-1)+' 人')
    stream=io.BytesIO()
    wb.save(stream)
    return dict(file=base64.b64encode(stream.getvalue()).decode())

def read_xlsx(value):
    try:
        if not isinstance(value,str) or len(value)>4_200_000:raise ValueError()
        file=io.BytesIO(base64.b64decode(value,validate=True))
        with zipfile.ZipFile(file) as archive:
            if len(archive.infolist())>300 or sum(x.file_size for x in archive.infolist())>20_000_000:
                raise ValueError()
        wb=load_workbook(file,read_only=True,data_only=False,keep_links=False)
        ws=wb.active
        if (ws.max_row or 0)>1001 or (ws.max_column or 0)>len(HEAD):raise ValueError()
        source=ws.iter_rows(max_col=len(HEAD),max_row=1002,values_only=True)
        if list(next(source))!=HEAD:raise E.ScheduleError('欄位不相符，請使用學生名冊範本。')
        result=[]
        for i,row in enumerate(source,2):
            if not any(v is not None for v in row):continue
            if i>1001:raise ValueError()
            if any(str(v).startswith('=') for v in row):raise E.ScheduleError(f'第 {i} 列含公式，請改為文字。')
            result.append(clean(dict(zip(FIELDS,['' if v is None else str(v) for v in row]))))
        wb.close()
        if not result:raise E.ScheduleError('名冊沒有學生資料。')
        return result
    except E.ScheduleError:raise
    except Exception as e:
        raise E.ScheduleError('請使用 3 MB 以內、最多 1,000 人的 .xlsx 範本。') from e

@router.post('/import')
def import_data(data:dict):
    core.require('academic')
    rows=read_xlsx(data.get('file'))
    with core.db() as c:
        core.lock_write(c)
        known={r['name'] for r in c.execute("SELECT name FROM resource WHERE kind='student'")}
        for x in rows:
            if x['name'] in known:raise E.ScheduleError('代號重複或已存在，未寫入任何一筆。請核對「'+x['name']+'」。',409)
            known.add(x['name'])
        if data.get('apply') is True:
            for x in rows:
                save_person(c,x,'student',0)
                for g in filter(None,map(str.strip,x['group'].split('、'))):
                    add(c,'group',g)
                    change(c,x['name'],'',g,date.today(),'從名冊匯入')
            core.audit(c,'名冊匯入',str(len(rows))+' 人')
        return dict(rows=rows)

