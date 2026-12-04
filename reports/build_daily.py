"""Build the Roofing Force daily email (HTML) from a pull folder.

usage: python3 build_daily.py <pull_dir> <report_date YYYY-MM-DD> <out.html>
Prints a JSON summary (subject, headline, push text) on stdout.
"""
import json
import sys
from datetime import date, datetime, time, timedelta

from rf_common import (CONTACT_OK_MIN, PLACEHOLDER_MAX, TZ, WAITING_FLAG_HOURS, booking_issues,
                       contact_stats, fmt_minutes, is_given, is_test, load, money, plural,
                       rev_numbers, to_local)

ORANGE, RED, GREEN, GREY, INK = "#E8641B", "#B42318", "#067647", "#667085", "#1D2939"
FONT = "font-family:Arial,Helvetica,sans-serif;"


def h2(t):
    return (f'<h2 style="{FONT}font-size:16px;color:{ORANGE};margin:22px 0 6px 0;'
            f'border-bottom:2px solid {ORANGE};padding-bottom:3px">{t}</h2>')


def p(t, color=INK, size=14):
    return f'<p style="{FONT}font-size:{size}px;color:{color};margin:4px 0;line-height:1.45">{t}</p>'


def table(head, rows, widths=None):
    th = "".join(f'<th style="{FONT}font-size:12px;text-align:left;background:#F2F4F7;color:{GREY};'
                 f'padding:5px 7px;border-bottom:1px solid #D0D5DD">{h}</th>' for h in head)
    body = ""
    for r in rows:
        body += "<tr>" + "".join(f'<td style="{FONT}font-size:13px;color:{INK};padding:5px 7px;'
                                 f'border-bottom:1px solid #EAECF0;vertical-align:top">{c}</td>' for c in r) + "</tr>"
    return f'<table cellpadding="0" cellspacing="0" style="border-collapse:collapse;width:100%;margin:4px 0 8px 0">' \
           f'<tr>{th}</tr>{body}</table>'


def tile(label, value, sub="", color=INK):
    return (f'<td style="padding:8px 10px;background:#F9FAFB;border:1px solid #EAECF0;width:25%;vertical-align:top">'
            f'<div style="{FONT}font-size:11px;color:{GREY};text-transform:uppercase">{label}</div>'
            f'<div style="{FONT}font-size:20px;font-weight:bold;color:{color}">{value}</div>'
            f'<div style="{FONT}font-size:11px;color:{GREY}">{sub}</div></td>')


def bad(t):
    return f'<span style="color:{RED};font-weight:bold">{t}</span>'


def good(t):
    return f'<span style="color:{GREEN};font-weight:bold">{t}</span>'


def build(pull, report_date):
    today = date.fromisoformat(report_date)
    yday = today - timedelta(days=1 if today.weekday() != 0 else 3)   # Monday looks back to Friday
    yname = "Friday" if today.weekday() == 0 else "yesterday"
    ylabel = f"{yname} ({yday.strftime('%a %-m/%-d')})"
    notes, push = [], []

    rv = rev_numbers(load(pull, "rev_yesterday.json"))
    v = lambda k: (rv.get(k) or (None, None))[0]
    ar = load(pull, "ar_aging.json") or {}
    s = ar.get("summary", {})
    inv = [i for b in (ar.get("invoices") or {}).values() for i in b]
    real = [i for i in inv if i["total"] > PLACEHOLDER_MAX]
    owed = sum(i["balance_due"] for i in real)
    past = sum(i["balance_due"] for i in real if i.get("days_past_due", 0) > 0)
    d90 = sum(i["balance_due"] for i in ar.get("invoices", {}).get("days_90_plus", []) if i["total"] > PLACEHOLDER_MAX)
    past_pct = past / owed * 100 if owed else 0
    cash = v("cash_collected")

    # ---- appointments / booking
    appt = load(pull, "appt_check.json") or {}
    cal = load(pull, "cal_today.json") or {}
    cust_today, today_issues = booking_issues(cal.get("items", []))

    # ---- leads
    leads = [j for j in (load(pull, "leads_recent.json") or {}).get("jobs", []) if not is_test(j)]
    for j in leads:
        j["_local"] = to_local(j["created_at"])
    y_leads = [j for j in leads if j["_local"].date() == yday or (today.weekday() == 0 and yday <= j["_local"].date() < today)]
    y_given = [j for j in y_leads if is_given(j)]
    y_stats = contact_stats(y_given)
    now = datetime.combine(today, time(6, 30), TZ)   # the report's "as of" moment
    waiting = [j for j in leads if is_given(j) and j.get("first_contact_minutes") is None
               and j.get("status") == "new_lead"
               and (now - j["_local"]).total_seconds() > WAITING_FLAG_HOURS * 3600
               and (now - j["_local"]).days <= 14]
    waiting.sort(key=lambda j: j["_local"])
    no_rep = [j for j in leads if not j.get("rep") and j.get("status") == "new_lead"]

    # ---- billing leaks
    due = load(pull, "due_to_invoice.json") or {}
    drafts = [d for d in (load(pull, "drafts.json") or {}).get("invoices", [])
              if d["total"] > PLACEHOLDER_MAX and d.get("job_id")]
    sent_nothing = sorted([i for i in real if i["status"] == "sent"], key=lambda i: -i["balance_due"])
    chase = sent_nothing[0] if sent_nothing else None

    # ================= headline
    head_bits = []
    if cash is not None:
        head_bits.append(f"Cash in {yname}: {money(cash)}" + (" (refunds were bigger than payments)" if cash < 0 else ""))
    head_bits.append(f"Owed to you: {money(owed)}, {past_pct:.0f}% past due")
    if appt:
        head_bits.append(f"{appt.get('missing', 0)} appointments missing updates")
    if waiting:
        head_bits.append(f"{plural(len(waiting), 'lead')} never contacted")
    headline = " · ".join(head_bits)

    out = [f'<div style="max-width:720px;margin:0 auto;padding:6px">',
           f'<div style="{FONT}font-size:22px;font-weight:bold;color:{INK}">Roofing Force — Daily Report</div>',
           p(f"{today.strftime('%A, %B %-d, %Y')} · numbers as of 6:30 AM, covering {ylabel}", GREY, 12)]
    out.append('<table cellpadding="0" cellspacing="6" style="width:100%;margin-top:8px"><tr>' +
               tile(f"Cash collected {yname}", money(cash), "payments minus refunds", RED if (cash or 0) < 0 else GREEN) +
               tile("Owed to you", money(owed), f"{money(past)} past due ({past_pct:.0f}%)", RED if past_pct >= 40 else INK) +
               tile(f"Sold {yname}", money(v("sales_approved")), plural(int(v("jobs_sold") or 0), "job") + " approved") +
               tile(f"Built {yname}", money(v("built_revenue")), plural(int(v("jobs_built") or 0), "job") + " finished") +
               "</tr></table>")

    # ================= 1. Money
    out.append(h2("1. Money"))
    if chase:
        out.append(p(f"<b>Call to make today:</b> {chase['customer_name']} — {chase['invoice_number']}, "
                     f"<b>{money(chase['balance_due'], True)}</b>, nothing paid yet, invoiced {date.fromisoformat(chase['issue_date']).strftime('%-m/%-d')}"
                     + (f", {chase['days_past_due']} days past due." if chase.get('days_past_due') else
                        f", due {chase.get('due_date') or 'now'}.")))
    rows = [["Past due (all)", money(past), plural(sum(1 for i in real if i.get('days_past_due', 0) > 0), 'invoice')],
            ["90+ days", money(d90), plural(sum(1 for i in ar.get('invoices', {}).get('days_90_plus', []) if i['total'] > PLACEHOLDER_MAX), 'invoice')],
            ["Past due with nothing collected", money(sum(i['balance_due'] for i in sent_nothing if i.get('days_past_due', 0) > 0)),
             plural(sum(1 for i in sent_nothing if i.get('days_past_due', 0) > 0), 'invoice') + " where the customer hasn't paid a dollar"]]
    if drafts:
        rows.append([bad("Drafted but never sent"), bad(money(sum(d['total'] for d in drafts))),
                     plural(len(drafts), 'invoice') + " the customer has never seen"])
    if due.get("missing_count"):
        rows.append([bad("Finished, not invoiced"), bad(money(sum(m.get('contract_amount') or 0 for m in due.get('missing', [])))),
                     ", ".join(f"{m['customer_name']} ({m['days_since']} days)" for m in due.get("missing", [])[:5])])
    if v("signed_waiting_approval"):
        rows.append(["Signed, waiting for approval", money(v("signed_waiting_approval")),
                     "reps haven't submitted most of these for approval"])
    out.append(table(["", "Amount", "Detail"], rows))

    # ================= 2. Yesterday's appointments
    out.append(h2(f"2. Appointment updates (reps' visits through {yday.strftime('%-m/%-d')})"))
    if appt:
        out.append(p(f"{appt['checked']} appointments checked over the last 14 days · "
                     f"{good(str(appt['updated']) + ' updated')} · {bad(str(appt['missing']) + ' missing')} "
                     f"({appt['new']} new, {appt['reassigned']} reassigned, oldest {appt['oldest_days']} days)."))
        out.append(p("Rep tasks were created and reassigned automatically. Full list by office and rep is below the line.", GREY, 12))
        if appt.get("note"):
            notes.append(appt["note"])
    else:
        out.append(p(bad("The appointment check did not run — see notes.")))

    # ================= 3. Today's schedule check
    out.append(h2(f"3. Today's schedule — booking check ({today.strftime('%-m/%-d')})"))
    out.append(p(f"{plural(len(cust_today), 'customer appointment')} on the calendar today."))
    if today_issues:
        out.append(table(["Rep", "Appointment", "Problem"],
                         [[i["rep"], f"{i['time'] or ''} {i['customer']}", i["why"]] for i in today_issues]))
        out.append(p("A task was created for Teresa Neal to fix these before the reps head out.", GREY, 12))
    else:
        out.append(p(good("All booked correctly: attached to a job, rep assigned, sensible time, no duplicates.")))

    # ================= 4. Leads & speed to contact
    out.append(h2(f"4. New leads & speed to contact ({ylabel})"))
    sg = len(y_leads) - len(y_given)
    out.append(p(f"<b>{plural(len(y_leads), 'new lead')}</b> came in — {len(y_given)} given to the team "
                 f"(phone, web, Google, referrals) and {sg} self-generated by reps door knocking."))
    if y_given:
        st = y_stats
        out.append(p(f"Speed to first contact on the {len(y_given)} given leads: median <b>{fmt_minutes(st['median'])}</b> · "
                     f"{st['within_15']} within 15 min · {st['within_60']} within an hour · "
                     + (bad(f"{st['never']} not contacted yet") if st['never'] else good("all contacted"))))
        rows = []
        for j in sorted(y_given, key=lambda j: j["_local"]):
            m = j.get("first_contact_minutes")
            speed = fmt_minutes(m)
            if m is None:
                speed = bad("not yet")
            elif m > CONTACT_OK_MIN:
                speed = f'<span style="color:{RED}">{speed}</span>'
            rows.append([j["_local"].strftime("%-I:%M %p"), j["customer_name"].strip(), j.get("source_group") or "—",
                         j.get("rep") or bad("no rep"), speed])
        out.append(table(["Came in", "Lead", "Source", "Rep", "First contact"], rows))
    if waiting:
        out.append(p(f"<b>{bad(plural(len(waiting), 'given lead'))} from the last 2 weeks have had no call, text or email logged:</b>"))
        out.append(table(["Came in", "Lead", "Source", "Rep", "Waiting"],
                         [[j["_local"].strftime("%-m/%-d %-I:%M %p"), j["customer_name"].strip(), j.get("source_group") or "—",
                           j.get("rep") or bad("no rep"), fmt_minutes((now - j["_local"]).total_seconds() / 60)] for j in waiting[:15]]))
    if no_rep:
        out.append(p(f"{plural(len(no_rep), 'new lead')} from the last 2 weeks still have no rep assigned "
                 f"({sum(1 for j in no_rep if j.get('first_contact_minutes') is not None)} of them were contacted by the inbound team)."))

    # ================= 5. Production
    out.append(h2("5. Production"))
    out.append(p(f"{plural(int(v('jobs_built') or 0), 'job')} finished {yname} ({money(v('built_revenue'))}). "
                 f"Sold and waiting to be built: {plural(int(v('backlog_jobs') or 0), 'job')} ({money(v('backlog_value'))}), "
                 f"of which <b>{money(v('not_scheduled'))}</b> has no crew date yet."))

    # ================= notes
    notes += [
        "Speed to contact counts the first call, text or email logged in EaveSide by a person. Calls made from a personal phone and not logged don't count.",
        "Placeholder invoices of $1.00 or less are left out of every dollar figure.",
    ]
    out.append(h2("Notes"))
    out += [p("• " + n, GREY, 12) for n in notes]
    out.append("</div>")

    subject = (f"RF Daily – {today.strftime('%-m/%-d')}: {money(owed)} owed ({past_pct:.0f}% past due), "
               f"{appt.get('missing', '?')} appt updates missing")
    push = headline
    html = (f'<html><head><meta charset="utf-8"><title>{subject}</title></head>'
            f'<body style="margin:0;background:#fff">' + "\n".join(out) + "</body></html>")
    return html, {"subject": subject, "headline": headline, "push": push,
                  "today_issues": today_issues, "waiting": len(waiting)}


if __name__ == "__main__":
    pull, d, out = sys.argv[1:4]
    html, meta = build(pull, d)
    open(out, "w").write(html)
    print(json.dumps({k: v for k, v in meta.items() if k != "today_issues"} | {"booking_issues": len(meta["today_issues"])}, indent=1))
