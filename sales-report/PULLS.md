# Sales Manager Report: data pulls

`report.py <data_dir> <YYYY-MM-DD>` reads the nine JSON files below from `<data_dir>` and writes these files:
- `Sales-Manager-Report-<date>.html`
- `Next-Steps-<date>.csv`
- `rep_metrics.json` (per-rep numbers to use when writing talking points)

All pulls are **read-only** EaveSide calls. Run each numbered block in its own subagent. Each subagent writes the file with python, so the raw output stays out of context, and reports back counts only.

Dates below use these names:
- TODAY = the run date (America/Chicago)
- LY0 = Jan 1 of last year
- P90 = TODAY minus 90 days
- C200 = TODAY minus 200 days
- A14 = TODAY minus 14 days

## 1. sold.json, closed_profit.json, insurance_ids.json
1. Sold jobs. Call `list_sold_jobs` date="approved" payment="all" for each calendar month from LY0 through TODAY. Each call caps at 500 rows: if a month returns truncated=true or exactly 500 rows, split it in halves and pull again. Write `sold.json` as an array of `{job_id, job_number, customer_name, address, date (approved date), rep, office, status, contract_amount, balance_due}`, deduped by job_id.
2. Closed-job margin. Call `list_sold_jobs` date="installed" payment="paid" from=P90 to=TODAY include_profit=true. These are jobs installed in the last 90 days and paid in full. It caps at 300 jobs: if it returns 300, split the window and pull again. Write `closed_profit.json` as an array of the jobs, keeping every field (job_id, customer_name, date, rep, status, contract_amount, net_revenue, gross_profit, margin_pct, cost_basis, commission_projected, gross_profit_after_commission, profit_missing). report.py uses only cost_basis == "actual" rows.
3. Insurance flag. Call `list_jobs` insurance=true include_finished=true include_dead=true limit=200 sort="created", paging with offset=next_offset until next_offset is gone. Write `insurance_ids.json` as an array of job_ids. The count must equal `total`.

## 2. ar.json
Call `ar_aging_report` per_bucket=500 split_by="rep". For any invoice whose job has no rep, call `get_job` to get the rep and status.

Write `ar.json` as `{"as_of": TODAY, "summary", "split", "invoices": [...]}`. Each invoice is `{invoice_number, job_id, customer_name, job_address, issue_date, due_date, total, balance_due, amount_paid (= total - balance_due), days_past_due (TODAY - due_date, 0 if not yet due), bucket, rep, job_status, invoice_status, sent}`.

The invoice balances must add up to the grand total.

## 3. jobs_cohort.json
Call `list_jobs` include_dead=true include_finished=true include_milestones=true include_first_contact=true created_from=C200 limit=200 sort="created", paging until next_offset is gone. The row count must equal `total`.

Write an array of `{job_id, customer_name, address, status, status_label, rep, insurance, work_type, lead_source, source_group, contract_amount, estimated_value, created_at, closed_on, first_contact_at, first_contact_minutes, last_contact_at, milestones (whole object)}`.

## 4. leads.json, approvals.json, goals.json
1. Leads. Call `list_jobs` pipeline="unsigned" include_first_contact=true include_milestones=true limit=200, paging until next_offset is gone. Write `leads.json` as an array of `{job_id, customer_name, city, state, status, status_label, lead_mark, rep, insurance, value (contract_amount, else estimated_value, else value), lead_source, created_at, next_action (whole object or null), first_contact_at, first_contact_minutes, last_contact_at, appointment_booked, inspection_done, estimate_made, proposal_sent}`.
2. Approvals. Call `list_approvals` with no tab and write the full result to `approvals.json`.
3. Goals. Call `list_goals` month=<this month> year=<this year> and write `goals.json` as `{"month": <that result>}`. report.py finds `company_revenue_targets` with month equal to this month.

## 5. appts.json
Call `get_calendar` everyone=true date=A14 days=14 only="appointment". This covers the 14 days before today.

Keep appointments that have a job_id and are not cancelled. Skip test customers and Will Shaner. For each job, use its latest appointment, with times in Central:
- `get_job_activity` limit=30: has_note_after is true if a person logged a note, call, text, email or site visit after the appointment start. Automated notes, status changes and "Appt set for…" messages don't count.
- `list_job_photos`: has_photo_after is true if any photo was taken or created after the appointment start.
- `get_estimates`: has_estimate is true if any estimate exists.

Write an array of `{job_id, customer_name, city, appt_date, appt_time, appt_title, rep, has_note_after, has_photo_after, has_estimate, last_update_at, errors}`.

## 6. closed_fin.json (margin leaks: estimated vs actual GP; runs after block 1)
The $400 self-gen bonus is not a job cost. If a job's notes show a self-gen exclusion, add `selfgen: 400` to that row. Otherwise report.py treats other costs of exactly $400 as the self-gen and takes it out of costs.
For every job in `closed_profit.json` with cost_basis == "actual", call `get_job_financials` job_id=<id> (read-only). Split the jobs across about 4 parallel subagents; each writes its part with python and reports counts only. Keep these fields from each result, merged with the job's {job_id, job_number, customer_name, rep, date} from closed_profit.json: contract_amount, margin_revenue, margin_costs, material_cost, material_actual, labor_cost, crew_pay_total, additional_costs, total_costs, recorded_costs, estimate_budget_costs, cost_parts, gross_profit, margin_pct, cost_basis, costs_incomplete, cost_data_known, actual_cost_data_known, commission_projected, gross_profit_after_commission, invoiced_total, collected_total. If a call errors, write {"job_id": ..., "error": "..."} for it. Combine into `closed_fin.json` (an array); the count must equal the number of actual-cost jobs.
report.py compares each job's actual gross profit with its estimate budget (estimated GP = revenue − estimate_budget_costs). ANY job that finished under its estimated GP is a margin leak (George's rule: flag every slip). The margin pages show only jobs MOVED TO CLOSED THIS WEEK (block 7). It adds a company "Jobs closed this week" page listing every one of those jobs against its estimated margin, a "GP vs estimate" scorecard column, and a red margin-leak table plus a coaching item on each rep's page. If closed_fin.json is missing, those parts are skipped.

## 7. closed_week_fin.json (jobs moved to Closed this week)
Call `list_jobs` pipeline="closed" closed_from=<TODAY−6> closed_to=TODAY limit=200 (page with next_offset). For every job, call `get_job_financials` job_id=<id> (read-only) and keep the same fields as block 6, merged with {job_id, job_number, customer_name, rep, closed_on, work_type, warranty: true if work_type contains "warranty"}. Write `closed_week_fin.json` as an array; the count must equal list_jobs `total`. report.py compares every non-warranty job with its estimated margin and lists any job that was closed without all actual costs in.

## Talking points: talk.json (written by the run, optional)
Format:
`{"top5": "<h2>Top 5 for George &amp; Rick today</h2><ol>…</ol>", "office": {"Kansas City": "<ul>…</ul>", ...}, "reps": {"<rep name exactly as in SALES>": {"good": [...], "bad": [...], "coach": [...]}}}`

report.py already writes the numbers-driven "Going well" and "Needs attention" bullets, and default coaching, on every rep page. Use talk.json only for specifics the numbers can't show:
- named jobs, customers and $
- what get_job_activity shows
- the exact question to ask

Don't repeat a bullet report.py already writes. Custom coaching is listed first, and each rep shows at most 5 coaching items. Run report.py once to get rep_metrics.json, then write talk.json and run it again.

## PDF
```
NODE_PATH=$(npm root -g) node pdf.js <abs html path> <abs pdf path>
```

## Weekly rep packets
Every report.py run also writes:
- `<data_dir>/reps/<rep-slug>-<date>.html`: that rep's office overview, then their own pages, with "Your focus this week" (rep-facing) in place of the manager coaching.
- `<data_dir>/reps/manifest.json`: `[{rep, office, email, html, pdf}]`. The emails were confirmed by George on 12/18 (first initial + last name @roofingforce.com; Ricky Davis Jr. = rmdavis@).

In talk.json, `reps[<name>].focus` adds rep-facing items. Write those to the rep, in second person, with no manager-only remarks. Render each packet with pdf.js to the `pdf` path in the manifest.

Office managers (`OFFICE_MANAGERS` in report.py): Solomon Grant (Fort Smith), Brett Primm (Wichita) and Mike Youngblood (St Louis). Their packet also has a "Your team" section, with every other rep's pages in their office, including the manager coaching points. In the manifest these are marked `office_manager: true`.

## Daily appointment check (appt_check.py)
Window: the previous business day. On Monday it covers Friday through Sunday.
1. Call `get_calendar` everyone=true date=<first day> days=<1, or 3 on Monday> only="appointment". Keep customer appointments that have a job_id and are not cancelled.
2. For each job (most recent appointment in the window as the reference time, America/Chicago), in parallel subagents:
   - `get_job_activity` limit=30: has_note_after is true if a person logged a note, call, text, email or site visit after the appointment start. Automated notes, status changes and "Appt set for…" messages don't count.
   - `list_job_photos`: has_photo_after is true if a photo was taken or created after the appointment start.
   - `get_estimates`: has_estimate is true if any estimate exists.
   - `list_job_tasks`: next_step = the open task with the earliest due date, as {title, due}, or null if there is no open task.
3. Write `appts_day.json` as an array of `{job_id, customer_name, city, appt_date, appt_time, appt_title, rep, status_label, has_note_after, has_photo_after, has_estimate, next_step, errors}`.
4. Run `python3 sales-report/appt_check.py <data_dir> <TODAY>`. It keeps the sales team only and writes `Appt-Check-<TODAY>.html` (render with pdf.js) and `appt_email.html` (the email body).

## Monthly ranking (rank.py)
AS_OF = the last day of the previous month.
1. Run the 7 pull blocks above, then `python3 report.py <data_dir> <AS_OF>`. It writes rep_metrics.json and reps/manifest.json as of AS_OF.
2. Closed jobs year to date: call `list_sold_jobs` date="installed" payment="paid" include_profit=true from Jan 1 of AS_OF's year to AS_OF, split into windows of at most 3 months. Each call caps at 300 jobs: split further if one hits 300. Write the combined jobs, deduped by job_id, to `closed_ytd.json`.
3. Optionally write `rank_notes.json` as `{"<rep>": "why"}`, a specific one-line reason per rep. Otherwise rank.py writes one from the numbers.
4. Run `python3 sales-report/rank.py <data_dir> <AS_OF>` and render `Rep-Ranking-<AS_OF>.html` with pdf.js.
Fixed rules live in rank.py: EXCLUDE (Adrianna Davis), UNRANKED_MANAGERS (Solomon Grant) and CONTEXT (Dusty Ericksen's storm year).

## Pre-close check (preclose.py)
Rule: closed jobs are never edited. Every fix is made before a job moves to closed and before the rep's final commission is paid.
1. `list_jobs` pipeline="ready_to_collect" limit=200, plus `list_jobs` pipeline="in_production" and keep status "post_production" (Wrapping up). Skip test leads.
2. Split the jobs across about 4 subagents. Each one follows `sales-report/PRECLOSE_BRIEF.md` (read-only) and writes one JSON object per job, including `invoiced_total`, `invoiced` and a `recon` object (the job's EaveSide reconciliation status and Crew tab pay; see the brief). Jobs that aren't invoiced get status NOT_INVOICED and are not checked, because their costs may still be coming in.
3. Merge into `preclose.json`, mapping COMMISSION_OVERBOOKED to COMMISSION_MISMATCH. Then run `python3 sales-report/preclose.py <data_dir> <TODAY>`. It writes `Pre-Close-Check-<TODAY>.html` (render with pdf.js) and `preclose_email.html`.
4. Reconciliation clean? A job with no fixes only counts as clear once its reconciliation is clean: it has been run, every match is reviewed, no invoice line is left unmatched (over $100), every budgeted material line has a cost, Crew tab pay equals labor posted, and nothing is hand-entered. See RECONCILIATION_PROCEDURE.md.
