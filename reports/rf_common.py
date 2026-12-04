"""Shared rules and helpers for the Roofing Force daily and weekly reports.

Every report reads the same files from one pull folder (see PROCEDURE.md), so
the numbers and definitions can never disagree between reports.
"""
import json
import os
import statistics
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/Chicago")

# ---- George's rules -------------------------------------------------------
RECIPIENTS = ["gdavis@roofingforce.com", "rdavis@roofingforce.com"]
TARGET_MARGIN = 30.0          # % gross margin a job should clear
SUSPECT_MARGIN = 70.0         # above this, costs are probably missing
PLACEHOLDER_MAX = 1.00        # invoices at or under $1 are placeholders
CONTACT_GOOD_MIN = 15         # first contact within 15 min = on target
CONTACT_OK_MIN = 60           # within an hour = acceptable
WAITING_FLAG_HOURS = 4        # a given lead with no contact after this is flagged
SELF_GEN_GROUPS = {"Door Knocking"}   # leads the rep found themselves
TEST_WORDS = ("TEST ONLY", "TEST")
SKIP_REPS = {"Will Shaner", "williamshaner3@gmail.com", "lukedfairbanks@gmail.com"}

OFFICE_ORDER = ["Kansas City", "Joplin", "Fort Smith", "Mena", "St. Louis", "Wichita"]


def load(pull, name, default=None):
    p = os.path.join(pull, name)
    if not os.path.exists(p):
        return default
    with open(p) as f:
        return json.load(f)


def money(v, cents=False):
    if v is None:
        return "—"
    neg = v < 0
    s = f"${abs(v):,.2f}" if cents else f"${abs(v):,.0f}"
    return f"-{s}" if neg else s


def pct(v, d=0):
    return "—" if v is None else f"{v:.{d}f}%"


def plural(n, one, many=None):
    return f"{n:,} {one if n == 1 else (many or one + 's')}"


def rev_numbers(doc):
    """revenue_summary -> {key: (value, prior_value)}"""
    out = {}
    for sec in (doc or {}).get("sections", []):
        for n in sec.get("numbers", []):
            out[n["key"]] = (n.get("value"), n.get("prior_value"))
    return out


def to_local(ts):
    if not ts:
        return None
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(TZ)


def fmt_minutes(m):
    if m is None:
        return "not yet"
    if m < 60:
        return f"{m:.0f} min"
    if m < 60 * 24:
        return f"{m / 60:.1f} hrs"
    return f"{m / 1440:.1f} days"


# ---- offices --------------------------------------------------------------
def build_office_map(pull):
    """rep name/email -> office. EaveSide's team list first (one office only),
    then the office EaveSide stamps on that rep's sold/installed jobs."""
    team = load(pull, "team_offices.json", {}) or {}
    m = {}
    for name, offices in team.items():
        real = [o for o in offices if o in OFFICE_ORDER]
        if len(real) == 1:
            m[name] = real[0]
    votes = defaultdict(Counter)
    for f in ("sold_4w.json", "installed_4w.json"):
        for j in (load(pull, f, {}) or {}).get("jobs", []):
            if j.get("rep") and j.get("office") in OFFICE_ORDER:
                votes[j["rep"]][j["office"]] += 1
    for rep, c in votes.items():
        m.setdefault(rep, c.most_common(1)[0][0])
    return m


def office_of(rep, omap):
    if not rep:
        return "No rep"
    if rep in omap:
        return omap[rep]
    local = rep.split("@")[0]
    for k, v in omap.items():
        if k.split("@")[0].lower() == local.lower():
            return v
    return "Office not set"


# ---- leads / speed to contact ---------------------------------------------
def is_test(job):
    n = (job.get("customer_name") or "").upper()
    return any(w in n for w in TEST_WORDS) or job.get("rep") in SKIP_REPS


def is_given(job):
    """A lead the company gave the rep (phone, web, Google, referral...),
    as opposed to one the rep found door knocking."""
    return job.get("source_group") not in SELF_GEN_GROUPS and "self-gen" not in (job.get("lead_source") or "").lower()


def contact_stats(jobs):
    mins = [j["first_contact_minutes"] for j in jobs if j.get("first_contact_minutes") is not None]
    n = len(jobs)
    return {
        "leads": n,
        "contacted": len(mins),
        "median": statistics.median(mins) if mins else None,
        "within_15": sum(1 for m in mins if m <= CONTACT_GOOD_MIN),
        "within_60": sum(1 for m in mins if m <= CONTACT_OK_MIN),
        "within_day": sum(1 for m in mins if m <= 1440),
        "never": n - len(mins),
    }


# ---- appointment booking check --------------------------------------------
NOT_CUSTOMER_WORDS = {
    "birthday", "bday", "meeting", "mtg", "lunch", "practice", "bingo", "off", "prep", "quest",
    "call", "training", "teams", "zoom", "knock", "knocking", "workout", "gym", "blocked", "unavailable",
    "available", "follow", "ups", "planning", "huddle", "church", "office", "finger", "prints",
    "anniversary", "sick", "busy", "drive", "airport", "luncheon", "social", "kids", "work", "family",
    "ideas", "time", "rest", "day", "golf", "invitational", "teach", "teaching", "open", "houses",
    "marketing", "license", "report", "reports", "audit", "review", "check", "monday", "hour", "power",
    "weekend", "event", "trip", "vacation", "holiday", "appts", "only", "fridays", "eaveside", "study",
}
CONNECTORS = {"and", "&", "-", "–", "mr", "mrs", "dr"}


def looks_like_customer(item, recurring=frozenset()):
    """Linked appointments are customer visits. An unlinked one counts only if its
    title reads like a person's name and it isn't a repeating calendar block."""
    if item.get("link") or item.get("customer_name"):
        return True
    title = (item.get("title") or "").strip()
    if title in recurring:
        return False
    name = title.split(" - ")[0].split(" – ")[0]
    words = [w.strip(",.()") for w in name.split()]
    words = [w for w in words if w and w.lower() not in CONNECTORS]
    if not 2 <= len(words) <= 5:
        return False
    if any(w.lower() in NOT_CUSTOMER_WORDS for w in words):
        return False
    return all(w[0].isupper() and w.replace("'", "").replace("-", "").isalpha() for w in words)


def booking_issues(items, history=None):
    """Return (customer_appts, issues) for a list of calendar items. `history` is a longer
    stretch of calendar used only to spot repeating blocks (meetings, gym, etc.)."""
    titles = Counter(i.get("title") for i in (history or items) if i.get("kind") == "appointment" and not i.get("link"))
    recurring = frozenset(t for t, n in titles.items() if n > 2)
    appts = [i for i in items if i.get("kind") == "appointment" and i.get("status") != "cancelled"
             and not any(r in SKIP_REPS for r in i.get("with") or [])]
    cust = [i for i in appts if looks_like_customer(i, recurring) and "internal labor" not in (i.get("title") or "").lower()]
    issues = []

    def add(i, kind, why):
        issues.append({"date": i.get("date"), "time": i.get("time"), "title": i.get("title"),
                       "customer": i.get("customer_name") or i.get("title"),
                       "rep": ", ".join(i.get("with") or []) or "NO REP", "kind": kind, "why": why})

    for i in cust:
        if not i.get("with"):
            add(i, "No rep", "No rep assigned, so nobody owns this visit")
        if not i.get("link"):
            add(i, "No job", "Not attached to a job, so follow-up can't be checked")
        t = i.get("time")
        if not t:
            add(i, "Time", "Customer visit booked with no time")
        else:
            h = int(t[:2])
            if h < 7 or h >= 20:
                add(i, "Time", f"Starts at {t} — check AM/PM")
        if i.get("end_date") and i.get("end_date") != i.get("date"):
            add(i, "Time", f"Runs past midnight into {i['end_date']} — end time wrong")
    # duplicates: same customer on the same day more than once
    seen = defaultdict(list)
    for i in cust:
        key = ((i.get("customer_name") or i.get("title") or "").split(" - ")[0].strip().lower(), i.get("date"))
        seen[key].append(i)
    for (name, d), lst in seen.items():
        if len(lst) > 1 and name:
            reps = sorted({r for x in lst for r in (x.get("with") or ["no rep"])})
            add(lst[0], "Duplicate", f"Booked {len(lst)} times that day ({', '.join(reps)}) — move or reassign, don't rebook")
    # double-booked reps
    by_rep = defaultdict(list)
    for i in cust:
        for r in i.get("with") or []:
            if i.get("time"):
                by_rep[(r, i["date"], i["time"])].append(i)
    for (r, d, t), lst in by_rep.items():
        names = {(x.get("customer_name") or x.get("title") or "").split(" - ")[0].strip().lower() for x in lst}
        if len(names) > 1:
            add(lst[0], "Double-booked", f"{r} has {len(names)} customers at {t}: " + ", ".join(sorted(x.get('customer_name') or x.get('title') for x in lst)))
    # contradictory availability blocks
    blocks = defaultdict(set)
    for i in appts:
        t = (i.get("title") or "").lower()
        for r in i.get("with") or []:
            if "unavailable" in t:
                blocks[r].add("un")
            elif "available" in t:
                blocks[r].add("av")
    for r, s in blocks.items():
        if s == {"un", "av"}:
            issues.append({"date": None, "time": None, "title": "", "customer": "—", "rep": r, "kind": "Calendar",
                           "why": f"{r}'s calendar says both 'available' and 'unavailable' for appointments — booking team can't tell"})
    return cust, issues
