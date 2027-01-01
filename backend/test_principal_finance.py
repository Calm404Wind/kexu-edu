"""Reconcile the principal's cash figures on the isolated payroll/finance fixture."""
import json
from datetime import date
from decimal import Decimal

import finance
import payroll
from principal_finance import summary
from test_finance import campus, contract, login, payment
from test_payroll import MONTH, action, ready, slip


def read(start=None, end=None):
    with finance.db() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        today = c.execute("SELECT current_date AS day").fetchone()['day']
        report = summary(c, start or today, end or today, today)
        # JSON-safe output with no ledger description, person or voucher fields.
        text = json.dumps(report, ensure_ascii=False)
        assert not any(name in text for name in ('小文', '甲', 'R1', '發薪憑證'))
        return report


def test_no_activity_fills_days_and_zero_balances(ready):
    r = read(date(2024, 2, 28), date(2024, 3, 1))
    assert [x['day'] for x in r['daily']] == ['2024-02-28', '2024-02-29', '2024-03-01']
    assert not any(r['previous'].values())
    assert all(r[key] == 0 for key in r if key not in ('daily', 'previous'))


def test_totals_match_finance_and_live_balances(ready, campus):
    account = contract()
    payment(account)
    finance.post('usage', dict(account=account, lesson_id=1, student='小文', qty=1, amount='10.01'))
    # A partly paid contract and a refund on a fully paid contract are distinct.
    second = finance.post('contract', dict(code='C2', student='小文', subject='全科', unit='次',
                                           qty=2, amount='35.37'))['id']
    finance.post('receipt', dict(account=second, proof='R2', qty=1, amount='15.35'))
    finance.post('request', dict(account=account, qty=0, amount='2.03', note='待審'))
    one = finance.post('request', dict(account=account, qty=0, amount='1.01', note='已批'))
    two = finance.post('request', dict(account=account, qty=1, amount='3.02', note='已退'))
    login('director', 2)
    for req in (one, two):
        finance.post('approve', dict(**req, note='同意'))
    login()
    finance.post('refund', dict(**two, proof='P2'))
    r = read()
    ledger = finance.board(campus)['total']
    for key, value in ledger.items():
        assert r[key] == int(Decimal(value) * 100)
    assert (r['received'], r['refunded'], r['net'], r['consumed']) == (4538, 302, 4236, 1001)
    assert (r['pending_refunds'], r['approved_refunds'], r['reserved']) == (1, 1, 304)
    assert r['available'] == 4236 - 1001 - 304
    assert (r['outstanding'], r['outstanding_contracts']) == (2002, 1)
    old = read(date(2000, 1, 1), date(2000, 1, 1))
    assert old['net'] == 0 and old['outstanding'] == 2002 and old['reserved'] == 304


def test_equal_previous_period_and_reversal_posting_day(ready):
    account = contract()
    receipt = payment(account)
    reversal = finance.post('reverse', dict(id=receipt, note='更正'))['id']
    again = finance.post('receipt', dict(account=account, proof='R2', amount='0.01', qty=1))['id']
    after = finance.post('receipt', dict(account=account, proof='R3', amount='0.02', qty=1))['id']
    with finance.db() as c:
        for ident, at in [(receipt, '2026-03-30 00:00:00+08'), (reversal, '2026-03-31 16:00:00+00'),
                          (again, '2026-04-02 23:59:59.999+08'), (after, '2026-04-03 00:00:00+08')]:
            c.execute("UPDATE finance_entry SET created=%s WHERE id=%s", (at, ident))
    r = read(date(2026, 4, 1), date(2026, 4, 2))
    assert r['previous']['net'] == 3003
    assert [d['net'] for d in r['daily']] == [-3003, 1]
    assert r['net'] == r['received'] == -3002
    assert read(date(2026, 4, 1), date(2026, 4, 1))['previous']['net'] == 0


def test_payroll_uses_payment_date_not_teaching_month_or_accrual(ready):
    accrual = finance.post('pay', dict(lesson_id=1, amount='12.45', qty='1.25'))
    finance.post('settle', dict(teacher='甲', month=MONTH, ids=[accrual['id']], note='核定'))
    payroll.post('profile', dict(teacher='甲', base='10.10', bonus='6.30', rate='25',
                                 allowance='0', deduction='0'))
    payroll.post('generate', dict(month=MONTH))
    action('submit', slip())
    login('director', 2)
    action('approve', slip())
    assert read()['payroll'] == 0
    login()
    action('paid', slip(), proof='發薪憑證')
    r = read()
    assert r['payroll'] == 2885 and r['remuneration'] == 1245
    assert r['net'] == 0
    with finance.db() as c:
        c.execute("UPDATE payroll_slip SET paid_at='2026-05-01 00:00+08' WHERE status='paid'")
    r = read(date(2026, 5, 2), date(2026, 5, 2))
    assert r['previous']['payroll'] == 2885 and r['payroll'] == 0
