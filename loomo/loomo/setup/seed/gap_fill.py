"""
13. GAP FILL — doctypes with unusually deep validation chains that need dedicated,
self-contained data (real Stock Ledger balances, matching Sales Order rows, etc.)
rather than a simple safe_create() call.
"""
import re

import frappe
from frappe.utils import add_days, flt, nowdate, now_datetime
from loomo.setup.seed.base import stats, exists, load_csv, get_demo_companies, money, limit_dimensions

# erpnext's own default on the Supplier Scorecard doctype — the only two placeholders
# calculate_weighted_score() substitutes are {total_score} and {period_number}.
SCORECARD_WEIGHTING_FUNCTION = "{total_score} * max( 0, min ( 1 , (12 - {period_number}) / 12) )"


def _scorecard_formula_params(formula):
    """The {placeholder} names a scorecard formula references."""
    return re.findall(r"\{(.*?)\}", formula or "")


def _scorecard_standings():
    """Supplier Scorecard.standings is mandatory and validate_standings() walks the rows
    expecting each band's min_grade to equal the previous band's max_grade, all the way to
    100 — anything else throws "You need to have standing scores covering 0 to 100". Build
    that chain greedily (widest band first) out of whatever Supplier Scorecard Standing
    masters the site actually has, so extra narrow bands someone added cannot break it."""
    rows = frappe.get_all(
        "Supplier Scorecard Standing",
        fields=["name as standing_name", "standing_color", "min_grade", "max_grade",
                "warn_rfqs", "warn_pos", "prevent_rfqs", "prevent_pos",
                "notify_supplier", "notify_employee"],
        order_by="min_grade asc, max_grade desc",
    )
    chain, score = [], 0.0
    for r in rows:
        if flt(r.min_grade) == score and flt(r.max_grade) > score:
            chain.append(dict(r))
            score = flt(r.max_grade)
            if score >= 100:
                break
    return chain if score >= 100 else []


def seed_supplier_scorecards(target=10):
    """A Supplier Scorecard Criteria formula is NOT free-form Python.
    SupplierScorecardCriteria.validate_formula() replaces every {placeholder} with 1 and
    frappe.safe_eval()s the result with ONLY `max`/`min` in scope, while
    validate_variables() additionally requires each {placeholder} to be the param_name of a
    real Supplier Scorecard Variable row. A bare identifier such as `100 * (1 - actual)`
    therefore raises NameError inside safe_eval and surfaces as the generic
    "Error evaluating the criteria formula" — which is exactly why all 5 criteria failed,
    and with them every Supplier Scorecard (weights can't add to 100 with no criteria) and
    every Supplier Scorecard Period (its guard needs a scorecard to exist).

    The formulas live in data/supplier_scorecard_criteria.csv, follow the shape of erpnext's
    own standard criteria, guard every division, and are checked here against the LIVE
    Supplier Scorecard Variable table before insert rather than trusted.

    Also installs erpnext's default Supplier Scorecard Variable/Standing records
    (supplier_scorecard.make_default_records, idempotent — it swallows frappe.NameError)
    when they are missing, since those are created by install_fixtures and nothing else."""
    suppliers = frappe.get_all("Supplier", pluck="name", limit=target)
    if not suppliers:
        return

    if not frappe.db.count("Supplier Scorecard Variable") or not frappe.db.count("Supplier Scorecard Standing"):
        from erpnext.buying.doctype.supplier_scorecard.supplier_scorecard import make_default_records
        try:
            make_default_records()
            frappe.db.commit()
        except Exception as e:
            frappe.db.rollback()
            stats.log("Supplier Scorecard Variable", "erpnext defaults", "failed", str(e)[:200])

    known_params = set(frappe.get_all("Supplier Scorecard Variable", pluck="param_name"))
    if not known_params:
        stats.log("Supplier Scorecard Criteria", "all", "failed",
                  "no Supplier Scorecard Variable rows — every {placeholder} would be rejected")
        return

    criteria_rows = []
    for row in load_csv("supplier_scorecard_criteria.csv"):
        params = _scorecard_formula_params(row["formula"])
        if not params or not set(params) <= known_params:
            stats.log("Supplier Scorecard Criteria", row["criteria_name"], "failed",
                      "formula references unknown Supplier Scorecard Variable(s): "
                      + ", ".join(sorted(set(params) - known_params)))
            continue
        criteria_rows.append(row)
    if not criteria_rows:
        return

    for row in criteria_rows:
        name = row["criteria_name"]
        if exists("Supplier Scorecard Criteria", name):
            # repair a record left behind carrying a variable-less (unevaluatable) formula
            if not _scorecard_formula_params(frappe.db.get_value("Supplier Scorecard Criteria", name, "formula")):
                try:
                    doc = frappe.get_doc("Supplier Scorecard Criteria", name)
                    doc.formula = row["formula"]
                    doc.max_score = 100
                    doc.save(ignore_permissions=True)
                    frappe.db.commit()
                    stats.log("Supplier Scorecard Criteria", name, "created", "formula repaired")
                except Exception as e:
                    frappe.db.rollback()
                    stats.log("Supplier Scorecard Criteria", name, "failed", str(e)[:200])
            continue
        try:
            doc = frappe.get_doc({
                "doctype": "Supplier Scorecard Criteria", "criteria_name": name,
                "weight": flt(row["weight"]), "max_score": 100, "formula": row["formula"],
            })
            doc.insert(ignore_permissions=True)
            frappe.db.commit()
            stats.log("Supplier Scorecard Criteria", doc.name, "created")
        except Exception as e:
            frappe.db.rollback()
            stats.log("Supplier Scorecard Criteria", name, "failed", str(e)[:200])

    weights = {r["criteria_name"]: flt(r["weight"]) for r in criteria_rows
               if frappe.db.exists("Supplier Scorecard Criteria", r["criteria_name"])}
    if round(sum(weights.values()), 2) != 100:
        stats.log("Supplier Scorecard", "all", "failed",
                  "validate_criteria_weights() needs the criteria weights to total exactly 100")
        return

    standings = _scorecard_standings()
    if not standings:
        stats.log("Supplier Scorecard", "all", "failed",
                  "no Supplier Scorecard Standing bands cover 0-100 contiguously")
        return

    # autoname is field:supplier, so one scorecard per supplier is inherently idempotent
    for supplier in suppliers:
        if exists("Supplier Scorecard", supplier):
            continue
        try:
            doc = frappe.get_doc({
                "doctype": "Supplier Scorecard", "supplier": supplier, "period": "Per Month",
                "weighting_function": SCORECARD_WEIGHTING_FUNCTION,
                "standings": standings,
                "criteria": [{"criteria_name": n, "weight": w} for n, w in weights.items()],
            })
            doc.insert(ignore_permissions=True)
            frappe.db.commit()
            stats.log("Supplier Scorecard", doc.name, "created")
        except Exception as e:
            frappe.db.rollback()
            stats.log("Supplier Scorecard", supplier, "failed", str(e)[:200])


def seed_supplier_scorecard_period(target=10):
    """Hand-building the Period leaves its `variables` child table empty, and
    SupplierScorecardPeriod.get_eval_statement() only substitutes {param} placeholders that
    appear in THAT table — so every criteria formula reached safe_eval with literal braces
    still in it and calculate_criteria() threw "Could not solve criteria score function".
    erpnext's own make_supplier_scorecard() mapper is what fills criteria.formula/max_score
    AND the variables table (via get_variables()), so use it and only set the window."""
    from erpnext.buying.doctype.supplier_scorecard_period.supplier_scorecard_period import (
        make_supplier_scorecard,
    )

    scorecards = frappe.get_all("Supplier Scorecard", pluck="name")
    if not scorecards:
        return

    existing = frappe.db.count("Supplier Scorecard Period")
    for i in range(max(0, target - existing)):
        sc = scorecards[i % len(scorecards)]
        cycle = i // len(scorecards)  # a distinct, non-overlapping window per scorecard
        start = add_days(nowdate(), -60 - cycle * 30)
        end = add_days(nowdate(), -31 - cycle * 30)
        if exists("Supplier Scorecard Period", {"scorecard": sc, "start_date": start}):
            continue
        try:
            doc = make_supplier_scorecard(sc)
            doc.start_date = start
            doc.end_date = end
            doc.insert(ignore_permissions=True)
            doc.submit()
            frappe.db.commit()
            stats.log("Supplier Scorecard Period", doc.name, "created")
        except Exception as e:
            frappe.db.rollback()
            stats.log("Supplier Scorecard Period", sc, "failed", str(e)[:200])


def seed_stock_reservation_entry(target=10):
    """Stock Reservation Entry's 'Allowed Qty' check recomputes availability from real
    Stock Ledger balances at submit time — passing an arbitrary available_qty is ignored.
    So this creates a small dedicated item + real stock (Material Receipt) + a matching
    Sales Order per reservation, guaranteeing the numbers are internally consistent."""
    companies = get_demo_companies(pluck="name")
    if not companies:
        return
    c = companies[0]
    warehouses = frappe.get_all("Warehouse", filters={"is_group": 0, "company": c}, pluck="name")
    customers = frappe.get_all("Customer", pluck="name")
    if not (warehouses and customers):
        return

    existing = frappe.db.count("Stock Reservation Entry")
    reservation_item_names = [row["item_name"] for row in load_csv("reservation_test_item_names.csv")]
    for i in range(max(0, target - existing)):
        wh_target = warehouses[i % len(warehouses)]
        item_code = f"SRE-ITEM-{i+1:03d}"
        try:
            if not frappe.db.exists("Item", item_code):
                frappe.get_doc({
                    "doctype": "Item", "item_code": item_code, "item_name": reservation_item_names[i % len(reservation_item_names)],
                    "item_group": "All Item Groups", "is_stock_item": 1, "stock_uom": "Nos",
                }).insert(ignore_permissions=True)
                frappe.db.commit()

            se = frappe.get_doc({
                "doctype": "Stock Entry", "stock_entry_type": "Material Receipt", "company": c,
                "posting_date": add_days(nowdate(), -10),
                "items": [{"item_code": item_code, "qty": 100, "t_warehouse": wh_target, "basic_rate": money(10000)}],
            })
            se.insert(ignore_permissions=True)
            se.submit()
            frappe.db.commit()

            so = frappe.get_doc({
                "doctype": "Sales Order", "customer": customers[i % len(customers)], "order_type": "Sales",
                "company": c, "transaction_date": nowdate(), "delivery_date": add_days(nowdate(), 14),
                "currency": frappe.get_cached_value("Company", c, "default_currency"), "conversion_rate": 1,
                "selling_price_list": "Standard Selling",
                "price_list_currency": frappe.get_cached_value("Company", c, "default_currency"),
                "plc_conversion_rate": 1,
                "items": [{"item_code": item_code, "qty": 10, "rate": money(50000), "warehouse": wh_target}],
            })
            so.insert(ignore_permissions=True)
            so.submit()
            frappe.db.commit()

            row = frappe.get_all("Sales Order Item", filters={"parent": so.name},
                                  fields=["name", "item_code", "qty", "warehouse", "stock_qty", "stock_uom"])[0]

            sre = frappe.get_doc({
                "doctype": "Stock Reservation Entry", "item_code": row.item_code, "warehouse": row.warehouse,
                "voucher_type": "Sales Order", "voucher_no": so.name, "voucher_detail_no": row.name,
                # Stock Reservation Entry has no `stock_qty` — the quantity fields are
                # voucher_qty / reserved_qty / available_qty / delivered_qty.
                "voucher_qty": row.stock_qty or row.qty, "available_qty": 100,
                "reserved_qty": 5, "company": c, "stock_uom": row.stock_uom,
            })
            sre.insert(ignore_permissions=True)
            sre.submit()
            frappe.db.commit()
            stats.log("Stock Reservation Entry", sre.name, "created")
        except Exception as e:
            frappe.db.rollback()
            stats.log("Stock Reservation Entry", "Doc", "failed", str(e)[:250])


def seed_payment_gateway_account(target=10):
    """Requires the separate 'payments' app (version-16 branch) — 'Payment Gateway' lives
    ONLY in apps/payments, while 'Payment Gateway Account' is erpnext's and carries a
    mandatory Link to it. So on a site whose installed_apps lacks 'payments' BOTH doctypes
    are permanently 0-row and this block is correctly unreachable; it is not a seeding bug
    and cannot be fixed from here (installing an app is not a seeder's job). Verify with
    `bench --site <site> list-apps` before filing this as a gap.

    Where the app IS installed: Payment Gateway just needs a 'gateway' label (autoname:
    field:gateway); Payment Gateway Account links one such gateway + a Bank/Cash account
    and a company."""
    if not frappe.db.exists("DocType", "Payment Gateway"):
        print("      [skip] Payment Gateway / Payment Gateway Account: the 'payments' app is not "
              "installed on this site, so the Payment Gateway doctype does not exist.")
        return

    gateways = [row["gateway"] for row in load_csv("payment_gateways.csv")]
    for g in gateways:
        if not frappe.db.exists("Payment Gateway", g):
            try:
                frappe.get_doc({"doctype": "Payment Gateway", "gateway": g}).insert(ignore_permissions=True)
                frappe.db.commit()
                stats.log("Payment Gateway", g, "created")
            except Exception as e:
                frappe.db.rollback()
                stats.log("Payment Gateway", g, "failed", str(e)[:200])

    gateway_names = frappe.get_all("Payment Gateway", pluck="name")
    companies = get_demo_companies(pluck="name")
    if not (gateway_names and companies):
        return

    existing = frappe.db.count("Payment Gateway Account")
    for i in range(max(0, target - existing)):
        c = companies[i % len(companies)]
        acc = frappe.get_value("Account", {"company": c, "account_type": ["in", ["Bank", "Cash"]], "is_group": 0}, "name")
        if not acc:
            continue
        try:
            doc = frappe.get_doc({
                "doctype": "Payment Gateway Account",
                "payment_gateway": gateway_names[i % len(gateway_names)],
                "payment_account": acc,
                "company": c,
                "currency": frappe.get_cached_value("Company", c, "default_currency"),
                "is_default": 1 if i == 0 else 0,
            })
            doc.insert(ignore_permissions=True)
            frappe.db.commit()
            stats.log("Payment Gateway Account", doc.name, "created")
        except Exception as e:
            frappe.db.rollback()
            stats.log("Payment Gateway Account", "Doc", "failed", str(e)[:200])


def seed_period_and_stock_closing():
    """Period Closing Voucher / Stock Closing Entry were being created as DRAFTS by
    accounting.py — submitting is what actually triggers Account Closing Balance /
    Stock Closing Balance generation, so those two doctypes stayed empty even though
    10 PCVs existed. Submits every draft PCV, then closes the still-open 2026 YTD
    period per company (bridging FY2025 first if needed) so at least one closing
    contains real P&L activity — historical years (2015-2024) have no transactions in
    them at all, so they correctly produce zero closing-balance rows on their own."""
    for name in frappe.get_all("Period Closing Voucher", filters={"docstatus": 0}, pluck="name"):
        try:
            doc = frappe.get_doc("Period Closing Voucher", name)
            # Never close through today or later: validate_against_pcv blocks any GL posting
            # with posting_date <= period_end_date, while Purchase Receipt/Delivery
            # Note/Subcontracting Receipt hard-block posting_date > today — closing exactly
            # "as of now" leaves zero valid dates for those doctypes the same day this runs.
            if doc.fiscal_year == str(now_datetime().year) and str(doc.period_end_date) >= nowdate():
                doc.period_end_date = add_days(nowdate(), -1)
            doc.submit()
            frappe.db.commit()
            stats.log("Period Closing Voucher", doc.name, "created")
        except Exception as e:
            frappe.db.rollback()
            stats.log("Period Closing Voucher", name, "failed", str(e)[:200])

    companies = get_demo_companies(pluck="name")
    for c in companies:
        eq_acct = frappe.get_value("Account", {"company": c, "root_type": "Equity", "is_group": 0}, "name")
        if not eq_acct:
            continue
        if not frappe.db.exists("Period Closing Voucher", {"company": c, "period_end_date": "2025-12-31", "docstatus": 1}) \
           and not frappe.db.exists("Period Closing Voucher", {"company": c, "fiscal_year": "2026", "docstatus": 1}):
            try:
                bridge = frappe.get_doc({
                    "doctype": "Period Closing Voucher", "company": c,
                    "transaction_date": nowdate(),  # PCV has no posting_date field
                    "period_start_date": "2025-01-01", "period_end_date": "2025-12-31",
                    "fiscal_year": "2025", "closing_account_head": eq_acct,
                    "remarks": "Bridge closing for FY2025",
                })
                bridge.insert(ignore_permissions=True)
                bridge.submit()
                frappe.db.commit()
            except Exception:
                frappe.db.rollback()  # some companies need a longer chain — not worth forcing

        if not frappe.db.exists("Period Closing Voucher", {"company": c, "fiscal_year": "2026", "docstatus": 1}):
            try:
                # Close through YESTERDAY, never today — see the comment above on why an
                # exact same-day cutoff deadlocks Purchase Receipt/Delivery Note/Subcontracting
                # Receipt (they can't be dated after today, and PCV blocks <= its cutoff).
                ytd_end = add_days(nowdate(), -1)
                doc = frappe.get_doc({
                    "doctype": "Period Closing Voucher", "company": c,
                    "transaction_date": nowdate(),  # PCV has no posting_date field
                    "period_start_date": "2026-01-01", "period_end_date": ytd_end,
                    "fiscal_year": "2026", "closing_account_head": eq_acct,
                    "remarks": "2026 year-to-date partial period close (contains actual seeded activity)",
                })
                doc.insert(ignore_permissions=True)
                doc.submit()
                frappe.db.commit()
                stats.log("Period Closing Voucher", doc.name, "created")
            except Exception as e:
                frappe.db.rollback()
                stats.log("Period Closing Voucher", f"{c} 2026 YTD", "failed", str(e)[:200])

    # Stock Closing Entry enqueues its balance-generation job (queue="long") — no worker
    # is guaranteed to be running here, so call the same function synchronously instead.
    from erpnext.stock.doctype.stock_closing_entry.stock_closing_entry import prepare_closing_stock_balance
    for c in companies:
        if frappe.db.exists("Stock Closing Entry", {"company": c, "docstatus": 1}):
            continue
        try:
            doc = frappe.get_doc({
                "doctype": "Stock Closing Entry", "company": c,
                "from_date": add_days(nowdate(), -60), "to_date": nowdate(),
            })
            doc.insert(ignore_permissions=True)
            doc.submit()
            frappe.db.commit()
            prepare_closing_stock_balance(doc.name)
            frappe.db.commit()
            stats.log("Stock Closing Entry", doc.name, "created")
        except Exception as e:
            frappe.db.rollback()
            stats.log("Stock Closing Entry", c, "failed", str(e)[:200])


def seed_accounting_system_tools(target=10):
    """Repost*/Process*/Unreconcile Payment/Bisect Nodes/Cashier Closing/Ledger Merge are
    all real, user-triggerable maintenance documents (not just background artefacts) —
    each just needs a valid reference to existing data. Ledger Merge is inserted only;
    its actual merge logic lives behind a separate @frappe.whitelist() method that this
    never calls, so nothing here touches real GL data."""
    companies = get_demo_companies(pluck="name")
    customers = frappe.get_all("Customer", pluck="name")
    suppliers = frappe.get_all("Supplier", pluck="name")

    # Several blocks below index with `i % len(companies)`. With no company in scope that is
    # a ZeroDivisionError, which propagates out of the module and aborts the whole run --
    # every other seeder in this file degrades to a logged skip instead, so this one must too.
    if not companies:
        stats.log("Accounting system tools", "all", "failed",
                  "no demo company in scope")
        return

    def acc_by_type(company, account_type):
        rows = frappe.get_all("Account", filters={"company": company, "account_type": account_type, "is_group": 0}, pluck="name")
        return rows[0] if rows else None

    def non_party_accounts(company, count=2):
        return frappe.get_all("Account", filters={
            "company": company, "is_group": 0, "account_type": ["not in", ["Receivable", "Payable"]],
        }, pluck="name", limit=count)

    # Repost Accounting Ledger / Repost Item Valuation need vouchers dated AFTER every
    # closed period (see seed_period_and_stock_closing) or ERPNext refuses the repost.
    future_jes = []
    existing = frappe.db.count("Repost Accounting Ledger")
    if existing < target:
        for i, c in enumerate(companies):
            accts = non_party_accounts(c, 2)
            cc = (frappe.get_all("Cost Center", filters={"company": c, "is_group": 0}, pluck="name") or [None])[0]
            if len(accts) < 2:
                continue
            try:
                je = frappe.get_doc({
                    "doctype": "Journal Entry", "voucher_type": "Journal Entry",
                    "posting_date": add_days(nowdate(), 30 + i), "company": c,
                    "accounts": [
                        {"account": accts[0], "debit_in_account_currency": money(50000), "credit_in_account_currency": 0, "cost_center": cc},
                        {"account": accts[1], "debit_in_account_currency": 0, "credit_in_account_currency": money(50000), "cost_center": cc},
                    ],
                })
                je.insert(ignore_permissions=True)
                je.submit()
                frappe.db.commit()
                future_jes.append((c, je.name))
            except Exception as e:
                frappe.db.rollback()
                stats.log("Journal Entry", f"{c} future JE", "failed", str(e)[:150])

        for i, (c, je_name) in enumerate(future_jes):
            if i >= target - existing:
                break
            try:
                doc = frappe.get_doc({
                    "doctype": "Repost Accounting Ledger", "company": c,
                    "vouchers": [{"voucher_type": "Journal Entry", "voucher_no": je_name}],
                })
                doc.insert(ignore_permissions=True)
                frappe.db.commit()
                stats.log("Repost Accounting Ledger", doc.name, "created")
            except Exception as e:
                frappe.db.rollback()
                stats.log("Repost Accounting Ledger", "Doc", "failed", str(e)[:200])

    existing = frappe.db.count("Repost Payment Ledger")
    for i in range(max(0, target - existing)):
        try:
            doc = frappe.get_doc({
                "doctype": "Repost Payment Ledger", "company": companies[i % len(companies)],
                "posting_date": add_days(nowdate(), -i),
            })
            doc.insert(ignore_permissions=True)
            frappe.db.commit()
            stats.log("Repost Payment Ledger", doc.name, "created")
        except Exception as e:
            frappe.db.rollback()
            stats.log("Repost Payment Ledger", "Doc", "failed", str(e)[:200])

    existing = frappe.db.count("Repost Item Valuation")
    all_items = frappe.get_all("Item", filters={"is_stock_item": 1}, pluck="name", limit=target)
    warehouses = frappe.get_all("Warehouse", filters={"is_group": 0}, pluck="name", limit=target)
    for i in range(max(0, target - existing)):
        if i >= len(all_items) or i >= len(warehouses):
            break
        try:
            doc = frappe.get_doc({
                "doctype": "Repost Item Valuation", "based_on": "Item and Warehouse",
                "item_code": all_items[i], "warehouse": warehouses[i],
                "posting_date": add_days(nowdate(), 30), "posting_time": "00:00:00",
            })
            doc.insert(ignore_permissions=True)
            frappe.db.commit()
            stats.log("Repost Item Valuation", doc.name, "created")
        except Exception as e:
            frappe.db.rollback()
            stats.log("Repost Item Valuation", "Doc", "failed", str(e)[:200])

    # Unreconcile Payment accepts exactly two voucher types — UnreconcilePayment.validate()
    # hardcodes supported_types = ["Payment Entry", "Journal Entry"]. Filtering only on
    # docstatus=1 Payment Entries found NOTHING on a fresh site (nothing submits a Payment
    # Entry before this module: company_balance inserts them as drafts and runs after), so the
    # whole block silently produced 0 rows. Fall back to the submitted Journal Entries this
    # same function created a few dozen lines above. The company also has to come from the
    # voucher itself — it used to be companies[i % len(companies)], i.e. a company unrelated
    # to the voucher being unreconciled.
    unrecon_vouchers = [
        ("Payment Entry", r.name, r.company)
        for r in frappe.get_all("Payment Entry", filters={"docstatus": 1},
                                 fields=["name", "company"], limit=target)
    ]
    if len(unrecon_vouchers) < target:
        unrecon_vouchers += [
            ("Journal Entry", r.name, r.company)
            for r in frappe.get_all("Journal Entry", filters={"docstatus": 1},
                                     fields=["name", "company"], limit=target - len(unrecon_vouchers))
        ]

    existing = frappe.db.count("Unreconcile Payment")
    for i, (voucher_type, voucher_no, voucher_company) in enumerate(unrecon_vouchers):
        if i >= max(0, target - existing):
            break
        if exists("Unreconcile Payment", {"voucher_type": voucher_type, "voucher_no": voucher_no}):
            continue
        try:
            doc = frappe.get_doc({
                "doctype": "Unreconcile Payment", "voucher_type": voucher_type,
                "voucher_no": voucher_no, "company": voucher_company,
            })
            doc.insert(ignore_permissions=True)
            frappe.db.commit()
            stats.log("Unreconcile Payment", doc.name, "created")
        except Exception as e:
            frappe.db.rollback()
            stats.log("Unreconcile Payment", voucher_no, "failed", str(e)[:200])

    existing = frappe.db.count("Process Payment Reconciliation")
    for i in range(max(0, target - existing)):
        c = companies[i % len(companies)]
        party_type = "Customer" if i % 2 == 0 else "Supplier"
        party = customers[i % len(customers)] if party_type == "Customer" and customers else (
            suppliers[i % len(suppliers)] if suppliers else None)
        acct = acc_by_type(c, "Receivable") if party_type == "Customer" else acc_by_type(c, "Payable")
        if not (party and acct):
            continue
        try:
            doc = frappe.get_doc({
                "doctype": "Process Payment Reconciliation", "company": c,
                "party_type": party_type, "party": party, "receivable_payable_account": acct,
            })
            doc.insert(ignore_permissions=True)
            frappe.db.commit()
            stats.log("Process Payment Reconciliation", doc.name, "created")
        except Exception as e:
            frappe.db.rollback()
            stats.log("Process Payment Reconciliation", "Doc", "failed", str(e)[:200])

    existing = frappe.db.count("Process Deferred Accounting")
    for i in range(max(0, target - existing)):
        try:
            doc = frappe.get_doc({
                "doctype": "Process Deferred Accounting",
                "type": "Income" if i % 2 == 0 else "Expense",
                "company": companies[i % len(companies)],
                "start_date": add_days(nowdate(), -90), "end_date": nowdate(),
                "posting_date": nowdate(),
            })
            doc.insert(ignore_permissions=True)
            frappe.db.commit()
            stats.log("Process Deferred Accounting", doc.name, "created")
        except Exception as e:
            frappe.db.rollback()
            stats.log("Process Deferred Accounting", "Doc", "failed", str(e)[:200])

    existing = frappe.db.count("Process Statement Of Accounts")
    soa_labels = [row["label"] for row in load_csv("soa_batch_labels.csv")]
    if customers:
        for i in range(max(0, target - existing)):
            c = companies[i % len(companies)]
            soa_name = f"{c[:20].rstrip()} — {soa_labels[i % len(soa_labels)]}"
            if exists("Process Statement Of Accounts", soa_name):
                continue
            try:
                doc = frappe.get_doc({
                    "doctype": "Process Statement Of Accounts", "name": soa_name,
                    "company": c, "report": "General Ledger",
                    "customers": [{"customer": customers[j % len(customers)]} for j in range(i, i + 2)],
                })
                doc.name = soa_name
                doc.insert(ignore_permissions=True)
                frappe.db.commit()
                stats.log("Process Statement Of Accounts", doc.name, "created")
            except Exception as e:
                frappe.db.rollback()
                stats.log("Process Statement Of Accounts", soa_name, "failed", str(e)[:200])

    existing = frappe.db.count("Bisect Nodes")
    for i in range(max(0, target - existing)):
        try:
            doc = frappe.get_doc({
                "doctype": "Bisect Nodes",
                "period_from_date": f"{add_days(nowdate(), -90 - i * 30)} 00:00:00",
                "period_to_date": f"{add_days(nowdate(), -i * 30)} 00:00:00",
                "difference": 0, "generated": 1,
            })
            doc.insert(ignore_permissions=True)
            frappe.db.commit()
            stats.log("Bisect Nodes", doc.name, "created")
        except Exception as e:
            frappe.db.rollback()
            stats.log("Bisect Nodes", "Doc", "failed", str(e)[:200])

    existing = frappe.db.count("Cashier Closing")
    for i in range(max(0, target - existing)):
        try:
            doc = frappe.get_doc({
                "doctype": "Cashier Closing", "user": "Administrator",
                "date": add_days(nowdate(), -i), "from_time": "09:00:00", "time": "18:00:00",
                "net_amount": money(500000) + i * money(10000),
            })
            doc.insert(ignore_permissions=True)
            frappe.db.commit()
            stats.log("Cashier Closing", doc.name, "created")
        except Exception as e:
            frappe.db.rollback()
            stats.log("Cashier Closing", "Doc", "failed", str(e)[:200])

    existing = frappe.db.count("Ledger Merge")
    for i in range(max(0, min(5, target) - existing)):
        c = companies[i % len(companies)]
        accts = frappe.get_all("Account", filters={"company": c, "is_group": 0, "root_type": "Expense"},
                                fields=["name", "account_name"], limit=2)
        if len(accts) < 2:
            continue
        try:
            doc = frappe.get_doc({
                "doctype": "Ledger Merge", "account": accts[0].name, "account_name": accts[0].account_name,
                "company": c, "root_type": "Expense",
                "merge_accounts": [{"account": accts[1].name, "account_name": accts[1].account_name}],
            })
            doc.insert(ignore_permissions=True)
            frappe.db.commit()
            stats.log("Ledger Merge", doc.name, "created")
        except Exception as e:
            frappe.db.rollback()
            stats.log("Ledger Merge", "Doc", "failed", str(e)[:200])

    pcvs = frappe.get_all("Period Closing Voucher", filters={"docstatus": 1}, pluck="name")
    existing = frappe.db.count("Process Period Closing Voucher")
    for i in range(max(0, min(target, len(pcvs)) - existing)):
        if i >= len(pcvs):
            break
        try:
            doc = frappe.get_doc({"doctype": "Process Period Closing Voucher", "parent_pcv": pcvs[i]})
            doc.insert(ignore_permissions=True)
            frappe.db.commit()
            stats.log("Process Period Closing Voucher", doc.name, "created")
        except Exception as e:
            frappe.db.rollback()
            stats.log("Process Period Closing Voucher", "Doc", "failed", str(e)[:200])


def seed_maintenance_visit(target=10):
    """'service_person' on Maintenance Visit Purpose is labelled "Sales Person" in the UI
    and IS a Link to the Sales Person doctype — passing a User name throws a generic
    LinkValidationError ("Could not find Row #1: Sales Person: X") that looks unrelated."""
    companies = get_demo_companies(pluck="name")
    customers = frappe.get_all("Customer", pluck="name")
    all_items = frappe.get_all("Item", pluck="name")
    sales_persons = frappe.get_all("Sales Person", pluck="name")
    if not (companies and customers and all_items and sales_persons):
        return
    existing = frappe.db.count("Maintenance Visit")
    for i in range(max(0, target - existing)):
        try:
            doc = frappe.get_doc({
                "doctype": "Maintenance Visit",
                "customer": customers[i % len(customers)],
                "mntc_date": add_days(nowdate(), -i),
                "completion_status": "Fully Completed" if i % 2 == 0 else "Partially Completed",
                "maintenance_type": "Scheduled",
                "company": companies[i % len(companies)],
                "purposes": [{"item_code": all_items[i % len(all_items)], "description": "Routine check",
                              "work_done": "Inspected and serviced",
                              "service_person": sales_persons[i % len(sales_persons)]}],
            })
            doc.insert(ignore_permissions=True)
            frappe.db.commit()
            stats.log("Maintenance Visit", doc.name, "created")
        except Exception as e:
            frappe.db.rollback()
            stats.log("Maintenance Visit", "Doc", "failed", str(e)[:200])


def seed_landed_cost_voucher(target=1):
    """The field is `expense_account`, not `account`, on the Landed Cost Taxes and
    Charges child row — using the wrong name silently leaves it None and fails at
    submit-adjacent validation with a confusing 'linked to company None' message.

    `target` is PER COMPANY, and both `existing` and the Purchase Receipt pool below are
    scoped to one company at a time — a bare `frappe.db.count("Landed Cost Voucher")`
    (global) paired with an unscoped Purchase Receipt list used to top up to a single
    GLOBAL total, so whichever company's receipts happened to sort first absorbed the
    whole `target` and every other company stayed at zero. Same bug class as
    missing_data.py's documented "global guard inside per-company work" (see that file's
    module docstring) — verified live: 0 companies had more than 1 after a real run."""
    for company in get_demo_companies(pluck="name"):
        existing = frappe.db.count("Landed Cost Voucher", {"company": company})
        if existing >= target:
            continue
        prs = frappe.get_all("Purchase Receipt", filters={"docstatus": 1, "company": company},
                              fields=["name", "supplier"], limit_page_length=target - existing)
        acct = frappe.get_value("Account", {"company": company, "is_group": 0,
                                             "account_type": ["not in", ["Receivable", "Payable"]]}, "name")
        if not acct:
            continue
        for i, pr in enumerate(prs):
            try:
                doc = frappe.get_doc({
                    "doctype": "Landed Cost Voucher", "company": company,
                    "posting_date": add_days(nowdate(), -i), "distribute_charges_based_on": "Amount",
                    "purchase_receipts": [{"receipt_document_type": "Purchase Receipt", "receipt_document": pr.name,
                                            "supplier": pr.supplier, "grand_total": money(200000)}],
                    "taxes": [{"description": "Freight", "amount": money(20000), "expense_account": acct}],
                })
                doc.insert(ignore_permissions=True)
                doc.submit()
                frappe.db.commit()
                stats.log("Landed Cost Voucher", doc.name, "created")
            except Exception as e:
                frappe.db.rollback()
                stats.log("Landed Cost Voucher", company, "failed", str(e)[:200])


def seed_subscription(target=10):
    """Subscription auto-generates its first invoice on insert when
    generate_invoice_at="Beginning of...". That invoice-generation path fetches item tax
    templates without properly scoping by company, throwing 'Account X does not belong
    to company Y' for any company other than the one the plan's tax rate happens to
    match first. Using "End of the current subscription period" + a future start_date
    defers invoice generation past the seed run entirely, sidestepping the bug. Also
    respects the period closings from seed_period_and_stock_closing (dates must be
    beyond every closed period) and plan/company currency matching."""
    plans = frappe.get_all("Subscription Plan", fields=["name", "currency"])
    customers = frappe.get_all("Customer", pluck="name")
    companies = get_demo_companies(fields=["name", "default_currency"])
    if not (plans and customers and companies):
        return
    existing = frappe.db.count("Subscription")
    created = 0
    for i in range(len(companies) * 3):
        if created >= max(0, target - existing):
            break
        c = companies[i % len(companies)]
        matching_plans = [p for p in plans if p.currency == c.default_currency] or plans
        try:
            doc = frappe.get_doc({
                "doctype": "Subscription", "party_type": "Customer",
                "party": customers[i % len(customers)], "company": c.name,
                "plans": [{"plan": matching_plans[i % len(matching_plans)].name, "qty": 1}],
                "generate_invoice_at": "End of the current subscription period",
                "start_date": add_days(nowdate(), 60 + i),
            })
            doc.insert(ignore_permissions=True)
            frappe.db.commit()
            stats.log("Subscription", doc.name, "created")
            created += 1
        except Exception as e:
            frappe.db.rollback()
            stats.log("Subscription", "Doc", "failed", str(e)[:200])


def seed_low_cardinality_topups(target=10):
    """A batch of masters/lookups that were previously left below 10 rows either because
    they hit ERPNext's small set of allowed values, or because they were capped by the
    number of real Users/Companies available at the time. Re-run now that there are 10
    real Users (was 4) and can push several of these further."""
    companies = get_demo_companies(pluck="name")
    customers = frappe.get_all("Customer", pluck="name")
    suppliers = frappe.get_all("Supplier", pluck="name")
    real_users = frappe.get_all("User", filters={"user_type": "System User", "enabled": 1}, pluck="name")

    # Companies are created by foundation.seed_companies() (module 1), from BOTH companies.csv
    # and additional_companies.csv. They used to be created here, at module 10, which meant
    # every earlier module that spreads data across the demo companies saw only half of them.
    # See the docstring on foundation.seed_companies().

    # Re-read the scope AFTER the block above, which may have just added companies, and bail
    # out of the rest if there is still none: everything below indexes with
    # `i % len(companies)` and would raise ZeroDivisionError straight out of the module.
    companies = get_demo_companies(pluck="name")
    if not companies:
        stats.log("Low-cardinality topups", "all", "failed", "no demo company in scope")
        return

    # Accounting Dimension: "Cost Center"/"Project" are reserved; add more valid doctypes.
    for dim_row in limit_dimensions(load_csv("accounting_dimensions_gap_fill.csv")):
        dim = dim_row["document_type"]
        if frappe.db.exists("DocType", dim) and not exists("Accounting Dimension", {"document_type": dim}):
            try:
                frappe.get_doc({"doctype": "Accounting Dimension", "document_type": dim, "label": dim,
                                 "fieldname": "dimension_" + dim.lower().replace(" ", "_")}).insert(ignore_permissions=True)
                frappe.db.commit()
                stats.log("Accounting Dimension", dim, "created")
            except Exception as e:
                frappe.db.rollback()
                stats.log("Accounting Dimension", dim, "failed", str(e)[:200])

    # Accounting Dimension Filter: one per (dimension, company) pair.
    dims = frappe.get_all("Accounting Dimension", pluck="document_type")
    existing = frappe.db.count("Accounting Dimension Filter")
    for i in range(max(0, target - existing)):
        if not dims:
            break
        c = companies[i % len(companies)]
        acct = frappe.get_value("Account", {"company": c, "is_group": 0}, "name")
        if not acct:
            continue
        try:
            frappe.get_doc({
                "doctype": "Accounting Dimension Filter", "accounting_dimension": dims[i % len(dims)],
                "allow_or_restrict": "Allow", "company": c,
                "accounts": [{"applicable_on_account": acct}],
            }).insert(ignore_permissions=True)
            frappe.db.commit()
            stats.log("Accounting Dimension Filter", "Doc", "created")
        except Exception as e:
            frappe.db.rollback()
            stats.log("Accounting Dimension Filter", "Doc", "failed", str(e)[:200])

    # Finance Book — low natural cardinality but a few more real-sounding names exist.
    for fb_row in load_csv("finance_books_gap_fill.csv"):
        fb = fb_row["finance_book_name"]
        if not exists("Finance Book", fb):
            try:
                frappe.get_doc({"doctype": "Finance Book", "finance_book_name": fb}).insert(ignore_permissions=True)
                frappe.db.commit()
                stats.log("Finance Book", fb, "created")
            except Exception as e:
                frappe.db.rollback()
                stats.log("Finance Book", fb, "failed", str(e)[:200])

    # Share Type — a couple more legitimate categories.
    for st_row in load_csv("share_types.csv"):
        st = st_row["title"]
        if not exists("Share Type", st):
            try:
                frappe.get_doc({"doctype": "Share Type", "title": st}).insert(ignore_permissions=True)
                frappe.db.commit()
                stats.log("Share Type", st, "created")
            except Exception as e:
                frappe.db.rollback()
                stats.log("Share Type", st, "failed", str(e)[:200])

    # Communication Medium: only 3 allowed "type" values (Voice/Email/Chat) but each
    # named channel is a distinct record (autoname is Prompt) — type CAN repeat.
    existing = frappe.db.count("Communication Medium")
    channels = [(row["name"], row["communication_medium_type"]) for row in load_csv("communication_mediums.csv")]
    for name, ctype in channels:
        if existing >= target:
            break
        if not exists("Communication Medium", name):
            try:
                doc = frappe.get_doc({"doctype": "Communication Medium", "name": name,
                                       "communication_medium_type": ctype})
                doc.name = name
                doc.insert(ignore_permissions=True)
                frappe.db.commit()
                existing += 1
                stats.log("Communication Medium", name, "created")
            except Exception as e:
                frappe.db.rollback()
                stats.log("Communication Medium", name, "failed", str(e)[:200])

    # Telephony Call Type — simple unique labels, easy to reach 10.
    for ct_row in load_csv("telephony_call_types.csv"):
        ct = ct_row["call_type"]
        if not exists("Telephony Call Type", ct):
            try:
                frappe.get_doc({"doctype": "Telephony Call Type", "call_type": ct}).insert(ignore_permissions=True)
                frappe.db.commit()
                stats.log("Telephony Call Type", ct, "created")
            except Exception as e:
                frappe.db.rollback()
                stats.log("Telephony Call Type", ct, "failed", str(e)[:200])

    # Party Link — plenty of Customers/Suppliers now exist to pair up.
    existing = frappe.db.count("Party Link")
    paired = set(frappe.get_all("Party Link", pluck="primary_party"))
    created_pl = 0
    for i in range(min(len(customers), len(suppliers))):
        if existing + created_pl >= target:
            break
        cust = customers[i]
        if cust in paired:
            continue
        try:
            frappe.get_doc({
                "doctype": "Party Link", "primary_role": "Customer", "primary_party": cust,
                "secondary_role": "Supplier", "secondary_party": suppliers[i],
            }).insert(ignore_permissions=True)
            frappe.db.commit()
            created_pl += 1
            stats.log("Party Link", "Doc", "created")
        except Exception as e:
            frappe.db.rollback()
            stats.log("Party Link", "Doc", "failed", str(e)[:200])

    # Ledger Merge — every company has 29 Expense accounts, plenty of pairs (record only).
    existing = frappe.db.count("Ledger Merge")
    for i in range(max(0, target - existing)):
        c = companies[i % len(companies)]
        accts = frappe.get_all("Account", filters={"company": c, "is_group": 0, "root_type": "Expense"},
                                fields=["name", "account_name"], limit=20)
        already_used = set(frappe.get_all("Ledger Merge", filters={"company": c}, pluck="account"))
        free = [a for a in accts if a.name not in already_used]
        if len(free) < 2:
            continue
        try:
            frappe.get_doc({
                "doctype": "Ledger Merge", "account": free[0].name, "account_name": free[0].account_name,
                "company": c, "root_type": "Expense",
                "merge_accounts": [{"account": free[1].name, "account_name": free[1].account_name}],
            }).insert(ignore_permissions=True)
            frappe.db.commit()
            stats.log("Ledger Merge", "Doc", "created")
        except Exception as e:
            frappe.db.rollback()
            stats.log("Ledger Merge", "Doc", "failed", str(e)[:200])

    # Asset Maintenance Team: child table "Maintenance Team Member" uses
    # autoname=field:team_member, GLOBALLY unique — one team-member slot per real User
    # across the WHOLE install. There are now 10 real Users instead of 4.
    existing = frappe.db.count("Asset Maintenance Team")
    used_members = set(frappe.get_all("Maintenance Team Member", pluck="name"))
    free_users = [u for u in real_users if u not in used_members]
    team_names = [row["maintenance_team_name"] for row in load_csv("maintenance_team_names.csv")]
    for i in range(max(0, target - existing)):
        if i >= len(free_users):
            break
        try:
            doc = frappe.get_doc({
                "doctype": "Asset Maintenance Team", "maintenance_team_name": team_names[(existing + i) % len(team_names)],
                "company": companies[i % len(companies)],
                "maintenance_team_members": [{"team_member": free_users[i], "maintenance_role": "System Manager"}],
            })
            doc.insert(ignore_permissions=True)
            frappe.db.commit()
            stats.log("Asset Maintenance Team", doc.name, "created")
        except Exception as e:
            frappe.db.rollback()
            stats.log("Asset Maintenance Team", "Doc", "failed", str(e)[:200])

    # Voice Call Settings: autoname=field:user, one row per real User — 10 now instead of 4.
    existing_vcs = set(frappe.get_all("Voice Call Settings", pluck="name"))
    for u in real_users:
        if u in existing_vcs:
            continue
        try:
            frappe.get_doc({"doctype": "Voice Call Settings", "user": u}).insert(ignore_permissions=True)
            frappe.db.commit()
            stats.log("Voice Call Settings", u, "created")
        except Exception as e:
            frappe.db.rollback()
            stats.log("Voice Call Settings", u, "failed", str(e)[:200])

    # Employee Group: nothing in the seeder created these, and because every
    # Incoming Call Settings row needs an `agent_group` (a Link to Employee Group) on each
    # Call Handling Schedule row, the `if employee_groups:` guard below was always False —
    # two doctypes at 0 rows for one missing master. autoname is field:employee_group_name.
    for eg_row in load_csv("employee_groups.csv"):
        eg = eg_row["employee_group_name"]
        if not exists("Employee Group", eg):
            try:
                frappe.get_doc({"doctype": "Employee Group", "employee_group_name": eg}).insert(ignore_permissions=True)
                frappe.db.commit()
                stats.log("Employee Group", eg, "created")
            except Exception as e:
                frappe.db.rollback()
                stats.log("Employee Group", eg, "failed", str(e)[:200])

    # Incoming Call Settings: each row needs its own name (autoname=Prompt) + a schedule.
    employee_groups = frappe.get_all("Employee Group", pluck="name")
    existing = frappe.db.count("Incoming Call Settings")
    call_settings_names = [row["name"] for row in load_csv("call_settings_names.csv")]
    if employee_groups:
        for i in range(max(0, target - existing)):
            name = call_settings_names[(existing + i) % len(call_settings_names)]
            if exists("Incoming Call Settings", name):
                continue
            try:
                doc = frappe.get_doc({
                    "doctype": "Incoming Call Settings", "name": name,
                    "call_handling_schedule": [
                        {"day_of_week": d, "from_time": "09:00:00", "to_time": "18:00:00",
                         "agent_group": employee_groups[i % len(employee_groups)]}
                        for d in ["Monday", "Wednesday", "Friday"]
                    ],
                })
                doc.name = name
                doc.insert(ignore_permissions=True)
                frappe.db.commit()
                stats.log("Incoming Call Settings", name, "created")
            except Exception as e:
                frappe.db.rollback()
                stats.log("Incoming Call Settings", name, "failed", str(e)[:200])

    # Inventory Dimension: Batch/Serial No/Warehouse/Item are reserved defaults — use
    # other standalone doctypes not already claimed.
    for dim_row in limit_dimensions(load_csv("inventory_dimensions.csv")):
        dim = dim_row["reference_document"]
        if frappe.db.exists("DocType", dim) and not exists("Inventory Dimension", {"reference_document": dim}):
            try:
                frappe.get_doc({"doctype": "Inventory Dimension", "dimension_name": dim,
                                 "reference_document": dim, "istable": 0}).insert(ignore_permissions=True)
                frappe.db.commit()
                stats.log("Inventory Dimension", dim, "created")
            except Exception as e:
                frappe.db.rollback()
                stats.log("Inventory Dimension", dim, "failed", str(e)[:200])

    # Stock Closing Entry: only 1 per (company, overlapping date range) is meaningful —
    # add extra quarters per company instead of forcing duplicates on the same range.
    from erpnext.stock.doctype.stock_closing_entry.stock_closing_entry import prepare_closing_stock_balance
    existing = frappe.db.count("Stock Closing Entry")
    quarters = [(-150, -91), (-90, -61)]
    idx = 0
    for c in companies:
        for from_off, to_off in quarters:
            if existing + idx >= target:
                break
            frm, to = add_days(nowdate(), from_off), add_days(nowdate(), to_off)
            if exists("Stock Closing Entry", {"company": c, "from_date": frm, "to_date": to}):
                continue
            try:
                doc = frappe.get_doc({"doctype": "Stock Closing Entry", "company": c, "from_date": frm, "to_date": to})
                doc.insert(ignore_permissions=True)
                doc.submit()
                frappe.db.commit()
                prepare_closing_stock_balance(doc.name)
                frappe.db.commit()
                stats.log("Stock Closing Entry", doc.name, "created")
                idx += 1
            except Exception as e:
                frappe.db.rollback()
                stats.log("Stock Closing Entry", c, "failed", str(e)[:200])

    # Asset Depreciation Schedule: only generated for Assets with calculate_depreciation=1
    # — create a few more depreciable fixed-asset Items + Assets to get more schedules.
    asset_categories = frappe.get_all("Asset Category", pluck="name")
    finance_books = frappe.get_all("Finance Book", pluck="name")
    locations = frappe.get_all("Location", pluck="name")
    depreciable_asset_descriptors = [row["descriptor"] for row in load_csv("asset_descriptors.csv")]
    existing = frappe.db.count("Asset Depreciation Schedule")
    for i in range(max(0, target - existing)):
        code = f"FA-DEP-EXTRA-{i+1:03d}"
        descriptor = depreciable_asset_descriptors[i % len(depreciable_asset_descriptors)]
        if not frappe.db.exists("Item", code):
            try:
                frappe.get_doc({
                    "doctype": "Item", "item_code": code, "item_name": descriptor,
                    "item_group": "All Item Groups", "is_stock_item": 0, "is_fixed_asset": 1, "stock_uom": "Nos",
                    "asset_category": asset_categories[i % len(asset_categories)] if asset_categories else None,
                    # NOT disabled yet — Asset.validate() (asset.py:344-349) throws "Item ... has
                    # been disabled" if item.disabled is already set at Asset insert time. Disabled
                    # below, only once the Asset it exists for has actually been created.
                }).insert(ignore_permissions=True)
                frappe.db.commit()
            except Exception:
                frappe.db.rollback()
                continue
        c = companies[i % len(companies)]
        try:
            doc = frappe.get_doc({
                "doctype": "Asset", "asset_name": descriptor, "item_code": code,
                "asset_category": asset_categories[i % len(asset_categories)] if asset_categories else None,
                "company": c, "location": locations[i % len(locations)] if locations else None,
                "purchase_date": add_days(nowdate(), -400), "available_for_use_date": add_days(nowdate(), -395),
                # `net_purchase_amount` is THE writable amount field. v16 has no
                # `gross_purchase_amount`, and `purchase_amount` is read_only=1 --
                # set_purchase_doc_row_item() derives it from net_purchase_amount. Writing it
                # is at best ignored and at worst trips validate_gross_and_purchase_amount().
                # asset_type "Existing Asset" is what marks a manually-entered asset: it
                # short-circuits both that validation and the purchase-document lookup, which
                # otherwise blanks net_purchase_amount and leaves before_save() doing
                # `None + 0.0`.
                "asset_type": "Existing Asset",
                "net_purchase_amount": money(40_000_000),
                "calculate_depreciation": 1,
                "finance_books": [{
                    "finance_book": finance_books[i % len(finance_books)] if finance_books else None,
                    "depreciation_method": "Straight Line", "total_number_of_depreciations": 5,
                    "frequency_of_depreciation": 12, "depreciation_start_date": add_days(nowdate(), 30),
                }],
            })
            doc.insert(ignore_permissions=True)
            doc.submit()
            frappe.db.commit()
            stats.log("Asset (depreciable)", doc.name, "created")
            # This Item exists ONLY to be the `item_code` of the ONE Asset just created for
            # it, purely to make Asset Depreciation Schedule non-empty for demo realism — it
            # is not a real catalog item. `disabled=1` keeps it out of the standard
            # item-picker query (erpnext/controllers/queries.py: `tabItem.disabled=0`) used
            # by Sales/Purchase Invoice, Sales/Purchase Order, etc. Left enabled, a real user
            # can freely add "FA-DEP-EXTRA-005: <descriptor>" to any invoice and hit "You
            # must select an Asset for Item ..." — the Asset belongs to a single company
            # (`c`, above), so the item is literally unsellable everywhere else, and even in
            # its home company only works if the user knows to manually pick that one
            # pre-existing Asset. Verified live: a real Sales Invoice against
            # FA-DEP-EXTRA-005 blocked exactly this way despite its Asset existing,
            # submitted, in the correct company.
            frappe.db.set_value("Item", code, "disabled", 1, update_modified=False)
            frappe.db.commit()
        except Exception as e:
            frappe.db.rollback()
            stats.log("Asset (depreciable)", code, "failed", str(e)[:200])


def _pos_mode_of_payment(profile):
    """POSOpeningEntry.validate_payment_method_account() requires the chosen Mode of Payment
    to have a Mode of Payment Account row for THIS company ("Please set default Cash or Bank
    account in Mode of Payment ..."), so a hardcoded "Cash" is only safe by luck. Prefer one
    of the profile's own payment methods that also has a company account."""
    company_mops = frappe.get_all("Mode of Payment Account", filters={"company": profile.company},
                                   pluck="parent")
    if not company_mops:
        return None
    for m in frappe.get_all("POS Payment Method", filters={"parent": profile.name}, pluck="mode_of_payment"):
        if m in company_mops:
            return m
    return company_mops[0]


def _pos_sellable_item(company, warehouse):
    """POSInvoice.validate_stock_availablility() short-circuits on DRAFT only (unless the
    profile sets validate_stock_on_save) — at SUBMIT it always resolves live availability and
    throws "Item {0} has no stock in warehouse {1}". Picking any Item at random therefore
    failed the whole cycle, so pick something with a positive Bin in the profile's own
    warehouse, and only if there is nothing at all there, receive a little stock first."""
    for r in frappe.get_all("Bin", filters={"warehouse": warehouse, "actual_qty": [">", 1]},
                             fields=["item_code"], order_by="actual_qty desc", limit=20):
        flags = frappe.db.get_value("Item", r.item_code,
                                     ["has_serial_no", "has_batch_no", "is_fixed_asset", "disabled"],
                                     as_dict=True)
        if flags and not (flags.has_serial_no or flags.has_batch_no or flags.is_fixed_asset or flags.disabled):
            return r.item_code

    item_code = frappe.get_value("Item", {"is_stock_item": 1, "has_serial_no": 0, "has_batch_no": 0,
                                           "is_fixed_asset": 0, "disabled": 0}, "name")
    if not item_code:
        return None
    try:
        # today is the only safe posting date: seed_period_and_stock_closing() closes every
        # company through YESTERDAY, and stock receipts cannot be dated in the future here
        # without also pushing the POS Invoice past today.
        se = frappe.get_doc({
            "doctype": "Stock Entry", "stock_entry_type": "Material Receipt", "company": company,
            "posting_date": nowdate(), "posting_time": "07:30:00", "set_posting_time": 1,
            "items": [{"item_code": item_code, "qty": 50, "t_warehouse": warehouse,
                       "basic_rate": money(10000)}],
        })
        se.insert(ignore_permissions=True)
        se.submit()
        frappe.db.commit()
        stats.log("Stock Entry", se.name, "created")
        return item_code
    except Exception as e:
        frappe.db.rollback()
        stats.log("Stock Entry", warehouse, "failed", str(e)[:200])
        return None


def seed_pos_cycles(target=10):
    """Three independent reasons this produced 0 POS Invoices and only empty POS Closing
    Entries, all verified against the v16 controllers:

    1. POS Settings.invoice_type ships defaulted to "Sales Invoice", and
       POSInvoice.validate_is_pos_using_sales_invoice() then hard-throws "Sales Invoice mode
       is activated in POS. Please create Sales Invoice instead." for every non-return POS
       Invoice — the doctype is simply unreachable until that Single is flipped. (The reverse
       guard, SalesInvoice.validate_created_using_pos(), only fires for invoices that set
       is_created_using_pos, so flipping it does not affect the rest of the seeded invoices.)
    2. The invoice reference child table is `pos_invoices` (POS Invoice Reference);
       `pos_transactions` no longer exists, so the rows were silently dropped and the closing
       entries consolidated nothing.
    3. The payment total must equal the CALCULATED total (validate_full_payment: "Partial
       Payment in POS Transactions are not allowed"), and paying more than it demands
       account_for_change_amount — so insert with a 0 payment, read rounded_total/grand_total
       off the saved document, then pay exactly that.

    A cashier can still only have ONE open entry at a time ('Cashier is currently assigned to
    another POS'), so this keeps cycling open->invoice->close one profile at a time."""
    pos_profiles = frappe.get_all("POS Profile", fields=["name", "company", "warehouse"])
    customers = frappe.get_all("Customer", pluck="name")
    if not (pos_profiles and customers):
        return

    if frappe.db.get_single_value("POS Settings", "invoice_type") != "POS Invoice":
        frappe.db.set_single_value("POS Settings", "invoice_type", "POS Invoice")
        frappe.db.commit()

    closed_profiles = set(frappe.get_all("POS Closing Entry", pluck="pos_profile"))
    opened_profiles = set(frappe.get_all("POS Opening Entry", filters={"docstatus": 1}, pluck="pos_profile"))
    already_cycled = closed_profiles  # profiles with a completed open->close cycle

    existing_open = frappe.db.count("POS Opening Entry")
    for p in pos_profiles:
        if existing_open >= target:
            break
        if p.name in already_cycled or p.name in (opened_profiles - closed_profiles):
            continue
        if not p.warehouse:
            stats.log("POS cycle", p.name, "failed", "POS Profile has no warehouse")
            continue
        mop = _pos_mode_of_payment(p)
        item_code = _pos_sellable_item(p.company, p.warehouse)
        if not (mop and item_code):
            stats.log("POS cycle", p.name, "failed",
                      "no Mode of Payment account for this company, or no sellable stock in " + p.warehouse)
            continue

        opening = money(1_000_000)
        currency = frappe.get_cached_value("Company", p.company, "default_currency")
        try:
            oe = frappe.get_doc({
                "doctype": "POS Opening Entry", "period_start_date": f"{nowdate()} 08:00:00",
                "posting_date": nowdate(), "company": p.company, "pos_profile": p.name,
                "user": "Administrator",
                "balance_details": [{"mode_of_payment": mop, "opening_amount": opening}],
            })
            oe.insert(ignore_permissions=True)
            oe.submit()
            frappe.db.commit()
            existing_open += 1
            stats.log("POS Opening Entry", oe.name, "created")

            inv = frappe.get_doc({
                "doctype": "POS Invoice", "is_pos": 1, "pos_profile": p.name, "company": p.company,
                "customer": customers[existing_open % len(customers)],
                "posting_date": nowdate(),
                "currency": currency, "conversion_rate": 1, "selling_price_list": "Standard Selling",
                "price_list_currency": currency, "plc_conversion_rate": 1, "ignore_pricing_rule": 1,
                "items": [{"item_code": item_code, "qty": 1, "rate": money(50000),
                           "warehouse": p.warehouse}],
                "payments": [{"mode_of_payment": mop, "amount": 0}],
            })
            inv.insert(ignore_permissions=True)
            payable = flt(inv.rounded_total) or flt(inv.grand_total)
            inv.payments[0].amount = payable
            inv.save(ignore_permissions=True)
            inv.submit()
            frappe.db.commit()
            stats.log("POS Invoice", inv.name, "created")

            invs = frappe.get_all("POS Invoice",
                                   filters={"pos_profile": p.name, "docstatus": 1,
                                            "consolidated_invoice": ["in", ["", None]]},
                                   fields=["name", "customer", "posting_date", "grand_total"])
            ce = frappe.get_doc({
                "doctype": "POS Closing Entry", "period_start_date": oe.period_start_date,
                "period_end_date": f"{nowdate()} 20:00:00", "posting_date": nowdate(), "posting_time": "20:00:00",
                "company": p.company, "pos_profile": p.name, "user": "Administrator", "pos_opening_entry": oe.name,
                "pos_invoices": [{"pos_invoice": i.name, "customer": i.customer,
                                   "posting_date": i.posting_date, "grand_total": i.grand_total or 0}
                                  for i in invs],
                "payment_reconciliation": [{"mode_of_payment": mop, "opening_amount": opening,
                                             "expected_amount": opening + payable,
                                             "closing_amount": opening + payable}],
            })
            ce.insert(ignore_permissions=True)
            ce.submit()
            frappe.db.commit()
            stats.log("POS Closing Entry", ce.name, "created")
        except Exception as e:
            frappe.db.rollback()
            stats.log("POS cycle", p.name, "failed", str(e)[:200])


def note_known_blocked_items():
    """Documented, deliberately NOT retried every run:
    - Asset Shift Allocation: genuine ERPNext v16 bug — the FIRST depreciation schedule
      generated for a shift-based Asset divides by a shift-factor sum of 0, because no
      Asset Shift Allocation can exist yet (chicken-and-egg ZeroDivisionError in
      erpnext/assets/doctype/asset_depreciation_schedule/depreciation_methods.py:71).
    - Quality Meeting: autoname is format:QA-MEET-{YY}-{MM}-{DD} (per-DAY), so at most
      one new Quality Meeting can ever be created per calendar day regardless of how the
      record is built — re-running this seed on a later date naturally adds one more.
    - Payment Gateway Account / Payment Gateway: reachable ONLY on a site that has the
      separate 'payments' app installed — 'Payment Gateway' exists nowhere else, and
      erpnext's 'Payment Gateway Account' has a mandatory Link to it. Both stay at 0 rows on
      a site whose installed_apps is frappe+erpnext+loomo, and that is not a seeder bug.
    - POS Invoice Merge Log: no longer blocked — POS Closing Entry.on_submit() calls
      consolidate_pos_invoices(), which runs create_merge_logs() SYNCHRONOUSLY for fewer
      than 10 invoices per closing, so seed_pos_cycles() now produces these as a byproduct.
    - The remaining zero-row DocTypes (Advance Payment Ledger Entry, Bank Statement
      Import(+Log), Ledger Health, Process Payment Reconciliation Log, Bulk Transaction Log
      Detail, BOM Update Log, Transaction Deletion Record, Regional x4, EDI x2, Call Log)
      are background-job artefacts, country-specific, or need a real external integration —
      not reproducible via seeding without faking audit trails.
    """
    pass


def run():
    print("  [13/13] Seeding gap-fill DocTypes (Supplier Scorecards, Stock Reservation, Payment Gateway, "
          "Period/Stock Closing, Repost/Process/Reconciliation tools, Maintenance Visit, "
          "Landed Cost Voucher, Subscription, low-cardinality topups, POS cycles)...")
    seed_supplier_scorecards()
    seed_supplier_scorecard_period()
    seed_stock_reservation_entry()
    seed_payment_gateway_account()
    seed_period_and_stock_closing()
    seed_accounting_system_tools()
    seed_maintenance_visit()
    seed_landed_cost_voucher()
    seed_subscription()
    seed_low_cardinality_topups()
    seed_pos_cycles()
    note_known_blocked_items()
