# Roofing Force monthly Sales Rep Ranking.
# usage: python3 rank.py <data_dir> <AS_OF YYYY-MM-DD>
# Needs, in <data_dir>: rep_metrics.json and reps/manifest.json (from report.py run with the same AS_OF date),
# closed_ytd.json (list_sold_jobs date=installed payment=paid include_profit, Jan 1 of AS_OF's year -> AS_OF),
# optional rank_notes.json {"<rep short name>": "why text"}.
# Writes Rep-Ranking-<AS_OF>.html (render with pdf.js).
import json, os, sys, html, collections, datetime as dt
E = html.escape
D = os.path.join(sys.argv[1], '')
AS_OF = dt.date.fromisoformat(sys.argv[2])

EXCLUDE = {'Adrianna Davis'}                      # George: remove from ranking
UNRANKED_MANAGERS = {'Solomon Grant': 'Fort Smith manager; few personal sales'}
CONTEXT = {'Dusty Ericksen': 'Last year included a large storm, so the drop from last year is not a performance signal.'}

def short(n):
    n = (n or '').replace('@roofingforce.com', '').replace('Bryan bGuerra', 'Bryan Guerra')
    return ' '.join(w if (w[:1].isupper() and not w.isupper()) or w.endswith('.') else w.capitalize() for w in n.split())

m = json.load(open(D + 'rep_metrics.json'))
office = {x['rep']: x['office'] for x in json.load(open(D + 'reps/manifest.json'))}
notes = json.load(open(D + 'rank_notes.json')) if os.path.exists(D + 'rank_notes.json') else {}

# closed-job margin, year to date: actual costs only; a job with costs but no invoice recorded is left out
closed = json.load(open(D + 'closed_ytd.json'))
def no_inv(c): return (c.get('gross_profit') or 0) < 0 and not c.get('margin_pct') and not c.get('commission_projected')
M = collections.defaultdict(lambda: [0, 0.0, 0.0, 0.0]); left_out = []
for c in closed:
    if c.get('cost_basis') != 'actual' or c.get('profit_missing'): continue
    if not c.get('rep'): continue
    if no_inv(c): left_out.append(c); continue
    rv = c.get('net_revenue') or c.get('contract_amount') or 0
    if not rv: continue
    k = short(c['rep']); M[k][0] += 1; M[k][1] += rv; M[k][2] += c.get('gross_profit') or 0; M[k][3] += c.get('gross_profit_after_commission') or 0
tr = sum(v[1] for v in M.values()); tg = sum(v[2] for v in M.values()); tc = sum(v[3] for v in M.values())

R = []
for raw, x in m.items():
    n = short(raw)
    if n not in office or n in EXCLUDE: continue
    g = lambda k: float(x.get(k, 0) or 0)
    v = M.get(n)
    R.append(dict(n=n, o=office[n], ytd=g('Year to date'), ly=g('Year to date_ly'), mtd=g('Month to date'), ran=g('ran'), won=g('won'),
                  open=g('open'), fail=g('ns_none') + g('ns_over') + g('ns_nodate'), ar30=g('ar_30$'), props=g('props$'),
                  lkn=g('lk_n'), lks=g('lk_slip'), lkl=g('lk_leak'), lke=g('lk_egp'), lka=g('lk_agp'), lkr=g('lk_rev'), cn=v[0] if v else 0, crev=v[1] if v else 0, cm=100 * v[2] / v[1] if v and v[1] else None, cmc=100 * v[3] / v[1] if v and v[1] else None))
ytds = [x['ytd'] for x in R if x['n'] not in UNRANKED_MANAGERS]
def pct(v): return sum(1 for a in ytds if a <= v) / len(ytds)
for x in R:
    cr = x['won'] / x['ran'] if x['ran'] >= 5 else None
    crs = min(cr / 0.6, 1) if cr is not None else 0.25
    ms = max(0, min((x['cmc'] / 100 - 0.10) / 0.25, 1)) if x['cmc'] is not None and x['crev'] > 30000 else 0.5
    hyg = 1 - x['fail'] / x['open'] if x['open'] else 0.5
    col = max(0, 1 - (x['ar30'] / x['ytd']) / 0.05) if x['ytd'] else (1 if not x['ar30'] else 0)
    x['score'] = round(100 * (0.40 * pct(x['ytd']) + 0.20 * crs + 0.20 * ms + 0.10 * hyg + 0.10 * col))
    x['cr'] = cr
ranked = sorted([x for x in R if x['n'] not in UNRANKED_MANAGERS and x['ytd'] >= 20000], key=lambda x: -x['score'])
low = sorted([x for x in R if x['n'] not in UNRANKED_MANAGERS and x['ytd'] < 20000], key=lambda x: -x['score'])
mgr = [x for x in R if x['n'] in UNRANKED_MANAGERS]
team_cr = sum(x['won'] for x in R) / max(1, sum(x['ran'] for x in R))

def auto_why(x):
    p = []
    if x['cr'] is not None and x['cr'] >= team_cr + 0.10: p.append(f'strong closer ({round(100*x["cr"])}%)')
    if x['cr'] is not None and x['ran'] >= 10 and x['cr'] <= team_cr - 0.10: p.append(f'low close rate ({round(100*x["cr"])}%)')
    if x['cm'] is not None and x['crev'] > 30000:
        if x['cmc'] >= 32: p.append(f'high margin ({x["cm"]:.0f}% / {x["cmc"]:.0f}%)')
        elif x['cmc'] < 24: p.append(f'low margin ({x["cm"]:.0f}% / {x["cmc"]:.0f}%)')
    if x['open'] >= 5 and x['fail'] / x['open'] >= 0.6: p.append(f'{int(x["fail"])} of {int(x["open"])} leads missing a next step')
    if x['open'] >= 3 and x['fail'] / x['open'] <= 0.15: p.append('clean pipeline')
    if x['lks']: p.append(f'{int(x["lks"])} of {int(x["lkn"])} closed jobs under estimated GP (−${x["lkl"]/1000:,.1f}K)')
    elif x['lkn'] >= 2: p.append('every closed job held its estimated GP')
    if x['ar30'] >= 15000: p.append(f'${x["ar30"]/1000:,.0f}K AR over 30 days')
    if x['props'] >= 150000: p.append(f'${x["props"]/1000:,.0f}K in open proposals')
    if x['ly'] > 50000 and x['ytd'] >= 1.3 * x['ly']: p.append(f'up {round(100*(x["ytd"]-x["ly"])/x["ly"])}% on last year')
    s = '; '.join(p)
    return (s[:1].upper() + s[1:] + '.') if s else ''

def row(i, x, prefix=''):
    cr = f"{round(100*x['won']/x['ran'])}% ({int(x['won'])}/{int(x['ran'])})" if x['ran'] >= 5 else ('low vol' if x['ran'] else '—')
    mg = f"{x['cm']:.0f}% / {x['cmc']:.0f}%" if x['cm'] is not None else '—'
    chg = f" ({'+' if x['ytd'] >= x['ly'] else ''}{round(100*(x['ytd']-x['ly'])/x['ly'])}%)" if x['ly'] > 50000 and abs(x['ytd'] - x['ly']) / x['ly'] < 3 else ''
    fl = f"{int(x['fail'])}/{int(x['open'])}" if x['open'] else '—'
    lk = (f"<span style='color:#b00020'>−${x['lkl']/1000:,.1f}K</span><div class=s>{int(x['lks'])}/{int(x['lkn'])} jobs · {100*x['lke']/x['lkr']:.0f}%→{100*x['lka']/x['lkr']:.0f}%</div>" if x['lks'] else ("<span style='color:#1b7f3b'>held</span>" if x['lkn'] else '—'))
    why = notes.get(x['n']) or auto_why(x)
    if x['n'] in CONTEXT: why = (why + ' ' if why else '') + CONTEXT[x['n']]
    why = prefix + why
    top = ' class="top"' if i and i <= 5 else ''
    return (f"<tr{top}><td class=n>{i or ''}</td><td><b>{E(x['n'])}</b><div class=s>{E(x['o'])}</div></td><td class=n>{x['score']}</td>"
            f"<td class=n>${x['ytd']/1000:,.0f}K{chg}</td><td class=n>{cr}</td><td class=n>{mg}<div class=s>{x['cn']} jobs</div></td><td class=n>{lk}</td><td class=n>{fl}</td>"
            f"<td class=n>{'$%dK' % round(x['ar30']/1000) if x['ar30'] else '—'}</td><td>{E(why)}</td></tr>")

rows = ''.join(row(i, x) for i, x in enumerate(ranked, 1))
mrows = ''.join(row(None, x, UNRANKED_MANAGERS[x['n']] + '. ') for x in mgr)
period = AS_OF.strftime('%B %Y')
H = ('<tr><th>#</th><th>Rep</th><th class=n>Score</th><th class=n>YTD sales (vs LY)</th><th class=n>Close rate (90d)</th>'
     '<th class=n>Margin closed YTD<br>(pre / post comm.)</th><th class=n>GP vs estimate<br>(closed, 90d)</th><th class=n>Leads failing</th><th class=n>AR 30+</th><th>Why</th></tr>')
doc = f'''<!DOCTYPE html><html><head><meta charset="utf-8"><style>
body{{font-family:Helvetica,Arial,sans-serif;font-size:9.5px;color:#1d1d1f}} h1{{font-size:19px;margin:0}} .sub{{color:#666;margin:2px 0 8px}}
table{{border-collapse:collapse;width:100%}} th{{background:#eef1f6;text-align:left;font-size:8.5px;padding:4px;border-bottom:1.5px solid #888}}
td{{padding:4px;border-bottom:1px solid #e4e4e4;vertical-align:top}} .n{{text-align:right;white-space:nowrap}} .s{{color:#777;font-size:8px}}
tr.top td{{background:#eef8f0}} tr{{page-break-inside:avoid}} .box{{border-left:4px solid #0b3d91;background:#f5f7fb;padding:6px 10px;margin:8px 0}} h2{{font-size:13px;color:#0b3d91;margin:12px 0 4px}}
</style></head><body>
<h1>Roofing Force — Sales Rep Ranking, {period}</h1><div class="sub">EaveSide data through {AS_OF.strftime("%B %-d, %Y")} · sales reps and selling managers</div>
<div class="box"><b>Score (out of 100):</b> sales year to date (40%, ranked against the other reps) · close rate on appointments run in the last 90 days (20%) · margin after commission on <b>closed jobs this year</b> (20%: installed, paid in full, actual costs) · pipeline discipline, meaning leads with a dated next step (10%) · collections, meaning AR over 30 days compared with sales (10%). Company margin on {sum(v[0] for v in M.values())} closed jobs this year: <b>{100*tg/tr:.0f}% before commission, {100*tc/tr:.0f}% after</b>.</div>
<table>{H}{rows}</table>
{('<h2>Office managers (not ranked)</h2><table>' + H + mrows + '</table>') if mgr else ''}
<p><b>New or barely selling (under $20K this year, not ranked):</b> {E(", ".join(x["n"] for x in low)) or "none"}.</p>
<h2>Notes</h2><ul>
<li>GP vs estimate = gross profit each closed job (installed and paid in the last 90 days) actually made, compared with its EaveSide estimate budget. Any job under its estimate is counted as a leak; details are in the weekly Sales Manager Report. Shown for coaching; not part of the score.</li>
<li>Removed from the ranking: {E(", ".join(sorted(EXCLUDE)))}.</li>
<li>{len(left_out)} closed job(s) have costs but no invoice or payment recorded in EaveSide, so they are left out of margin: {E(", ".join(f"{c.get('customer_name')} ({short(c['rep'])})" for c in left_out)) or "none"}.</li>
</ul></body></html>'''
open(D + f'Rep-Ranking-{AS_OF}.html', 'w').write(doc)
print('ranked', len(ranked), 'managers', len(mgr), 'low', len(low), 'top5', [x['n'] for x in ranked[:5]])
