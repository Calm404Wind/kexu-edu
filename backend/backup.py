"""Local, immutable-by-name logical snapshots. Restoration checks use a fresh database."""
from pathlib import Path
from datetime import datetime
import subprocess, sys, os, uuid
import core
from fastapi import APIRouter
from engine import ScheduleError

router = APIRouter(prefix='/api/backup')
directory = core.HOME/'backups'
if os.getenv('EDU_DB')=='edu_school':
    directory = directory/'school'
elif os.getenv('EDU_DB')=='edu_trial_forms':
    directory = directory/'forms-preview'
elif core.portal_preview():
    directory = directory/'portal-preview'
container='edu-timetable-local-db-1'

def docker(*cmd, data=None):
    return subprocess.run(['docker.exe','exec','-i',container,*cmd],input=data,capture_output=True,
                          check=True,timeout=180, creationflags=subprocess.CREATE_NO_WINDOW).stdout

def snapshot(tag='manual'):
    directory.mkdir(parents=True,exist_ok=True)
    with core.db() as c:
        c.execute('SELECT pg_advisory_xact_lock(159423,2)')
        stamp=datetime.now().strftime('%Y%m%d-%H%M%S-%f')
        if tag=='daily' and any(directory.glob(f'{stamp[:8]}-*-daily.dump')):
            return
        data=docker('pg_dump','-U','edu','-Fc','--exclude-table-data=public.staff_session','--exclude-table-data=public.login_failure','--no-owner','--no-acl','-d',c.info.dbname)
        verify=docker('pg_restore','-l',data=data)
        if b'TABLE DATA public lesson ' not in verify:
            raise RuntimeError('備份未通過課次資料表檢查。')
        path=directory/f'{stamp}-{tag}.dump'
        temp=path.with_suffix('.tmp')
        with temp.open('xb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        temp.rename(path)
        core.audit(c,'資料備份',path.name)
        return path.name

def restore_copy(path, keep=False):
    temp='edu_trial_'+uuid.uuid4().hex[:12]
    data=Path(path).read_bytes()
    docker('createdb','-U','edu',temp)
    saved=False
    try:
        docker('pg_restore','--no-acl','--no-owner','-1','-U','edu','-d',temp,data=data)
        rows=docker('psql','-U','edu','-d',temp,'-Atc',
                    'SELECT count(*) FROM lesson WHERE cancelled_at IS NULL').decode().strip()
        print('Restored',temp,'active lessons:',rows)
        saved=keep
    finally:
        if not saved:
            docker('dropdb','-U','edu',temp)
    return temp

@router.get('')
def status():
    core.require()
    return [dict(name=x.name,size=x.stat().st_size) for x in sorted(directory.glob('*.dump'),reverse=True)[:20]]

@router.post('')
def create():
    core.require()
    try:
        return dict(name=snapshot())
    except (OSError,RuntimeError,subprocess.SubprocessError) as e:
        raise ScheduleError('備份失敗，請確認 Docker、磁碟和目錄權限。',503) from e

if __name__=='__main__':
    if len(sys.argv)>2 and sys.argv[1] in ['verify','restore-copy']:
        restore_copy(sys.argv[2],sys.argv[1]=='restore-copy')
    else:
        print(snapshot('before' if 'before' in sys.argv else 'manual'))

