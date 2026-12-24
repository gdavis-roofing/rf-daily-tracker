#!/usr/bin/env python3
"""Weekly Financials page for the Monday owners' report (George and Rick).

Input: a JSON file (see FINANCIALS_BRIEF.md) built read-only from QuickBooks
and EaveSide. Output: one HTML page (render to PDF with pdf.js).

usage: financials.py data.json out.html
"""
import json, sys, html


def m(v, k=False):
    if v is None:
        return '—'
    s = '-' if v < 0 else ''
    v = abs(v)
    if k and v >= 1000:
        return f'{s}${v/1000:,.1f}K'
    return f'{s}${v:,.0f}'


def esc(x):
    return html.escape(str(x if x is not None else ''))


def build(d):
    c = d['cash']; cards = d['cards']; ap = d['ap']; out = d['out']; rtc = d['rtc']
    wip = d.get('wip', [])
    jami = d.get('last_report', {})

    cash_total = c['checking_sweep_total']
    card_total = sum(x['bal'] for x in cards)

    # money out, next 2 weeks
    out_rows = out['rows']
    out_total = sum(r['amt'] for r in out_rows if r.get('amt'))

    # money in
    wip_left = [w for w in wip if (w.get('left_to_bill') or 0) > 0 or (w.get('balance_due') or 0) > 0]
    wrap = [w for w in wip_left if w.get('stage') == 'Wrapping up']
    prod = [w for w in wip_left if w.get('stage') != 'Wrapping up']
    def owed(w):
        return (w.get('left_to_bill') or 0) + (w.get('balance_due') or 0)
    wrap_t = sum(owed(w) for w in wrap)
    prod_t = sum(owed(w) for w in prod)
    b = rtc['buckets']
    likely = b['<=30'][1] + b['31-60'][1] + wrap_t

    # position
    cash_in_hand = cash_total + c.get('undeposited', 0)
    after_out = cash_in_hand - out_total
    after_in = after_out + likely

    def tr(cells, cls=''):
        return f'<tr class="{cls}">' + ''.join(cells) + '</tr>'

    def td(x, num=False, cls=''):
        return f'<td class="{"n " if num else ""}{cls}">{x}</td>'

    cmp_rows = []
    for label, now, then in [
        ('Bank (checking + sweep)', cash_total, jami.get('bank')),
        ('AMEX', next((x['bal'] for x in cards if 'AMEX' in x['name']), None), jami.get('amex')),
        ('ABC – due now', ap['abc']['due_now'], jami.get('abc_due')),
        ('ABC – total balance', ap['abc']['net'], jami.get('abc_total')),
        ('QXO – due now', ap['qxo']['due_now'], jami.get('qxo_due')),
        ('QXO – total balance', ap['qxo']['net'], jami.get('qxo_total')),
    ]:
        cmp_rows.append(tr([td(label), td(m(now), True), td(m(then), True)]))

    top = rtc['top']
    top_rows = ''.join(tr([td(esc(t['job'])), td(esc(t['customer'][:20])), td(esc(t['rep'])),
                            td('Ins' if t['ins'] else 'Retail'), td(t['days'] if t['days'] is not None else '—', True),
                            td(m(t['bal']), True)]) for t in top[:7])

    wip_rows = ''.join(tr([td(esc(w['job'])), td(esc(w['customer'][:20])), td('Wrap-up' if w.get('stage')=='Wrapping up' else 'Prod'),
                            td(m(w.get('contract')), True), td(m(w.get('collected')), True),
                            td(m(owed(w)), True)]) for w in sorted(wip_left, key=lambda w: -owed(w)))

    out_html = ''.join(tr([td(esc(r['what'])), td(esc(r['when'])), td(m(r['amt']) if r.get('amt') is not None else 'unknown', True)]) for r in out_rows)

    notes = ''.join(f'<li>{n}</li>' for n in d.get('notes', []))

    bk = rtc['buckets']
    bucket_html = ''.join(tr([td(k), td(bk[k][0], True), td(m(bk[k][1]), True)]) for k in ['<=30', '31-60', '61-90', '>90', 'unknown'])

    return f'''<!DOCTYPE html><html><head><meta charset="utf-8"><title>Weekly Financials</title>
<style>
@page {{ size: letter; margin: 0.3in; }}
body {{ font-family: -apple-system, Segoe UI, Helvetica, Arial, sans-serif; font-size: 7.6pt; color:#1d2330; margin:0; }}
h1 {{ font-size: 15pt; margin:0 0 2px; }}
.sub {{ color:#5b6475; margin-bottom:8px; }}
.tiles {{ display:grid; grid-template-columns: repeat(5,1fr); gap:6px; margin-bottom:8px; }}
.tile {{ border:1px solid #d9dee7; border-radius:6px; padding:6px 8px; }}
.tile .v {{ font-size:13pt; font-weight:700; }}
.tile .l {{ color:#5b6475; font-size:7.6pt; }}
.grid {{ display:grid; grid-template-columns: 1fr 1fr; gap:10px; }}
h2 {{ font-size:9pt; margin:5px 0 2px; border-bottom:2px solid #1d2330; padding-bottom:2px; }}
table {{ width:100%; border-collapse:collapse; }}
td, th {{ padding:1.5px 3px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; max-width:1.6in; border-bottom:1px solid #eceff4; vertical-align:top; }}
th {{ text-align:left; color:#5b6475; font-weight:600; font-size:7.6pt; }}
.n {{ text-align:right; white-space:nowrap; }}
tr.t td {{ font-weight:700; border-top:1px solid #1d2330; }}
.neg {{ color:#b42318; }}
ul {{ margin:2px 0 0 14px; padding:0; }} li {{ margin-bottom:1px; }} ul li, .muted {{ white-space:normal; }}
.muted {{ color:#5b6475; }}
</style></head><body>
<h1>Weekly Financials</h1>
<div class="sub">Roofing Force · as of {esc(d['as_of'])} · QuickBooks (cash, cards, bills) + EaveSide (jobs to collect). Read-only pull.</div>
<div class="tiles">
 <div class="tile"><div class="v">{m(cash_total, True)}</div><div class="l">Bank: checking + sweep (one balance)</div></div>
 <div class="tile"><div class="v">{m(card_total, True)}</div><div class="l">Credit cards owed (AMEX {m(cards[0]['bal'], True)})</div></div>
 <div class="tile"><div class="v">{m(out_total, True)}</div><div class="l">Known bills &amp; payroll due by {esc(out['through'])}</div></div>
 <div class="tile"><div class="v">{m(likely, True)}</div><div class="l">Likely to collect in ~30 days</div></div>
 <div class="tile"><div class="v{' neg' if after_out < 0 else ''}">{m(after_out, True)}</div><div class="l">Cash left after bills due by {esc(out['through'])} (before collections)</div></div>
</div>
<div class="grid">
<div>
 <h2>Cash &amp; cards (QuickBooks)</h2>
 <table>
  {tr([td('Arvest Sweep Checking (3923)'), td(m(c['sweep']), True)])}
  {tr([td('Checking (6669)'), td(m(c['checking']), True)])}
  {tr([td('Bank total (counted once)'), td(m(cash_total), True)], 't')}
  {tr([td('Undeposited funds (received, not yet deposited)'), td(m(c.get('undeposited')), True)])}
  {''.join(tr([td(esc(x['name'])), td(m(x['bal']), True)]) for x in cards)}
  {tr([td('Cards total owed'), td(m(card_total), True)], 't')}
 </table>
 <h2>Vendors we owe</h2>
 <table><tr><th>Vendor</th><th class="n">Due by 12/31</th><th class="n">Due later</th><th class="n">Credits</th><th class="n">Net balance</th></tr>
  {tr([td('ABC Supply'), td(m(ap['abc']['due_now']), True), td(m(ap['abc']['later']), True), td(m(ap['abc']['credits']), True), td(m(ap['abc']['net']), True)])}
  {tr([td('QXO'), td(m(ap['qxo']['due_now']), True), td(m(ap['qxo']['later']), True), td(m(ap['qxo']['credits']), True), td(m(ap['qxo']['net']), True)])}
  {''.join(tr([td(esc(v['name'])), td(m(v.get('due_now')), True), td(m(v.get('later')), True), td(m(v.get('credits')), True), td(m(v['net']), True)]) for v in ap.get('others', []))}
  {tr([td('All vendors (A/P)'), td(''), td(''), td(''), td(m(ap['total']), True)], 't')}
 </table>
 <div class="muted">{esc(ap['abc'].get('note', ''))}</div>
 <h2>Money going out through {esc(out['through'])}</h2>
 <table><tr><th>What</th><th>When</th><th class="n">Amount</th></tr>{out_html}
  {tr([td('Total known'), td(''), td(m(out_total), True)], 't')}</table>
 <h2>Compared with Jami's last report</h2>
 <table><tr><th></th><th class="n">Now (QB)</th><th class="n">Jami's figure</th></tr>{''.join(cmp_rows)}</table>
</div>
<div>
 <h2>Money coming in: Ready to collect (EaveSide)</h2>
 <table><tr><th>Time in Invoicing</th><th class="n">Jobs</th><th class="n">Balance due</th></tr>{bucket_html}
  {tr([td('Total open balance'), td(rtc['count'], True), td(m(rtc['total']), True)], 't')}</table>
 <div class="muted">Insurance jobs: {m(rtc['ins_total'])} of it ({rtc['ins_count']} jobs), often waiting on the carrier. "unknown" = jobs moved before EaveSide tracked time in stage.</div>
 <h2>Largest balances to collect</h2>
 <table><tr><th>Job</th><th>Customer</th><th>Rep</th><th>Type</th><th class="n">Days</th><th class="n">Balance</th></tr>{top_rows}</table>
 <h2>Jobs finishing: still to bill or collect</h2>
 <table><tr><th>Job</th><th>Customer</th><th>Stage</th><th class="n">Contract</th><th class="n">Collected</th><th class="n">Still owed</th></tr>{wip_rows}
  {tr([td('Wrapping up'), td(''), td(''), td(''), td(''), td(m(wrap_t), True)], 't')}
  {tr([td('In production'), td(''), td(''), td(''), td(''), td(m(prod_t), True)], 't')}</table>
 <h2>My read</h2>
 <table>
  {tr([td('Bank + undeposited'), td(m(cash_in_hand), True)])}
  {tr([td(f'Less known bills &amp; payroll due by {esc(out["through"])}'), td(m(-out_total), True)])}
  {tr([td('Plus likely collections (Invoicing ≤60 days + wrapping-up jobs)'), td(m(likely), True)])}
  {tr([td('Estimated cash after two weeks'), td(m(after_in), True)], 't')}
 </table>
 </div></div>
<h2>Notes &amp; checks for Tabitha</h2><ul style="columns:2;column-gap:16px">{notes}</ul>
</body></html>'''


if __name__ == '__main__':
    d = json.load(open(sys.argv[1]))
    open(sys.argv[2], 'w').write(build(d))
