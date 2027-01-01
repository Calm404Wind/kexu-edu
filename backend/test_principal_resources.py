"""Cross-check school and warehouse figures inside test_api's private schema."""
from datetime import timedelta
import json

import pytest

import core
import principal_resources
from test_admissions import CLASS, prepare_class, today
from test_api import LESSON, ROSTER, anyio_backend, board, cancel, client, create, ok
from test_warehouse import ISSUE, SUMMARY, group, issue_sheet, move, new_item, plan, state

pytestmark = pytest.mark.anyio


def snapshot(today, start=None, end=None):
    with core.db() as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        result = principal_resources.summary(c, start or today, end or today, today)
    text = json.dumps(result, ensure_ascii=False)
    assert all(name not in text for name in [*ROSTER, '示例甲', '借用人', '教材備註'])
    return result


async def test_empty_counts_and_live_seats(client, today):
    data = snapshot(today)
    assert not any(data['education'].values())
    assert not any(v for k,v in data['warehouse'].items() if k != 'kinds')
    await prepare_class(client, today, capacity=2)
    await prepare_class(client, today, group='空班', capacity=8)
    await group(client, ROSTER[:2])
    await group(client, ROSTER[1:4], '自由班')
    ok(await client.post('/api/resources', json=dict(kind='student', name=ROSTER[5])))
    school = snapshot(today)['education']
    assert (school['students'], school['classes']) == (4,3)
    assert (school['capacity'], school['capped_students'], school['full']) == (10,2,1)
    assert {r['name']:r['students'] for r in school['groups']} == {CLASS:2,'空班':0,'自由班':3}


def roll(c, lesson, status, marks):
    c.execute("""
        INSERT INTO teaching_record(lesson_id,teacher,actual_start,actual_end,minutes,
                                    status,saved_by,approved_at)
        SELECT id,teacher,lower(slot),upper(slot),55,%s,'demo',CASE WHEN %s THEN now() END
        FROM lesson WHERE id=%s
    """, (status,status=='approved',lesson['id']))
    for student, mark in marks.items():
        c.execute('INSERT INTO attendance(lesson_id,student,status) VALUES(%s,%s,%s)',
                  (lesson['id'],student,mark))


async def test_lessons_and_rolls_match_existing_views(client, today):
    monday = today - timedelta(days=today.weekday()+7)
    def entry(day, **kwargs):
        return dict(LESSON, date=(monday+timedelta(days=day)).isoformat(),
                    students=ROSTER[:5], group=CLASS) | kwargs
    original = await create(client, entry(0))
    # One attendee leaves the group lesson for an individual make-up lesson.
    separate = await create(client, entry(0, kind='一對一', teacher='替課', room='教室二', group='',
                                          students=ROSTER[:1], origin_id=original['id']))
    review = await create(client, entry(1, students=ROSTER[:2]))
    await create(client, entry(2, published=False))
    ok(await cancel(client, await create(client, entry(3))))
    await create(client, entry(7))
    with core.db() as c:
        roll(c, original, 'approved', dict(zip(ROSTER[1:5],('present','late','early','leave'))))
        roll(c, separate, 'submitted', {ROSTER[0]:'absent'})
        roll(c, review, 'draft', {ROSTER[0]:'pending', ROSTER[1]:'present'})
    school = snapshot(today, monday, monday+timedelta(days=6))['education']
    week = ok(await client.get('/api/attendance/week', params={'monday':monday.isoformat()}))
    calendar = await board(client, monday.isoformat())
    assert school['scheduled'] == len(calendar['lessons']) == 4
    assert school['published'] == len(week['lessons']) == 3
    for field in ('expected','attended','leave','absent','missing'):
        assert school[field] == week['stats'][field]
    assert (school['expected'],school['marked'],school['attended']) == (7,6,4)
    assert (school['submitted'],school['minutes'],school['approved'],school['due']) == (1,55,1,1)
    [row] = school['groups']
    assert (row['scheduled'],row['attended'],row['marked']) == (3,4,5)
    assert snapshot(today, monday, monday)['education']['scheduled'] == 2
    assert snapshot(today, monday, monday+timedelta(days=7))['education']['scheduled'] == 5


async def test_plan_shortage_and_class_movements(client, today):
    await group(client, ROSTER[:3])
    await group(client, ROSTER[3:6], '乙班')
    book = await move(client, await new_item(client, minimum=4, note='教材備註'), 'in', 4)
    await plan(client, book)
    await plan(client, book, '乙班')
    # The stock of a different edition is not interchangeable.
    spare = await move(client, await new_item(client, code='B2', edition='新'), 'in', 20)
    used = await move(client, spare, 'out', 2, recipient='借用人')
    await move(client, used, 'return', 2, ref_id=used['move_id'])
    await new_item(client, code='E1', kind='exam', minimum=1)
    await new_item(client, code='M1', kind='material', minimum=1, archived=True)
    device = await move(client, await new_item(client, code='D1', kind='device'), 'in')
    await move(client, device, 'loan', recipient='借用人')
    assert snapshot(today)['warehouse']['shortage'] == 2
    issued = ok(await client.post(ISSUE, json=await issue_sheet(client, book)))
    original = (await state(client))['moves'][0]
    await move(client, issued, 'return', ref_id=original['id'])
    data = snapshot(today)
    stock = data['warehouse']
    assert stock.items() >= ok(await client.get(SUMMARY)).items()
    assert (stock['items'],stock['low'],stock['loans']) == (4,2,1)
    assert {r['kind']:r['items'] for r in stock['kinds']} == dict(book=2, exam=1, device=1, material=0)
    assert (stock['need'],stock['pending'],stock['shortage']) == (6,4,2)
    assert (stock['issued'],stock['returned']) == (3,1)
    assert {r['name']:r['pending'] for r in data['education']['groups']} == {CLASS:1,'乙班':3}
    day = today - timedelta(days=1)
    assert snapshot(today, day, day)['warehouse'] == dict(stock, issued=0, returned=0)


async def test_one_student_taking_two_classes_shares_the_same_edition(client, today):
    await group(client, ROSTER[:1])
    await group(client, ROSTER[:1], '乙班')
    book = await move(client, await new_item(client), 'in', 1)
    await plan(client, book)
    await plan(client, book, '乙班')
    before = snapshot(today)
    assert [row['pending'] for row in before['education']['groups']] == [1,1]
    assert ok(await client.get(SUMMARY))['pending'] == before['warehouse']['pending'] == 2

    # Verify the actual dispatch endpoint: one issue satisfies both plans.
    issued = ok(await client.post(ISSUE, json=await issue_sheet(client, book)))
    assert issued['qty'] == 1
    assert not (await issue_sheet(client, issued, '乙班'))['students']
    assert ok(await client.get(SUMMARY))['pending'] == 0
    assert before['warehouse']['shortage'] == 0
    assert before['warehouse']['unique_need'] == before['warehouse']['remaining'] == 1
    after = snapshot(today)['warehouse']
    assert (after['need'],after['unique_need'],after['pending'],after['remaining'],after['shortage']) == (2,1,0,0,0)

    # A higher per-student requirement is shared only up to the largest plan.
    await plan(client, issued, '乙班', 3)
    await plan(client, issued, CLASS, 2)
    higher = snapshot(today)['warehouse']
    assert (higher['need'],higher['unique_need'],higher['pending'],higher['remaining'],higher['shortage']) == (5,3,3,2,2)
    original = (await state(client))['moves'][0]
    await move(client, issued, 'return', ref_id=original['id'])
    returned = snapshot(today)['warehouse']
    assert (returned['remaining'],returned['shortage']) == (3,2)
