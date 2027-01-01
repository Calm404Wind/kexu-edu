"""Intake, permissions and payroll handoff in a disposable PostgreSQL schema."""
import base64
from uuid import uuid4
from io import BytesIO

import pytest
from openpyxl import Workbook, load_workbook
from PIL import Image

import core
import finance
import forms
import form_files
import payroll
from engine import ScheduleError
from test_finance import campus, login
from test_api import anyio_backend,client,ok


@pytest.fixture
def trial(campus,monkeypatch):
    monkeypatch.setattr(core,'db',finance.db)
    monkeypatch.setattr(payroll,'db',finance.db)
    with core.db() as c:
        c.execute('ALTER TABLE resource ADD COLUMN created bigint GENERATED ALWAYS AS IDENTITY')
        forms.init(c)
        forms.init(c)
        payroll.init(c)
        c.execute("INSERT INTO resource VALUES('teacher','甲'),('teacher','乙')")
    login('admin')
    return dict(kind='salary', month='2026-04',source='manual',title='測試工資',
                rows=[dict(teacher='甲',base='3,000',units='1',pay='180.30',bonus='50',net='3230.30')])


def change(record,op,note=''):
    return forms.action(dict(id=record['id'],version=record['version'],action=op,note=note))


def test_approve_and_import(trial):
    r=forms.save(trial)
    assert r['total']=='3230.30' and not r['errors'] and not r['warnings']
    with pytest.raises(ScheduleError):
        forms.save(trial)
    updated=change(r,'submit')
    with pytest.raises(ScheduleError):
        change(r,'submit')
    login('finance')
    with pytest.raises(ScheduleError):
        change(updated,'approve')
    login('director')
    approved=change(updated,'approve')
    with pytest.raises(ScheduleError):
        change(approved,'import')
    login('finance')
    result=change(approved,'import')
    assert result['status']=='imported' and len(result['events'])==4
    slip=payroll.board(trial['month'])['rows'][0]
    assert slip['total']=='3230.30' and slip['source_id']==result['id'] and slip['status']=='draft'
    with pytest.raises(ScheduleError):
        change(result,'import')
    with pytest.raises(ScheduleError):
        change(result,'void','測試')
    # Second batch conflicts with 甲. No partial draft for 乙 is created.
    more=forms.save(dict(trial,rows=[dict(teacher='乙',base='3000'),dict(teacher='甲',base='3000')]))
    login('admin')
    more=change(change(more,'submit'),'approve')
    with pytest.raises(ScheduleError):
        change(more,'import')
    assert len(payroll.board(trial['month'])['rows'])==1
    assert forms.batch(more['id'])['status']=='approved'


def test_paper_history_security(trial):
    jpg=BytesIO()
    Image.new('RGB',(120,80),'white').save(jpg,'PNG')
    data=dict(trial,source='paper',serial='P-01',file=base64.b64encode(jpg.getvalue()).decode())
    batch=forms.save(data)
    assert batch['attachment'].startswith('data:image/jpeg;')
    assert forms.attachment(batch['id']).body.startswith(b'\xff\xd8')
    r=change(change(batch,'submit'),'return','重查')
    fixed=forms.save(dict(r,rows=[dict(teacher='甲',base='100',note='=2+4')]))
    assert fixed['attachment']==batch['attachment']
    with pytest.raises(ScheduleError):
        forms.save(dict(data,serial='p-01'))
    book=load_workbook(BytesIO(forms.download(fixed['id']).body))
    assert book.active['I2'].data_type=='s'
    login('academic')
    assert not forms.history()['items']
    for endpoint in [forms.attachment,forms.batch,forms.download,forms.refill]:
        with pytest.raises(ScheduleError):
            endpoint(batch['id'])
    login('teacher')
    with pytest.raises(ScheduleError):
        forms.meta()
    login('admin')
    assert change(fixed,'void','重錄')['status']=='void'
    assert forms.save(data)['id'] != fixed['id']


def test_xlsx_mapping(trial):
    wb=Workbook()
    wb.active.title='封面'
    sh=wb.create_sheet('月工資')
    sh.append(['工資表'])
    sh.merge_cells('A1:C1')
    sh.append(['姓名','基本工資','公式'])
    sh.append(['甲',2500,'=B3+2'])
    sh.row_dimensions[3].hidden=True
    out=BytesIO()
    wb.save(out)
    f=base64.b64encode(out.getvalue()).decode()
    data=dict(trial,source='excel',header=2,sheet=1,mapping={'teacher':0,'base':1},file=f)
    parsed=forms.parse(data)
    assert parsed['sheets']==['封面','月工資'] and len(parsed['warnings'])>=3
    assert parsed['rows'][2]==['甲','2500','待核公式']
    saved=forms.template(data)
    assert forms.meta()['templates'][0]['mapping']==data['mapping']
    forms.remove_template(saved)
    r=forms.save(data)
    assert forms.attachment(r['id']).body==out.getvalue()
    copy=load_workbook(BytesIO(forms.refill(r['id']).body))
    assert copy.worksheets[1]['C3'].value=='=B3+2'
    assert copy.worksheets[1]['B3'].value==3000
    r=forms.save(dict(r,rows=[dict(teacher='乙',base='12')]))
    with pytest.raises(ScheduleError):
        forms.refill(r['id'])


def test_invalid_and_duplicate(trial):
    invalid=forms.save(dict(trial,rows=[dict(teacher='甲',base='200.111'),dict(teacher='甲',base='1')]))
    assert len(invalid['errors'])==2
    with pytest.raises(ScheduleError):
        change(invalid,'submit')
    with pytest.raises(ScheduleError):
        form_files.parse_book(b'bad',0)
    with pytest.raises(ScheduleError):
        form_files.photo(b'bad')
    table=forms.save(dict(trial,kind='grade',rows=[dict(student='001',exam='第一周',subject='英語',score='0')]))
    assert table['rows'][0]['score']=='0.00' and not table['errors']
    with pytest.raises(ScheduleError):
        change(change(change(table,'submit'),'approve'),'import')


@pytest.mark.anyio
async def test_intake_to_payroll_api(client):
    async def send(path,**data):
        return ok(await client.post('/api/'+path,json=data))

    await send('resources',kind='teacher',name='李老師')
    password=uuid4().hex
    await send('auth/accounts',username='reviewer',password=password,role='director',display_name='測試覆核')
    month='2026-05'
    img=await send('forms/qr',kind='salary',month=month,serial='TEST-01')
    assert img['image'].startswith('data:image/png;base64,')
    data=dict(title='補錄',kind='salary',month=month,source='paper',serial='TEST-01',
              file=img['image'],rows=[dict(teacher='李老師',base='1320.30',bonus='123.45',net='1443.75')])
    doc=await send('forms/save',**data)
    assert doc['attachment'].startswith('data:image/jpeg;base64,')
    for op in ['submit','approve','import']:
        doc=await send('forms/action',action=op,id=doc['id'],version=doc['version'])
    assert doc['status']=='imported'
    slip=ok(await client.get('/api/payroll/board?month='+month))['rows'][0]
    assert slip['total']=='1443.75'
    sent=await send('payroll/submit',id=slip['id'],version=slip['version'])
    body=dict(id=sent['id'],version=sent['version'])
    assert (await client.post('/api/payroll/approve',json=body)).status_code==403
    await send('auth/logout')
    await send('auth/login',username='reviewer',password=password)
    await send('auth/password',old=password,password=uuid4().hex)
    signed=await send('payroll/approve',**body)
    assert signed['status']=='approved'
    result=await client.get('/api/payroll/export?month='+month)
    headings,values=list(load_workbook(BytesIO(result.content)).active.values)
    exported = dict(zip(headings,values))
    assert exported['實發']==1443.75 and exported['狀態']=='已核准'
