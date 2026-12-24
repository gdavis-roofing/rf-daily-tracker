#!/usr/bin/env python3
"""Weekly Financials page for the Monday report. Simple one-page view.

Input: data JSON (see financials_sample_*.json), built read-only from
QuickBooks (cash, cards, bills) and EaveSide (jobs to collect).
usage: financials.py data.json out.html
"""
import json, sys, html

GREEN, RED, AMBER, BLUE, INK, GREY = '#1a7f4b', '#c0392b', '#d98a00', '#1f5fa8', '#1d2330', '#6b7280'


def m(v, k=False):
    if v is None:
        return '—'
    s = '-' if v < 0 else ''
    v = abs(v)
    if k:
        return f'{s}${v/1000:,.0f}K' if v >= 1000 else f'{s}${v:,.0f}'
    return f'{s}${v:,.0f}'


def esc(x):
    return html.escape(str(x if x is not None else ''))


def build(d):
    c, cards, ap, out, rtc = d['cash'], d['cards'], d['ap'], d['out'], d['rtc']
    wip = d.get('wip', [])
    bank = c['checking_sweep_total'] + c.get('undeposited', 0)
    card_total = sum(x['bal'] for x in cards)
    out_total = sum(r['amt'] for r in out['rows'] if r.get('amt'))

    owed = lambda w: (w.get('left_to_bill') or 0) + (w.get('balance_due') or 0)
    wrap = sorted([w for w in wip if w.get('stage') == 'Wrapping up' and owed(w) > 0], key=lambda w: -owed(w))
    prod = sorted([w for w in wip if w.get('stage') != 'Wrapping up' and owed(w) > 0], key=lambda w: -owed(w))
    wrap_t = sum(owed(w) for w in wrap)
    prod_t = sum(owed(w) for w in prod)
    b = rtc['buckets']
    soon = b['<=30'][1] + b['31-60'][1] + wrap_t
    after = bank - out_total + soon

    def tile(color, val, label, sub=''):
        return (f'<div class="tile" style="border-top:5px solid {color}"><div class="l">{label}</div>'
                f'<div class="v" style="color:{color}">{val}</div><div class="s">{sub}</div></div>')

    tiles = (tile(GREEN, m(bank, True), 'Cash in the bank', 'checking + sweep + undeposited')
             + tile(RED, m(out_total, True), f'Bills due by {esc(out["through"])}', 'ABC, bills, payroll, commissions, crews')
             + tile(BLUE, m(soon, True), 'Should collect in ~30 days', 'invoiced recently + jobs wrapping up')
             + tile(AMBER, m(card_total, True), 'Owed on credit cards', f'AMEX {m(cards[0]["bal"], True)}'))

    owe = [
        ('ABC Supply – due by 12/31', ap['abc']['due_now'], RED),
        ('ABC Supply – due in January', ap['abc']['later'], AMBER),
        ('QXO (due 1/25)', ap['qxo']['net'], AMBER),
    ] + [(r['what'], r['amt'], RED) for r in out['rows'][1:] if r.get('amt') is not None] \
      + [(x['name'], x['bal'], AMBER) for x in cards]
    owe_rows = ''.join(f'<tr><td><span class="dot" style="background:{col}"></span>{esc(n)}</td><td class="n">{m(v)}</td></tr>' for n, v, col in owe)

    order = [('<=30', 'Under 30 days', GREEN), ('31-60', '31–60 days', '#6cbf3c'), ('61-90', '61–90 days', AMBER),
             ('>90', 'Over 90 days', RED), ('unknown', 'Age unknown', '#9aa3af')]
    tot = rtc['total'] or 1
    bar = ''.join(f'<div style="width:{b[k][1]/tot*100:.1f}%;background:{col}"></div>' for k, _, col in order)
    legend = ''.join(f'<tr><td><span class="dot" style="background:{col}"></span>{lab}</td><td class="n">{b[k][0]} jobs</td><td class="n">{m(b[k][1])}</td></tr>' for k, lab, col in order)

    top = ''.join(f'<tr><td>{esc(t["customer"][:22])}</td><td>{esc(t["rep"])}</td><td class="n">{t["days"] if t["days"] is not None else "—"}</td><td class="n">{m(t["bal"])}</td></tr>' for t in rtc['top'][:4])
    wraps = ''.join(f'<tr><td>{esc(w["customer"][:22])}</td><td class="n">{m(owed(w))}</td></tr>' for w in wrap)
    prods = ''.join(f'<tr><td>{esc(w["customer"][:22])}</td><td class="n">{m(owed(w))}</td></tr>' for w in prod[:4])
    W_ = d.get('warranty')
    war = ''
    if W_:
        war = (f'<h2 style="border-left:5px solid {RED}">Spent on warranty</h2><table><tr><th></th><th class="n">Jobs closed</th><th class="n">Cost</th></tr>'
               + ''.join(f'<tr><td>{lbl}</td><td class="n">{W_[k]["n"]}</td><td class="n" style="color:{RED};font-weight:700">{m(W_[k]["amt"])}</td></tr>' for k, lbl in [('week', 'This week'), ('mtd', 'Month to date'), ('ytd', 'Year to date')])
               + '</table>'
               + ('<table style="margin-top:4px"><tr><th>Closed this week – review</th><th>Rep</th><th class="n">Cost</th></tr>'
                  + ''.join(f'<tr><td>{esc(j["customer"])} <span style="color:#6b7280;font-size:7.8pt">{esc(j["job"] or "")} · {int(j["closed"][5:7])}/{int(j["closed"][8:])}</span></td><td>{esc(j["rep"] or "")}</td><td class="n">{m(j["amt"])}</td></tr>' for j in W_.get('week_jobs', [])[:6])
                  + (f'<tr><td colspan="3" style="color:#6b7280">+ {len(W_["week_jobs"])-6} more (full list in the email)</td></tr>' if len(W_['week_jobs']) > 6 else '')
                  + '</table>' if W_.get('week_jobs') else '<div style="color:#6b7280;font-size:8pt">No warranty jobs closed this week.</div>'))
    checks = ''.join(f'<li>{n}</li>' for n in d.get('checks', []))

    return f'''<!DOCTYPE html><html><head><meta charset="utf-8"><title>Weekly Financials</title>
<style>
body {{ font-family: -apple-system, Segoe UI, Helvetica, Arial, sans-serif; font-size:9.2pt; color:{INK}; margin:0; }}
.hdr {{ background:{INK}; color:#fff; padding:10px 14px; border-radius:8px; display:flex; justify-content:space-between; align-items:baseline; }}
.hdr h1 {{ margin:0; font-size:17pt; }} .hdr span {{ color:#c9d1dc; }}
.tiles {{ display:grid; grid-template-columns:repeat(4,1fr); gap:8px; margin:10px 0; }}
.tile {{ background:#f7f8fa; border-radius:8px; padding:8px 10px; }}
.tile .l {{ font-weight:600; }} .tile .v {{ font-size:20pt; font-weight:800; margin:2px 0; }} .tile .s {{ color:{GREY}; font-size:7.8pt; }}
.grid {{ display:grid; grid-template-columns:1fr 1fr; gap:14px; }}
h2 {{ font-size:11pt; margin:10px 0 4px; padding-left:8px; }}
table {{ width:100%; border-collapse:collapse; }}
td, th {{ padding:2.5px 4px; border-bottom:1px solid #eceff4; }}
th {{ text-align:left; color:{GREY}; font-size:8pt; font-weight:600; }}
.n {{ text-align:right; white-space:nowrap; }}
tr.t td {{ font-weight:800; border-top:2px solid {INK}; border-bottom:none; }}
.dot {{ display:inline-block; width:9px; height:9px; border-radius:50%; margin-right:6px; }}
.bar {{ display:flex; height:16px; border-radius:8px; overflow:hidden; margin:4px 0 6px; }}
.outlook {{ display:flex; align-items:center; justify-content:space-between; gap:6px; background:#eef5ff; border:1px solid #cfe0f5; border-radius:8px; padding:10px 14px; margin-top:12px; font-size:10pt; }}
.outlook b {{ font-size:14pt; }} .op {{ color:{GREY}; font-size:14pt; }}
.check {{ background:#fff7e6; border-left:5px solid {AMBER}; border-radius:6px; padding:6px 12px; margin-top:10px; }}
.check ul {{ margin:2px 0 0 14px; padding:0; font-size:7.9pt; }} .check li {{ margin-bottom:1px; }}
</style></head><body>
<div class="hdr"><h1>Weekly Financials</h1><span>as of {esc(d['as_of'])} · QuickBooks + EaveSide</span></div>
<div class="tiles">{tiles}</div>
<div class="grid">
<div>
 <h2 style="border-left:5px solid {RED}">What we owe</h2>
 <table>{owe_rows}</table>
 <h2 style="border-left:5px solid {AMBER}">Jobs finishing – still to bill</h2>
 <table><tr><th>Wrapping up</th><th class="n">Still owed</th></tr>{wraps}
 <tr class="t"><td>Wrapping up total</td><td class="n">{m(wrap_t)}</td></tr></table>
 <table style="margin-top:6px"><tr><th>Biggest in production</th><th class="n">Still owed</th></tr>{prods}
 <tr class="t"><td>In production total ({len(prod)} jobs)</td><td class="n">{m(prod_t)}</td></tr></table>
</div>
<div>
 <h2 style="border-left:5px solid {BLUE}">Waiting to collect: {m(rtc['total'])} on {rtc['count']} jobs</h2>
 <div class="bar">{bar}</div>
 <table>{legend}</table>
 <h2 style="border-left:5px solid {BLUE}">Biggest balances to collect</h2>
 <table><tr><th>Customer</th><th>Rep</th><th class="n">Days</th><th class="n">Owed</th></tr>{top}</table>
{war}
<div class="check"><b>Check with Tabitha</b><ul>{checks}</ul></div>
</div></div>
<div class="outlook">
 <div>Cash now<br><b style="color:{GREEN}">{m(bank, True)}</b></div><div class="op">−</div>
 <div>Bills, payroll &amp; crews<br><b style="color:{RED}">{m(out_total, True)}</b></div><div class="op">+</div>
 <div>Likely collections<br><b style="color:{BLUE}">{m(soon, True)}</b></div><div class="op">=</div>
 <div>Cash in ~2 weeks<br><b style="color:{GREEN if after >= 0 else RED}">{m(after, True)}</b></div>
</div>
</body></html>'''


if __name__ == '__main__':
    d = json.load(open(sys.argv[1]))
    open(sys.argv[2], 'w').write(build(d))
