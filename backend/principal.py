"""Read-only school management report. The five areas share one database snapshot."""
from datetime import date, timedelta

from fastapi import APIRouter

import core
from engine import ScheduleError, _date

router = APIRouter(prefix='/api/principal')


def dates(start, end, today):
    if not start and not end:
        return today - timedelta(days=13), today
    if not start or not end:
        raise ScheduleError('請同時選擇開始及結束日期。')
    first, last = _date(start), _date(end)
    if first > last:
        raise ScheduleError('結束日期不可早於開始日期。')
    if first < date(2001, 1, 1) or last > today:
        raise ScheduleError('經營看板只統計 2001 年起至校區今天的實際記錄。')
    return first, last


@router.get('/overview')
def overview(start: str = '', end: str = ''):
    core.require('director')
    import principal_admissions
    import principal_resources
    import principal_finance
    with core.db() as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        stamp = c.execute('SELECT current_timestamp AS stamp').fetchone()['stamp']
        today = stamp.date()
        first, last = dates(start, end, today)
        delta = timedelta(days=(last-first).days+1)
        period = dict(start=first, end=last, previous_start=first-delta, previous_end=first-timedelta(days=1),
                      days=delta.days, today=today, updated=stamp.isoformat(timespec='seconds'))
        school = c.execute('SELECT name, school_year, term FROM portal_school WHERE id=1').fetchone()
        intake = principal_admissions.summary(c, first, last, today)
        operations = principal_resources.summary(c, first, last, today)
        finance = principal_finance.summary(c, first, last, today)
        return dict(period=period, school=school, **intake, **operations, finance=finance)
