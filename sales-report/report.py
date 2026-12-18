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
              'Mena': ['David Ward','Dusty Ericksen','Adrianna Davis'],
              'St Louis': ['Mike Youngblood','Jeremy Dickerson'],
              'Wichita': ['Brett Primm','Ben Holthaus','Jonathan Eye','Matthew Revas'],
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
profit = json.load(open(D + 'profit.json'))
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
    if MO0 <= s['_d'] <= TODAY:
        rep[r]['mtd_ins' if s['_ins'] else 'mtd_ret'] += s['_amt']
    if YR0 <= s['_d'] <= TODAY:
        rep[r]['ytd_ins' if s['_ins'] else 'ytd_ret'] += s['_amt']

# margin (last 90 days)
if isinstance(profit, list):
    for p in profit:
        if p.get('profit_missing') or p.get('rep') not in SALES_SET: continue
        rep[p['rep']]['m_rev'] += p.get('contract_amount') or 0
        rep[p['rep']]['m_gp'] += p.get('gross_profit') or 0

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

# ---------- office pages ----------
def cr_cell(x):
    if not x['ran']: return '<span class="mut">—</span>'
    p = round(100 * x['won'] / x['ran'])
    s = f'{p}% <span class="small">({int(x["won"])}/{int(x["ran"])})</span>'
    return f'<span class="mut">{s} low vol</span>' if x['ran'] < 5 else s
def stl_cell(x):
    v = x.get('stl') if isinstance(x.get('stl'), list) else None
    if not v: return '<span class="mut">—</span>'
    m = statistics.median(v)
    t = f'{m:.0f} min' if m < 120 else f'{m/60:.1f} hr'
    return f'<span class="{"red" if m > 60 else ("amb" if m > 15 else "")}">{t}</span>'
def pct_cls(p): return 'red' if p >= 70 else ('amb' if p >= 40 else '')

team_cr = round(100 * cr_team[1] / cr_team[0]) if cr_team[0] else 0
for o in OFFICES:
    reps_o = [r for r in SALES if office(r) == o and (rep[r]['open'] or rep[r]['Year to date'] or rep[r]['ar'])]
    if not reps_o: continue
    out.append(f'<div class="pb"></div><h2>{o}</h2>')
    om = sum(rep[r]['Month to date'] for r in reps_o); oy = sum(rep[r]['Year to date'] for r in reps_o)
    oar = sum(rep[r]['ar'] for r in reps_o); o30 = sum(rep[r]['ar_30$'] for r in reps_o)
    out.append(f'<div class="small">Office: MTD {money(om)} · YTD {money(oy)} · AR {money(oar)} · over 30 days <span class="red">{money(o30)}</span></div>')
    # sales table
    rows = []
    for r in sorted(reps_o, key=lambda r: -rep[r]['Month to date']):
        x = rep[r]; mtd = x['Month to date']
        mix = (x['mtd_ins'] / mtd) if mtd else None
        marg = (100 * x['m_gp'] / x['m_rev']) if x['m_rev'] else None
        exp = x['props$'] * (x['won'] / x['ran']) if x['ran'] else None
        rows.append([E(short(r)), money(x['Yesterday']) if x['Yesterday'] else '—', money(x['Week to date']) if x['Week to date'] else '—', money(mtd) if mtd else '—', money(x['Year to date']),
                     ('—' if mix is None else f'{round(100*mix)}/{100-round(100*mix)}'), cr_cell(x), ('—' if marg is None else f'{marg:.0f}%'),
                     f'{int(x["props"])} · {money(x["props$"], True)}' if x['props'] else '—', money(exp, True) if exp else '—', stl_cell(x)])
    out.append('<h3>Sales</h3>' + table(['Rep', 'Yesterday', 'WTD', 'MTD', 'YTD', 'MTD ins/ret %', 'Close rate (90d)', 'Margin (90d)', 'Open proposals', 'Expected from props', 'Speed to lead'], rows, num=(1, 2, 3, 4, 8, 9)))
    # AR + activity table
    rows = []
    for r in sorted(reps_o, key=lambda r: -rep[r]['ar']):
        x = rep[r]
        late = f'<span class="red">{int(x["ar_30"])} · {money(x["ar_30$"])}</span>' if x['ar_30'] else '—'
        zero = f'<b>{int(x["ar_zero"])} · {money(x["ar_zero$"])}</b>' if x['ar_zero'] else '—'
        nsp = (x['ns_none'] + x['ns_over'] + x['ns_nodate'])
        pc = round(100 * nsp / x['open']) if x['open'] else 0
        rows.append([E(short(r)), money(x['ar']) if x['ar'] else '—', int(x['ar#']) or '—', zero, late,
                     f'{int(x["nsub"])} · {money(x["nsub$"])}' if x['nsub'] else '—', int(x['open']) or '—', int(x['ns_none']) or '—', int(x['ns_over']) or '—',
                     f'<span class="{pct_cls(pc)}">{pc}%</span>' if x['open'] else '—', f'<span class="red">{int(x["noupdate"])}</span>' if x['noupdate'] else '—'])
    out.append('<h3>AR, approvals and follow-up</h3>' + table(['Rep', 'AR balance', 'Invoices', '$0 collected', 'Over 30 days', 'Signed, not submitted', 'Open leads', 'No next step', 'Overdue step', '% failing', 'Appts no update'], rows, num=(1, 2)))
    # office AR detail
    oi = sorted([i for i in ar_sales if office(i['rep']) == o], key=lambda i: (-(i.get('days_past_due') or 0)))
    if oi:
        rows = []
        for i in oi:
            cls = 'cls:redbg' if i['_late'] else 'cls:'
            dp = i.get('days_past_due') or 0
            rows.append(([E(short(i['rep'])), E(i.get('invoice_number') or ''), f'<a href="{LINK}{i["job_id"]}">{E(i.get("customer_name") or "")}</a>', (i.get('issue_date') or '')[:10],
                          money(i['total']), money(i.get('amount_paid')), money(i['balance_due']), f'<span class="red">{dp}</span>' if dp > 30 else (dp or 'current'),
                          '<b>$0 collected</b>' if i['_zero'] else ''], cls))
        out.append('<h3>Open invoices (red = over 30 days past due)</h3>' + table(['Rep', 'Invoice', 'Customer', 'Issued', 'Total', 'Paid', 'Balance', 'Days past due', ''], rows, num=(4, 5, 6, 7)))
    out.append(f'@@TALK:{o}@@')

# ---------- lead sources ----------
rows = []
for k, v in sorted(src.items(), key=lambda kv: -kv[1][3]):
    if v[0] < 5: continue
    rows.append([E(k), v[0], v[1], v[2], f'{round(100*v[2]/v[1])}%' if v[1] else '—', money(v[3])])
out.append('<div class="pb"></div><h2>Lead sources (leads created ' + SRC0.strftime('%b %-d') + ' – ' + CR_B.strftime('%b %-d') + ')</h2>' + table(['Source', 'Leads', 'Appts run', 'Sold', 'Close rate', 'Sold $'], rows, num=(1, 2, 3, 4, 5)))

# ---------- appendix: appointments with no update ----------
rows = [[E(short(a.get('rep') or '')), f'<a href="{LINK}{a["job_id"]}">{E(a.get("customer_name") or "")}</a>', E(a.get('city') or ''), f'{a.get("appt_date")} {a.get("appt_time") or ""}', E((a.get('appt_title') or '')[:40]), (a.get('last_update_at') or '')[:10] or '—'] for a in sorted(noup, key=lambda a: a.get('appt_date') or '')]
out.append('<h2>Appointments with no notes/photos afterward and no estimate (last 14 days)</h2>' + (table(['Rep', 'Customer', 'City', 'Appointment', 'Type', 'Last update'], rows) if rows else '<p>None.</p>'))

# ---------- appendix: failing leads ----------
fl = [l for l in sl if l['_fail']]
out.append(f'<div class="pb"></div><h2>Every lead with no next step or an overdue one ({len(fl)})</h2>')
for o in OFFICES:
    lo = [l for l in fl if office(l['rep']) == o]
    if not lo: continue
    out.append(f'<h3>{o}</h3>')
    rows = []
    for l in sorted(lo, key=lambda l: (short(l['rep']), l['_fail'] != 'NONE', (l.get('next_action') or {}).get('due') or '')):
        na = l.get('next_action') or {}
        due = (na.get('due') or '')[:10]
        prob = 'NONE' if l['_fail'] == 'NONE' else ('NO DATE' if l['_fail'] == 'NO DATE' else f'{(TODAY - dt.date.fromisoformat(due)).days}d late')
        rows.append([E(short(l['rep'])), f'<span class="{"red" if l["_fail"]=="NONE" else "amb"}">{prob}</span>', f'<a href="{LINK}{l["job_id"]}">{E(l.get("customer_name") or "")}</a>', E(l.get('city') or ''), E(l.get('status_label') or ''), money(l['value']) if l.get('value') else '', (l.get('last_contact_at') or '')[:10] or '—', E((na.get('title') or '—')[:38])])
    out.append(table(['Rep', 'Problem', 'Customer', 'City', 'Status', 'Value', 'Last touch', 'Next step'], rows, num=(5,)))

# ---------- how built ----------
ar_tot = sum(i['balance_due'] for i in inv)
out.append(f'''<h2>How this was built</h2><ul class="small">
<li>Sales = EaveSide Sold Jobs by office-approved date (Central time); last year = the same calendar dates in {TODAY.year - 1}. Target = the EaveSide Forecast for {MONTH} ({money(target)}); no per-rep goals are set.</li>
<li>Only sales reps (role Sales) and the selling managers Mike Youngblood, Brett Primm, Solomon Grant and Bryan Hebert are shown. Company tiles on page 1 include every sold job.</li>
<li>Close rate = signed ÷ appointments run, for appointments in {CR_A.strftime("%b %-d")} – {CR_B.strftime("%b %-d")} (90 days, ending 14 days ago so new deals have time to close). "Run" = an inspection, estimate, proposal or signature exists on the job; Unqualified jobs are excluded. EaveSide has no lost-reason field, so no other leads are excluded. Fewer than 5 appointments shows grey "low vol". Team: {team_cr}%.</li>
<li>Expected from proposals = open proposal $ × the rep's close rate. Proposals of $1M or more are left out as likely data errors ({sum(int(rep[r]["jumbo"]) for r in SALES)} found).</li>
<li>Margin = gross profit ÷ contract on jobs approved in the last 90 days, from the EaveSide job P&amp;L. Speed to lead = median minutes from lead creation to the first call, text or email, for leads created in the last 30 days (red over 1 hour, orange over 15 minutes).</li>
<li>AR = EaveSide receivables, {len(inv)} open invoices totalling {money(ar_tot)} company-wide; {money(sum(i["balance_due"] for i in ar_sales))} sits with sales reps and {money(sum(i["balance_due"] for i in ar_other))} with others (not shown). "$0 collected" = no payment at all on the invoice.</li>
<li>Next step = the lead's open EaveSide task. {len(unassigned)} leads have no rep and are not counted here. Test and demo leads are excluded.</li></ul>''')

json.dump({k: dict(v) for k, v in rep.items()}, open(D + 'rep_metrics.json', 'w'), default=str)
open(D + 'body.html', 'w').write('\n'.join(out))
open(D + 'css.txt', 'w').write(CSS)
print('team close rate', team_cr, cr_team, 'MTD', mtd_all, 'target', target, 'YTD', ytd_all, 'LY', overview[3][2], 'yday', overview[0][1], 'wtd', overview[1][1])
print('nsub', len(nsub_all), sum(j.get('contract_amount') or 0 for j in nsub_all), 'noup', len(noup), 'unassigned', len(unassigned), 'failing', len(fl), 'of', len(sl))

# ---------- assemble ----------
T = json.load(open(D + 'talk.json')) if os.path.exists(D + 'talk.json') else {'top5': '', 'talk': {}}
body = '\n'.join(out).replace('@@TOP5@@', T['top5'])
import re
body = re.sub(r'@@TALK:([^@]+)@@', lambda m: T['talk'].get(m.group(1), ''), body)
open(D + f'Sales-Manager-Report-{TODAY}.html', 'w').write(f'<!DOCTYPE html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>{body}</body></html>')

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
