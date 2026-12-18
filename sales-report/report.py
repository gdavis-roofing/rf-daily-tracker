import json, csv, html, collections, datetime as dt, statistics, sys, os
# Roofing Force Sales Manager Report builder. See PULLS.md for the input files.
# usage: python3 report.py <data_dir> [YYYY-MM-DD]
D = os.path.join(sys.argv[1] if len(sys.argv) > 1 else '.', '')
E = html.escape
TODAY = dt.date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else dt.date.today()
YDAY = TODAY - dt.timedelta(days=3 if TODAY.weekday() == 0 else 1)   # previous business day
MONTH = TODAY.strftime('%B')
WK0 = TODAY - dt.timedelta(days=TODAY.weekday())          # Monday
MO0 = TODAY.replace(day=1)
YR0 = TODAY.replace(month=1, day=1)
LINK = 'https://app.eaveside.com/jobs/'

SALES = ['Adrianna Davis','Andrew JOHNSON','Anthony Dominguez','Ben Holthaus','Bill Frey','Brandon Rosales','Bryan bGuerra@roofingforce.com','Calvin Avery','Carlos Luna','Chris Williams','Claudia Alexander','David Ward','Dusty Ericksen','Jack Overesch','Jennifer Smith','Jeremy Dickerson','John Kincaid','Jonathan Eye','Josh Oliver','Keegan Lindsay','Kriss Williams','Marty Rangel','Matthew Revas','Michael Cuevas','Noah Simkins','Preston Golden','Randall Blundell','Ricky Davis Jr.','Spencer Bailey','Stephen Watkins','Tanner Gilliland','wesley standridge',
         'Mike Youngblood','Brett Primm','Solomon Grant','Bryan Hebert']
SALES_SET = set(SALES)
OFFMAP = {}
for o, ns in {'Kansas City': ['Randall Blundell','Carlos Luna','Ricky Davis Jr.','Jack Overesch','Marty Rangel','Bill Frey','Keegan Lindsay','John Kincaid','Anthony Dominguez'],
              'Joplin': ['Preston Golden','Chris Williams','Claudia Alexander','Andrew JOHNSON','wesley standridge','Spencer Bailey','Kriss Williams'],
              'Fort Smith': ['Solomon Grant','Michael Cuevas','Brandon Rosales','Josh Oliver','Noah Simkins','Bryan bGuerra@roofingforce.com'],
              'Mena': ['David Ward','Dusty Ericksen','Adrianna Davis','Jeremy Dickerson'],   # Mena reports to George
              'St Louis': ['Mike Youngblood'],
              'Wichita': ['Brett Primm','Ben Holthaus','Jonathan Eye','Matthew Revas','Calvin Avery'],
              'Commercial': ['Bryan Hebert']}.items():
    for n in ns: OFFMAP[n] = o
OFFICES = ['Kansas City', 'Joplin', 'Fort Smith', 'Mena', 'St Louis', 'Wichita', 'Commercial', 'Office?']
def office(rep): return OFFMAP.get(rep, 'Office?')
def _short_orig(rep): return rep.replace('@roofingforce.com', '').replace('Bryan bGuerra', 'Bryan Guerra')

def money(v, k=False):
    if v is None: return '—'
    if k: return '${:,.0f}K'.format(v / 1000) if abs(v) >= 1000 else '${:,.0f}'.format(v)
    return '${:,.0f}'.format(v)

def central_date(s):
    t = dt.datetime.fromisoformat(s.replace('Z', '+00:00'))
    return (t - dt.timedelta(hours=6)).date()

# ---------- load ----------
sold = json.load(open(D + 'sold.json'))
ins_ids = set(json.load(open(D + 'insurance_ids.json')))
profit = None   # replaced by closed_profit.json (margin on closed jobs)
ar = json.load(open(D + 'ar.json'))
cohort = json.load(open(D + 'jobs_cohort.json'))
leads = json.load(open(D + 'leads.json'))
appr = json.load(open(D + 'approvals.json'))
appts = json.load(open(D + 'appts.json'))
goals = json.load(open(D + 'goals.json'))

for s in sold:
    s['_d'] = central_date(s['date'])
    s['_ins'] = s['job_id'] in ins_ids
    s['_amt'] = s.get('contract_amount') or 0

def period_sum(rows, a, b):
    r = [s for s in rows if a <= s['_d'] <= b]
    return sum(s['_amt'] for s in r), len(r)

def ly(d):
    return d.replace(year=d.year - 1)

PERIODS = [('Yesterday', YDAY, YDAY), ('Week to date', WK0, TODAY), ('Month to date', MO0, TODAY), ('Year to date', YR0, TODAY)]

# December target
target = None
def _walk(x):
    if isinstance(x, dict):
        for g in x.get('company_revenue_targets', []) or []:
            if g.get('month') == TODAY.month and (x.get('year') in (None, TODAY.year)): yield g['target']
        for v in x.values(): yield from _walk(v)
    elif isinstance(x, list):
        for v in x: yield from _walk(v)
target = next(_walk(goals), None)
if target is None:
    raise SystemExit('no target found for this month in goals.json')

# ---------- per-rep metrics ----------
rep = collections.defaultdict(lambda: collections.defaultdict(float))
for s in sold:
    r = s['rep']
    if r not in SALES_SET: continue
    for name, a, b in PERIODS:
        if a <= s['_d'] <= b:
            rep[r][name] += s['_amt']; rep[r][name + '#'] += 1
        if ly(a) <= s['_d'] <= ly(b):
            rep[r][name + '_ly'] += s['_amt']
    if MO0 <= s['_d'] <= TODAY:
        rep[r]['mtd_ins' if s['_ins'] else 'mtd_ret'] += s['_amt']
    if YR0 <= s['_d'] <= TODAY:
        rep[r]['ytd_ins' if s['_ins'] else 'ytd_ret'] += s['_amt']

# margin (last 90 days)
# margin on CLOSED jobs: installed in the last 90 days, paid in full, actual (not estimated) costs
closed = json.load(open(D + 'closed_profit.json')) if os.path.exists(D + 'closed_profit.json') else []
# a closed job with costs but no invoice/payment recorded shows EaveSide margin 0 and a loss equal to its costs: leave it out and flag it
def _no_invoice(c): return (c.get('gross_profit') or 0) < 0 and not c.get('margin_pct') and not c.get('commission_projected')
closed_noinv = [c for c in closed if c.get('cost_basis') == 'actual' and _no_invoice(c)]
closed_ok = [c for c in closed if c.get('cost_basis') == 'actual' and not c.get('profit_missing') and not _no_invoice(c) and (c.get('net_revenue') or c.get('contract_amount'))]
closed_skip = len(closed) - len(closed_ok)
# $400 self-gen bonus: paid to the rep, booked in EaveSide as an "Other Direct Cost - Review" and excluded from commission.
# It is not a job cost, so it is taken back out of costs everywhere in this report (margin, GP, leaks).
# The fin pull may give `selfgen` (dollars found in notes); otherwise other costs of exactly $400 are taken to be the self-gen.
fin = json.load(open(D + 'closed_fin.json')) if os.path.exists(D + 'closed_fin.json') else []
def selfgen(f):
    if f.get('selfgen') is not None: return f['selfgen'] or 0
    return 400 if abs((f.get('additional_costs') or 0) - 400) < 0.5 else 0
SG = {f['job_id']: selfgen(f) for f in fin if f.get('job_id') and not f.get('error')}
for c in closed_ok:
    if SG.get(c.get('job_id')):
        c['gross_profit'] = (c.get('gross_profit') or 0) + SG[c['job_id']]
        if c.get('gross_profit_after_commission') is not None: c['gross_profit_after_commission'] += SG[c['job_id']]
    _rv = c.get('net_revenue') or c.get('contract_amount') or 0
    c['_m'] = 100 * (c.get('gross_profit') or 0) / _rv if _rv else 0   # computed: EaveSide's margin_pct floors losses at 0
    if c['rep'] not in SALES_SET: continue
    rv = c.get('net_revenue') or c.get('contract_amount') or 0
    rep[c['rep']]['m_rev'] += rv; rep[c['rep']]['m_gp'] += c.get('gross_profit') or 0
    rep[c['rep']]['m_gpc'] += c.get('gross_profit_after_commission') or 0; rep[c['rep']]['m_n'] += 1

# margin leak: estimated GP (estimate budget) vs actual GP on closed jobs, from get_job_financials (closed_fin.json)
LEAK, LEAK_SKIP = [], collections.Counter()
for f in fin:
    if f.get('error'): LEAK_SKIP['lookup error'] += 1; continue
    rv = f.get('margin_revenue') or f.get('contract_amount') or 0
    bud = f.get('estimate_budget_costs') or 0
    act = f.get('margin_costs') if f.get('margin_costs') is not None else (f.get('total_costs') or 0)
    act -= selfgen(f)                                              # self-gen bonus is not a job cost
    if f.get('cost_basis') != 'actual' or f.get('costs_incomplete'): LEAK_SKIP['costs not all actual'] += 1; continue
    if not (f.get('invoiced_total') or 0): LEAK_SKIP['no invoice recorded'] += 1; continue
    if rv <= 0: LEAK_SKIP['no revenue'] += 1; continue
    if bud <= 0: LEAK_SKIP['no estimate budget to compare'] += 1; continue
    j = dict(f); j['_rev'], j['_bud'], j['_act'] = rv, bud, act
    j['_egp'], j['_agp'] = rv - bud, rv - act
    j['_var'] = j['_agp'] - j['_egp']                              # negative = slipped (leak)
    j['_em'], j['_am'] = 100 * j['_egp'] / rv, 100 * j['_agp'] / rv
    j['_mat'] = (f.get('material_actual') or 0) - (f.get('material_cost') or 0)   # + = over budget
    j['_lab'] = (f.get('crew_pay_total') or 0) - (f.get('labor_cost') or 0)
    j['_oth'] = (act - bud) - j['_mat'] - j['_lab']
    j['_sg'] = selfgen(f)
    j['_slip'] = j['_var'] <= -1
    _mb, _ma, _lb, _la = f.get('material_cost') or 0, f.get('material_actual') or 0, f.get('labor_cost') or 0, f.get('crew_pay_total') or 0
    j['_chk'] = (_ma > 500 and _mb < 0.4 * _ma) or (_la > 500 and _lb < 0.4 * _la)   # a budget line far below actual: estimate may be incomplete
    LEAK.append(j)
    r = f.get('rep')
    if r in SALES_SET:
        x = rep[r]; x['lk_n'] += 1; x['lk_rev'] += rv; x['lk_egp'] += j['_egp']; x['lk_agp'] += j['_agp']
        if j['_slip']: x['lk_slip'] += 1; x['lk_leak'] += -j['_var']
        else: x['lk_gain'] += j['_var']
        for k in ('_mat', '_lab', '_oth'): x['lk' + k] += max(j[k], 0)
def leak_cell(x):
    if not x['lk_n']: return '—'
    if not x['lk_slip']: return f'<span class="grn">held ({int(x["lk_n"])})</span>'
    return f'<span class="red">−{money(x["lk_leak"], True)}</span> <span class="small">{int(x["lk_slip"])}/{int(x["lk_n"])} jobs</span>'
def biggest(x):
    parts = sorted([('materials', x['lk_mat']), ('labor', x['lk_lab']), ('other costs', x['lk_oth'])], key=lambda p: -p[1])
    return ', '.join(f'{n} {money(v, True)}' for n, v in parts if v >= 1) or '—'

# close rate: appointment ran (inspection, estimate, proposal or signed; appointment date when present), window 90 days ending 14 days ago
CR_A, CR_B = TODAY - dt.timedelta(days=104), TODAY - dt.timedelta(days=14)
ms = lambda r, k: (r.get('milestones') or {}).get(k)
def ran_date(r):
    if r['status'] == 'unqualified': return None
    c = [ms(r, k) for k in ['inspection_done', 'estimate_made', 'proposal_sent', 'contract_signed'] if ms(r, k)]
    if not c: return None
    if ms(r, 'appointment_booked'): c.append(ms(r, 'appointment_booked'))
    return dt.date.fromisoformat(min(x[:10] for x in c))
cr_team = [0, 0]
for r in cohort:
    d = ran_date(r)
    if d and CR_A <= d <= CR_B:
        signed = bool(ms(r, 'contract_signed'))
        if r['rep'] in SALES_SET:
            rep[r['rep']]['ran'] += 1; rep[r['rep']]['won'] += signed
            cr_team[0] += 1; cr_team[1] += signed

# speed to lead: leads created in the last 30 days
for r in cohort:
    if r['rep'] in SALES_SET and r.get('created_at') and dt.date.fromisoformat(r['created_at'][:10]) >= TODAY - dt.timedelta(days=30):
        rep[r['rep']]['new30'] += 1
        if r.get('first_contact_minutes') is not None:
            rep[r['rep']].setdefault('stl', [])
            rep[r['rep']]['stl'].append(r['first_contact_minutes'])
        else:
            rep[r['rep']]['nocontact30'] += 1

# open leads / next-step audit / open proposals
def fail(l):
    na = l.get('next_action')
    if not na: return 'NONE'
    d = (na.get('due') or '')[:10]
    if not d: return 'NO DATE'
    return 'OVERDUE' if d < str(TODAY) else None
def is_test(l):
    n = (l.get('customer_name') or '').lower()
    return 'test' in n or 'ricky bobby' in n or l.get('rep') == 'Will Shaner'
leads = [l for l in leads if not is_test(l)]
unassigned = [l for l in leads if not l.get('rep')]
sl = [l for l in leads if l.get('rep') in SALES_SET]
for l in sl:
    l['_fail'] = fail(l)
    r = rep[l['rep']]
    r['open'] += 1
    if l['_fail'] == 'NONE': r['ns_none'] += 1
    elif l['_fail'] == 'OVERDUE': r['ns_over'] += 1
    elif l['_fail'] == 'NO DATE': r['ns_nodate'] += 1
    if l['status'] == 'proposal_sent' and (l.get('value') or 0) < 1_000_000:
        r['props'] += 1; r['props$'] += l.get('value') or 0
    if l.get('value') and l['value'] >= 1_000_000: r['jumbo'] += 1

# AR
inv = ar['invoices']
for i in inv:
    i['_zero'] = (i.get('amount_paid') or 0) <= 0.005
    i['_late'] = (i.get('days_past_due') or 0) > 30
    if i['rep'] in SALES_SET:
        r = rep[i['rep']]
        r['ar'] += i['balance_due']; r['ar#'] += 1
        if i['_zero']: r['ar_zero'] += 1; r['ar_zero$'] += i['balance_due']
        if i['_late']: r['ar_30'] += 1; r['ar_30$'] += i['balance_due']
ar_sales = [i for i in inv if i['rep'] in SALES_SET]
ar_other = [i for i in inv if i['rep'] not in SALES_SET]

# appointments with no follow-up
noup = [a for a in appts if a.get('has_estimate') is False and a.get('has_note_after') is False and a.get('has_photo_after') is not True]
for a in noup:
    if a.get('rep') in SALES_SET: rep[a['rep']]['noupdate'] += 1

# signed not submitted
nsub = [j for j in appr.get('not_submitted', []) if j.get('rep') in SALES_SET]
for j in nsub:
    rep[j['rep']]['nsub'] += 1; rep[j['rep']]['nsub$'] += j.get('contract_amount') or 0

# ---------- company overview ----------
def tot(a, b, rows=sold, only_sales=False):
    rr = [s for s in rows if (not only_sales or s['rep'] in SALES_SET)]
    return period_sum(rr, a, b)
overview = []
for name, a, b in PERIODS:
    cur = tot(a, b); last = tot(ly(a), ly(b))
    overview.append((name, cur, last))
mtd_all = overview[2][1][0]
days_in_month = 31
month_pct = round(100 * TODAY.day / days_in_month)
mtd_ins = sum(s['_amt'] for s in sold if MO0 <= s['_d'] <= TODAY and s['_ins'])
ytd_ins = sum(s['_amt'] for s in sold if YR0 <= s['_d'] <= TODAY and s['_ins'])
ytd_all = overview[3][1][0]
nsub_all = appr.get('not_submitted', [])

# ---------- lead sources (leads created Jun 1 to 14 days ago) ----------
SRC0 = TODAY - dt.timedelta(days=200)   # about 6 months of leads, ending 14 days ago
src = collections.defaultdict(lambda: [0, 0, 0, 0.0])
for r in cohort:
    if r['status'] == 'unqualified' or r.get('rep') == 'Will Shaner': continue
    if not (SRC0 <= dt.date.fromisoformat(r['created_at'][:10]) <= CR_B): continue
    k = r.get('source_group') or r.get('lead_source') or '(none)'
    src[k][0] += 1
    if ran_date(r): src[k][1] += 1
    if ms(r, 'contract_signed'):
        src[k][2] += 1; src[k][3] += r.get('contract_amount') or 0

# ---------- HTML ----------
CSS = '''
@page { size: Letter; margin: 0.45in 0.45in 0.5in 0.45in; }
body { font-family: Helvetica, Arial, sans-serif; color: #1d1d1f; font-size: 9.5px; }
h1 { font-size: 20px; margin: 0 0 2px; }
.sub { color: #666; font-size: 10px; margin-bottom: 10px; }
h2 { font-size: 14px; color: #0b3d91; border-bottom: 2px solid #0b3d91; padding-bottom: 2px; margin: 14px 0 6px; }
h3 { font-size: 11.5px; margin: 10px 0 4px; }
table { border-collapse: collapse; width: 100%; margin: 2px 0 8px; page-break-inside: auto; }
tr { page-break-inside: avoid; }
th { background: #eef1f6; text-align: left; font-size: 8.5px; padding: 3px 4px; border-bottom: 1.5px solid #888; }
td { padding: 2.5px 4px; border-bottom: 1px solid #e4e4e4; vertical-align: top; }
td.n, th.n { text-align: right; }
.red { color: #c00; font-weight: bold; }
.redbg { background: #fde8e8; }
.amb { color: #c25e00; font-weight: bold; }
.grn { color: #1b7a2d; font-weight: bold; }
.mut { color: #999; }
.kpis { display: flex; gap: 8px; margin: 6px 0 8px; }
.kpi { flex: 1; border: 1px solid #d6dbe4; border-radius: 6px; padding: 7px 9px; }
.kpi .l { color: #555; font-size: 9px; text-transform: uppercase; letter-spacing: .3px; }
.kpi .v { font-size: 18px; font-weight: bold; margin: 2px 0; }
.kpi .c { font-size: 9px; color: #555; }
.box { border-left: 4px solid #0b3d91; background: #f5f7fb; padding: 6px 10px; margin: 6px 0; font-size: 10px; }
ol { margin: 4px 0 4px 16px; padding: 0; } li { margin-bottom: 4px; }
.pb { page-break-before: always; }
a { color: #0b3d91; text-decoration: none; }
.small { font-size: 8.5px; color: #555; }
.band { background: #0b3d91; color: #fff; font-size: 16px; font-weight: bold; padding: 6px 10px; border-radius: 4px; margin: 0 0 6px; }
.bandsub { font-size: 11px; font-weight: normal; opacity: .85; margin-left: 8px; }
table.stats td { border: 1px solid #d6dbe4; padding: 5px 7px; width: 16.6%; }
table.stats .l { color: #555; font-size: 8.5px; text-transform: uppercase; }
table.stats .sv { font-size: 11.5px; font-weight: bold; margin: 2px 0; }
table.gb { table-layout: fixed; } table.gb td { width: 50%; border: none; padding: 6px 8px; }
table.gb td.g { background: #eef8f0; border-left: 4px solid #1b7a2d; } table.gb td.b { background: #fdf0f0; border-left: 4px solid #c00; }
.gh { color: #1b7a2d; font-weight: bold; font-size: 11px; } .bh { color: #c00; font-weight: bold; font-size: 11px; }
table.gb ul { margin: 4px 0 0 14px; padding: 0; } table.gb li { margin-bottom: 3px; }
.coach { background: #fff8e6; border-left: 4px solid #e0a100; padding: 6px 10px; margin: 4px 0 8px; }
.ch { font-weight: bold; font-size: 11px; color: #8a5a00; }
'''

def short(n):
    n = _short_orig(n)
    return ' '.join(w if (w[:1].isupper() and not w.isupper()) or w.endswith('.') else w.capitalize() for w in n.split())

def table(head, rows, num=()):
    h = '<table><tr>' + ''.join(f'<th class="{"n" if i in num else ""}">{x}</th>' for i, x in enumerate(head)) + '</tr>'
    for row in rows:
        cls = ''
        if isinstance(row, tuple) and len(row) == 2 and isinstance(row[1], str) and row[1].startswith('cls:'):
            row, cls = row[0], row[1][4:]
        h += f'<tr class="{cls}">' + ''.join(f'<td class="{"n" if i in num else ""}">{c}</td>' for i, c in enumerate(row)) + '</tr>'
    return h + '</table>'

def chg(cur, last):
    if not last: return '<span class="mut">no prior-year data</span>'
    p = round(100 * (cur - last) / last)
    if abs(p) > 300: return f'<span class="mut">vs {money(last, True)} last year</span>'
    c = 'grn' if p >= 0 else 'red'
    return f'<span class="{c}">{"+" if p >= 0 else ""}{p}%</span> vs {money(last, True)} last year'

out = []
out.append(f'<h1>Roofing Force — Sales Manager Report</h1><div class="sub">{TODAY.strftime("%A, %B %-d, %Y")} · built from EaveSide · sales reps and selling managers only · for George &amp; Rick</div>')

# KPI tiles
tiles = ''
for name, (c, cn), (l, ln) in overview:
    if name == 'Yesterday' and TODAY.weekday() == 0: name = 'Friday'
    tiles += f'<div class="kpi"><div class="l">{name}</div><div class="v">{money(c, True)}</div><div class="c">{cn} jobs · {chg(c, l)}</div></div>'
out.append(f'<div class="kpis">{tiles}</div>')
gap = target - mtd_all
out.append(f'<div class="box"><b>{MONTH}: {money(mtd_all)} of the {money(target)} target ({round(100*mtd_all/target)}%) with {month_pct}% of the month gone.</b> '
           f'Another <b>{money(sum(j.get("contract_amount") or 0 for j in nsub_all))}</b> is signed but not submitted for approval ({len(nsub_all)} jobs). '
           f'Mix this month: insurance {round(100*mtd_ins/mtd_all) if mtd_all else 0}% / retail {100-round(100*mtd_ins/mtd_all) if mtd_all else 0}% · year to date: insurance {round(100*ytd_ins/ytd_all)}% / retail {100-round(100*ytd_ins/ytd_all)}%.</div>')
out.append('@@TOP5@@')

# leaderboard
lb = sorted([r for r in SALES if rep[r]['Month to date'] or rep[r]['Year to date']], key=lambda r: -rep[r]['Month to date'])
rows = []
for i, r in enumerate(lb, 1):
    x = rep[r]
    ytd = x['Year to date']; mix = x['ytd_ins'] / ytd if ytd else 0
    rows.append([i, E(short(r)), office(r), money(x['Month to date']), int(x['Month to date#']), money(x['Year to date']), int(x['Year to date#']), f'{round(100*mix)}% / {100-round(100*mix)}%'])
out.append('<h2>Leaderboard — month to date</h2>' + table(['#', 'Rep', 'Office', 'MTD $', 'Jobs', 'YTD $', 'Jobs', 'YTD ins / retail'], rows, num=(0, 3, 4, 5, 6)))

# ---------- margin leaks (company) ----------
def vcell(v): return f'<span class="red">+{money(v)}</span>' if v >= 1 else (f'<span class="grn">−{money(-v)}</span>' if v <= -1 else '—')
if LEAK:
    LS = [j for j in LEAK if j.get('rep') in SALES_SET]
    n, ns = len(LS), sum(1 for j in LS if j['_slip'])
    rv = sum(j['_rev'] for j in LS); egp = sum(j['_egp'] for j in LS); agp = sum(j['_agp'] for j in LS)
    lost = sum(-j['_var'] for j in LS if j['_slip']); gain = sum(j['_var'] for j in LS if not j['_slip'])
    mo, lo, oo = (sum(max(j[k], 0) for j in LS) for k in ('_mat', '_lab', '_oth'))
    out.append('<div class="pb"></div><div class="band">Margin leaks — estimated vs actual gross profit</div>')
    out.append('<div class="kpis">' + ''.join(f'<div class="kpi"><div class="l">{a}</div><div class="v">{b}</div><div class="c">{c}</div></div>' for a, b, c in [
        ('Jobs that slipped', f'{ns} of {n}', f'{round(100*ns/n) if n else 0}% of closed jobs (90d)'),
        ('GP lost on those jobs', f'<span class="red">{money(lost, True)}</span>', f'{100*lost/rv:.1f}% of revenue · ≈ {money(lost*365/90, True)} a year at this pace'),
        ('Estimated → actual margin', f'{100*egp/rv:.1f}% → {100*agp/rv:.1f}%', f'net {"+" if agp>=egp else "−"}{money(abs(agp-egp), True)} across all {n} jobs'),
        ('Where the overruns were', f'{money(mo, True)} mat.', f'labor {money(lo, True)} · other {money(oo, True)}'),
        ('Jobs that beat estimate', f'{n-ns}', f'+{money(gain, True)}')]) + '</div>')
    out.append(f'<div class="box">Each closed job (installed and paid in the last 90 days, actual costs) is compared with its own EaveSide estimate budget. <b>Any job that finished under its estimated gross profit is a leak</b>, whatever the size. Every 1 point of margin on $15M of sales is $150,000 a year. The $400 self-gen bonus is not a job cost and is left out of all margin and GP figures ({sum(1 for j in LEAK if j["_sg"])} jobs).</div>')
    rows = []
    for o in OFFICES:
        oj = [j for j in LS if office(j['rep']) == o]
        if not oj: continue
        orv = sum(j['_rev'] for j in oj); osl = [j for j in oj if j['_slip']]
        rows.append([o, len(oj), len(osl), f'{100*sum(j["_egp"] for j in oj)/orv:.1f}%', f'{100*sum(j["_agp"] for j in oj)/orv:.1f}%', f'<span class="red">{money(sum(-j["_var"] for j in osl))}</span>' if osl else '—',
                     money(sum(max(j['_mat'], 0) for j in oj)), money(sum(max(j['_lab'], 0) for j in oj)), money(sum(max(j['_oth'], 0) for j in oj))])
    out.append('<h3>By office</h3>' + table(['Office', 'Jobs', 'Slipped', 'Est. margin', 'Actual margin', 'GP lost', 'Materials over', 'Labor over', 'Other costs'], rows, num=(1, 2, 3, 4, 5, 6, 7, 8)))
    rows = []
    for r in sorted([r for r in SALES if rep[r]['lk_n']], key=lambda r: -rep[r]['lk_leak']):
        x = rep[r]
        rows.append([E(short(r)), office(r), int(x['lk_n']), int(x['lk_slip']) or '—', f'{100*x["lk_egp"]/x["lk_rev"]:.1f}%', f'{100*x["lk_agp"]/x["lk_rev"]:.1f}%', f'<span class="red">{money(x["lk_leak"])}</span>' if x['lk_slip'] else '<span class="grn">held</span>', biggest(x)])
    out.append('<h3>By rep (biggest leak first)</h3>' + table(['Rep', 'Office', 'Jobs', 'Slipped', 'Est. margin', 'Actual margin', 'GP lost', 'Overruns'], rows, num=(2, 3, 4, 5, 6)))
    top = sorted([j for j in LS if j['_slip']], key=lambda j: j['_var'])[:15]
    rows = [[f'<a href="{LINK}{j["job_id"]}">{E(j.get("customer_name") or "")}</a>' + (' <span class="amb">check estimate</span>' if j['_chk'] else ''), E(short(j['rep'])), (j.get('date') or '')[:10], money(j['_rev']), f'{j["_em"]:.1f}% → {j["_am"]:.1f}%', f'<span class="red">−{money(-j["_var"])}</span>', vcell(j['_mat']), vcell(j['_lab']), vcell(j['_oth'])] for j in top]
    out.append('<h3>Biggest leaks (top 15 jobs)</h3>' + table(['Customer', 'Rep', 'Installed', 'Revenue', 'Est. → actual margin', 'GP lost', 'Materials', 'Labor', 'Other'], rows, num=(3, 5, 6, 7, 8)))
    oth = [j for j in LEAK if j.get('rep') not in SALES_SET and j['_slip']]
    out.append('<p class="small"><span class="amb">check estimate</span> = a materials or labor budget under 40% of what was actually spent. The estimate may have been built incomplete (missing line items) rather than the job running over; either way it is a pricing gap to fix.'
               + (f' Not shown above: {len(oth)} slipped job(s) sold by people outside the sales team ({", ".join(sorted(set(short(j["rep"] or "no rep") for j in oth)))}), {money(sum(-j["_var"] for j in oth))} lost.' if oth else '') + '</p>')
    if LEAK_SKIP: out.append('<p class="small">Not compared: ' + ', '.join(f'{v} {k}' for k, v in LEAK_SKIP.items()) + '. Materials / labor / other = actual minus estimate budget (positive = over budget; "other" is costs the estimate did not budget).</p>')

# ---------- office overview + rep pages ----------
OFFICE_HTML, REP_HTML, REP_HTML_MGR = {}, {}, {}
OFFICE_MANAGERS = {'Solomon Grant': 'Fort Smith', 'Brett Primm': 'Wichita', 'Mike Youngblood': 'St Louis'}   # their weekly packet also has every rep in their office
def cr_val(x): return round(100 * x['won'] / x['ran']) if x['ran'] else None
def cr_cell(x):
    if not x['ran']: return '<span class="mut">—</span>'
    s = f'{cr_val(x)}% <span class="small">({int(x["won"])}/{int(x["ran"])})</span>'
    return f'<span class="mut">{s} low vol</span>' if x['ran'] < 5 else s
def stl_med(x):
    v = x.get('stl') if isinstance(x.get('stl'), list) else None
    return statistics.median(v) if v else None
def fmt_min(m): return f'{m:.0f} min' if m < 120 else f'{m/60:.1f} hr'
def stl_cell(x):
    m = stl_med(x)
    if m is None: return '<span class="mut">—</span>'
    return f'<span class="{"red" if m > 60 else ("amb" if m > 15 else "")}">{fmt_min(m)}</span>'
def pct_cls(p): return 'red' if p >= 70 else ('amb' if p >= 40 else '')
def marg(x): return (100 * x['m_gp'] / x['m_rev']) if x['m_rev'] else None
def marg_c(x): return (100 * x['m_gpc'] / x['m_rev']) if x['m_rev'] else None
def nfail(x): return int(x['ns_none'] + x['ns_over'] + x['ns_nodate'])
def pfail(x): return round(100 * nfail(x) / x['open']) if x['open'] else 0
def pct_chg(c, l): return round(100 * (c - l) / l) if l else None

team_cr = round(100 * cr_team[1] / cr_team[0]) if cr_team[0] else 0
t_rev = sum(rep[r]['m_rev'] for r in SALES); t_gp = sum(rep[r]['m_gp'] for r in SALES); t_gpc = sum(rep[r]['m_gpc'] for r in SALES)
team_mc = 100 * t_gpc / t_rev if t_rev else 0
team_m = 100 * t_gp / t_rev if t_rev else 0
mtd_rank = {r: i for i, r in enumerate(sorted([r for r in SALES if rep[r]['Month to date']], key=lambda r: -rep[r]['Month to date']), 1)}
leads_by = collections.defaultdict(list)
for l in sl: leads_by[l['rep']].append(l)
inv_by = collections.defaultdict(list)
for i in ar_sales: inv_by[i['rep']].append(i)
noup_by = collections.defaultdict(list)
for a in noup: noup_by[a.get('rep')].append(a)
nsub_by = collections.defaultdict(list)
for j in nsub: nsub_by[j['rep']].append(j)
fl = [l for l in sl if l['_fail']]
T = json.load(open(D + 'talk.json')) if os.path.exists(D + 'talk.json') else {}
T_OFF = T.get('office') or T.get('talk') or {}
T_REP = T.get('reps') or {}

def auto_points(r):
    x = rep[r]; good, bad, coach, focus = [], [], [], []
    mtd, ytd = x['Month to date'], x['Year to date']; ly_ytd = x['Year to date_ly']
    cr = cr_val(x); m = marg(x); sm = stl_med(x)
    if mtd and mtd_rank.get(r, 99) <= 5: good.append(f'#{mtd_rank[r]} in the company this month: {money(mtd)} on {int(x["Month to date#"])} job(s).')
    elif mtd >= 10000: good.append(f'{money(mtd)} sold this month ({int(x["Month to date#"])} job(s)).')
    pc = pct_chg(ytd, ly_ytd)
    if pc is not None and 10 <= pc <= 300 and ytd > 50000: good.append(f'Year to date {money(ytd)}, up {pc}% on last year ({money(ly_ytd, True)}).')
    if cr is not None and x['ran'] >= 5 and cr >= team_cr + 10: good.append(f'Close rate {cr}% ({int(x["won"])} of {int(x["ran"])}) vs team {team_cr}%.')
    if m is not None and m >= team_m + 5 and x['m_rev'] > 20000: good.append(f'Margin {m:.0f}% on {int(x["m_n"])} closed jobs, {marg_c(x):.0f}% after commission (team {team_m:.0f}% / {team_mc:.0f}%).')
    if x['open'] >= 3 and pfail(x) <= 20: good.append(f'Clean pipeline: {nfail(x)} of {int(x["open"])} open leads missing a dated next step.')
    if sm is not None and sm <= 15 and len(x['stl']) >= 3: good.append(f'Fast to the lead: median {fmt_min(sm)} to first contact.')
    if x['ar'] and not x['ar_30']: good.append(f'No AR over 30 days ({money(x["ar"])} open, all current).')

    if x['nsub']:
        js = nsub_by[r]; old = max((TODAY - dt.date.fromisoformat(j['signed_on'][:10])).days for j in js if j.get('signed_on')) if any(j.get('signed_on') for j in js) else 0
        bad.append(f'<b>{money(x["nsub$"])} signed but not submitted</b> ({int(x["nsub"])} job(s), oldest {old} days).')
        coach.append('Submit the signed jobs today; it doesn\'t count until it\'s approved. Ask what\'s holding each one.'); focus.append('Submit your signed jobs below for approval. They don\'t count toward your numbers until they\'re approved.')
    if x['ar_30']: bad.append(f'<b>{money(x["ar_30$"])} over 30 days past due</b> ({int(x["ar_30"])} invoice(s)).')
    if x['ar_zero']: bad.append(f'{int(x["ar_zero"])} invoice(s) with $0 collected ({money(x["ar_zero$"])}).')
    if x['ar_30'] or x['ar_zero']: coach.append('Get a payment date on every invoice in red below; the rep owns the collection conversation with the homeowner.'); focus.append('Call each customer with an invoice in red below and get a payment date. You own that conversation with the homeowner.')
    if cr is not None and x['ran'] >= 10 and cr <= team_cr - 10:
        bad.append(f'Close rate {cr}% ({int(x["won"])} of {int(x["ran"])}) vs team {team_cr}%.')
        coach.append('Review the last 3 proposals that didn\'t sign together (price, scope, who was at the table, follow-up). Consider a ride-along on the next appointment.'); focus.append(f'Your close rate is {cr}% against the team\'s {team_cr}%. Pick your last 3 proposals that didn\'t sign and go over them with your manager: price, scope, who was at the table, and the follow-up.')
    if x['open'] >= 3 and pfail(x) >= 40:
        bad.append(f'{nfail(x)} of {int(x["open"])} open leads have no next step or an overdue one ({pfail(x)}%).')
        coach.append('Every open lead needs a dated next step in EaveSide. Have them clean the list below before end of week.'); focus.append('Give every lead in the list below a dated next step (a task) in EaveSide by Friday.')
    if x['noupdate']:
        bad.append(f'{int(x["noupdate"])} appointment(s) in the last 2 weeks with no notes, photos or estimate.')
        coach.append('After every appointment: notes + photos + estimate the same day.'); focus.append('After every appointment, put your notes, photos and the estimate in EaveSide the same day.')
    if sm is not None and sm > 60 and len(x['stl']) >= 3: bad.append(f'Slow to first contact: median {fmt_min(sm)} (goal: under 15 min).')
    if x['nocontact30'] >= 3: bad.append(f'{int(x["nocontact30"])} of {int(x["new30"])} new leads (30 days) have no call/text/email logged.')
    if (sm is not None and sm > 60) or x['nocontact30'] >= 3: coach.append('Call new leads within 15 minutes and log it (door-knock leads: log the visit).'); focus.append('Call new leads within 15 minutes and log the call, text or visit in EaveSide.')
    if not mtd and month_pct > 33 and (x['open'] or ytd): bad.append(f'No sales yet this month ({month_pct}% of the month gone).')
    if pc is not None and pc <= -20 and ly_ytd > 50000: bad.append(f'Year to date {money(ytd)}, down {-pc}% on last year ({money(ly_ytd, True)}).')
    if m is not None and m < team_m - 7 and x['m_rev'] > 20000: bad.append(f'Margin {m:.0f}% on {int(x["m_n"])} closed jobs ({marg_c(x):.0f}% after commission) vs team {team_m:.0f}%. Review pricing and job costs on the jobs below.')
    if x['lk_slip']:
        em, am = 100 * x['lk_egp'] / x['lk_rev'], 100 * x['lk_agp'] / x['lk_rev']
        bad.append(f'<b>{int(x["lk_slip"])} of {int(x["lk_n"])} closed jobs finished under their estimated gross profit: {money(x["lk_leak"])} lost</b> (estimated {em:.1f}% → actual {am:.1f}%). Overruns: {biggest(x)}.')
        coach.append('Go job by job through the red margin-leak list below: was it priced short (measurements, waste, missing line items) or did production run over (materials, crew, extras)? Fix the estimate or the crew/supplier before the next one.')
        focus.append('Look at each job below that finished under your estimated profit. Check your measurements, waste factor and line items so your next estimate covers the real cost.')
    elif x['lk_n'] >= 2: good.append(f'All {int(x["lk_n"])} closed jobs held or beat their estimated gross profit (+{money(x["lk_gain"])}).')
    if x['jumbo']: bad.append(f'{int(x["jumbo"])} lead(s) valued at $1M+, likely a data error; verify.')
    if x['props'] and cr:
        coach.append(f'Pipeline: {int(x["props"])} open proposal(s) worth {money(x["props$"])}; at their close rate that\'s about {money(x["props$"]*cr/100)}. Ask which ones sign this month.')
        focus.append(f'You have {int(x["props"])} open proposal(s) worth {money(x["props$"])}. Decide which ones can sign this month, and put a dated follow-up on each.')
    return good, bad, coach, focus

def ul(items, cls=''): return '<ul>' + ''.join(f'<li>{i}</li>' for i in items) + '</ul>' if items else '<p class="mut">—</p>'

for o in OFFICES:
    reps_o = [r for r in SALES if office(r) == o and (rep[r]['open'] or rep[r]['Year to date'] or rep[r]['ar'])]
    if not reps_o: continue
    reps_o.sort(key=lambda r: (-rep[r]['Month to date'], -rep[r]['Year to date']))
    om = sum(rep[r]['Month to date'] for r in reps_o); oy = sum(rep[r]['Year to date'] for r in reps_o); oly = sum(rep[r]['Year to date_ly'] for r in reps_o)
    oar = sum(rep[r]['ar'] for r in reps_o); o30 = sum(rep[r]['ar_30$'] for r in reps_o)
    ons = sum(rep[r]['nsub$'] for r in reps_o); ofl = sum(nfail(rep[r]) for r in reps_o); oop = sum(rep[r]['open'] for r in reps_o)
    ov = []
    ov.append(f'<div class="pb"></div><div class="band">{o} — office overview</div>')
    ov.append('<div class="kpis">' + ''.join(f'<div class="kpi"><div class="l">{a}</div><div class="v">{b}</div><div class="c">{c}</div></div>' for a, b, c in [
        ('Month to date', money(om, True), f'{sum(int(rep[r]["Month to date#"]) for r in reps_o)} jobs'),
        ('Year to date', money(oy, True), chg(oy, oly)),
        ('AR open', money(oar, True), f'<span class="red">{money(o30, True)}</span> over 30 days'),
        ('Signed, not submitted', money(ons, True), f'{sum(int(rep[r]["nsub"]) for r in reps_o)} jobs'),
        ('Leads failing next step', f'{ofl} / {int(oop)}', f'{round(100*ofl/oop) if oop else 0}% of open leads')]) + '</div>')
    rows = []
    for r in reps_o:
        x = rep[r]
        rows.append([f'<b>{E(short(r))}</b>', money(x['Month to date']) if x['Month to date'] else '—', money(x['Year to date']), cr_cell(x),
                     f'{marg(x):.0f}% / {marg_c(x):.0f}%' if marg(x) is not None else '—', leak_cell(x), f'{int(x["props"])} · {money(x["props$"], True)}' if x['props'] else '—', stl_cell(x),
                     f'<span class="red">{money(x["ar_30$"], True)}</span>' if x['ar_30'] else '—', money(x['nsub$'], True) if x['nsub'] else '—',
                     f'<span class="{pct_cls(pfail(x))}">{nfail(x)}/{int(x["open"])}</span>' if x['open'] else '—', f'<span class="red">{int(x["noupdate"])}</span>' if x['noupdate'] else '—'])
    ov.append('<h3>Rep scorecard</h3>' + table(['Rep', 'MTD', 'YTD', 'Close rate (90d)', 'Margin closed (pre / post comm.)', 'GP vs estimate (90d)', 'Open proposals', 'Speed to lead', 'AR 30+', 'Not submitted', 'Leads failing', 'Appts no update'], rows, num=(1, 2, 8, 9)))
    if T_OFF.get(o): ov.append('<h3>Office notes</h3>' + T_OFF[o])

    out.extend(ov); OFFICE_HTML[o] = list(ov)
    for r in reps_o:
        pg = []
        x = rep[r]
        pg.append(f'<div class="pb"></div><div class="band">{E(short(r))} <span class="bandsub">{o}</span></div>')
        tiles = ''
        for name, _, _ in PERIODS:
            nm = 'Friday' if name == 'Yesterday' and TODAY.weekday() == 0 else name
            tiles += f'<div class="kpi"><div class="l">{nm}</div><div class="v">{money(x[name], True) if x[name] else "$0"}</div><div class="c">{int(x[name + "#"])} jobs · {chg(x[name], x[name + "_ly"]) if x[name + "_ly"] else "<span class=mut>none last year</span>"}</div></div>'
        pg.append(f'<div class="kpis">{tiles}</div>')
        ytd = x['Year to date']; mix = x['ytd_ins'] / ytd if ytd else None
        cr = cr_val(x); m = marg(x)
        stats = [('Close rate (90d)', cr_cell(x), f'team {team_cr}%'), ('Margin, closed jobs (90d)', f'{m:.0f}% <span class="small">/ {marg_c(x):.0f}% after comm.</span>' if m is not None else '—', f'{int(x["m_n"])} jobs · team {team_m:.0f}% / {team_mc:.0f}%'),
                 ('Sells (YTD)', f'{round(100*mix)}% ins / {100-round(100*mix)}% retail' if mix is not None else '—', ''),
                 ('Open proposals', f'{int(x["props"])} · {money(x["props$"], True)}' if x['props'] else '—', f'expect ≈ {money(x["props$"]*cr/100, True)}' if x['props'] and cr else ''),
                 ('Speed to lead', stl_cell(x), f'{int(x["new30"])} new leads (30d)'),
                 ('Open leads', f'{int(x["open"])}', f'<span class="{pct_cls(pfail(x))}">{nfail(x)} failing next step</span>' if x['open'] else '')]
        pg.append('<table class="stats"><tr>' + ''.join(f'<td><div class="l">{a}</div><div class="sv">{b}</div><div class="small">{c}</div></td>' for a, b, c in stats) + '</tr></table>')
        good, bad, coach, focus = auto_points(r)
        tr = T_REP.get(r) or T_REP.get(short(r)) or {}
        good = (tr.get('good') or []) + good; bad = (tr.get('bad') or []) + bad
        LK_C = [c for c in coach if c.startswith('Go job by job through the red margin-leak')]; LK_F = [c for c in focus if c.startswith('Look at each job below that finished under')]
        coach = LK_C + [c for c in (tr.get('coach') or []) + coach if c not in LK_C][:5 - len(LK_C)]   # margin leaks always make the list
        focus = LK_F + [c for c in (tr.get('focus') or []) + focus if c not in LK_F][:5 - len(LK_F)]
        pg.append(f'<table class="gb"><tr><td class="g"><div class="gh">✔ Going well</div>{ul(good)}</td><td class="b"><div class="bh">✖ Needs attention</div>{ul(bad)}</td></tr></table>')
        coach_mgr = (f'<div class="coach"><div class="ch">Coaching — what to talk about</div><ol>' + ''.join(f'<li>{c}</li>' for c in coach) + '</ol></div>') if coach else ''
        coach_rep = (f'<div class="coach"><div class="ch">Your focus this week</div><ol>' + ''.join(f'<li>{c}</li>' for c in focus) + '</ol></div>') if focus else '<div class="coach"><div class="ch">Your focus this week</div><p>Keep it up: no open items this week.</p></div>'
        pg.append('@@COACH@@')
        ni = [c for c in closed_noinv if c['rep'] == r]
        if ni:
            pg.append('<h3>Data check: closed jobs with no invoice or payment recorded (left out of margin)</h3>' + table(['Customer', 'Installed', 'Contract', 'Costs recorded'], [[f'<a href="{LINK}{c["job_id"]}">{E(c.get("customer_name") or "")}</a>', (c.get('date') or '')[:10], money(c.get('contract_amount')), money(-(c.get('gross_profit') or 0))] for c in ni], num=(2, 3)))
        lj = [j for j in LEAK if j.get('rep') == r]
        if lj:
            sl_ = sorted([j for j in lj if j['_slip']], key=lambda j: j['_var'])
            held = [j for j in lj if not j['_slip']]
            if sl_:
                rows = [[f'<a href="{LINK}{j["job_id"]}">{E(j.get("customer_name") or "")}</a>' + (' <span class="amb">check estimate</span>' if j['_chk'] else ''), (j.get('date') or '')[:10], money(j['_rev']), f'{money(j["_egp"])} <span class="small">{j["_em"]:.1f}%</span>', f'{money(j["_agp"])} <span class="small">{j["_am"]:.1f}%</span>',
                         f'<span class="red">−{money(-j["_var"])}</span>', f'<span class="red">{j["_am"]-j["_em"]:+.1f}</span>', vcell(j['_mat']), vcell(j['_lab']), vcell(j['_oth'])] for j in sl_]
                pg.append(f'<h3>Margin leaks: closed jobs that finished under estimated GP (last 90 days) — {money(x["lk_leak"])} lost</h3>' + table(['Customer', 'Installed', 'Revenue', 'Estimated GP', 'Actual GP', 'Lost', 'Pts', 'Materials', 'Labor', 'Other'], rows, num=(2, 3, 4, 5, 6, 7, 8, 9))
                          + (f'<p class="small">{len(held)} other closed job(s) held or beat the estimate (+{money(sum(j["_var"] for j in held))}). Materials / labor / other = actual minus estimate budget; positive = over budget.</p>'))
            else:
                pg.append(f'<p class="grn">Margin check: all {len(lj)} closed jobs in the last 90 days held or beat their estimated gross profit (+{money(sum(j["_var"] for j in lj))}).</p>')
        lowm = sorted([c for c in closed_ok if c['rep'] == r and c['_m'] < 30], key=lambda c: c['_m'])
        if lowm:
            rows = [[f'<a href="{LINK}{c["job_id"]}">{E(c.get("customer_name") or "")}</a>', (c.get('date') or '')[:10], money(c.get('net_revenue') or c.get('contract_amount')), money(c.get('gross_profit')),
                     f'<span class="red">{c["_m"]:.0f}%</span>', money(c.get('gross_profit_after_commission'))] for c in lowm]
            pg.append('<h3>Closed jobs under 30% margin (last 90 days)</h3>' + table(['Customer', 'Installed', 'Revenue', 'Gross profit', 'Margin', 'Profit after comm.'], rows, num=(2, 3, 4, 5)))
        if nsub_by[r]:
            rows = [[f'<a href="{LINK}{j["job_id"]}">{E(j.get("customer_name") or "")}</a>', E(j.get('address') or ''), j.get('signed_on') or '', f'{(TODAY - dt.date.fromisoformat(j["signed_on"][:10])).days}' if j.get('signed_on') else '', money(j.get('contract_amount'))] for j in sorted(nsub_by[r], key=lambda j: -(j.get('contract_amount') or 0))]
            pg.append('<h3>Signed, not submitted</h3>' + table(['Customer', 'Address', 'Signed', 'Days', 'Contract'], rows, num=(3, 4)))
        if inv_by[r]:
            rows = []
            for i in sorted(inv_by[r], key=lambda i: -(i.get('days_past_due') or 0)):
                dp = i.get('days_past_due') or 0
                rows.append(([E(i.get('invoice_number') or ''), f'<a href="{LINK}{i["job_id"]}">{E(i.get("customer_name") or "")}</a>', (i.get('issue_date') or '')[:10], money(i['total']), money(i.get('amount_paid')), money(i['balance_due']),
                              f'<span class="red">{dp}</span>' if dp > 30 else (dp or 'current'), '<b>$0 collected</b>' if i['_zero'] else ''], 'cls:redbg' if i['_late'] else 'cls:'))
            pg.append(f'<h3>Open invoices — {money(x["ar"])} (red = over 30 days past due)</h3>' + table(['Invoice', 'Customer', 'Issued', 'Total', 'Paid', 'Balance', 'Days past due', ''], rows, num=(3, 4, 5, 6)))
        if noup_by[r]:
            rows = [[f'<a href="{LINK}{a["job_id"]}">{E(a.get("customer_name") or "")}</a>', E(a.get('city') or ''), f'{a.get("appt_date")} {a.get("appt_time") or ""}', E((a.get('appt_title') or '')[:40]), (a.get('last_update_at') or '')[:10] or '—'] for a in noup_by[r]]
            pg.append('<h3>Appointments with no notes, photos or estimate (last 14 days)</h3>' + table(['Customer', 'City', 'Appointment', 'Type', 'Last update'], rows))
        props = sorted([l for l in leads_by[r] if l['status'] == 'proposal_sent'], key=lambda l: -(l.get('value') or 0))
        if props:
            rows = [[f'<a href="{LINK}{l["job_id"]}">{E(l.get("customer_name") or "")}</a>', E(l.get('city') or ''), money(l.get('value')) + (' <span class="amb">verify</span>' if (l.get('value') or 0) >= 1_000_000 else ''), (l.get('last_contact_at') or '')[:10] or '—', E(((l.get('next_action') or {}).get('title') or '—')[:40]), ((l.get('next_action') or {}).get('due') or '')[:10] or '—'] for l in props[:12]]
            pg.append(f'<h3>Open proposals{" (top 12 of " + str(len(props)) + ")" if len(props) > 12 else ""}</h3>' + table(['Customer', 'City', 'Value', 'Last touch', 'Next step', 'Due'], rows, num=(2,)))
        lf = sorted([l for l in leads_by[r] if l['_fail']], key=lambda l: (l['_fail'] != 'NONE', (l.get('next_action') or {}).get('due') or ''))
        if lf:
            rows = []
            for l in lf:
                na = l.get('next_action') or {}; due = (na.get('due') or '')[:10]
                prob = 'NONE' if l['_fail'] == 'NONE' else ('NO DATE' if l['_fail'] == 'NO DATE' else f'{(TODAY - dt.date.fromisoformat(due)).days}d late')
                rows.append([f'<span class="{"red" if l["_fail"]=="NONE" else "amb"}">{prob}</span>', f'<a href="{LINK}{l["job_id"]}">{E(l.get("customer_name") or "")}</a>', E(l.get('city') or ''), E(l.get('status_label') or ''), money(l['value']) if l.get('value') else '', (l.get('last_contact_at') or '')[:10] or '—', E((na.get('title') or '—')[:38])])
            pg.append(f'<h3>Leads with no next step or an overdue one ({len(lf)} of {int(x["open"])})</h3>' + table(['Problem', 'Customer', 'City', 'Status', 'Value', 'Last touch', 'Next step'], rows, num=(4,)))
        else:
            pg.append('<p class="grn">Every open lead has a dated next step.</p>' if x['open'] else '')

        out.extend([p.replace('@@COACH@@', coach_mgr) for p in pg]); REP_HTML[r] = (o, [p.replace('@@COACH@@', coach_rep) for p in pg]); REP_HTML_MGR[r] = [p.replace('@@COACH@@', coach_mgr) for p in pg]
# ---------- lead sources ----------
rows = []
for k, v in sorted(src.items(), key=lambda kv: -kv[1][3]):
    if v[0] < 5: continue
    rows.append([E(k), v[0], v[1], v[2], f'{round(100*v[2]/v[1])}%' if v[1] else '—', money(v[3])])
out.append('<div class="pb"></div><h2>Lead sources (leads created ' + SRC0.strftime('%b %-d') + ' – ' + CR_B.strftime('%b %-d') + ')</h2>' + table(['Source', 'Leads', 'Appts run', 'Sold', 'Close rate', 'Sold $'], rows, num=(1, 2, 3, 4, 5)))

# ---------- how built ----------
ar_tot = sum(i['balance_due'] for i in inv)
out.append(f'''<h2>How this was built</h2><ul class="small">
<li>Sales = EaveSide Sold Jobs by office-approved date (Central time); last year = the same calendar dates in {TODAY.year - 1}. Target = the EaveSide Forecast for {MONTH} ({money(target)}); no per-rep goals are set.</li>
<li>Only sales reps (role Sales) and the selling managers Mike Youngblood, Brett Primm, Solomon Grant and Bryan Hebert are shown. Company tiles on page 1 include every sold job.</li>
<li>Close rate = signed ÷ appointments run, for appointments in {CR_A.strftime("%b %-d")} – {CR_B.strftime("%b %-d")} (90 days, ending 14 days ago so new deals have time to close). "Run" = an inspection, estimate, proposal or signature exists on the job; Unqualified jobs are excluded. EaveSide has no lost-reason field, so no other leads are excluded. Fewer than 5 appointments shows grey "low vol". Team: {team_cr}%.</li>
<li>Expected from proposals = open proposal $ × the rep's close rate. Proposals of $1M or more are left out as likely data errors ({sum(int(rep[r]["jumbo"]) for r in SALES)} found).</li>
<li>Margin = gross profit ÷ revenue on CLOSED jobs only: installed in the last 90 days, paid in full, with actual (not estimated) costs, from the EaveSide job P&amp;L ({len(closed_ok)} jobs; {closed_skip} closed jobs left out for estimated, mixed or missing costs, {len(closed_noinv)} of them because no invoice or payment is recorded). Shown before and after the rep's commission. Speed to lead = median minutes from lead creation to the first call, text or email, for leads created in the last 30 days (red over 1 hour, orange over 15 minutes).</li>
<li>AR = EaveSide receivables, {len(inv)} open invoices totalling {money(ar_tot)} company-wide; {money(sum(i["balance_due"] for i in ar_sales))} sits with sales reps and {money(sum(i["balance_due"] for i in ar_other))} with others (not shown). "$0 collected" = no payment at all on the invoice.</li>
<li>Next step = the lead's open EaveSide task. {len(unassigned)} leads have no rep and are not counted here. Test and demo leads are excluded.</li></ul>''')

json.dump({k: dict(v) for k, v in rep.items()}, open(D + 'rep_metrics.json', 'w'), default=str)
open(D + 'body.html', 'w').write('\n'.join(out))
open(D + 'css.txt', 'w').write(CSS)
print('team close rate', team_cr, cr_team, 'MTD', mtd_all, 'target', target, 'YTD', ytd_all, 'LY', overview[3][2], 'yday', overview[0][1], 'wtd', overview[1][1])
print('reps pages', sum(1 for r in SALES if rep[r]['open'] or rep[r]['Year to date'] or rep[r]['ar']), 'nsub', len(nsub_all), sum(j.get('contract_amount') or 0 for j in nsub_all), 'noup', len(noup), 'unassigned', len(unassigned), 'failing', len(fl), 'of', len(sl))

# ---------- assemble ----------
body = '\n'.join(out).replace('@@TOP5@@', T.get('top5', ''))
open(D + f'Sales-Manager-Report-{TODAY}.html', 'w').write(f'<!DOCTYPE html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>{body}</body></html>')

# ---------- weekly rep packets: their office overview + their own pages (rep-facing coaching) ----------
import re as _re
os.makedirs(D + 'reps', exist_ok=True)
EMAIL_OVERRIDE = {'Ricky Davis Jr.': 'rmdavis@roofingforce.com'}   # rdavis@ is Rick Sr.
def rep_email(n):
    if n in EMAIL_OVERRIDE: return EMAIL_OVERRIDE[n]
    n = short(n).replace('Jr.', '').replace('Sr.', '').split()
    return (n[0][0] + n[-1]).lower() + '@roofingforce.com' if len(n) >= 2 else ''
manifest = []
for r, (o, pages) in REP_HTML.items():
    head = (f'<h1>{E(short(r))} — weekly sales report</h1><div class="sub">{TODAY.strftime("%A, %B %-d, %Y")} · {o} · from EaveSide · questions? ask George or Rick</div>')
    ovp = list(OFFICE_HTML[o]); ovp[0] = ovp[0].replace('<div class="pb"></div>', '', 1)
    extra = []
    if OFFICE_MANAGERS.get(r) == o:
        team = [t for t, (to, _) in REP_HTML.items() if to == o and t != r]
        if team:
            extra.append(f'<div class="pb"></div><div class="band">Your team — {o}</div><p>Pages for each rep in your office, with coaching points for your one-on-ones: {", ".join(E(short(t)) for t in team)}.</p>')
            for t in team: extra += REP_HTML_MGR[t]
            head = head.replace('weekly sales report', 'weekly sales report (office manager)')
    body = head + '\n'.join(ovp + pages + extra)
    slug = _re.sub(r'[^a-z0-9]+', '-', short(r).lower()).strip('-')
    fn = D + f'reps/{slug}-{TODAY}.html'
    open(fn, 'w').write(f'<!DOCTYPE html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>{body}</body></html>')
    manifest.append({'rep': short(r), 'office': o, 'email': rep_email(r), 'html': fn, 'pdf': fn[:-5] + '.pdf', 'office_manager': bool(extra)})
json.dump(manifest, open(D + 'reps/manifest.json', 'w'), indent=1)
print('rep packets', len(manifest))

# ---------- CSV of every failing lead ----------
with open(D + f'Next-Steps-{TODAY}.csv', 'w', newline='') as fh:
    w = csv.writer(fh)
    w.writerow(['Office', 'Rep', 'Problem', 'Days overdue', 'Customer', 'City', 'State', 'Status', 'Value', 'Lead created', 'Last contact', 'Next step', 'Next step due', 'Job link'])
    for l in sorted(fl, key=lambda l: (OFFICES.index(office(l['rep'])), short(l['rep']), l['_fail'] != 'NONE')):
        na = l.get('next_action') or {}; due = na.get('due') or ''
        late = (TODAY - dt.date.fromisoformat(due[:10])).days if l['_fail'] == 'OVERDUE' and due else ''
        w.writerow([office(l['rep']), short(l['rep']), l['_fail'], late, (l.get('customer_name') or '').strip(), l.get('city') or '', l.get('state') or '', l.get('status_label') or '',
                    l.get('value') or '', (l.get('created_at') or '')[:10], (l.get('last_contact_at') or '')[:10], na.get('title') or '', due[:10], LINK + l['job_id']])
print('csv rows', len(fl))
