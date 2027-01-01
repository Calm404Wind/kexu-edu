"""Staff-only attribution by first inquiry. Public pages get only the form options."""
from collections import defaultdict
from io import BytesIO
from urllib.parse import urlencode

from fastapi import APIRouter, Request, Response
import qrcode

import core
from engine import ScheduleError, _date
import outreach_config as config

router = APIRouter()
READERS = ('director','academic','editor','reception')
METRICS = ('count','followed','visited','signed','enrolled','closed','direct')
GROUPS = ('source','campaign','content','program','week')
# Simple aliases avoid splitting the same manually entered channels on script or spelling.
ALIASES = {'官网':'官網','小红书':'小紅書','微信视频号':'微信視頻號','視頻號':'微信視頻號',
           '视频号':'微信視頻號','公众号':'微信公眾號','微信公众平台':'微信公眾號',
           '電話諮詢':'電話','家长介绍':'家長介紹','朋友介绍':'朋友介紹','到校咨询':'到校諮詢'}


@router.get('/family/config')
def options():
    if not config.local_only():
        raise ScheduleError('僅限本機試用。',404)
    return config.public_info()


def _label(text):
    if text in config.CHANNELS.values():
        return text
    return ALIASES.get(text, config.CHANNELS.get(text.lower(), '其他'))


def _group(row, by, programs):
    source = _label(row['source'])
    campaign = row['campaign'] or '未標記'
    content = row['content'] or '未標記'
    if by == 'week':
        return (row['week'].isoformat(), '', '', '')
    if by == 'program':
        name = programs.get(row['program_id'],row['program'])
        # A manually typed programme or source can contain private, free-form notes.
        allowed = set(programs.values()) | {'中考全科班','高考綜合班','夏考綜合班','夏考精講小班',
                                             '春考依學考班','藝考文化課班'}
        return (name if name in allowed else '其他或未指定', '', '', '')
    if by == 'content':
        return (content, source, campaign, content)
    if by == 'campaign':
        return (campaign, source, campaign, '')
    return (source, source, '', '')


def _counts():
    return dict.fromkeys(METRICS,0)


@router.get('/api/outreach/report')
def report(start:str='', end:str='', track:str='', by:str='source', scope:str='web',
           source:str='', program_id:str=''):
    core.require(*READERS)
    info = config.public_info()
    programs = {p['id']:p['name'] for p in info['programs']}
    if (by not in GROUPS or scope not in ('web','all') or track not in ('','中考','高考')
            or (source and source not in config.CHANNELS) or (program_id and program_id not in programs)):
        raise ScheduleError('請核對篩選條件。')
    begin, finish = _date(start) if start else None, _date(end) if end else None
    if begin and finish and begin>finish:
        raise ScheduleError('結束日期不可早於開始日期。')
    params = dict(start=begin,end=finish,track=track,scope=scope,program=program_id,
                  title=programs.get(program_id,''),source=config.CHANNELS.get(source,''))
    # One admission row per applicant, never one per message, visit or contract.
    with core.db() as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        received = c.execute("""
            SELECT source, count(*) AS submitted, count(*) FILTER (WHERE status='repeat') AS repeat,
                count(*) FILTER (WHERE status='review') AS pending
            FROM web_inquiry WHERE (%(start)s::date IS NULL OR created::date >= %(start)s)
              AND (%(end)s::date IS NULL OR created::date <= %(end)s)
              AND (%(track)s='' OR track=%(track)s)
              AND (%(program)s='' OR program_id=%(program)s)
              AND (%(source)s='' OR source=%(source)s)
            GROUP BY source ORDER BY count(*) DESC,source
        """,params).fetchall()
        cases = c.execute("""
            SELECT coalesce(w.source, a.source) AS source, w.utm_campaign AS campaign,
              w.utm_content AS content, w.program_id, coalesce(w.program,a.program) AS program,
              date_trunc('week',a.first_day)::date AS week, 1 AS count,
              EXISTS(SELECT 1 FROM admission_event e WHERE e.case_id=a.id AND e.kind='follow') AS followed,
              a.visit_day IS NOT NULL AS visited, a.signed_day IS NOT NULL AS signed,
              a.enrolled_day IS NOT NULL AS enrolled, a.stage='closed' AS closed,
              a.visit_day IS NULL AND a.signed_day IS NOT NULL AS direct
            FROM admission_case a LEFT JOIN web_inquiry w ON w.case_id=a.id AND w.first_case
            WHERE (%(scope)s='all' OR w.id IS NOT NULL)
              AND (%(start)s::date IS NULL OR a.first_day >= %(start)s)
              AND (%(end)s::date IS NULL OR a.first_day <= %(end)s)
              AND (%(track)s='' OR coalesce(w.track,a.track)=%(track)s)
              AND (%(program)s='' OR w.program_id=%(program)s
                    OR (w.id IS NULL AND a.program=%(title)s))
        """,params).fetchall()
    groups = defaultdict(_counts)
    total = _counts()
    for row in cases:
        if source and _label(row['source'])!=params['source']:
            continue
        bucket = groups[_group(row,by,programs)]
        for column in METRICS:
            bucket[column] += row[column]
            total[column] += row[column]
    rows = [dict(label=label,source=src,campaign=campaign,content=content,**counts)
            for (label,src,campaign,content),counts in groups.items()]
    if by == 'week':
        rows.sort(key=lambda r:r['label'],reverse=True)
    else:
        rows.sort(key=lambda r:(-r['count'],r['source'],r['campaign'],r['label']))
    submissions = {k:sum(row[k] for row in received) for k in ('submitted','repeat','pending')}
    return dict(**info,rows=rows,total=total,inbox=submissions,received=received)


@router.get('/api/outreach/qr')
def qr(request:Request, landing:str='consult', utm_source:str='website', utm_campaign:str='',
       utm_content:str='', class_id:str=''):
    core.require(*READERS)
    if not config.local_only():
        raise ScheduleError('僅限本機試用。',404)
    key = request.query_params.get('class',class_id)
    if (landing not in ('home','consult') or utm_source not in config.CHANNELS or
            (key and key not in {x['id'] for x in config.programs()}) or
            any(config.tag(s) != s for s in (utm_campaign,utm_content))):
        raise ScheduleError('請重新核對宣傳連結。')
    # Only encode the fixed local family routes. Do not accept arbitrary target URLs.
    query = {'class':key,'utm_source':utm_source,'utm_campaign':utm_campaign,'utm_content':utm_content}
    host = 'localhost' if request.url.hostname=='localhost' else '127.0.0.1'
    path = '/family/consult.html' if landing=='consult' else '/family/'
    url = 'http://'+host+':8793'+path+'?'+urlencode({k:v for k,v in query.items() if v})
    image = qrcode.make(url,box_size=8,border=4)
    buf = BytesIO()
    image.save(buf,format='PNG')
    return Response(buf.getvalue(),media_type='image/png',
                    headers={'Content-Disposition':'inline; filename="haobo-local.png"'})
