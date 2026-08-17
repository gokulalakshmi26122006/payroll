# PayrollPro_Fixed — Implementation Plan: Wire Up the Broken Monthly-Question Features

## How to use this document

Paste this whole document as your first message in a new chat, along with the
`august6payroll.zip` file (the PayrollPro_Fixed project). Ask Claude to work through
the phases in order, testing each one against real data before moving to the next.

This plan was produced by actually reading every relevant file in the codebase
(`Modules/*.py`, `app.py`, `database.py`, `index (1).html`) and tracing each
feature's data flow from the UI file-input, through `collectPayrollFormData()`,
to `/run-payroll`, into `module_8_runpayroll.py`, and finally into
`module_6_pfmode.py::process_payroll_task()` — not guessed from the UI alone.

---

## 0. Project context (read this first)

**Stack:** Flask + PostgreSQL (`psycopg2`), pandas/openpyxl for Excel processing,
a single-page vanilla-JS frontend (`index (1).html`), background payroll jobs run
in a `ThreadPoolExecutor` (see `module_6_pfmode.py::process_payroll_task`).

**Key files:**
- `app.py` — registers every `Modules/module_*.py`'s Flask routes into the main app.
  New modules MUST be added to the `modules_list` array here or their routes never load.
- `database.py` — `db_fetchone` / `db_fetchall` / `db_execute` / `get_bg_db()` (background threads
  can't use Flask's `g`, they open their own connection via `get_bg_db()`).
- `Modules/module_1_auth.py` — `token_required`, `role_required([...])` decorators,
  `ROLE_ADMIN`, `ROLE_HR`, `ROLE_VIEWER`, `BASE_DIR`, `ACTIVE_PAYROLL_REGISTRY` (in-memory
  job status/result cache keyed by `user_id`).
- `Modules/module_3_master.py` — shared helpers used everywhere: `load_data()` (auto-detects
  the header row in a messy Excel), `normalize_id()` (turns `123.0`/`"123"`/`" 123 "` into `"123"`),
  `safe_get()` / `safe_get_str()`, `POSSIBLE_ID_COLS`, `POSSIBLE_LOCATION_COLS`,
  `POSSIBLE_TOTAL_DAYS_COLS`.
- `Modules/module_6_pfmode.py` — **the actual payroll engine**. Runs in a background thread
  (`process_payroll_task`). This is where salary math happens: PF modes 1–4, gross-up calc,
  transfer/attendance/OT merges, the final wage-sheet DataFrame and `.xlsx` export.
- `Modules/module_7_uploadattendance.py` — staging endpoints for attendance/salary-hold files.
- `Modules/module_8_runpayroll.py` — `/run-payroll` and `/api/run-payroll`: receives the
  multipart form, stages files to `uploads/`, inserts a `payroll_jobs` row, kicks off the
  background thread.
- `Modules/module_9_download.py` — wage sheet / PF report / bank statement / payslip downloads.
- `index (1).html` — frontend. Search for `collectPayrollFormData()` (~line 4918) to see
  exactly which file inputs get attached to the `/run-payroll` request, and
  `handleMonthlyFileUpload()` (~line 4756) for the "Monthly Questions" step UI wiring.

**Column-name conventions to follow religiously** (used everywhere, don't invent new ones):
- Employee ID: check against `POSSIBLE_ID_COLS` (`code`, `employee id`, `emp code`, etc.)
- Always call `normalize_id()` on any Employee ID column before merging/joining.
- Use `load_data(path, sheet_name=...)` instead of raw `pd.read_excel()` — it auto-detects
  header rows, which real uploaded files need (see `find_header_row()`).
- Master file's real column names (from the actual sample file,
  `Sample/Updated Master File  (1).xlsx`, sheet `"Working 1"`): `Code`, `Employee Name`,
  `Fixed Basic 51%`, `Fixed HRA`, `Conveyance`, `Fixed Sodexo`, `Fixed Other Allowance`,
  `Fixed Special Allowance`, `EPF 12%`, `ESI 3.25%`, `Bonus `, `Basic Pay `,
  `Dearness Allowance`, `Other Allowance`, `LTA `, `Leave encashment`, `Daily Allowance`,
  `Inclusion Total`, `Statutory Bonus`, `Value Of House Accomodation` (sic — no second "m"),
  `Any Contribution Paid By The Employer To Any Pension Or Provident Fund 12%`,
  `Conveyance Allowance`, `Sum Paid To Defray Special Expenses`,
  `House Rent Allowance (HRA)`, `Any Remuneration Paid Towards Award/ Settlement`,
  `Any Overtime Allowance`, `Any Commission`,
  `Any Gratuity Payable On The Termination Of Employment`,
  `Any Retrenchment Compensation / Retirement Benefit Payable To The Employee Or Any Ex Gratia Payment`,
  `Exclusion Total`, `Gross`, `Employee EPF 12%`, `Employee ESI .75%`, `Professional Tax`,
  `LWF`, `Deduction Total`, `Take Home`.

**Sample files already in the repo** (`Sample/` folder) — use these for real-data testing:
`OT template.xlsx`, `lop_reversal (1).xlsx` (columns: `code`, `month`, `lop_days` — currently
unused despite the name!), `salary hold.xlsx`, `Sales commission.xlsx`,
`Updated Master File  (1).xlsx`.

---

## 1. Ground truth: what is actually broken (verified by code inspection)

| Feature | Frontend UI | File reaches `/run-payroll`? | Backend reads/processes it? | Verdict |
|---|:---:|:---:|:---:|---|
| Sales Commission | ✅ (`salesCommissionFile`) | ❌ — **not in `fileFields` array** in `collectPayrollFormData()` | ❌ | **Fully broken — file never leaves the browser** |
| Increment | ✅ (`incrementFile`) | ❌ — **not in `fileFields` array** | ❌ | **Fully broken — file never leaves the browser** |
| Promotion | ✅ (`promotionsFile`) | ✅ as form field `promotions` | ❌ — no module reads `request.files.get("promotions")` | **Broken — silently dropped server-side** |
| VPF | ✅ (`vpfFile`) | ✅ as form field `vpf_file` | ❌ — no module reads it; also `vpfRangeForm` UI (from/to date + "Gross - LOP - PF - VPF" note) has no backend counterpart at all | **Broken — silently dropped server-side** |
| LOP (as a distinct deduction, not just "Payable Days") | ✅ (via attendance file) | ✅ | ⚠️ Partial — `module_6_pfmode.py` only extracts a `Payable Days` column from the attendance file if its header matches `POSSIBLE_TOTAL_DAYS_COLS`; there is no LOP **amount** deduction line anywhere in the net-salary formula | **Half-built** |
| LOP Reversal | ✅ (`lopReversalFile`) | ✅ as form field `lop_reversal` | ❌ — no module reads it | **Broken — silently dropped server-side** |
| Salary Hold | ✅ | ✅ as `salary_hold_file` (+ `salary_hold_manual` JSON) | ✅ **Works** — flags `Payroll Status = "Salary Hold"` and excludes those rows from totals in `module_9_download.py` | **Working** |
| New Deduction | ✅ (`otherDedFile`) | ✅ as form field `other_deductions` | ❌ — no module reads it | **Broken — silently dropped server-side** |
| Employee Separation | (none pre-existing) | n/a | ✅ Already implemented separately as `separation_engine.py` + `Modules/module_11_separation.py` (delivered previously — install per its own README, not covered further here) | **Working (separate deliverable)** |

There is also a **dead endpoint bug**: the frontend calls `fetch('/prepare-payroll', ...)`
before `/run-payroll`, but no `/prepare-payroll` route exists anywhere in the Python
codebase. This needs a real route or the frontend call needs to be removed/bypassed
— confirm which with the user before deciding (Phase 0 below).

---

## 2. Design principles to follow for every fix

1. **Don't rearchitect.** Match the existing pattern: stage the file in
   `module_8_runpayroll.py`'s `input_files` dict → read it inside
   `module_6_pfmode.py::process_payroll_task()` → merge into `raw_df` on the
   normalized Employee ID → feed the resulting per-employee amount into the
   Inclusion/Exclusion/PF/Net Salary formula, same way `ot_pay` and `Payable Days`
   are handled today (read lines 188–263 of `module_6_pfmode.py` as the template).
2. **Every new merge must use `normalize_id()`** on both sides before `pd.merge`,
   exactly like the existing OT/transfer/attendance merges.
3. **Never let a missing optional file crash the run.** Wrap each new block in
   `try/except` and `print(f"[PAYROLL] X failed: {e}")`, same as existing blocks —
   the payroll run must always complete even if one add-on file is malformed.
4. **Add new output columns to `col_order`** in `module_6_pfmode.py` (around line 401)
   so they actually show up in the wage sheet — a value computed but not added to
   `col_order` silently vanishes from the Excel output. This is an easy, invisible bug
   to introduce — check for it after every phase.
5. **New Net Salary formula must stay auditable.** Current formula (line ~361):
   `net = round(fg - new_ded + ot_pay, 2)` where `fg` = final gross, `new_ded` =
   `old_ded - old_pf + fp` (recomputed deduction total). Any new deduction (VPF, new
   ad-hoc deduction, LOP amount) must be added into `new_ded`; any new addition
   (commission, increment-driven pay change) must be added into `fg`/inclusion
   *before* PF is calculated on it, if it's PF-eligible — confirm PF-eligibility
   per component with the user, don't assume.
6. **Write a companion Excel-producing test script per phase** (like
   `separation_engine.py`'s test harness) — generate synthetic input files from
   the real `Sample/` files, run `process_payroll_task` logic in isolation (extract
   the pure-calculation parts into a testable function if needed), and manually
   verify at least one employee's numbers by hand before calling a phase "done".
7. **Update `index (1).html`'s `collectPayrollFormData()`** wherever a file is
   currently missing from the `fileFields` array (Sales Commission, Increment) —
   otherwise the backend fix is unreachable from the UI no matter how correct it is.

---

## 3. Phased plan

### Phase 0 — Triage session (do this first, ask the user, don't assume)
- Confirm processing order/precedence when multiple monthly add-ons apply to the
  same employee in the same run (e.g., increment effective mid-month + LOP same month).
- Confirm whether `/prepare-payroll` should be implemented (staging/preview before
  commit) or whether the frontend should just call `/run-payroll` directly — check
  `pollStagedJobStatus()` usage to see how deep the staging flow is wired into the UI
  before deciding.
- Confirm PF-eligibility per new component (does Increment's new Basic Pay count
  toward PF base? Is Sales Commission PF-exempt like it is today under "Any
  Commission" in Exclusion Total? Is VPF employee-side, so it reduces Net Salary
  but does NOT change Employer PF Contribution?).
- Get/confirm exact expected column headers for each add-on file from the user —
  the `Sample/` files (`Sales commission.xlsx`, `lop_reversal (1).xlsx`) are the only
  ground truth available; inspect them with `pandas.read_excel` before writing parsers.

### Phase 1 — Fix the two fully-broken frontend wires (quick win, do first)
**Files:** `index (1).html`
- Add `{ id: 'salesCommissionFile', name: 'sales_commission_file' }` and
  `{ id: 'incrementFile', name: 'increment_file' }` to the `fileFields` array inside
  `collectPayrollFormData()` (~line 4918).
- Verify with browser devtools / a manual multipart request that both files now
  actually appear in the `/run-payroll` POST body.

### Phase 2 — LOP as a real deduction (not just Payable Days)
**Files:** `Modules/module_6_pfmode.py`
- Inspect `Sample/lop_reversal (1).xlsx` for its real column layout (`code`, `month`,
  `lop_days`) — note this file is a *reversal* file (adds days back), so LOP itself
  needs its own primary source; confirm with the user whether LOP amount should be
  derived from `lop_days × (Basic Pay / days-in-month)` or supplied as a pre-computed
  rupee amount in the attendance file. Implement whichever the user confirms, applied
  as a new deduction line feeding into `new_ded`.
- Add an "LOP Days", "LOP Amount" pair of output columns.

### Phase 3 — LOP Reversal
**Files:** `Modules/module_8_runpayroll.py`, `Modules/module_6_pfmode.py`
- Stage `lop_reversal` in `module_8_runpayroll.py`'s file-staging loop (~line 76),
  same pattern as `attendance`/`ot_file`.
- In `module_6_pfmode.py`, load it, group by normalized Employee ID, subtract
  reversed days/amount from whatever Phase 2 computed for LOP, floor at 0
  (never let LOP go negative).

### Phase 4 — Salary components: Increment, Promotion, Sales Commission
**Files:** `Modules/module_8_runpayroll.py`, `Modules/module_6_pfmode.py`
- Increment: merge a per-employee new Basic Pay (or delta) into `raw_df` before the
  main payroll loop; this changes the PF base, so it must land before the
  Inclusion Total calculation, not after.
- Promotion: likely just a designation/grade change with an optional pay change —
  clarify with the user whether Promotion should independently update `New
  Designation` (already an output column, currently only populated from
  `desig_col`/`cur_desig`) and/or feed a Basic Pay change like Increment.
- Sales Commission: merge into the `Any Commission` field per employee, mirroring
  how OT is merged and summed (`ot_summary = ... .groupby("Employee ID", ...).sum()`,
  lines ~153–159) — Commission is an Exclusion Total component per the existing
  column list, not PF-eligible, so it should NOT feed into PF calculation, only into
  `static_excl`/`new_exc_l`.

### Phase 5 — VPF (Voluntary Provident Fund)
**Files:** `Modules/module_6_pfmode.py`
- Read the `vpfFile` (Employee ID + VPF Amount/Percentage per the UI's own hint text
  at line 2367).
- VPF is an **employee-side** deduction — per the UI's own formula hint
  ("Gross - LOP - PF - VPF"), it reduces Net Salary but should NOT be added into
  Employer PF Contribution (`fp`) or Exclusion Total. Add it directly into `new_ded`.
- Implement the `vpfFrom`/`vpfTo` date-range UI (line 2373) as a simple validity
  window check — if the payroll month/year falls inside the saved range, apply VPF;
  otherwise skip. Confirm with the user whether this range logic is actually needed
  for v1 or can be deferred (it's UI-only today, no backend consumes it at all).

### Phase 6 — New (ad-hoc) Deduction
**Files:** `Modules/module_6_pfmode.py`
- Read the `otherDedFile` (Employee ID + Deduction Amount + optional Label/Reason —
  confirm exact headers with the user or from a fresh sample file).
- Sum per employee, add into `new_ded`. Consider surfacing the deduction label as
  its own output column (e.g., "Other Deduction Reason") for payslip transparency —
  check `payslip.py` to see if payslips need updating too.

### Phase 7 — Wire `/prepare-payroll` (only if Phase 0 confirms it's needed)
**Files:** new route in `module_8_runpayroll.py` or a new module
- Should mirror `/run-payroll`'s staging logic but return a **preview** (row counts,
  detected columns per uploaded file, any obvious mismatches) without committing a
  `payroll_jobs` row or running the background thread — check `pollStagedJobStatus()`
  in the frontend for the exact response shape it expects.

### Phase 8 — Regression test everything together
- Run a full payroll with ALL add-on files attached simultaneously (increment +
  promotion + commission + LOP + LOP reversal + VPF + new deduction + salary hold,
  on overlapping employee IDs) against a copy of `Sample/Updated Master File  (1).xlsx`.
- For at least 2 employees, hand-calculate the expected Net Salary end-to-end and
  assert the wage sheet matches exactly.
- Confirm no previously-working feature (Salary Hold, OT, Transfer, PF modes 1–4,
  Employee Separation module) regressed.

---

## 4. Definition of done (per phase)

A phase is NOT done until:
1. The relevant file is staged, read, merged, and its effect is visible in the
   final wage sheet's `col_order` list (i.e., you can point to a specific output
   column and its correct value in a generated `.xlsx`).
2. At least one hand-verified numeric example is shown in the response (like the
   Employee Separation module's "Basic Pay 142,632 → prorated 32,207.23" check).
3. A malformed/missing file for that feature does not crash the payroll run — verify
   by literally omitting the file and re-running.
4. `col_order` and any new columns are confirmed present in the actual output
   `.xlsx` by opening it with pandas/openpyxl, not just by reading the code.
