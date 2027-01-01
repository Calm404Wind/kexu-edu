"""Principal's period activity, first-inquiry cohorts and current admissions backlog.

All reads use the caller's single snapshot. Money amounts are integer cents.
"""
from collections import defaultdict
from datetime import timedelta

import outreach


ACTIVITY = ('count', 'signed', 'enrolled', 'contracts', 'amount')
COHORT = (*outreach.METRICS, 'withdrawn', 'retained', 'unverified', 'net')
INBOX = ('submitted', 'repeat', 'pending')


def _activity(c, start, end):
    # A second contract contributes its face value and count, not a second signer.
    length = (end - start).days + 1
    rows = c.execute("""
        WITH activity AS (
            SELECT d.day, d.kind, 0 AS amount
            FROM admission_case a
            CROSS JOIN LATERAL (VALUES
                (a.first_day, 'first'), (a.signed_day, 'sign'), (a.enrolled_day, 'enrol')
            ) d(day,kind)
            UNION ALL
            SELECT day, 'contract', amount FROM admission_contract
        )
        SELECT day, count(*) FILTER (WHERE kind='first') AS count,
            count(*) FILTER (WHERE kind='sign') AS signed,
            count(*) FILTER (WHERE kind='enrol') AS enrolled,
            count(*) FILTER (WHERE kind='contract') AS contracts,
            (sum(amount)*100)::bigint AS amount
        FROM activity WHERE day BETWEEN %s AND %s GROUP BY day
    """, (start - timedelta(days=length), end)).fetchall()
    previous = dict.fromkeys(ACTIVITY, 0)
    current = previous.copy()
    daily = [dict(day=(start + timedelta(days=i)).isoformat(), **current) for i in range(length)]
    for row in rows:
        day = row['day']
        target = previous if day < start else current
        for key in ACTIVITY:
            target[key] += row[key]
            if day >= start:
                daily[(day - start).days][key] = row[key]
    return dict(current=current, previous=previous, daily=daily)


def _cohorts(c, start, end, today):
    # A new admission can bind an existing student after a past withdrawal.
    # Reconstruct the class count just BEFORE each admission by undoing roster
    # changes in reverse event order. Transfers have zero net effect. Boundaries
    # must include admissions outside the requested first-inquiry dates.
    # Roll cash entries up by case BEFORE counting applicants. Only contracts
    # transferred from this case qualify; the same student can have other accounts.
    rows = c.execute("""
        WITH roster AS (
            SELECT student, count(*) AS active
            FROM home_group CROSS JOIN LATERAL unnest(students) AS m(student)
            GROUP BY student
        ), history AS (
            SELECT e.id, e.student, e.day, e.from_group, e.to_group, e.reason,
                coalesce(r.active,0) + sum(CASE WHEN e.to_group='' THEN 1
                                              WHEN e.from_group='' THEN -1 ELSE 0 END)
                    OVER (PARTITION BY e.student ORDER BY e.id DESC) AS before_count
            FROM enrolment_event e LEFT JOIN roster r USING(student)
            WHERE e.day<=%s
        ), entries AS (
            SELECT a.id, a.student, a.enrolled_day, coalesce(r.active,0) AS active,
                count(h.id) AS matches, min(h.id) AS entry_id, min(h.before_count) AS before_count
            FROM admission_case a
            LEFT JOIN roster r ON r.student=a.student
            LEFT JOIN history h ON h.student=a.student AND h.day=a.enrolled_day
                AND h.from_group='' AND h.to_group=a.class_name AND h.reason='招生轉入 #'||a.id
            WHERE a.enrolled_day IS NOT NULL
            GROUP BY a.id,r.active
        ), periods AS (
            SELECT *, lead(entry_id) OVER sequence AS next_id,
                lead(before_count,1,active) OVER sequence AS end_count,
                count(*) OVER (PARTITION BY student) AS admissions,
                bool_and(matches=1) OVER (PARTITION BY student) AS reliable
            FROM entries
            WINDOW sequence AS (PARTITION BY student ORDER BY entry_id)
        ), departures AS (
            SELECT p.id FROM periods p
            WHERE p.end_count=0 AND (p.admissions=1 OR p.reliable)
              AND EXISTS (
                  SELECT 1 FROM history e WHERE e.student=p.student
                    AND e.from_group<>'' AND e.to_group='' AND e.day>=p.enrolled_day
                    AND (p.entry_id IS NULL OR e.id>p.entry_id)
                    AND (p.next_id IS NULL OR e.id<p.next_id)
              )
        ), selected AS (
            SELECT a.id, a.visit_day, a.signed_day, a.enrolled_day, a.stage,
                coalesce(w.source, a.source) AS source, w.id IS NOT NULL AS web,
                d.id IS NOT NULL AS withdrawn,
                p.admissions>1 AND NOT p.reliable AS unverified,
                EXISTS(SELECT 1 FROM admission_event e WHERE e.case_id=a.id AND e.kind='follow') AS followed
            FROM admission_case a
            LEFT JOIN web_inquiry w ON w.case_id=a.id AND w.first_case
            LEFT JOIN departures d ON d.id=a.id
            LEFT JOIN periods p ON p.id=a.id
            WHERE a.first_day BETWEEN %s AND %s
        ), cash AS (
            SELECT ac.case_id, sum(CASE WHEN e.kind='receipt' THEN e.amount ELSE -e.amount END) AS net
            FROM selected s JOIN admission_contract ac ON ac.case_id=s.id
            JOIN finance_entry e ON e.account=ac.finance_id
            WHERE e.kind IN ('receipt','refund') AND e.created < %s::date + 1
            GROUP BY ac.case_id
        )
        SELECT source, web, count(*) AS count,
            count(*) FILTER (WHERE followed) AS followed,
            count(visit_day) AS visited, count(signed_day) AS signed, count(enrolled_day) AS enrolled,
            count(*) FILTER (WHERE stage='closed') AS closed,
            count(*) FILTER (WHERE visit_day IS NULL AND signed_day IS NOT NULL) AS direct,
            count(*) FILTER (WHERE withdrawn) AS withdrawn,
            count(*) FILTER (WHERE unverified) AS unverified,
            count(signed_day) - count(*) FILTER (WHERE withdrawn) AS retained,
            (coalesce(sum(net),0)*100)::bigint AS net
        FROM selected s LEFT JOIN cash ON cash.case_id=s.id
        GROUP BY source, web
    """, (today, start, end, today)).fetchall()
    total = dict.fromkeys(COHORT, 0)
    web = total.copy()
    grouped = defaultdict(lambda: dict.fromkeys(COHORT + INBOX, 0))
    for row in rows:
        source = grouped[outreach._label(row['source'])]
        for key in COHORT:
            total[key] += row[key]
            source[key] += row[key]
            if row['web']:
                web[key] += row[key]

    # Later submissions may use another channel, or refer to an older or as-yet
    # unconfirmed case. Preserve them independently of the first-inquiry cohort.
    messages = c.execute("""
        SELECT source, count(*) AS submitted, count(*) FILTER (WHERE status='repeat') AS repeat,
            count(*) FILTER (WHERE status='review') AS pending
        FROM web_inquiry WHERE created >= %s::date AND created < %s::date + 1
        GROUP BY source
    """, (start, end)).fetchall()
    inbox = dict.fromkeys(INBOX, 0)
    for row in messages:
        source = grouped[outreach._label(row['source'])]
        for key in INBOX:
            source[key] += row[key]
            inbox[key] += row[key]
    channels = [dict(source=source, **values) for source, values in grouped.items()]
    channels.sort(key=lambda r: (-r['count'], -r['submitted'], r['source']))
    return total, dict(cohort=web, channels=channels, **inbox)


def _todo(c, today):
    # Matches the reception desk's current tasks even on historical reports.
    return c.execute("""
        SELECT count(*) FILTER (WHERE stage IN ('new','following','booked','visited')
                   AND consent AND next_day<=%s) AS due,
               count(*) FILTER (WHERE stage='booked' AND appointment::date<=%s) AS visits,
               count(*) FILTER (WHERE stage='signed') AS signed,
               (SELECT count(*) FROM web_inquiry WHERE NOT handled) AS unread,
               (SELECT count(*) FROM web_inquiry WHERE NOT handled AND status='review') AS review
        FROM admission_case
    """, (today, today)).fetchone()


def summary(c, start, end, today):
    cohort, messages = _cohorts(c, start, end, today)
    admissions = dict(**_activity(c, start, end), cohort=cohort, todo=_todo(c, today))
    return dict(admissions=admissions, outreach=messages)
