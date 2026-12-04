"""Build the Roofing Force Monday weekly report: a PDF plus a short HTML email body.

usage: python3 build_weekly.py <pull_dir> <week_start YYYY-MM-DD (a Monday)> <out.pdf> <out_email.html>
The week covered is week_start .. week_start+6. Trends use the three weeks before it.
"""
import json
import statistics
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

from rf_common import (OFFICE_ORDER, PLACEHOLDER_MAX, SUSPECT_MARGIN, TARGET_MARGIN, booking_issues,
                       build_office_map, contact_stats, fmt_minutes, is_given, is_test, load, money,
                       office_of, pct, plural, rev_numbers, to_local)

ORANGE = colors.HexColor("#E8641B"); GREY = colors.HexColor("#667085"); RED = colors.HexColor("#B42318")
LIGHT = colors.HexColor("#F2F4F7"); DARK = colors.HexColor("#1D2939")
ss = getSampleStyleSheet()
H1 = ParagraphStyle("H1", parent=ss["Title"], fontSize=18, leading=22, alignment=0, spaceAfter=2, textColor=DARK)
SUB = ParagraphStyle("SUB", parent=ss["Normal"], fontSize=9, textColor=GREY, spaceAfter=6)
H2 = ParagraphStyle("H2", parent=ss["Heading2"], fontSize=12.5, leading=15, textColor=ORANGE, spaceBefore=10, spaceAfter=4)
B = ParagraphStyle("B", parent=ss["Normal"], fontSize=9, leading=12)
SM = ParagraphStyle("SM", parent=B, fontSize=8, leading=10)
SMB = ParagraphStyle("SMB", parent=SM, fontName="Helvetica-Bold", textColor=colors.white)
NOTE = ParagraphStyle("NOTE", parent=SM, textColor=GREY)


def P(t, st=SM):
    return Paragraph(str(t), st)


def red(t):
    return f"<font color='#B42318'><b>{t}</b></font>"


def tbl(head, rows, widths, total_row=False):
    data = [[P(h, SMB) for h in head]] + [[P(c) for c in r] for r in rows]
    t = Table(data, colWidths=widths, repeatRows=1)
    st = [("BACKGROUND", (0, 0), (-1, 0), DARK), ("VALIGN", (0, 0), (-1, -1), "TOP"),
          ("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.HexColor("#D0D5DD")),
          ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
          ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4)]
    for i in range(2, len(data), 2):
        st.append(("BACKGROUND", (0, i), (-1, i), LIGHT))
    if total_row:
        st += [("BACKGROUND", (0, len(data) - 1), (-1, len(data) - 1), colors.HexColor("#FDEAD7")),
               ("LINEABOVE", (0, len(data) - 1), (-1, len(data) - 1), 0.8, ORANGE)]
    t.setStyle(TableStyle(st))
    return t


def chg(cur, prev, is_money=True):
    if cur is None or prev in (None, 0):
        return "—"
    d = (cur - prev) / abs(prev) * 100
    arrow = "▲" if d > 0 else ("▼" if d < 0 else "")
    return f"{arrow} {abs(d):.0f}%"


def margin(j):
    if j.get("gross_profit") is None or not j.get("contract_amount"):
        return None
    return j["gross_profit"] / j["contract_amount"] * 100


def build(pull, week_start, out_pdf, out_html):
    ws = date.fromisoformat(week_start)
    we = ws + timedelta(days=6)
    weeks = [ws - timedelta(days=7 * k) for k in (3, 2, 1, 0)]
    wlabel = lambda d: f"{d.strftime('%-m/%-d')}–{(d + timedelta(days=6)).strftime('%-m/%-d')}"
    in_week = lambda d: ws <= d <= we
    omap = build_office_map(pull)
    notes = []

    revs = {w: rev_numbers(load(pull, f"rev_week_{w.isoformat()}.json")) for w in weeks}
    val = lambda w, k: (revs[w].get(k) or (None, None))[0]
    cur = revs[ws]

    # ---------- data sets
    leads = [j for j in (load(pull, "leads_4w.json") or load(pull, "leads_nov.json") or {}).get("jobs", []) if not is_test(j)]
    for j in leads:
        j["_d"] = to_local(j["created_at"]).date()
    wk_leads = [j for j in leads if in_week(j["_d"])]
    sold = (load(pull, "sold_4w.json") or {}).get("jobs", [])
    built = (load(pull, "installed_4w.json") or {}).get("jobs", [])
    cal_items = []
    for f in ("cal_a.json", "cal_b.json", "cal_4w_a.json", "cal_4w_b.json"):
        cal_items += (load(pull, f) or {}).get("items", [])
    seen = set(); cal = []
    for i in cal_items:
        k = json.dumps(i, sort_keys=True)
        if k not in seen:
            seen.add(k); cal.append(i)
    wk_cal = [i for i in cal if in_week(date.fromisoformat(i["date"]))]
    cust_appts, bk_issues = booking_issues(wk_cal, history=cal)
    run_appts = [i for i in cust_appts if i.get("link")]

    ar = load(pull, "ar_aging.json") or {}
    inv = [i for b in (ar.get("invoices") or {}).values() for i in b if i["total"] > PLACEHOLDER_MAX]
    repmap = {}
    for f in ("ready_to_collect.json", "leads_4w.json", "leads_nov.json", "leads_recent.json"):
        for j in (load(pull, f) or {}).get("jobs", []):
            repmap[j["job_id"][:8]] = j.get("rep")
    repmap.update(load(pull, "rep_lookups.json", {}) or {})
    for i in inv:
        i["_rep"] = repmap.get(i["job_id"][:8]) or "(rep not found)"
        i["_office"] = office_of(i["_rep"], omap) if i["_rep"] != "(rep not found)" else "Office not set"
    closed_bal = load(pull, "closed_with_balance.json", []) or []
    drafts = [d for d in (load(pull, "drafts.json") or {}).get("invoices", []) if d["total"] > PLACEHOLDER_MAX and d.get("job_id")]
    appt = load(pull, "appt_check.json") or {}

    story = []
    story.append(Paragraph("Roofing Force — Weekly Report", H1))
    story.append(Paragraph(f"Week of {ws.strftime('%B %-d')}–{we.strftime('%-d, %Y')} · company, offices, reps · "
                           f"for George Davis and Rick Davis", SUB))

    # ---------- 1. company scorecard with 4-week trend
    story.append(Paragraph("1. Company scorecard — this week and the 3 before it", H2))
    rows = []
    spec = [("Cash collected", "cash_collected", True), ("Sales approved", "sales_approved", True),
            ("Jobs sold", "jobs_sold", False), ("New leads", "new_leads", False),
            ("Jobs built", "jobs_built", False), ("Revenue built", "built_revenue", True)]
    for label, k, ism in spec:
        vals = [val(w, k) for w in weeks]
        f = (lambda x: money(x)) if ism else (lambda x: "—" if x is None else f"{x:,.0f}")
        avg3 = [x for x in vals[:3] if x is not None]
        avg = sum(avg3) / len(avg3) if avg3 else None
        rows.append([f"<b>{label}</b>"] + [f(x) for x in vals[:3]] + [f"<b>{f(vals[3])}</b>", chg(vals[3], vals[2]), chg(vals[3], avg)])
    story.append(tbl(["", *[wlabel(w) for w in weeks[:3]], f"<b>{wlabel(ws)}</b>", "vs last wk", "vs 3-wk avg"], rows,
                     [1.35 * inch, 0.95 * inch, 0.95 * inch, 0.95 * inch, 1.0 * inch, 0.75 * inch, 0.8 * inch]))
    snap = [["Owed to you", money(val(ws, "owed_to_us")), "Ready to bill (finished, not fully billed)", money(val(ws, "to_invoice"))],
            ["61+ days late", money(val(ws, "owed_over_60")), "Signed, waiting for approval", money(val(ws, "signed_waiting_approval"))],
            ["Sold, not built", f"{money(val(ws, 'backlog_value'))} ({int(val(ws, 'backlog_jobs') or 0)} jobs)", "Sold with no crew date", money(val(ws, "not_scheduled"))]]
    story.append(Spacer(1, 3))
    story.append(tbl(["Balances today", "", "", ""], snap, [1.35 * inch, 1.45 * inch, 2.4 * inch, 1.55 * inch]))
    if (val(ws, "jobs_built") or 0) == 0 and (val(weeks[2], "jobs_built") or 0) > 0:
        notes.append(f"No jobs were marked built the week of {wlabel(ws)} (Thanksgiving week). Check that finished jobs were closed out in EaveSide.")

    # ---------- 2. offices
    story.append(Paragraph("2. Offices", H2))
    off = defaultdict(lambda: defaultdict(float))
    for j in wk_leads:
        o = office_of(j.get("rep"), omap); off[o]["leads"] += 1
        off[o]["given"] += is_given(j)
    for i in run_appts:
        for r in i.get("with") or []:
            off[office_of(r, omap)]["appts"] += 1
    for j in sold:
        o = j.get("office") if j.get("office") in OFFICE_ORDER else office_of(j.get("rep"), omap)
        off[o]["sold"] += j["contract_amount"]; off[o]["sold_n"] += 1
    for j in built:
        o = j.get("office") if j.get("office") in OFFICE_ORDER else office_of(j.get("rep"), omap)
        off[o]["built"] += j["contract_amount"]
        if j.get("gross_profit") is not None and (margin(j) or 0) <= SUSPECT_MARGIN:
            off[o]["b_gp"] += j["gross_profit"]; off[o]["b_rev"] += j["contract_amount"]
    d90_ids = {i["invoice_number"] for i in (ar.get("invoices", {}).get("days_90_plus") or [])}
    for i in inv:
        off[i["_office"]]["owed"] += i["balance_due"]
        if i["invoice_number"] in d90_ids:
            off[i["_office"]]["d90"] += i["balance_due"]
    order = [o for o in OFFICE_ORDER] + sorted(k for k in off if k not in OFFICE_ORDER)
    rows = []
    for o in order:
        d = off.get(o)
        if not d:
            continue
        bm = d["b_gp"] / d["b_rev"] * 100 if d["b_rev"] else None
        rows.append([f"<b>{o}</b>", f"{d['leads']:.0f} ({d['given']:.0f} given)", f"{d['appts']:.0f}",
                     f"{money(d['sold'])} ({d['sold_n']:.0f})", money(d["built"]),
                     red(pct(bm)) if bm is not None and bm < TARGET_MARGIN else pct(bm),
                     money(d["owed"]), money(d["d90"])])
    story.append(tbl(["Office", f"Leads in ({wlabel(ws)})", "Appts run", "Sold, last 4 wks", "Built, last 4 wks",
                      "Built margin", "Owed (AR)", "90+ days"], rows,
                     [1.0 * inch, 1.05 * inch, 0.6 * inch, 1.15 * inch, 0.95 * inch, 0.7 * inch, 0.9 * inch, 0.75 * inch]))
    story.append(Paragraph("Office comes from the rep. Leads in the 'No rep' row haven't been assigned yet. "
                           "Built margin leaves out jobs over 70% (costs probably missing).", NOTE))

    # ---------- 3. speed to contact
    story.append(Paragraph(f"3. Speed to contact — given leads that came in {wlabel(ws)}", H2))
    given = [j for j in wk_leads if is_given(j)]
    cs = contact_stats(given)
    story.append(Paragraph(
        f"{plural(len(wk_leads), 'lead')} came in: <b>{len(given)} given</b> to the team and {len(wk_leads) - len(given)} self-generated door knocking. "
        f"Given leads: median first contact <b>{fmt_minutes(cs['median'])}</b>; {cs['within_15']} within 15 min, "
        f"{cs['within_60']} within an hour, {cs['within_day']} within a day, {red(str(cs['never']) + ' never contacted') if cs['never'] else '0 never contacted'}.", B))
    by = defaultdict(list)
    for j in given:
        by[j.get("rep") or "No rep (inbound team)"].append(j)
    srcs = defaultdict(list)
    for j in given:
        srcs[j.get("source_group") or "Unknown"].append(j)
    rows = []
    for rep, lst in sorted(by.items(), key=lambda kv: -len(kv[1])):
        c = contact_stats(lst)
        rows.append([rep, office_of(rep, omap) if not rep.startswith("No rep") else "—", c["leads"], fmt_minutes(c["median"]),
                     f"{c['within_60']}/{c['leads']}", red(c["never"]) if c["never"] else "0"])
    left = tbl(["Rep", "Office", "Leads", "Median", "≤1 hr", "Never"], rows,
               [1.35 * inch, 0.8 * inch, 0.4 * inch, 0.6 * inch, 0.45 * inch, 0.45 * inch])
    rows = []
    for s_, lst in sorted(srcs.items(), key=lambda kv: -len(kv[1])):
        c = contact_stats(lst)
        rows.append([s_, c["leads"], fmt_minutes(c["median"]), red(c["never"]) if c["never"] else "0"])
    right = tbl(["Source", "Leads", "Median", "Never"], rows, [1.05 * inch, 0.4 * inch, 0.6 * inch, 0.45 * inch])
    two = Table([[left, right]], colWidths=[4.15 * inch, 2.6 * inch])
    two.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    story.append(Spacer(1, 3)); story.append(two)

    # ---------- 4. rep scorecard
    story.append(PageBreak())
    story.append(Paragraph("4. Rep scorecard", H2))
    reps = defaultdict(lambda: defaultdict(float))
    for j in wk_leads:
        if j.get("rep"):
            reps[j["rep"]]["leads"] += 1
    for i in run_appts:
        for r in i.get("with") or []:
            reps[r]["appts"] += 1
    for j in sold:
        r = reps[j["rep"]]; r["sold"] += j["contract_amount"]; r["sold_n"] += 1
        m = margin(j)
        if m is not None and m <= SUSPECT_MARGIN:
            r["s_gp"] += j["gross_profit"]; r["s_rev"] += j["contract_amount"]
    for i in inv:
        r = reps[i["_rep"]]; r["owed"] += i["balance_due"]
        if i.get("days_past_due", 0) > 0:
            r["past"] += i["balance_due"]
    rows = []
    for rep, d in sorted(reps.items(), key=lambda kv: (office_of(kv[0], omap), -kv[1]["sold"])):
        if rep in ("(rep not found)",) or (d["leads"] + d["appts"] + d["sold"] + d["owed"]) == 0:
            continue
        sm = d["s_gp"] / d["s_rev"] * 100 if d["s_rev"] else None
        rows.append([rep, office_of(rep, omap), f"{d['leads']:.0f}", f"{d['appts']:.0f}",
                     f"{money(d['sold'])} ({d['sold_n']:.0f})" if d["sold_n"] else "—",
                     red(pct(sm)) if sm is not None and sm < TARGET_MARGIN else pct(sm),
                     money(d["owed"]) if d["owed"] else "—", red(money(d["past"])) if d["past"] else "—"])
    story.append(tbl(["Rep", "Office", f"Leads ({wlabel(ws)})", "Appts run", "Sold, last 4 wks", "Sold margin",
                      "Owed on their jobs", "Past due"], rows,
                     [1.35 * inch, 0.85 * inch, 0.7 * inch, 0.55 * inch, 1.05 * inch, 0.65 * inch, 0.95 * inch, 0.8 * inch]))
    if appt:
        story.append(Paragraph(
            f"Appointment updates: {appt.get('updated')} of {appt.get('checked')} appointments in the last 14 days have a note or photos "
            f"({appt.get('updated', 0) / max(appt.get('checked', 1), 1) * 100:.0f}%). Each rep's update rate is added here once the daily check has a full week of history.", NOTE))

    # ---------- 5. margins
    story.append(Paragraph(f"5. Job profit — target {TARGET_MARGIN:.0f}% margin", H2))
    low_b = sorted([j for j in built if margin(j) is not None and margin(j) < TARGET_MARGIN], key=lambda j: margin(j))
    low_s = sorted([j for j in sold if margin(j) is not None and margin(j) < TARGET_MARGIN], key=lambda j: margin(j))
    hi = [j for j in sold + built if margin(j) is not None and margin(j) > SUSPECT_MARGIN]
    nocost = [j for j in sold if j.get("gross_profit") is None]
    bw = [j for j in built if in_week(date.fromisoformat(j["date"][:10]))]
    story.append(Paragraph(
        f"Built this week: {plural(len(bw), 'job')}. Over the last 4 weeks, {plural(len(built), 'job')} were built "
        f"and <b>{red(len(low_b))}</b> came in under {TARGET_MARGIN:.0f}%.", B))
    mrow = lambda j, kind: [kind, j["customer_name"], j["rep"], j.get("office") or "", money(j["contract_amount"]),
                            money(j["gross_profit"]), red(pct(margin(j), 1))]
    rows = [mrow(j, "Built") for j in low_b] + [mrow(j, "Sold") for j in low_s]
    if rows:
        story.append(tbl(["", "Customer", "Rep", "Office", "Contract", "Gross profit", "Margin"], rows,
                         [0.45 * inch, 1.75 * inch, 1.25 * inch, 0.85 * inch, 0.85 * inch, 0.85 * inch, 0.6 * inch]))
    if hi or nocost:
        txt = []
        if hi:
            txt.append("Margins over 70% usually mean costs haven't been entered yet: " +
                       ", ".join(f"{j['customer_name']} ({pct(margin(j))})" for j in {j['customer_name']: j for j in hi}.values()) + ".")
        if nocost:
            txt.append("No costs entered at all: " + ", ".join(j["customer_name"] for j in nocost) + ".")
        story.append(Paragraph(" ".join(txt), NOTE))

    # ---------- 6. money leaks
    story.append(Paragraph("6. Money that's slipping", H2))
    rows = []
    for c in closed_bal:
        rows.append([c["customer"], c["rep"], c["status"], red(money(c["balance"], True)), c.get("inv", ""), c.get("note", "")])
    if rows:
        story.append(Paragraph("<b>Jobs marked Closed/Paid or Cancelled that still show a balance</b> (either collect it or fix the invoice):", B))
        story.append(tbl(["Customer", "Rep", "Job status", "Balance", "Invoice", "Note"], rows,
                         [1.5 * inch, 1.15 * inch, 0.85 * inch, 0.85 * inch, 0.6 * inch, 1.65 * inch]))
    if drafts:
        story.append(Spacer(1, 4))
        story.append(Paragraph(f"<b>Invoices drafted but never sent: {money(sum(d['total'] for d in drafts))} on {len(drafts)} invoices.</b> "
                               "Most were created in the July AccuLynx move; each needs to be sent or deleted.", B))
        story.append(tbl(["Customer", "Amount", "Drafted"],
                         [[d["customer_name"], money(d["total"], True), d["issue_date"]] for d in sorted(drafts, key=lambda d: -d["total"])],
                         [2.6 * inch, 1.0 * inch, 1.0 * inch]))
    top90 = sorted([i for i in (ar.get("invoices", {}).get("days_90_plus") or []) if i["total"] > PLACEHOLDER_MAX],
                   key=lambda i: -i["balance_due"])[:8]
    if top90:
        story.append(Spacer(1, 4))
        story.append(Paragraph("<b>Biggest balances over 90 days</b>", B))
        story.append(tbl(["Customer", "Invoice", "Rep", "Balance", "Days past due"],
                         [[i["customer_name"], i["invoice_number"], i["_rep"], money(i["balance_due"], True), i["days_past_due"]] for i in top90],
                         [1.8 * inch, 0.8 * inch, 1.6 * inch, 1.0 * inch, 0.9 * inch]))

    # ---------- 7. booking quality
    story.append(Paragraph(f"7. Booking quality (Teresa's team) — {wlabel(ws)}", H2))
    kinds = Counter(i["kind"] for i in bk_issues)
    story.append(Paragraph(
        f"{plural(len(cust_appts), 'customer appointment')} on the calendar; {plural(len(bk_issues), 'problem')} found"
        + (": " + ", ".join(f"{n} {k.lower()}" for k, n in kinds.most_common()) if kinds else "") + ".", B))
    if bk_issues:
        story.append(tbl(["Date", "Rep", "Appointment", "Problem"],
                         [[i["date"] or "", i["rep"], f"{i['time'] or ''} {i['customer']}", i["why"]] for i in bk_issues],
                         [0.75 * inch, 1.3 * inch, 1.7 * inch, 3.0 * inch]))

    # ---------- notes
    notes += ["Speed to contact counts the first call, text or email logged in EaveSide by a person. Calls made from a personal phone and not logged don't count.",
              "Sold and built margins come from each job's P&L in EaveSide. Jobs still being built use estimated costs.",
              "Placeholder invoices of $1.00 or less are left out of every figure.",
              "The AR by Rep spreadsheet is attached separately, as before."]
    story.append(Paragraph("Notes", H2))
    for n in notes:
        story.append(Paragraph("• " + n, NOTE))

    def footer(c, d):
        c.saveState(); c.setFont("Helvetica", 7); c.setFillColor(GREY)
        c.drawString(0.55 * inch, 0.35 * inch, f"Roofing Force · Weekly Report · week of {ws.strftime('%-m/%-d/%Y')}")
        c.drawRightString(letter[0] - 0.55 * inch, 0.35 * inch, f"Page {d.page}"); c.restoreState()
    SimpleDocTemplate(out_pdf, pagesize=letter, leftMargin=0.55 * inch, rightMargin=0.55 * inch,
                      topMargin=0.5 * inch, bottomMargin=0.55 * inch, title="Roofing Force Weekly Report").build(
        story, onFirstPage=footer, onLaterPages=footer)

    # ---------- short email body
    c, p_ = val(ws, "cash_collected"), val(weeks[2], "cash_collected")
    lines = [
        f"<b>Cash collected:</b> {money(c)} ({chg(c, p_)} vs last week)",
        f"<b>Sold:</b> {money(val(ws, 'sales_approved'))} on {int(val(ws, 'jobs_sold') or 0)} jobs · <b>Built:</b> {int(val(ws, 'jobs_built') or 0)} jobs ({money(val(ws, 'built_revenue'))})",
        f"<b>Leads:</b> {len(wk_leads)} in ({len(given)} given) · median first contact {fmt_minutes(cs['median'])} · {cs['never']} never contacted",
        f"<b>Owed to you:</b> {money(val(ws, 'owed_to_us'))} · 61+ days late {money(val(ws, 'owed_over_60'))}",
        f"<b>Under {TARGET_MARGIN:.0f}% margin:</b> {len(low_b)} built and {len(low_s)} sold in the last 4 weeks",
        f"<b>Closed/cancelled jobs still owing:</b> {money(sum(x['balance'] for x in closed_bal))} · <b>Drafts never sent:</b> {money(sum(d['total'] for d in drafts))}",
        f"<b>Booking problems:</b> {len(bk_issues)}",
    ]
    html = ('<div style="font-family:Arial,sans-serif;font-size:14px;color:#1D2939;max-width:680px">'
            f'<div style="font-size:20px;font-weight:bold">Roofing Force — Weekly Report, week of {ws.strftime("%-m/%-d")}</div>'
            '<p style="color:#667085;font-size:12px">The full report is attached as a PDF, with the AR by Rep spreadsheet.</p><ul>'
            + "".join(f"<li style='margin:4px 0'>{l}</li>" for l in lines) + "</ul></div>")
    open(out_html, "w").write(html)
    return {"subject": f"RF Weekly – week of {ws.strftime('%-m/%-d')}: {money(c)} collected, {money(val(ws, 'sales_approved'))} sold",
            "lines": lines}


if __name__ == "__main__":
    pull, wk, pdf, html = sys.argv[1:5]
    print(json.dumps(build(pull, wk, pdf, html), indent=1))
