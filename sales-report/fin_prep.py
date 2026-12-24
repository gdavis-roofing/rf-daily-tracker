#!/usr/bin/env python3
"""Turn the Monday financial pulls into data for financials.py.

usage: fin_prep.py <data_dir> <TODAY>
Reads from <data_dir>/fin/ (see FINANCIALS.md):
  qb.json   QuickBooks figures (cash, cards, ap, out) written by the run
  rtc.json  EaveSide list_jobs pipeline=ready_to_collect (raw answer)
  wip.json  get_job_financials rows for every in_production job
Writes <data_dir>/fin/data.json and prints a short summary.
"""
import json, re, sys, os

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

checks = list(qb.get('checks', []))
if test_jobs:
    checks.append('Remove test job(s) from Invoicing in EaveSide: ' + ', '.join(j['customer_name'] for j in test_jobs) + '.')

data = dict(as_of=qb['as_of'], cash=qb['cash'], cards=qb['cards'], ap=qb['ap'], out=qb['out'],
            rtc=dict(count=len(J), total=round(sum(j['balance_due'] for j in J), 2), buckets=b,
                     ins_count=sum(1 for j in J if j.get('insurance')),
                     ins_total=sum(j['balance_due'] for j in J if j.get('insurance')), top=top),
            wip=W, checks=checks)
json.dump(data, open(os.path.join(F, 'data.json'), 'w'), indent=1)
bank = qb['cash']['checking_sweep_total'] + qb['cash'].get('undeposited', 0)
out = sum(r['amt'] for r in qb['out']['rows'] if r.get('amt'))
wrap = sum(w['left_to_bill'] for w in W if w['stage'] == 'Wrapping up')
soon = b['<=30'][1] + b['31-60'][1] + wrap
print(json.dumps(dict(bank=round(bank), bills_out=round(out), likely_in=round(soon), est_2wk=round(bank - out + soon),
                      to_collect=round(data['rtc']['total']), to_collect_jobs=len(J), wip_jobs=len(W))))
