# Roofing Force daily appointment follow-up check.
# usage: python3 appt_check.py <data_dir> <TODAY YYYY-MM-DD>
# Reads <data_dir>/appts_day.json: one row per customer appointment in the window (see PULLS.md, "Daily appointment check"):
#   {job_id, customer_name, city, appt_date, appt_time, appt_title, rep, status_label,
#    has_note_after, has_photo_after, has_estimate, next_step: {title, due} | null, errors}
# Writes Appt-Check-<TODAY>.html (PDF via pdf.js) and appt_email.html (short email body), prints a summary.
import json, os, sys, html, datetime as dt, collections
E = html.escape
D = os.path.join(sys.argv[1], '')
TODAY = dt.date.fromisoformat(sys.argv[2])
LINK = 'https://app.eaveside.com/jobs/'
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# sales team + offices: same lists as report.py
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'report.py')).read()
ns = {}
exec(src[src.index('SALES = ['):src.index("OFFICES = [")], ns)
SALES_SET, OFFMAP = set(ns['SALES']), ns['OFFMAP']
def short(n):
    n = (n or '').replace('@roofingforce.com', '').replace('Bryan bGuerra', 'Bryan Guerra')
    return ' '.join(w if (w[:1].isupper() and not w.isupper()) or w.endswith('.') else w.capitalize() for w in n.split())

rows = json.load(open(D + 'appts_day.json'))
rows = [a for a in rows if a.get('rep') in SALES_SET and 'test' not in (a.get('customer_name') or '').lower() and 'ricky bobby' not in (a.get('customer_name') or '').lower()]
for a in rows:
    ns_ = a.get('next_step') or {}
    due = (ns_.get('due') or '')[:10]
    a['_ns'] = 'NONE' if not ns_ else ('NO DATE' if not due else ('OVERDUE' if due < str(TODAY) else 'OK'))
    a['_prob'] = [p for p, bad in [('No notes', not a.get('has_note_after')), ('No photos', not a.get('has_photo_after')),
                                    ('No estimate', not a.get('has_estimate')), ({'NONE': 'No next step', 'NO DATE': 'Next step has no date', 'OVERDUE': 'Next step overdue'}.get(a['_ns'], ''), a['_ns'] != 'OK')] if bad]
    a['_bad'] = bool({'No notes', 'No photos'} & set(a['_prob'])) or a['_ns'] != 'OK'
    a['_office'] = OFFMAP.get(a['rep'], 'Office?')
bad = [a for a in rows if a['_bad']]
ok = [a for a in rows if not a['_bad']]
days = sorted({a.get('appt_date') for a in rows if a.get('appt_date')})
span = (dt.date.fromisoformat(days[0]).strftime('%a %-m/%-d') + (' – ' + dt.date.fromisoformat(days[-1]).strftime('%a %-m/%-d') if len(days) > 1 else '')) if days else (TODAY - dt.timedelta(days=1)).strftime('%a %-m/%-d')

def yn(v): return '<span class="g">✔</span>' if v else '<span class="r">✖</span>'
def tr(a):
    ns_ = a.get('next_step') or {}
    nsc = {'OK': '', 'OVERDUE': 'r', 'NONE': 'r', 'NO DATE': 'a'}[a['_ns']]
    nst = (E(ns_.get('title') or '') + (f" · due {(ns_.get('due') or '')[:10]}" if ns_.get('due') else '')) if ns_ else 'none'
    return (f'<tr><td><b>{E(short(a["rep"]))}</b><div class="s">{E(a["_office"])}</div></td><td><a href="{LINK}{a["job_id"]}">{E((a.get("customer_name") or "").strip())}</a><div class="s">{E(a.get("city") or "")}</div></td>'
            f'<td>{E(a.get("appt_date") or "")} {E(a.get("appt_time") or "")}<div class="s">{E((a.get("appt_title") or "")[:40])}</div></td>'
            f'<td class="c">{yn(a.get("has_note_after"))}</td><td class="c">{yn(a.get("has_photo_after"))}</td><td class="c">{yn(a.get("has_estimate"))}</td>'
            f'<td class="{nsc}">{nst}</td></tr>')
H = '<tr><th>Rep</th><th>Customer</th><th>Appointment</th><th>Notes</th><th>Photos</th><th>Estimate</th><th>Next step</th></tr>'
key = lambda a: (list(OFFMAP.values()).index(a['_office']) if a['_office'] in OFFMAP.values() else 99, short(a['rep']), a.get('appt_time') or '')
by_rep = collections.Counter(short(a['rep']) for a in bad)
CSS = '''body{font-family:Helvetica,Arial,sans-serif;font-size:10px;color:#1d1d1f} h1{font-size:18px;margin:0} .sub{color:#666;margin:2px 0 8px}
table{border-collapse:collapse;width:100%;margin-bottom:10px} th{background:#eef1f6;text-align:left;font-size:9px;padding:4px;border-bottom:1.5px solid #888}
td{padding:4px;border-bottom:1px solid #e4e4e4;vertical-align:top} .s{color:#777;font-size:8.5px} .c{text-align:center} .g{color:#1b7a2d;font-weight:bold} .r{color:#c00;font-weight:bold} .a{color:#c25e00;font-weight:bold}
h2{font-size:13px;color:#0b3d91;margin:12px 0 4px} tr{page-break-inside:avoid}'''
summary = (f'<p><b>{len(rows)} customer appointment(s)</b> on {E(span)}. <b class="r">{len(bad)} need follow-up</b> (no notes, no photos, or no current next step). '
           + (('By rep: ' + ', '.join(f'{E(k)} {v}' for k, v in by_rep.most_common()) + '.') if bad else 'Every appointment was updated.') + '</p>')
doc = (f'<!DOCTYPE html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>'
       f'<h1>Appointment follow-up — {E(span)}</h1><div class="sub">Sales team only · from EaveSide · {TODAY.strftime("%A %B %-d, %Y")}</div>{summary}'
       + (f'<h2>Needs follow-up ({len(bad)})</h2><table>{H}' + ''.join(tr(a) for a in sorted(bad, key=key)) + '</table>' if bad else '')
       + (f'<h2>Updated, with a dated next step ({len(ok)})</h2><table>{H}' + ''.join(tr(a) for a in sorted(ok, key=key)) + '</table>' if ok else '')
       + '<p class="s">Notes = a note, call, text, email or site visit logged by a person after the appointment started. Photos = a photo taken or uploaded after the appointment. '
         'Next step = the job\'s open EaveSide task; red when missing or overdue. Estimate is shown for reference.</p></body></html>')
open(D + f'Appt-Check-{TODAY}.html', 'w').write(doc)
# short email body: the problems table only (inline styles survive email clients better than <style>)
email = (f'<p>George &amp; Rick, appointments from {E(span)}: <b>{len(rows)}</b> total, <b style="color:#c00">{len(bad)} need follow-up</b>.</p>'
         + (('<p>' + ', '.join(f'{E(k)}: {v}' for k, v in by_rep.most_common()) + '</p><ul>' + ''.join(
             f'<li><b>{E(short(a["rep"]))}</b>: <a href="{LINK}{a["job_id"]}">{E((a.get("customer_name") or "").strip())}</a> ({E(a.get("appt_date") or "")} {E(a.get("appt_time") or "")}): {E(", ".join(a["_prob"]))}</li>'
             for a in sorted(bad, key=key)) + '</ul>') if bad else '<p>Every appointment has notes, photos and a dated next step.</p>')
         + '<p style="color:#666;font-size:12px">The full list, including appointments that were updated, is in the attached PDF.</p>')
open(D + 'appt_email.html', 'w').write(email)
print('appointments', len(rows), 'need follow-up', len(bad), dict(by_rep))
