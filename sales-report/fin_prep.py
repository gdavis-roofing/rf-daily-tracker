#!/usr/bin/env python3
"""Turn the Monday financial pulls into data for financials.py.

usage: fin_prep.py <data_dir> <TODAY>
Reads from <data_dir>/fin/ (see FINANCIALS.md):
  qb.json   QuickBooks figures (cash, cards, ap, out) written by the run
  rtc.json  EaveSide list_jobs pipeline=ready_to_collect (raw answer)
  wip.json  get_job_financials rows for every in_production job
  payslips.jsonl  QuickBooks payslips, last 6 pay dates (name, pay_date, gross)
  comm.json  commission owed on jobs likely to collect (Invoicing <=60 days + wrapping up)
Writes <data_dir>/fin/data.json and prints a short summary.
"""
import json, re, sys, os, collections

# Office, hourly and owner payroll (steady every week). Everyone else on QB payroll is sales.
OFFICE = {'Bernardo Alonso', 'Brandy Ayala', 'Chad Burnett', 'Jonathan Cuevas', 'George Davis', 'Richard Davis',
          'Russell Fenno', 'Jami Hammers', 'Makenzie Harris', 'Sarah Karnes', 'Karen Lazar', 'Kevin Lowe', 'Ruben Luna',
          'Manuel Montoya Ramos', 'Teresa Neal', 'Marvin Rangel Ramirez', 'Tabitha Schulze', 'Georgina Serrano',
          'Carrie Spencer', 'Teagan Macon'}
PAYROLL_TAX = 0.0765

dd, today = sys.argv[1], sys.argv[2]
F = os.path.join(dd, 'fin')
qb = json.load(open(os.path.join(F, 'qb.json')))
rtc = json.load(open(os.path.join(F, 'rtc.json')))
wip = json.load(open(os.path.join(F, 'wip.json')))


def is_test(name, rep):
    return bool(re.search(r'test|ricky bobby', name or '', re.I)) or 'shaner' in (rep or '').lower()

jobs = rtc['jobs'] if isinstance(rtc, dict) else rtc
test_jobs = [j for j in jobs if is_test(j.get('customer_name'), j.get('rep'))]
J = [j for j in jobs if not is_test(j.get('customer_name'), j.get('rep')) and (j.get('balance_due') or 0) > 0]
b = {k: [0, 0.0] for k in ['<=30', '31-60', '61-90', '>90', 'unknown']}
for j in J:
    d = (j.get('phase_progress') or {}).get('days_in_phase')
    k = 'unknown' if d is None else '<=30' if d <= 30 else '31-60' if d <= 60 else '61-90' if d <= 90 else '>90'
    b[k][0] += 1
    b[k][1] += j['balance_due']
top = [dict(job=j['job_number'], customer=j['customer_name'], rep=j['rep'], ins=j.get('insurance'),
            days=(round(j['phase_progress']['days_in_phase']) if (j.get('phase_progress') or {}).get('days_in_phase') is not None else None),
            bal=j['balance_due']) for j in sorted(J, key=lambda j: -j['balance_due'])[:12]]

W = []
for w in wip:
    if is_test(w.get('customer'), w.get('rep')) or w.get('warranty'):
        continue
    con = w.get('contract_amount') or w.get('contract_basis') or 0
    col = w.get('collected_total') or 0
    W.append(dict(job=w['job_number'], customer=w['customer'], stage=w.get('stage', 'Production'),
                  contract=con, collected=col, left_to_bill=round(max(con - col, 0), 2), balance_due=0))

# ---- payroll, commissions, crew (replaces any payroll row in qb.json) ----
ps = [json.loads(l) for l in open(os.path.join(F, 'payslips.jsonl')) if l.strip()]
dates = sorted({p['pay_date'] for p in ps})
by = collections.defaultdict(lambda: collections.defaultdict(float))
for p in ps:
    by[p['name']][p['pay_date']] += p['gross']
office_wk = [sum(v.get(d, 0) for n, v in by.items() if n in OFFICE) for d in dates]
office_avg = sum(office_wk) / len(office_wk)
draws = {}
for n, v in by.items():
    if n in OFFICE:
        continue
    c = collections.Counter(round(v.get(d, 0), 2) for d in dates if v.get(d, 0) > 0)
    amt, k = c.most_common(1)[0] if c else (0, 0)
    if k >= 2 and any(v.get(d, 0) > 0 for d in dates[-3:]):
        draws[n] = amt
draw_wk = sum(draws.values())
comm = json.load(open(os.path.join(F, 'comm.json')))
# Commission looks inflated when costs aren't all in yet (implied rate > 15% of revenue).
# Those jobs are capped at the plan's standard 10% (40% margin) and flagged for Tabitha.
capped = []
for c in comm:
    rev = c.get('margin_revenue') or c.get('contract_amount') or 0
    owed = c.get('commission_owed_on_collection') or 0
    paid = (c.get('commission_booked') or 0) - (c.get('commission_unpaid') or 0)
    if rev and (c.get('commission_computed') or 0) > 0.15 * rev:
        new = max(round(0.10 * rev - paid, 2), 0)
        if new < owed:
            capped.append(f"{c['customer']} ${owed:,.0f}→${new:,.0f}")
            c['commission_owed_on_collection'] = new
comm_t = sum((c.get('commission_owed_on_collection') or 0) for c in comm)
# Crew pay (subs, paid by check when a job finishes): George's estimate = 25% of the
# contract on every job that is finishing (Wrapping up). Production jobs come later.
CREW_PCT = 0.25
fin_jobs = [w for w in W if w['stage'] == 'Wrapping up']
crew_t = CREW_PCT * sum(w['contract'] for w in fin_jobs)
prod_crew = CREW_PCT * sum(w['contract'] for w in W if w['stage'] != 'Wrapping up')
weeks = qb['out'].get('weeks', 2)
rows = [r for r in qb['out']['rows'] if 'payroll' not in r['what'].lower() and r.get('amt') is not None]
nulls = [r for r in qb['out']['rows'] if r.get('amt') is None]
pay_rows = [
    dict(what=f'Office & hourly payroll (${office_avg/1000:,.1f}K/wk)', kind='payroll', amt=round(office_avg * weeks, 2)),
    dict(what=f'Sales rep draws (${draw_wk/1000:,.1f}K/wk)', kind='payroll', amt=round(draw_wk * weeks, 2)),
    dict(what='Sales commissions (rough estimate)', kind='payroll', amt=round(comm_t, 2)),
]
pay_rows.append(dict(what='Employer payroll taxes (7.65%)', kind='payroll', amt=round(sum(r['amt'] for r in pay_rows) * PAYROLL_TAX, 2)))
pay_rows.append(dict(what=f'Crew pay (rough estimate, 25% of {len(fin_jobs)} jobs finishing)', kind='crew', amt=round(crew_t, 2)))
qb['out']['rows'] = rows + pay_rows + nulls

# ---- warranty spend: costs on warranty jobs, by the day they were moved to Closed ----
import datetime as _dt
WAR = None
wp = os.path.join(F, 'warranty.json')
if os.path.exists(wp):
    wj = [j for j in json.load(open(wp))['jobs'] if not j.get('error') and j.get('closed_on')]
    T = _dt.date.fromisoformat(today)
    def _w(a):
        r = [j for j in wj if a <= _dt.date.fromisoformat(j['closed_on'][:10]) <= T]
        return dict(n=len(r), amt=round(sum((j.get('cost') if j.get('cost') is not None else (j.get('total_costs') or j.get('margin_costs') or 0)) for j in r), 2))
    WAR = dict(week=_w(T - _dt.timedelta(days=6)), mtd=_w(T.replace(day=1)), ytd=_w(T.replace(month=1, day=1)))
    yt = WAR['ytd']
    _c = lambda j: j.get('cost') if j.get('cost') is not None else (j.get('total_costs') or 0)
    WAR['week_jobs'] = [dict(customer=j['customer_name'], job=j.get('job_number'), rep=j.get('rep'), type=j.get('work_type'), closed=j['closed_on'][:10], amt=_c(j))
                        for j in sorted([j for j in wj if T - _dt.timedelta(days=6) <= _dt.date.fromisoformat(j['closed_on'][:10]) <= T], key=lambda j: -_c(j))]

checks = list(qb.get('checks', []))
checks.append(f'Crew pay is an estimate: 25% of the contract on jobs finishing. Jobs still in production add ~${prod_crew/1000:,.0f}K later.')
if capped:
    big = sorted(capped, key=lambda x: -float(x.split('$')[1].split('→')[0].replace(',', '')))[:3]
    checks.append(f'Commission capped at 10% on {len(capped)} jobs where costs look incomplete (biggest: ' + '; '.join(big) + '). Enter remaining costs before final commission.')
if test_jobs:
    checks.append('Remove test job(s) from Invoicing in EaveSide: ' + ', '.join(j['customer_name'] for j in test_jobs) + '.')

data = dict(payroll=dict(office_avg=office_avg, draws=draws, weeks=weeks, comm=comm), as_of=qb['as_of'], cash=qb['cash'], cards=qb['cards'], ap=qb['ap'], out=qb['out'],
            rtc=dict(count=len(J), total=round(sum(j['balance_due'] for j in J), 2), buckets=b,
                     ins_count=sum(1 for j in J if j.get('insurance')),
                     ins_total=sum(j['balance_due'] for j in J if j.get('insurance')), top=top),
            wip=W, checks=checks, warranty=WAR)
json.dump(data, open(os.path.join(F, 'data.json'), 'w'), indent=1)
bank = qb['cash']['checking_sweep_total'] + qb['cash'].get('undeposited', 0)
out = sum(r['amt'] for r in qb['out']['rows'] if r.get('amt'))
wrap = sum(w['left_to_bill'] for w in W if w['stage'] == 'Wrapping up')
soon = b['<=30'][1] + b['31-60'][1] + wrap
print(json.dumps(dict(office_wk=round(office_avg), draws_wk=round(draw_wk), commissions=round(comm_t), crew=round(crew_t), bank=round(bank), bills_out=round(out), likely_in=round(soon), est_2wk=round(bank - out + soon),
                      to_collect=round(data['rtc']['total']), to_collect_jobs=len(J), wip_jobs=len(W))))
