# Weekly Financials page (page 1 of the Monday Sales Manager Report)

Read-only. QuickBooks and EaveSide are only read here. Never create, edit, pay or
send anything in QuickBooks. Files go in `<data_dir>/fin/`.

## 1. QuickBooks pulls (call `company_info` first) -> write `fin/qb.json`

Run these as one subagent, or do them yourself:

1. **Balance sheet as of TODAY.** Call `qbo_accounting_get_balance_sheet` with start_date = end_date = TODAY.
   - `cash.sweep` is "Arvest Sweep Checking (3923)".
   - `cash.checking` is "Checking (6669)".
   - `cash.checking_sweep_total` = sweep + checking. Checking sweeps into 3923, so the page shows them ONCE as one bank balance.
   - `cash.undeposited` is "Undeposited Funds".
   - `cards`: one entry per Credit Cards account with a non-zero balance, AMEX first. Each is `{name, bal}`.
   - Also note the A/R line, for the checks.
2. **A/P aging summary.**
   - Call `qbo_accounting_get_ap_aging_summary` with top_n 15.
   - `ap.total` = the total owed.
   - `ap.abc.net` = ABC Supply's total.
   - `ap.qxo.net` = QXO's total.
3. **ABC unpaid bills.** Call `qbo_billpay_get_bills` with vendor_name "ABC Supply" and status unpaid.
   - `ap.abc.due_now` = summary.totalOpenAmount of the call with due_date_to = last day of the current month.
   - `ap.abc.later` = summary.totalOpenAmount of the call with due_date_from = first day of next month.
   - `ap.abc.credits` = net − due_now − later.
4. **QXO.**
   - Call `qbo_billpay_get_bills` with vendor_name "QXO" and status unpaid. Use its totalOpenAmount and due dates.
   - `ap.qxo.due_now` = the amount due by the end of the month.
   - `ap.qxo.later` = the rest.
   - `ap.qxo.credits` = net − due_now − later.
5. **Bills due in the next 14 days.**
   - Call `qbo_billpay_get_bills` with status unpaid and due_date_to = TODAY+14. Use summary.totalOpenAmount, which includes anything overdue.
   - Also make the same call with vendor_name "ABC Supply".
   - `out.through` = TODAY+14, for example "Mon 1/11".
   - `out.rows`, in this order:
     - [0] `{what:"ABC Supply bills", when:<range>, amt:<ABC due by TODAY+14>}`
     - [1] `{what:"Other bills (top 3 vendors named)", when:<range>, amt:<all minus ABC>}`
     - Do NOT add a payroll row here: fin_prep.py builds the payroll, commission, tax and crew rows itself (section 2b).
   - Add `{what:"AMEX statement", amt:null}` and `{what:"Loan payments", amt:null}` rows. They show as unknown.
6. **checks**: a list of short plain sentences for Tabitha. Only include real problems:
   - The A/R aging total and the balance sheet A/R differ by more than $5K.
   - The AMEX payment and loan payments aren't in QuickBooks as bills.
   - Any vendor with a bill more than 30 days overdue over $1K.

`as_of` = "Mon M/D/YYYY".

## 2. EaveSide pulls

1. **Ready to collect.** Call `list_jobs` with pipeline ready_to_collect and limit 200.
   - The answer is large, so save the raw JSON answer to `fin/rtc.json`.
2. **Jobs in production.**
   - Call `list_jobs` with pipeline in_production and limit 100.
   - For each job, call `get_job_financials`. Write `fin/wip.json` as an array of `{job_number, customer, rep, stage, contract_amount, contract_basis, collected_total, warranty}`.
   - `stage` is "Wrapping up" for post_production, otherwise "Production".
   - `contract_basis` is margin_revenue. It's used when contract_amount is 0.
   - `warranty` is true when the work_type contains "Warranty".

## 2b. Payroll, commissions and crew pay

1. **Payslips (QuickBooks).**
   - Call `qbo_payroll_get_payslips` with input `{"pay_date_range":{"start_date":<TODAY-42>,"end_date":<TODAY+7>},"limit":20}`.
   - Page with `page_info.end_cursor` as `after` until `has_next_page` is false.
   - Write one JSON line per payslip to `fin/payslips.jsonl` as `{name, pay_date, gross}`, where name is first + last name and gross is gross_pay.current_amount.
   - The `qbo_payroll_get_company_last_payroll_run` tool returns only part of the run, so don't use it.
   - fin_prep.py then works out:
     - **office and hourly payroll:** the average for the people in its OFFICE list, which is steady every week;
     - **each rep's regular draw.**
   - If a new office or hourly person appears on payroll, add them to OFFICE in your local fin_prep.py and say so in the email.
2. **Commissions on jobs about to collect (EaveSide).** These are the jobs in Invoicing for 60 days or less with a balance due, plus every Wrapping up job.
   - For each job, call `get_job_financials`.
   - Write `fin/comm.json` as an array of `{job_number, customer, stage, margin_revenue, commission_computed, commission_booked, commission_unpaid, commission_owed_on_collection}`.
   - commission_owed_on_collection = computed − (booked − unpaid), floored at 0.
   - Final commission is paid after final payment, so this is what goes out as these jobs collect.
3. **Crew checks (EaveSide).** Crews are paid as subcontractors by check, not through payroll.
   - Call `list_crew_assignments` for every in_production and pre_production job.
   - Keep the assignments that are not declined or cancelled and whose end_date (or start_date) falls between TODAY−7 and TODAY+14.
   - Write `fin/crew.json` as `{window:{from,to}, rows:[...], total_crew_pay}`.
   - Also add to `checks` the last 5 weeks of QuickBooks crew labor ("Total for Cost of labor" from `profit_loss_quickbooks_account`, TODAY−35 to TODAY−1) as a weekly average. This is a sanity check.

## 3. Build

```
python3 sales-report/fin_prep.py <data_dir> <TODAY>
python3 sales-report/financials.py <data_dir>/fin/data.json <data_dir>/fin/Financials-<TODAY>.html
NODE_PATH=$(npm root -g) node sales-report/pdf.js <abs fin html> <abs fin pdf>
```

The page must be exactly 1 page.

Put it in front of the sales report:

```
pdfunite <fin pdf> <sales report pdf> <data_dir>/Sales-Manager-Report-<TODAY>-final.pdf
```

Attach the merged PDF.

If any QuickBooks pull fails, send the sales report without the financial page and say so in the email.
