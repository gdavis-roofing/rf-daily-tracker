# Pre-close check (READ-ONLY in EaveSide)

Roofing Force's rule: closed jobs are never edited. Every adjustment to a job's estimate, costs, invoices and commission must be made BEFORE the job is moved to closed and BEFORE the rep's final commission is paid. This check looks at jobs in "Ready to collect" (payments_invoicing) and "Wrapping up" and lists what must be fixed first.

NEVER call any EaveSide tool that writes (no update_*, create_*, add_*, send_*, record_*, set_*, approve_*, rebuild_*, reprice_*, save_*, submit_*, assign_*, email_*, text_*). Read only. Load schemas with ToolSearch, e.g. "select:mcp__EaveSide__get_job_financials,mcp__EaveSide__get_estimates,mcp__EaveSide__get_estimate,mcp__EaveSide__get_job_material_reconciliation,mcp__EaveSide__list_crew_assignments,mcp__EaveSide__list_invoices,mcp__EaveSide__get_job_activity,mcp__EaveSide__list_job_documents".
Outputs can be big: extract only what you need (write raw output to a scratch file inside your own folder and parse it with python if needed).

## Per job, pull
1. get_job_financials(job_id): margin_revenue, contract_amount, material_cost (budget), material_actual, labor_cost (budget), crew_pay_total, additional_costs (other costs) and any breakdown/notes, estimate_budget_costs, margin_costs, cost_basis, costs_incomplete, commission_projected, invoiced_total, collected_total, balance.
2. get_estimates(job_id): primary estimate name/status/sell; other estimates.
3. get_estimate(primary estimate id): only to find (a) lines with quantity > 0 and cost_total 0 (or unit_cost 0) in material/labor — unpriced work; (b) a manual (is_manual true) field-shingle line with unit SQ and unit_cost < $75 (bundle price keyed per square).
4. get_job_material_reconciliation(job_id): estimate material lines with no matched receipt (> $100), invoices coded to another job or 999 SHOP/MISC, unreadable receipts, unreviewed matches.
5. If crew pay > labor budget: list_crew_assignments / get_job_activity to see if there is a revised labor order or a note explaining it.
6. If other costs > 0: get_job_activity (or financial notes) to see what they are. Look for commission, self-gen, bonus, a check to a rep, paint/material for another job, dumpster, permit.

## Reconciliation clean? (every invoiced job, always record it)
George's goal: if everything is entered correctly, the job's EaveSide reconciliation comes out clean, and a job only closes once it does. For every invoiced job, record a "recon" object from get_job_material_reconciliation(job_id) and list_crew_assignments(job_id):
- run=null (no saved run) or enabled=false → "recon": {"run": false}. Do not run it yourself (read-only).
- Otherwise: {"run": true, "saved_at", "incomplete", "docs_pending" (documents_pending), "docs_failed" (documents_failed), "unreviewed" (unreviewed_lines),
  "unmatched_n" (count of unmatched_invoice_lines), "unmatched_amt" (sum of their amounts),
  "budget_no_cost": [{"line": description, "est": estimated_amount}] for material-category estimate lines with estimated_amount > 100 and charged_amount null,
  "crew_tab" (sum of crew_pay on assignments, skip nulls), "crew_posted" (crew_pay_total from get_job_financials),
  "hand_entries": a list of costs entered by hand in EaveSide ("Entered here") ONLY if a read tool shows the cost source; otherwise null}.
The report decides "clean" from these fields; don't add issue codes for them.

## Who owns what
- Bookkeeper = Tabitha Schulze (costs, receipts, coding, commission tool).
- Operations manager = Marvin Rangel Ramirez (crew pay, labor orders, punch lists, purchase orders, GP-gap notes). Use owner "operations" for anything the brief used to call production or production manager.

## Company rules (don't flag these)
- The $400 self-gen bonus is paid to the rep, is NOT a job cost and is NOT counted against the rep's commission (EaveSide notes it as "Excluded $400 of Other Direct Cost — Review from hitting commission. Reason: self gen"). Never flag it. Leave it out of other costs and add it back when you work out actual GP. Record it as "selfgen": 400 on the job.
- Commission plan (% of revenue, by margin BEFORE commission = actual GP ÷ revenue with the $400 self-gen added back): 40% margin pays 10%; above 40 the extra is split 50/50 (42% → 11%); below 40 it drops point for point (39% → 9%, 37% → 7%) down to 34% → 4%; under 34% a guaranteed 4%. Flag COMMISSION_MISMATCH when commission booked or paid differs from the plan amount by more than $25. Always record commission_booked, commission_paid (if shown), commission_computed and pre_commission_margin_pct.
- Final commission is only paid after final payment is received. Commission paid before close is an advance: flag it only if booked or paid is ABOVE what EaveSide computes (COMMISSION_MISMATCH), or if final commission was paid while a balance is still due. Always record balance_due.

## Checks (use these codes)
- PRIMARY_MISMATCH: primary estimate sell differs from contract/margin_revenue by > 2% and > $250, OR primary estimate is a draft, returns sheet, repair-only or a trade not sold. Owner: rep.
- UNPRICED_SCOPE: lines with qty > 0 but $0 cost, or job trade_types/work notes show scope (gutters, metal, decking) not on the primary estimate. Owner: rep.
- PRICING_ERROR: manual field-shingle line per SQ under $75, or accessory lines priced at pennies. Owner: rep / estimating.
- COSTS_INCOMPLETE: cost_basis not "actual" or costs_incomplete true, or no material cost recorded on a job that clearly had materials. Owner: bookkeeper.
- MISSING_RECEIPTS: material lines with no receipt (> $100 total) or other costs with no receipt; unreadable receipts. Owner: office / whoever bought.
- MISCODED_COST: supplier invoices for this job coded to 999 SHOP/MISC or another job, or costs here that belong to another job. Owner: bookkeeper.
- LABOR_OVER_ORDER: crew_pay_total > labor budget by > $100 and > 3% with no revised labor order or note. Owner: operations.
- COMMISSION_MISMATCH: commission booked/paid above what EaveSide computes, or final commission paid with a balance still due. Owner: bookkeeper.
- COMMISSION_IN_COSTS: a commission check or rep payment (NOT the $400 self-gen) booked in other costs (should be in the commission tool). Owner: bookkeeper.
- OTHER_COSTS_UNEXPLAINED: other costs > $300 that are not itemized / explained. Owner: bookkeeper.
- INVOICE_MISMATCH: invoiced_total < margin_revenue (or contract) by > $50, no invoice, or change orders/add-ons done but not invoiced. Owner: office.
- GP_GAP: actual GP below estimated GP (rev − estimate budget) by > 1 point of revenue, with no written reason. Owner: operations. Give est %, actual %, $ gap.
- BALANCE_DUE: money still owed (info only; can't close until collected). Owner: office.
Severity: "fix" for anything that changes the numbers; "info" for BALANCE_DUE.
Warranty / no-contract jobs: only check costs (COSTS_INCOMPLETE, MISSING_RECEIPTS, MISCODED_COST, LABOR_OVER_ORDER); note "warranty — cost only".

## Output
Write JSON to the path given: a list, one object per job:
{"job_id","job_number","customer_name","rep","stage","work_type","revenue","est_gp_pct","act_gp_pct","gp_gap_dollars","balance_due",
 "issues":[{"code","owner","detail (one plain sentence with $ amounts)","amount"}],
 "recon": {...see "Reconciliation clean?"},
 "status": "CLEAR" (no fix issues) | "FIX" | "ERROR", "summary": "one short sentence"}
Be specific in details (names, $ amounts, invoice numbers). Don't invent: if you couldn't verify something, say "could not verify".
When done, reply ONLY with: jobs checked, CLEAR count, FIX count, and the 5 biggest problems in one line each. Do not paste the JSON.
