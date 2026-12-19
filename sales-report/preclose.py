# Roofing Force pre-close check.
# Rule: closed jobs are never edited. Every fix to a job's estimate, costs, invoices and commission is made
# BEFORE the job moves to closed and BEFORE the rep's final commission is paid.
# usage: python3 preclose.py <data_dir> <TODAY YYYY-MM-DD>
# Reads <data_dir>/preclose.json (see PULLS.md, "Pre-close check"): one row per job in Ready to collect / Wrapping up:
#   {job_id, job_number, customer_name, rep, stage, work_type, revenue, invoiced_total, invoiced, est_gp_pct, act_gp_pct,
#    gp_gap_dollars, balance_due, issues: [{code, owner, detail, amount}], status: CLEAR|FIX|ERROR|NOT_INVOICED, summary}
# Only invoiced jobs are checked: until a job is invoiced its costs may still be coming in.
# Writes Pre-Close-Check-<TODAY>.html (PDF via pdf.js) and preclose_email.html (email body), prints a summary.
import json, os, sys, html, datetime as dt, collections
E = html.escape
D = os.path.join(sys.argv[1], '')
TODAY = dt.date.fromisoformat(sys.argv[2])
LINK = 'https://app.eaveside.com/jobs/'

LABEL = {
    'PRIMARY_MISMATCH': 'Primary estimate ≠ sold contract',
    'UNPRICED_SCOPE': 'Work done that was never priced',
    'PRICING_ERROR': 'Pricing / unit error on estimate',
    'COSTS_INCOMPLETE': 'Costs not complete',
    'MISSING_RECEIPTS': 'Missing receipts',
    'MISCODED_COST': 'Cost coded to wrong job / 999 SHOP',
    'LABOR_OVER_ORDER': 'Labor paid over labor order',
    'COMMISSION_IN_COSTS': 'Commission / bonus in job costs',
    'COMMISSION_MISMATCH': 'Commission booked ≠ computed',
    'OTHER_COSTS_UNEXPLAINED': 'Other costs not itemized',
    'INVOICE_MISMATCH': 'Invoice ≠ contract + change orders',
    'GP_GAP': 'GP below estimate, no reason',
    'BALANCE_DUE': 'Balance still due',
}
ORDER = list(LABEL)

# who owns each kind of fix (George, Dec 2026): Tabitha Schulze is the bookkeeper, Marvin Rangel Ramirez the operations manager
BK, OPS = 'Bookkeeper (Tabitha)', 'Operations (Marvin)'
def owner_group(o):
    o = (o or '').lower()
    for k, g in [('book', BK), ('production', OPS), ('operation', OPS), ('rep', 'Rep'), ('estimat', 'Rep'),
                 ('office', 'Office'), ('bought', 'Office')]:
        if k in o:
            return g
    return 'Office'

def m(v):
    return '—' if v is None else ('−' if v < 0 else '') + f'${abs(v):,.0f}'

def pct(v):
    return '—' if v is None else f'{v:.1f}%'

rows = json.load(open(D + 'preclose.json'))
rows = [r for r in rows if 'test' not in (r.get('customer_name') or '').lower()
        and 'ricky bobby' not in (r.get('customer_name') or '').lower() and 'will shaner' not in (r.get('customer_name') or '').lower()]
waiting = sorted([r for r in rows if r.get('status') == 'NOT_INVOICED' or not (r.get('invoiced') or (r.get('invoiced_total') or 0) > 0)],
                 key=lambda r: r.get('rep') or '')
rows = [r for r in rows if r not in waiting]
# $400 self-gen bonus: not a job cost and not counted against the rep's commission (EaveSide already excludes it from
# commission). Items that are only the self-gen are dropped; the $400 is added back to actual GP.
def is_selfgen(i):
    t = (i.get('detail') or '').lower().replace('-', ' ')
    sg = 'self gen' in t or 'selfgen' in t
    return i.get('code') in ('COMMISSION_IN_COSTS', 'OTHER_COSTS_UNEXPLAINED') and (sg or abs((i.get('amount') or 0) - 400) < 0.5)
for r in rows:
    sgi = [i for i in r.get('issues') or [] if is_selfgen(i)]
    r['_sg'] = 400 if sgi else 0
    keep = []
    for i in r.get('issues') or []:
        if i in sgi:
            left = (i.get('amount') or 0) - 400
            if left > 0.5:
                keep.append(dict(i, amount=left, detail=(i.get('detail') or '') + f' (after taking out the $400 self-gen: ${left:,.0f} left)'))
            continue
        keep.append(i)
    rev = r.get('revenue') or 0
    if r['_sg'] and rev:
        if r.get('act_gp_pct') is not None: r['act_gp_pct'] += 100 * r['_sg'] / rev
        g = r.get('gp_gap_dollars')
        if g is not None:
            g = abs(g) - r['_sg']; r['gp_gap_dollars'] = max(g, 0)
            if g <= 0.01 * rev:
                keep = [i for i in keep if i.get('code') != 'GP_GAP']
            else:
                keep = [dict(i, amount=g) if i.get('code') == 'GP_GAP' else i for i in keep]
    r['issues'] = keep
# Commission plan (% of revenue, by margin before commission, $400 self-gen added back):
#   40% margin pays 10%; above 40 the extra margin is split 50/50 (42% -> 11%);
#   below 40 it drops point for point (39% -> 9%, 37% -> 7%) down to 34% -> 4%;
#   under 34% the rep has a guaranteed 4% (George/Rick may cut it if the rep really messed up).
def plan_rate(m):
    return 10 + (m - 40) / 2 if m >= 40 else (m - 30 if m >= 34 else 4.0)
for r in rows:
    rev = r.get('revenue') or 0
    m_pre = r.get('act_gp_pct')
    r['_plan'] = round(plan_rate(m_pre) * rev / 100, 2) if rev and m_pre is not None else None
    booked = max(r.get('commission_booked') or 0, r.get('commission_paid') or 0)
    if r['_plan'] is None or not booked:
        continue
    diff = booked - r['_plan']
    if abs(diff) > 25 and not any(i.get('code') == 'COMMISSION_MISMATCH' and 'plan' in (i.get('detail') or '').lower() for i in r.get('issues') or []):
        r.setdefault('issues', []).append({'code': 'COMMISSION_MISMATCH', 'owner': 'bookkeeper', 'amount': round(abs(diff), 2),
            'detail': f"Margin before commission {m_pre:.1f}% pays {plan_rate(m_pre):.2f}% under the commission plan = ${r['_plan']:,.2f}; "
                      f"booked/paid ${booked:,.2f} is ${abs(diff):,.2f} {'over' if diff > 0 else 'under'} plan."})
# Reconciliation clean? (George, Dec 2026: "if everything is entered correctly the reconciliation on EaveSide comes out clean").
# Each job's EaveSide document reconciliation must pass before close. Not counted as a fix item (most jobs have no
# reconciliation run yet), but a job with no fixes is only "clear" once its reconciliation is clean.
def recon_reasons(rc):
    if rc is None:
        return None                       # not pulled (older data): unknown, doesn't block
    if not rc.get('run'):
        return ['reconciliation not run']
    out = []
    if rc.get('incomplete') or rc.get('docs_pending') or rc.get('docs_failed'):
        out.append(f"documents still reading or unreadable ({(rc.get('docs_pending') or 0) + (rc.get('docs_failed') or 0)})")
    if rc.get('unreviewed'):
        out.append(f"{rc['unreviewed']} matches not reviewed")
    if abs(rc.get('unmatched_amt') or 0) > 100:
        out.append(f"{rc.get('unmatched_n') or 0} invoice lines match nothing ({m(rc.get('unmatched_amt'))})")
    miss = [x for x in rc.get('budget_no_cost') or [] if (x.get('est') or 0) > 100]
    if miss:
        out.append('budgeted, no cost posted: ' + ', '.join(f"{x.get('line')} {m(x.get('est'))}" for x in miss[:4]) + (f' +{len(miss) - 4} more' if len(miss) > 4 else ''))
    ct, cp = rc.get('crew_tab'), rc.get('crew_posted')
    if ct is not None and cp is not None and abs(ct - cp) > 100:
        out.append(f"Crew tab pay {m(ct)} vs labor posted {m(cp)}")
    if rc.get('hand_entries'):
        out.append(f"{len(rc['hand_entries'])} hand-entered costs (\"Entered here\")")
    return out
for r in rows:
    r['_rr'] = recon_reasons(r.get('recon'))
    r['_rclean'] = r['_rr'] is None or not r['_rr']
for r in rows:
    # a draft primary estimate whose price matches the contract (common on jobs carried over from AccuLynx) is housekeeping, not a fix
    _draft = lambda i: i.get('code') == 'PRIMARY_MISMATCH' and not (i.get('amount') or 0)
    r['_fix'] = [i for i in r.get('issues') or [] if i.get('code') != 'BALANCE_DUE' and not _draft(i)]
    r['_info'] = [i for i in r.get('issues') or [] if i.get('code') == 'BALANCE_DUE']
    r['_draft'] = any(_draft(i) for i in r.get('issues') or [])
    r['_due'] = (r.get('balance_due') or 0) > 0.5 or bool(r['_info'])
    # final commission is only paid once final payment is in: clean jobs with money still owed wait on collection
    r['_state'] = 'ERROR' if r.get('status') == 'ERROR' else ('FIX' if r['_fix'] else ('RECON' if not r['_rclean'] else ('WAIT' if r['_due'] else 'CLEAR')))
    r['_at'] = sum(abs(i.get('amount') or 0) for i in r['_fix'])
    r['_codes'] = sorted({i['code'] for i in r['_fix']}, key=lambda c: ORDER.index(c) if c in ORDER else 99)

fix = sorted([r for r in rows if r['_state'] == 'FIX'], key=lambda r: (-len(r['_fix']), -r['_at']))
clear = [r for r in rows if r['_state'] == 'CLEAR']
wait = [r for r in rows if r['_state'] == 'WAIT']
rwait = [r for r in rows if r['_state'] == 'RECON']
rc_known = [r for r in rows if r['_rr'] is not None]
rc_clean = [r for r in rc_known if not r['_rr']]
rc_norun = [r for r in rc_known if r['_rr'] == ['reconciliation not run']]
rc_dirty = sorted([r for r in rc_known if r['_rr'] and r not in rc_norun], key=lambda r: -len(r['_rr']))
err = [r for r in rows if r['_state'] == 'ERROR']
code_n = collections.Counter(c for r in fix for c in r['_codes'])
own = collections.defaultdict(list)
for r in fix:
    for i in r['_fix']:
        own[owner_group(i.get('owner'))].append((r, i))
gap = [r for r in fix if 'GP_GAP' in r['_codes']]
gap_d = sum(abs(r.get('gp_gap_dollars') or 0) for r in gap)
rep_n = collections.Counter(r.get('rep') for r in fix)

def nm(r):
    return E((r.get('customer_name') or '').strip())

def jl(r):
    return f"<a href='{LINK}{E(r['job_id'])}'>{nm(r)}</a><div class=s>#{E(str(r.get('job_number') or ''))} · {E(r.get('rep') or 'no rep')} · {E(r.get('stage') or '')}</div>"

CSS = """body{font-family:Helvetica,Arial,sans-serif;font-size:10px;color:#1d1d1f} a{color:#0b2e59;text-decoration:none}
h1{font-size:19px;color:#0b2e59;margin:0} .sub{color:#666;margin:2px 0 8px}
h2{font-size:13px;color:#fff;background:#1f3a5f;padding:5px 8px;margin:14px 0 6px}
table{border-collapse:collapse;width:100%;margin:4px 0} th{background:#e9eef5;text-align:left;font-size:9px;padding:4px;border-bottom:1.5px solid #8a99ad}
td{padding:4px;border-bottom:1px solid #e3e3e3;vertical-align:top} tr{page-break-inside:avoid} .n{text-align:right;white-space:nowrap} .s{color:#666;font-size:8.5px}
.tiles{display:flex;gap:6px;margin:6px 0} .t{flex:1;border:1px solid #d5dbe5;border-radius:4px;padding:6px} .t b{display:block;font-size:17px;color:#0b2e59} .t.r b{color:#b00020} .t.g b{color:#1b7f3b}
.box{border-left:4px solid #0b3d91;background:#f3f6fb;padding:7px 10px;margin:8px 0}
.job{border:1px solid #d5dbe5;border-radius:4px;padding:6px 8px;margin:7px 0;page-break-inside:avoid} .jh{font-size:11.5px;font-weight:bold}
.tag{display:inline-block;background:#b00020;color:#fff;font-size:8px;padding:1px 5px;border-radius:3px;margin:1px 2px 1px 0}
.ok{color:#1b7f3b;font-weight:bold} .pb{page-break-before:always}"""

tiles = f"""<div class=tiles>
<div class=t><b>{len(rows)}</b>invoiced jobs waiting to close</div>
<div class='t r'><b>{len(fix)}</b>need fixes before close</div>
<div class='t g'><b>{len(clear)}</b>clear: paid in full, close &amp; pay final commission</div>
<div class=t><b>{len(wait)}</b>clean, waiting on final payment</div>
<div class='t{' g' if rc_known and len(rc_clean) == len(rc_known) else ' r'}'><b>{len(rc_clean)} / {len(rc_known)}</b>reconciliation clean ({len(rc_norun)} not run)</div>
<div class='t r'><b>{m(gap_d)}</b>GP below estimate with no reason ({len(gap)} jobs)</div>
</div>"""

cnt = ''.join(f"<tr><td>{E(LABEL.get(c, c))}</td><td class=n>{n}</td></tr>" for c, n in sorted(code_n.items(), key=lambda x: -x[1]))
owners = ''
for g in [BK, OPS, 'Rep', 'Office']:
    items = own.get(g) or []
    if not items:
        continue
    tr = ''.join(f"<tr><td style='width:28%'>{jl(r)}</td><td style='width:22%'>{E(LABEL.get(i['code'], i['code']))}</td><td>{E(i.get('detail') or '')}</td><td class=n>{m(i.get('amount'))}</td></tr>" for r, i in items)
    owners += f"<h2>{g} to-do — {len(items)} item{'s' if len(items) != 1 else ''}</h2><table><tr><th>Job</th><th>Problem</th><th>What to fix</th><th class=n>$</th></tr>{tr}</table>"

blocks = ''.join(f"<tr><td style='width:26%'>{jl(r)}</td><td>{''.join(f'<span class=tag>{E(LABEL.get(c, c))}</span>' for c in r['_codes'])}</td><td class=n>{pct(r.get('est_gp_pct'))} → {pct(r.get('act_gp_pct'))}</td><td class=n>{m(r['_at'])}</td></tr>" for r in fix)
first = sorted(fix, key=lambda r: -r['_at'])[:12]
first_t = ''.join(f"<tr><td style='width:26%'>{jl(r)}</td><td>{E('; '.join(i.get('detail') or '' for i in sorted(r['_fix'], key=lambda i: -abs(i.get('amount') or 0))[:2]))}</td><td class=n>{m(r['_at'])}</td></tr>" for r in first)
def stxt(r):
    if r['_state'] == 'RECON':
        return 'no fixes, but reconciliation not clean: ' + E('; '.join(r['_rr']))
    if r['_state'] == 'WAIT':
        return 'waiting on final payment (' + m(r.get('balance_due') or (r['_info'][0].get('amount') if r['_info'] else None)) + ')'
    return '<span class=ok>paid in full, reconciliation clean: close &amp; pay final commission</span>'
clr = ''.join(f"<tr><td>{jl(r)}</td><td class=n>{m(r.get('revenue'))}</td><td class=n>{pct(r.get('est_gp_pct'))} → {pct(r.get('act_gp_pct'))}</td><td>{stxt(r)}</td></tr>" for r in sorted(clear + wait + rwait, key=lambda r: (['CLEAR', 'WAIT', 'RECON'].index(r['_state']), r.get('rep') or '')))
errs = ''.join(f"<li>{nm(r)} — {E(r.get('summary') or 'could not check')}</li>" for r in err)

recon_t = ''
if rc_known:
    recon_t = (f"<h2>Reconciliation clean? Required before close: {len(rc_clean)} clean, {len(rc_dirty)} not clean, {len(rc_norun)} not run</h2>"
               "<p class=s>Clean means: every invoice is read and reviewed, no invoice line is left unmatched, every budgeted line has its cost posted, "
               "Crew tab pay equals labor posted, and nothing is hand-entered in EaveSide (all costs come from QuickBooks). This check can't see hand entries unless EaveSide shows them, so also look for \"Entered here\" on each job's Expenses tab. See the reconciliation procedure.</p>")
    if rc_dirty:
        recon_t += ("<table><tr><th>Job</th><th>Why it isn't clean</th></tr>"
                    + ''.join(f"<tr><td style='width:28%'>{jl(r)}</td><td>{E('; '.join(r['_rr']))}</td></tr>" for r in rc_dirty) + '</table>')
    if rc_norun:
        recon_t += (f"<p class=s><b>Reconciliation not run yet ({len(rc_norun)}): Tabitha, click Reconcile documents on each:</b> "
                    + E(', '.join(sorted((r.get('customer_name') or '').strip() + ' #' + str(r.get('job_number') or '') for r in rc_norun))) + '</p>')
low = sorted([r for r in rows if r.get('act_gp_pct') is not None and r['act_gp_pct'] < 34 and (r.get('revenue') or 0) > 0], key=lambda r: r['act_gp_pct'])
low_t = ('<h2>Under 34% margin: rep gets the guaranteed 4% unless you decide otherwise (' + str(len(low)) + ' jobs)</h2>'
         '<table><tr><th>Job</th><th class=n>Revenue</th><th class=n>Margin before commission</th><th class=n>4% commission</th></tr>'
         + ''.join(f"<tr><td>{jl(r)}</td><td class=n>{m(r.get('revenue'))}</td><td class=n>{pct(r.get('act_gp_pct'))}</td><td class=n>{m(r['_plan'])}</td></tr>" for r in low)
         + '</table>') if low else ''
doc = f"""<!DOCTYPE html><html><head><meta charset=utf-8><style>{CSS}</style></head><body>
<h1>Pre-close check: fix it before it closes</h1>
<div class=sub>Invoiced jobs in Ready to collect and Wrapping up · {TODAY:%b %-d, %Y} · for George &amp; Rick</div>
<div class=box><b>Rule:</b> closed jobs are never edited. Every adjustment (estimate, costs, receipts, labor, invoices, commission) is made <b>before</b> the job moves to closed and <b>before the rep's final commission is paid</b>. A job is clear only when nothing below is open for it <b>and final payment has been received</b>; final commission is never paid before that.<br>
<b>Commission plan</b> (% of revenue, by margin before commission): 40% → 10%; above 40 the extra is split 50/50 (42% → 11%); below 40 it drops point for point (37% → 7%) to 34% → 4%; under 34% the rep has a guaranteed 4% unless you decide to cut it. Payments made before close are treated as advances; the check flags commission booked or paid that differs from the plan. <b>The $400 self-gen bonus</b> is not a job cost and is not counted against the rep's commission: it is taken out of costs and added back to GP here, and never flagged.</div>
{tiles}
<table style='width:55%'><tr><th>Problem</th><th class=n>Jobs</th></tr>{cnt}</table>
<h2>Fix these first — biggest dollars at stake</h2>
<table><tr><th>Job</th><th>Biggest problems</th><th class=n>$ at stake</th></tr>{first_t}</table>
<p class=s>$ at stake adds up the dollar amounts on each open item; it is a size guide, not a loss figure.</p>
{owners}
<h2 class=pb>Job index — {len(fix)} jobs to fix</h2>
<table><tr><th>Job</th><th>Open problems</th><th class=n>GP est → actual</th><th class=n>$ at stake</th></tr>{blocks}</table>
{recon_t}
{low_t}
<h2>No fixes needed — {len(clear)} ready to close &amp; pay final commission, {len(wait)} waiting on final payment, {len(rwait)} waiting on a clean reconciliation</h2>
<table><tr><th>Job</th><th class=n>Revenue</th><th class=n>GP est → actual</th><th>Status</th></tr>{clr}</table>
<p class=s><b>Not checked yet — not invoiced ({len(waiting)} jobs):</b> costs may still be coming in; they'll be checked once invoiced. {E(', '.join(sorted(((r.get('customer_name') or '').strip() + ' (' + (r.get('rep') or 'no rep') + ')') for r in waiting)))}</p>
{f'<p class=s><b>Could not check:</b></p><ul class=s>{errs}</ul>' if err else ''}
<p class=s><b>Draft primary estimates ({sum(1 for r in rows if r['_draft'])} jobs, mostly carried over from AccuLynx):</b> the price matches the contract, so they aren't counted as fixes; mark the sold estimate as final when the job is closed out.</p>
{'' if rc_known else '<p class=s><b>Receipts:</b> reconciliation status was not pulled for this run, so missing receipts and miscoded supplier invoices could not be checked.</p>'}
<p class=s>Read-only check of EaveSide (financials, estimates, receipt reconciliation, crew pay, invoices, activity). Warranty jobs are checked for costs only. Balance due is shown for info; the job can't close until it's collected.</p>
</body></html>"""
open(D + f'Pre-Close-Check-{TODAY}.html', 'w').write(doc)

top = ''.join(f"<li><b>{nm(r)}</b> ({E(r.get('rep') or '')}): {E(', '.join(LABEL.get(c, c) for c in r['_codes']))}</li>" for r in fix[:8])
own_line = ' · '.join(f"{g}: {len(own[g])}" for g in [BK, OPS, 'Rep', 'Office'] if own.get(g))
email = f"""<div style="font-family:Arial,sans-serif;font-size:14px;color:#1d1d1f">
<p><b>Pre-close check — {TODAY:%a %b %-d}</b></p>
<p>{len(rows)} invoiced jobs are waiting to close ({len(waiting)} more aren't invoiced yet and weren't checked). <b>{len(fix)} need fixes</b> before they close and before final commission is paid; <b>{len(clear)} are clear</b> (paid in full, ready to close and pay final commission) and <b>{len(wait)}</b> have no fixes but are still waiting on final payment{f', and <b>{len(rwait)}</b> have no fixes but their reconciliation isn&#39;t clean' if rwait else ''}.</p>
{f'<p>Reconciliation clean on <b>{len(rc_clean)} of {len(rc_known)}</b> jobs ({len(rc_norun)} not run yet). A job only closes once its reconciliation is clean.</p>' if rc_known else ''}
<p>Open items by owner: {own_line or 'none'}.</p>
{f'<p>Jobs with the most to fix:</p><ul>{top}</ul>' if top else ''}
<p>Full list by owner and job is in the attached PDF.</p></div>"""
open(D + 'preclose_email.html', 'w').write(email)
print(json.dumps({'jobs': len(rows), 'not_invoiced': len(waiting), 'fix': len(fix), 'clear': len(clear), 'wait': len(wait), 'recon_wait': len(rwait), 'recon_clean': len(rc_clean), 'recon_not_clean': len(rc_dirty), 'recon_not_run': len(rc_norun), 'selfgen_jobs': sum(1 for r in rows if r['_sg']), 'error': len(err), 'by_code': code_n,
                  'by_owner': {g: len(v) for g, v in own.items()}, 'gp_gap': round(gap_d), 'by_rep': rep_n.most_common(8)}))
