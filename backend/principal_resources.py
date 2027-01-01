"""Aggregate class, teaching and stock figures in the dashboard's read-only snapshot."""
from collections import Counter

import warehouse


def _classes(c):
    # Enrolment is immediate. A timetable audience is a separate historical
    # snapshot, and a student may have a seat in more than one class.
    students = c.execute("""
        SELECT count(DISTINCT n.student) AS total
        FROM home_group g CROSS JOIN LATERAL unnest(g.students) n(student)
    """).fetchone()['total']
    groups = c.execute("""
        SELECT r.name,coalesce(cardinality(g.students),0) AS students,
               coalesce(p.capacity,0) AS capacity
        FROM resource r
        LEFT JOIN home_group g ON g.class_name=r.name
        LEFT JOIN class_profile p ON p.class_name=r.name
        WHERE r.kind='group' ORDER BY r.created
    """).fetchall()
    capped = [r for r in groups if r['capacity']]
    return dict(students=students, classes=len(groups), groups=groups,
                capacity=sum(r['capacity'] for r in capped),
                capped_students=sum(r['students'] for r in capped),
                full=sum(r['students'] >= r['capacity'] for r in capped))


def _teaching(c, start, end, today, groups):
    # One row per lesson before joining the actual teaching record. Attendance
    # is for published lessons only. A transferred seat moves to the new lesson.
    rows = c.execute("""
        WITH lessons AS (
            SELECT id,class_name,published,upper(slot) AS finish FROM lesson
            WHERE cancelled_at IS NULL
              AND lower(slot)>=%s::date AND lower(slot)<%s::date+1
        ), rolls AS (
            SELECT m.lesson_id, count(*) AS expected,
                   count(*) FILTER (WHERE a.status<>'pending') AS marked,
                   count(*) FILTER (WHERE a.status IN ('present','late','early')) AS attended,
                   count(*) FILTER (WHERE a.status='leave') AS leave_count,
                   count(*) FILTER (WHERE a.status='absent') AS absent,
                   count(*) FILTER (WHERE a.status='absent' AND coalesce(f.result,'')='') AS missing
            FROM lessons l JOIN lesson_member m ON m.lesson_id=l.id
            LEFT JOIN attendance a USING(lesson_id,student)
            LEFT JOIN absence_followup f USING(lesson_id,student)
            WHERE l.published AND m.replaced_by IS NULL
            GROUP BY m.lesson_id
        )
        SELECT l.class_name,count(*) AS scheduled,
               count(*) FILTER (WHERE l.published) AS published,
               count(*) FILTER (WHERE t.status='approved') AS approved,
               coalesce(sum(t.minutes) FILTER (WHERE t.status='approved'),0) AS minutes,
               count(*) FILTER (WHERE t.status='submitted') AS submitted,
               count(*) FILTER (WHERE l.published AND l.finish<=localtimestamp AND l.finish<%s::date+1
                                 AND (t.status IS NULL OR t.status='draft')) AS due,
               coalesce(sum(r.expected),0)::bigint AS expected,
               coalesce(sum(r.marked),0)::bigint AS marked,
               coalesce(sum(r.attended),0)::bigint AS attended,
               coalesce(sum(r.leave_count),0)::bigint AS leave,
               coalesce(sum(r.absent),0)::bigint AS absent,
               coalesce(sum(r.missing),0)::bigint AS missing
        FROM lessons l
        LEFT JOIN teaching_record t ON t.lesson_id=l.id
        LEFT JOIN rolls r ON r.lesson_id=l.id
        GROUP BY l.class_name
    """, (start, end, today)).fetchall()
    per_group = {r['class_name']: r for r in rows}
    for group in groups:
        stats = per_group.get(group['name'], {})
        for key in ('scheduled', 'approved', 'attended', 'marked'):
            group[key] = stats.get(key, 0)
    # Includes individual lessons without a named class.
    fields = ('scheduled', 'published', 'approved', 'minutes', 'submitted', 'due',
              'expected', 'marked', 'attended', 'leave', 'absent', 'missing')
    return {k: sum(r[k] for r in rows) for k in fields}


def _warehouse(c, start, end, groups):
    # Reuse the dispatch page's per-student net holdings, including returns
    # and transfers. Stock is shared by classes, but not by different editions.
    need, pending = Counter(), Counter()
    for plan in warehouse._plans(c):
        need[plan['class_name']] += plan['need']
        pending[plan['class_name']] += plan['pending']
    for group in groups:
        group.update(need=need[group['name']], pending=pending[group['name']])

    # A single issue can satisfy several class plans for the same student.
    # Cap demand per student and item before comparing each edition with stock.
    kinds = {k: dict(kind=k, items=0, low=0) for k in warehouse.UNITS}
    loans = unique_need = remaining = shortage = 0
    for item in c.execute("""
            WITH requirements AS (
                SELECT p.item_id,n.student,max(p.per_student) AS required
                FROM warehouse_plan p JOIN home_group g USING(class_name)
                CROSS JOIN LATERAL unnest(g.students) n(student)
                GROUP BY p.item_id,n.student
            ), holdings AS (
                SELECT item_id,student,-sum(delta) AS held
                FROM warehouse_move WHERE student<>'' GROUP BY item_id,student
            ), demand AS (
                SELECT item_id,sum(required) AS unique_need,
                       sum(greatest(required-coalesce(held,0),0))::bigint AS remaining
                FROM requirements LEFT JOIN holdings USING(item_id,student)
                GROUP BY item_id
            )
            SELECT kind,quantity,loaned,quantity<minimum AS low,
                   coalesce(d.unique_need,0) AS unique_need,coalesce(d.remaining,0) AS remaining
            FROM warehouse_item i LEFT JOIN demand d ON d.item_id=i.id
            WHERE NOT archived"""):
        kind = kinds[item['kind']]
        kind['items'] += 1
        kind['low'] += item['low']
        loans += item['loaned']
        unique_need += item['unique_need']
        remaining += item['remaining']
        shortage += max(0, item['remaining'] - item['quantity'])

    # A return of an ordinary stock withdrawal is not a class return.
    movement = c.execute("""
        SELECT coalesce(-sum(delta) FILTER (WHERE kind='issue'),0) AS issued,
               coalesce(sum(delta) FILTER (WHERE kind='return' AND student<>''),0) AS returned
        FROM warehouse_move WHERE day BETWEEN %s AND %s
    """, (start, end)).fetchone()
    return dict(items=sum(r['items'] for r in kinds.values()), kinds=list(kinds.values()),
                low=sum(r['low'] for r in kinds.values()), loans=loans,
                need=sum(need.values()), pending=sum(pending.values()),
                unique_need=unique_need, remaining=remaining, shortage=shortage, **movement)


def summary(c, start, end, today):
    """Live rosters and stock, with inclusive period flows and class-level rollups."""
    education = _classes(c)
    groups = education['groups']
    education.update(_teaching(c, start, end, today, groups))
    return dict(education=education, warehouse=_warehouse(c, start, end, groups))
