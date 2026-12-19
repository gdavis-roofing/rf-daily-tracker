# Job-cost procedure: a clean EaveSide reconciliation

Goal (George, Dec 2026): if everything is entered correctly, every job's EaveSide reconciliation comes out clean, and a job doesn't close until it does.
**Clean** = every invoice read and every match reviewed, no unmatched invoice lines (over $100), every budgeted line has its cost, Crew tab pay = labor posted, nothing hand-entered in EaveSide.

## Six rules
1. **QuickBooks is the only way a cost gets in.** No "Entered here" costs in EaveSide. (Tabitha)
2. **Every bill has its invoice PDF attached to the job**, because the reconciliation only matches documents it can read. (Tabitha)
3. **Every bill line is tagged to the right job in QuickBooks.** Multi-job bills get one line per job; shop/stock items go to 999 SHOP. Gutter-sub bills (labor and material) are coded to Gutter Labor, because the estimate budgets gutters as labor. (Tabitha)
4. **The estimate has a line for everything we pay for:** permit, warranty, porta-potty, dumpster, safety fence, equipment plus delivery/pickup fees, and fuel. (Reps; George owns the template)
5. **The estimate is final and matches the contract before production.** Changes go in as change orders or new versions. (Reps)
6. **Crew tab pay = what we actually owe the crew**, updated before paying. (Marvin)

## At close-out
1. Make sure there are no "Entered here" costs and every bill has synced from QuickBooks.
2. Run Financials › Reconcile documents.
3. Review every match. Match or move every unmatched line.
4. Post or explain every budgeted line that has no cost.
5. Marvin: Crew tab = labor posted, punch list done, work reviews approved, a note on any GP gap.
6. Commission by the plan; pay final commission only after final payment; then close the job.

Until EaveSide adds an Equipment category: keep equipment, permits and fees as estimate lines (they show under material), attach the invoice, and match it during review.

## Automated check
preclose.py reads each job's `recon` object (see PRECLOSE_BRIEF.md) and lists jobs whose reconciliation isn't clean. A job with no other fixes is "clear to close" only once its reconciliation is clean. Hand entries can't be seen by the tools, so step 1 stays manual.
