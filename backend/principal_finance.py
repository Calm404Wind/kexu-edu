"""Aggregate the tuition ledger and recorded salary disbursements, in integer cents."""
from datetime import timedelta


_METRICS = {'receipt': 'received', 'refund': 'refunded', 'usage': 'consumed',
            'pay': 'remuneration', 'salary': 'payroll'}


def _empty():
    return dict.fromkeys((*_METRICS.values(), 'net'), 0)


def summary(c, start, end, today):
    """Calendar days use the connection's campus timezone. Balances are live as of today."""
    length = (end - start).days + 1
    previous = _empty()
    period = _empty()
    daily = [dict(day=(start + timedelta(days=i)).isoformat(), **_empty()) for i in range(length)]

    # Match finance.board: every posting, including reversals, belongs to its
    # own posting date. A pay posting is an accrual, not a second salary payment.
    rows = c.execute("""
        SELECT day, kind, sum(amount) * 100 AS cents
        FROM (
            SELECT created::date AS day, kind, amount
            FROM finance_entry
            WHERE created >= %(first)s AND created < %(stop)s
            UNION ALL
            SELECT paid_at::date, 'salary', total
            FROM payroll_slip
            WHERE status='paid' AND paid_at >= %(first)s AND paid_at < %(stop)s
        ) postings
        GROUP BY day, kind
    """, dict(first=start - timedelta(days=length), stop=end + timedelta(days=1)))
    for row in rows:
        day = row['day']
        metric = _METRICS[row['kind']]
        amount = int(row['cents'])
        if day < start:
            previous[metric] += amount
        else:
            period[metric] += amount
            daily[(day - start).days][metric] += amount
    for entry in (previous, period, *daily):
        entry['net'] = entry['received'] - entry['refunded']

    # Contracts have no due date. The original receipt ceiling does not
    # increase when a refund is paid. Do not call this gap an overdue amount.
    balances = c.execute("""
        SELECT count(*) FILTER (WHERE amount > received) AS outstanding_contracts,
               coalesce(sum(amount - received), 0) * 100 AS outstanding,
               coalesce(sum(reserved), 0) * 100 AS reserved,
               coalesce(sum(available), 0) * 100 AS available
        FROM finance_balance
    """).fetchone()
    refunds = c.execute("""
        SELECT count(*) FILTER (WHERE status='pending') AS pending_refunds,
               count(*) FILTER (WHERE status='approved') AS approved_refunds
        FROM finance_refund WHERE status IN ('pending', 'approved')
    """).fetchone()
    return dict(**period, previous=previous, daily=daily, **refunds,
                **{key: int(amount) for key, amount in balances.items()})
