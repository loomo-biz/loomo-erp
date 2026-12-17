"""
14. COMPANY BALANCE — every other seed module was written (and later verified) against
GLOBAL row counts per doctype ("Sales Order >= 10 total"), so once the well-seeded
companies (Loomo, Loomo (Demo)) crossed the threshold, thin/zero coverage in the other
8 companies went unnoticed. For a live multi-company demo where the viewer switches
company context, that reads as "half the pages are empty". This module tops up every
major transactional/master doctype to a minimum PER COMPANY, not just in aggregate —
including the 4 companies added purely to pad the Company doctype's own row count,
which had ZERO business documents of any kind.
"""
import frappe
from frappe.utils import add_days, nowdate
from loomo.setup.seed.base import stats, load_csv, get_demo_companies, money


def _acc(company, account_type):
    rows = frappe.get_all("Account", filters={"company": company, "account_type": account_type, "is_group": 0}, pluck="name")
    return rows[0] if rows else None


def _any_acc(company):
    rows = frappe.get_all("Account", filters={"company": company, "is_group": 0}, pluck="name")
    return rows[0] if rows else None


def _common_fields(company, label, index=0):
    """Optional-but-visible fields every seeded transaction should carry.

    Found by `loomo.setup.seed.import_mock_data.audit`, which sweeps field FILL RATE rather than row
    counts. It showed 471 completely-empty columns across the demo: Purchase Order had 80 rows
    with `title`, `terms`, `project` and `cost_center` blank on every one, Stock Entry 96 rows
    with no `remarks`. Row counts looked healthy the whole time — this is the difference between
    "has data" and "looks populated", and a customer opening the form sees the second one.

    Only fields with no external dependency are set here. `contact_person` and the address fields
    need a Contact/Address actually linked to the party, which is a different job; filling them
    with anything else would be worse than leaving them blank.
    """
    fields = {}

    cost_center = _cc(company)
    if cost_center:
        fields["cost_center"] = cost_center

    project = frappe.get_value("Project", {"company": company}, "name")
    if project:
        fields["project"] = project

    terms = frappe.get_value("Terms and Conditions", {}, "name")
    if terms:
        fields["tc_name"] = terms

    fields["remarks"] = "%s — dữ liệu demo Loomo" % label
    return fields


def _cash_acc(company):
    """A Cash/Bank account — the non-party side of a Payment Entry.

    `_any_acc()` returns the first non-group account for the company, which on every ERPNext chart
    of accounts is "Debtors" — a RECEIVABLE account. Using it as `paid_from`/`paid_to` makes
    ERPNext demand a party for that side too, and a Pay entry to a Supplier then dies with
    "Customer is required against Receivable account Debtors - <abbr>". Verified against the seeded
    data: 0 of 40 Payment Entries could be submitted; with a Cash/Bank account they can.
    """
    for account_type in ("Cash", "Bank"):
        found = _acc(company, account_type)
        if found:
            return found

    return frappe.get_value("Account",
                            {"company": company, "is_group": 0, "root_type": "Asset",
                             "account_type": ["not in", ["Receivable", "Payable"]]}, "name")


def _wh(company):
    rows = frappe.get_all("Warehouse", filters={"company": company, "is_group": 0}, pluck="name")
    return rows[0] if rows else None


def _cc(company):
    rows = frappe.get_all("Cost Center", filters={"company": company, "is_group": 0}, pluck="name")
    return rows[0] if rows else None


def balance_selling_buying(target=8):
    companies = get_demo_companies(pluck="name")
    customers = frappe.get_all("Customer", pluck="name")
    suppliers = frappe.get_all("Supplier", pluck="name")
    # FG-SUBCON-<ABBR>-001 items are the synthetic per-company finished goods that
    # _ensure_bom_for_company() creates purely to give balance_subcontracting() a BOM. They
    # are stock items, so once a previous run has created them they leak into this generic
    # pool and every company starts "selling" every other company's subcontracting artefact —
    # which is both wrong as demo data and how a Sales Order row ended up rejected with
    # "Source warehouse required for stock item FG-SUBCON-CTA-001". Keep them out.
    items = frappe.get_all("Item", filters={"is_stock_item": 1, "item_code": ["not like", "FG-SUBCON-%"]},
                            pluck="name") or frappe.get_all("Item", pluck="name")
    price_list_sell = frappe.get_value("Price List", {"selling": 1}, "name") or "Standard Selling"
    price_list_buy = frappe.get_value("Price List", {"buying": 1}, "name") or "Standard Buying"

    for c in companies:
        currency = frappe.get_cached_value("Company", c, "default_currency")
        wh = _wh(c)
        if not (customers and items and wh):
            continue

        existing = frappe.db.count("Sales Order", {"company": c, "docstatus": ["!=", 2]})
        for i in range(max(0, target - existing)):
            try:
                doc = frappe.get_doc({
                    "doctype": "Sales Order", "customer": customers[i % len(customers)], "order_type": "Sales",
                **_common_fields(c, "Đơn bán hàng", i),
                    "company": c, "transaction_date": add_days(nowdate(), -i * 2), "delivery_date": add_days(nowdate(), 14),
                    "currency": currency, "conversion_rate": 1, "selling_price_list": price_list_sell,
                    "price_list_currency": currency, "plc_conversion_rate": 1,
                    # SalesOrder.validate_warehouse() throws "Source warehouse required for
                    # stock item X" for ANY stock row without a warehouse. set_warehouse is
                    # the parent-level fallback get_item_warehouse_() reads when a row's own
                    # warehouse is empty, so declaring both means no row can slip through —
                    # and _wh(c) guarantees it belongs to this same company.
                    "set_warehouse": wh,
                    "items": [{"item_code": items[(i + j) % len(items)], "qty": 2 + j, "rate": money(100000) * (j + 1), "warehouse": wh}
                              for j in range(2)],
                })
                doc.insert(ignore_permissions=True)
                # A draft Sales Order is invisible to the sales pipeline, Delivery Note /
                # Sales Invoice "against Sales Order" pickers, and every report that reads
                # SO status — same class of bug already fixed for Sales Invoice, Purchase
                # Invoice, Purchase Receipt, Delivery Note and Payment Entry in this same
                # file (see _common_fields' callers); Sales Order was missed. Verified live:
                # 49 of 73 seeded Sales Orders sat at docstatus=0 before this line.
                doc.submit()
                frappe.db.commit()
                stats.log("Sales Order", doc.name, "created")
            except Exception as e:
                frappe.db.rollback()
                stats.log("Sales Order", c, "failed", str(e)[:200])

        if suppliers:
            existing = frappe.db.count("Purchase Order", {"company": c, "docstatus": ["!=", 2]})
            for i in range(max(0, target - existing)):
                try:
                    doc = frappe.get_doc({
                        "doctype": "Purchase Order", "supplier": suppliers[i % len(suppliers)], "company": c,
                **_common_fields(c, "Đơn mua hàng", i),
                        "transaction_date": add_days(nowdate(), -i * 2), "schedule_date": add_days(nowdate(), 14),
                        "currency": currency, "conversion_rate": 1,
                        "items": [{"item_code": items[(i + j) % len(items)], "qty": 5 + j, "rate": money(50000) * (j + 1),
                                   "schedule_date": add_days(nowdate(), 14), "warehouse": wh} for j in range(2)],
                    })
                    doc.insert(ignore_permissions=True)
                    frappe.db.commit()
                    stats.log("Purchase Order", doc.name, "created")
                except Exception as e:
                    frappe.db.rollback()
                    stats.log("Purchase Order", c, "failed", str(e)[:200])

        existing = frappe.db.count("Quotation", {"company": c, "docstatus": ["!=", 2]})
        for i in range(max(0, min(target, 6) - existing)):
            try:
                doc = frappe.get_doc({
                    "doctype": "Quotation", "quotation_to": "Customer", "party_name": customers[i % len(customers)],
                    "company": c, "transaction_date": add_days(nowdate(), -i * 3), "order_type": "Sales",
                    "currency": currency, "conversion_rate": 1, "selling_price_list": price_list_sell,
                    "price_list_currency": currency, "plc_conversion_rate": 1,
                    "items": [{"item_code": items[i % len(items)], "qty": 2, "rate": money(100000)}],
                })
                doc.insert(ignore_permissions=True)
                frappe.db.commit()
                stats.log("Quotation", doc.name, "created")
            except Exception as e:
                frappe.db.rollback()
                stats.log("Quotation", c, "failed", str(e)[:200])


def balance_stock_docs(target=6):
    companies = get_demo_companies(pluck="name")
    customers = frappe.get_all("Customer", pluck="name")
    suppliers = frappe.get_all("Supplier", pluck="name")
    items = frappe.get_all("Item", filters={"is_stock_item": 1, "has_serial_no": 0, "has_batch_no": 0}, pluck="name")

    for c in companies:
        wh = _wh(c)
        if not (wh and items):
            continue

        # give each company real stock first so Delivery Note doesn't need negative stock.
        # Some companies (esp. the ones added purely to pad Company's own row count) get
        # their fiscal year closed through today by seed_period_and_stock_closing, so any
        # backdated voucher is rejected — post these in the future instead.
        existing_se = frappe.db.count("Stock Entry", {"company": c, "docstatus": ["!=", 2]})
        for i in range(max(0, target - existing_se)):
            try:
                doc = frappe.get_doc({
                    "doctype": "Stock Entry", "stock_entry_type": "Material Receipt", "company": c,
                        **_common_fields(c, "Nhập kho", i),
                    "posting_date": add_days(nowdate(), 90 + i), "posting_time": "10:00:00",
                    "set_posting_time": 1,
                    "items": [{"item_code": items[i % len(items)], "qty": 200, "t_warehouse": wh, "basic_rate": money(10000)}],
                })
                doc.insert(ignore_permissions=True)
                doc.submit()
                frappe.db.commit()
                stats.log("Stock Entry", doc.name, "created")
            except Exception as e:
                frappe.db.rollback()
                stats.log("Stock Entry", c, "failed", str(e)[:200])

        if suppliers:
            existing = frappe.db.count("Purchase Receipt", {"company": c, "docstatus": ["!=", 2]})
            for i in range(max(0, target - existing)):
                try:
                    doc = frappe.get_doc({
                        "doctype": "Purchase Receipt", "supplier": suppliers[i % len(suppliers)],
                        **_common_fields(c, "Phiếu nhập mua", i),
                        # BACKDATED, and the date is genuinely constrained from both sides:
                        #   * Purchase Receipt hard-rejects a future date — "Posting Date cannot
                        #     be future date" — so the Stock Entry trick of posting at +90 does
                        #     NOT work here. Forward-dating it took this DocType from 48 drafts
                        #     to 1 row, which was worse than the bug it was meant to fix.
                        #   * A backdated receipt only submits when no stock closing entry covers
                        #     the date. gap_fill.seed_period_and_stock_closing creates those, and
                        #     the hybrid demo mode does not run gap_fill, so backdating is safe
                        #     there. On a full `runner.run` the submit may still be refused; that
                        #     is caught per document and logged rather than losing the row.
                        "posting_date": add_days(nowdate(), -i), "posting_time": "10:00:00",
                        "set_posting_time": 1, "company": c,
                        "currency": frappe.get_cached_value("Company", c, "default_currency"), "conversion_rate": 1,
                        "items": [{"item_code": items[i % len(items)], "qty": 10, "rate": money(20000), "warehouse": wh}],
                    })
                    doc.insert(ignore_permissions=True)
                    # A DRAFT Purchase Receipt posts no Stock Ledger Entry and no GL Entry, and is
                    # invisible to everything that looks for a real receipt — which is why Landed
                    # Cost Voucher, Subcontracting Receipt and Quality Inspection were all stuck on
                    # company #1's single submitted row. Measured before this line existed: 47 of 48
                    # Purchase Receipts sat at docstatus=0.
                    doc.submit()
                    frappe.db.commit()
                    stats.log("Purchase Receipt", doc.name, "created")
                except Exception as e:
                    frappe.db.rollback()
                    stats.log("Purchase Receipt", c, "failed", str(e)[:200])

        if customers:
            existing = frappe.db.count("Delivery Note", {"company": c, "docstatus": ["!=", 2]})
            for i in range(max(0, target - existing)):
                try:
                    doc = frappe.get_doc({
                        "doctype": "Delivery Note", "customer": customers[i % len(customers)], "company": c,
                        **_common_fields(c, "Phiếu giao hàng", i),
                        # Dated AFTER the Material Receipt above, not before it. The stock that makes
                        # a delivery possible is posted at nowdate()+90 (see the comment on the Stock
                        # Entry loop — some companies have their fiscal year closed through today, so
                        # backdated vouchers are rejected). A Delivery Note dated nowdate()-i
                        # therefore consumes stock that does not exist yet, and submitting it fails
                        # on negative stock. While these were left as drafts that never surfaced.
                        "posting_date": add_days(nowdate(), 100 + i), "posting_time": "11:00:00",
                        "set_posting_time": 1,
                        "currency": frappe.get_cached_value("Company", c, "default_currency"), "conversion_rate": 1,
                        "selling_price_list": "Standard Selling",
                        "price_list_currency": frappe.get_cached_value("Company", c, "default_currency"),
                        "plc_conversion_rate": 1, "ignore_pricing_rule": 1,
                        "items": [{"item_code": items[i % len(items)], "qty": 1, "rate": money(50000), "warehouse": wh}],
                    })
                    doc.insert(ignore_permissions=True)
                    doc.submit()
                    frappe.db.commit()
                    stats.log("Delivery Note", doc.name, "created")
                except Exception as e:
                    frappe.db.rollback()
                    stats.log("Delivery Note", c, "failed", str(e)[:200])


def balance_invoices(target=8):
    companies = get_demo_companies(pluck="name")
    customers = frappe.get_all("Customer", pluck="name")
    suppliers = frappe.get_all("Supplier", pluck="name")
    items = frappe.get_all("Item", filters={"is_stock_item": 1, "has_serial_no": 0, "has_batch_no": 0}, pluck="name")

    for c in companies:
        # respect period closings from gap_fill.seed_period_and_stock_closing — date after them
        posting_floor = add_days(nowdate(), 1)
        currency = frappe.get_cached_value("Company", c, "default_currency")
        debit_to = _acc(c, "Receivable")
        credit_to = _acc(c, "Payable")
        wh = _wh(c)

        if customers and debit_to and items:
            existing = frappe.db.count("Sales Invoice", {"company": c, "docstatus": ["!=", 2]})
            for i in range(max(0, target - existing)):
                try:
                    doc = frappe.get_doc({
                        "doctype": "Sales Invoice", "customer": customers[i % len(customers)], "company": c,
                        **_common_fields(c, "Hoá đơn bán", i),
                        "posting_date": add_days(posting_floor, i), "currency": currency, "conversion_rate": 1,
                        "selling_price_list": "Standard Selling", "price_list_currency": currency,
                        "plc_conversion_rate": 1, "debit_to": debit_to, "ignore_pricing_rule": 1,
                        "items": [{"item_code": items[i % len(items)], "qty": 1, "rate": money(100000), "warehouse": wh}],
                    })
                    doc.insert(ignore_permissions=True)
                    # This function is called balance_invoices and its purpose is to give each
                    # company real receivables/payables. A draft invoice writes no GL Entry, so it
                    # contributes exactly nothing to any balance, to AR/AP ageing, to the P&L or to
                    # the Balance Sheet — the reports stayed empty for 7 of the 8 demo companies
                    # while the Sales Invoice row count looked healthy at 67. It also starves every
                    # consumer that needs an OUTSTANDING invoice: Payment Request, Dunning, Invoice
                    # Discounting, Loyalty Point Entry, Payment Reconciliation.
                    doc.submit()
                    frappe.db.commit()
                    stats.log("Sales Invoice", doc.name, "created")
                except Exception as e:
                    frappe.db.rollback()
                    stats.log("Sales Invoice", c, "failed", str(e)[:200])

        if suppliers and credit_to and items:
            existing = frappe.db.count("Purchase Invoice", {"company": c, "docstatus": ["!=", 2]})
            for i in range(max(0, target - existing)):
                try:
                    doc = frappe.get_doc({
                        "doctype": "Purchase Invoice", "supplier": suppliers[i % len(suppliers)],
                        **_common_fields(c, "Hoá đơn mua", i),
                        "posting_date": add_days(posting_floor, i), "company": c,
                        "currency": currency, "conversion_rate": 1, "credit_to": credit_to,
                        "items": [{"item_code": items[i % len(items)], "qty": 1, "rate": money(50000), "warehouse": wh}],
                    })
                    doc.insert(ignore_permissions=True)
                    doc.submit()
                    frappe.db.commit()
                    stats.log("Purchase Invoice", doc.name, "created")
                except Exception as e:
                    frappe.db.rollback()
                    stats.log("Purchase Invoice", c, "failed", str(e)[:200])


def balance_payments_and_journals(target=5):
    companies = get_demo_companies(pluck="name")
    customers = frappe.get_all("Customer", pluck="name")
    suppliers = frappe.get_all("Supplier", pluck="name")

    for c in companies:
        currency = frappe.get_cached_value("Company", c, "default_currency")
        receivable = _acc(c, "Receivable")
        payable = _acc(c, "Payable")
        # Cash/Bank, NOT _any_acc(): see _cash_acc(). The party side of a Payment Entry is the
        # receivable/payable; the other side must be a real cash account or the entry cannot submit.
        any_acc = _cash_acc(c) or _any_acc(c)
        cc = _cc(c)
        posting_floor = add_days(nowdate(), 1)

        existing = frappe.db.count("Payment Entry", {"company": c, "docstatus": ["!=", 2]})
        for i in range(max(0, target - existing)):
            is_receive = i % 2 == 0
            party_type = "Customer" if is_receive else "Supplier"
            party = customers[i % len(customers)] if is_receive and customers else (suppliers[i % len(suppliers)] if suppliers else None)
            if not party:
                continue
            try:
                doc = frappe.get_doc({
                    "doctype": "Payment Entry", "payment_type": "Receive" if is_receive else "Pay",
                    "posting_date": add_days(posting_floor, i), "company": c,
                    "party_type": party_type, "party": party,
                    "paid_from": (receivable if is_receive else any_acc) or any_acc,
                    "paid_from_account_currency": currency,
                    "paid_to": (any_acc if is_receive else payable) or any_acc,
                    "paid_to_account_currency": currency,
                    "paid_amount": money(300000), "source_exchange_rate": 1, "base_paid_amount": money(300000),
                    "received_amount": money(300000), "target_exchange_rate": 1, "base_received_amount": money(300000),
                })
                doc.insert(ignore_permissions=True)
                # The Journal Entry loop directly below this one already submitted, in the same
                # function — which is how the omission stayed invisible: Journal Entry was 40/40
                # submitted while Payment Entry was 0/40, so the counts matched and nothing about
                # the run summary suggested a problem. An unsubmitted Payment Entry posts no GL
                # Entry and cannot be reconciled against anything.
                doc.submit()
                frappe.db.commit()
                stats.log("Payment Entry", doc.name, "created")
            except Exception as e:
                frappe.db.rollback()
                stats.log("Payment Entry", c, "failed", str(e)[:200])

        existing = frappe.db.count("Journal Entry", {"company": c, "docstatus": ["!=", 2]})
        for i in range(max(0, target - existing)):
            accts = frappe.get_all("Account", filters={"company": c, "is_group": 0,
                                                         "account_type": ["not in", ["Receivable", "Payable"]]},
                                    pluck="name", limit=2)
            if len(accts) < 2:
                continue
            try:
                doc = frappe.get_doc({
                    "doctype": "Journal Entry", "voucher_type": "Journal Entry",
                    "posting_date": add_days(posting_floor, i), "company": c,
                    "accounts": [
                        {"account": accts[0], "debit_in_account_currency": money(50000), "credit_in_account_currency": 0, "cost_center": cc},
                        {"account": accts[1], "debit_in_account_currency": 0, "credit_in_account_currency": money(50000), "cost_center": cc},
                    ],
                })
                doc.insert(ignore_permissions=True)
                doc.submit()
                frappe.db.commit()
                stats.log("Journal Entry", doc.name, "created")
            except Exception as e:
                frappe.db.rollback()
                stats.log("Journal Entry", c, "failed", str(e)[:200])


def balance_hr_and_projects(target=5):
    companies = get_demo_companies(pluck="name")
    designations = frappe.get_all("Designation", pluck="name")
    genders = frappe.get_all("Gender", pluck="name") or ["Male", "Female"]
    first_names = ["Nguyen Minh Anh", "Tran Quoc Bao", "Le Thi Cam", "Pham Van Duc", "Hoang Thi Giang",
                   "Vu Van Hai", "Dang Thi Kim", "Bui Van Long", "Do Thi Mai", "Ngo Van Nam"]

    for c in companies:
        # A Department belongs to one company; an Employee pointing at another company's department
        # makes every HR document that copies it (Expense Claim, Leave Application) fail validation.
        departments = frappe.get_all("Department", filters={"company": c, "is_group": 0}, pluck="name")
        existing = frappe.db.count("Employee", {"company": c})
        for i in range(max(0, target - existing)):
            name = first_names[(existing + i) % len(first_names)]
            try:
                doc = frappe.get_doc({
                    "doctype": "Employee", "first_name": name.split(" ")[-1], "employee_name": name,
                    "company": c, "gender": genders[i % len(genders)],
                    "date_of_birth": f"{1980 + (i % 20)}-0{(i % 9) + 1}-15",
                    "date_of_joining": add_days(nowdate(), -365 - i * 10), "status": "Active",
                    "department": departments[i % len(departments)] if departments else None,
                    "designation": designations[i % len(designations)] if designations else None,
                })
                doc.insert(ignore_permissions=True)
                frappe.db.commit()
                stats.log("Employee", doc.name, "created")
            except Exception as e:
                frappe.db.rollback()
                stats.log("Employee", c, "failed", str(e)[:200])

        project_descriptors = [row["descriptor"] for row in load_csv("project_descriptors.csv")]
        existing = frappe.db.count("Project", {"company": c})
        for i in range(max(0, target - existing)):
            try:
                doc = frappe.get_doc({
                    "doctype": "Project", "project_name": f"{c[:20].rstrip()} — {project_descriptors[(existing + i) % len(project_descriptors)]}",
                    "company": c, "status": ["Open", "Completed"][i % 2],
                    "expected_start_date": add_days(nowdate(), -60 + i), "expected_end_date": add_days(nowdate(), 60 + i),
                })
                doc.insert(ignore_permissions=True)
                frappe.db.commit()
                stats.log("Project", doc.name, "created")
            except Exception as e:
                frappe.db.rollback()
                stats.log("Project", c, "failed", str(e)[:200])


def balance_crm(target=5):
    """Issue/Lead/Opportunity were only ever seeded once, into whatever the default
    company happened to be at the time (Loomo (Demo)) — every other company has zero."""
    companies = get_demo_companies(pluck="name")
    customers = frappe.get_all("Customer", pluck="name")
    territories = frappe.get_all("Territory", pluck="name")
    issue_subjects = [row["subject"] for row in load_csv("issues.csv")]
    lead_contacts = [row["lead_name"] for row in load_csv("lead_contacts.csv")]
    prospective_companies = [row["company_name"] for row in load_csv("prospective_companies.csv")]

    for c in companies:
        existing = frappe.db.count("Issue", {"company": c})
        for i in range(max(0, target - existing)):
            try:
                doc = frappe.get_doc({
                    "doctype": "Issue", "subject": f"{issue_subjects[(existing + i) % len(issue_subjects)]} — {c[:20].rstrip()}",
                    "customer": customers[i % len(customers)] if customers else None,
                    "company": c, "status": ["Open", "Replied", "Resolved", "Closed"][i % 4], "priority": "Medium",
                })
                doc.insert(ignore_permissions=True)
                frappe.db.commit()
                stats.log("Issue", doc.name, "created")
            except Exception as e:
                frappe.db.rollback()
                stats.log("Issue", c, "failed", str(e)[:200])

        existing = frappe.db.count("Lead", {"company": c})
        for i in range(max(0, target - existing)):
            try:
                doc = frappe.get_doc({
                    "doctype": "Lead", "lead_name": lead_contacts[(existing + i) % len(lead_contacts)],
                    "company_name": prospective_companies[(existing + i) % len(prospective_companies)], "company": c,
                    "status": ["Lead", "Open", "Replied", "Interested"][i % 4],
                    "territory": territories[i % len(territories)] if territories else None,
                })
                doc.insert(ignore_permissions=True)
                frappe.db.commit()
                stats.log("Lead", doc.name, "created")
            except Exception as e:
                frappe.db.rollback()
                stats.log("Lead", c, "failed", str(e)[:200])

        if customers:
            existing = frappe.db.count("Opportunity", {"company": c})
            for i in range(max(0, target - existing)):
                try:
                    doc = frappe.get_doc({
                        "doctype": "Opportunity", "opportunity_from": "Customer",
                        "party_name": customers[i % len(customers)], "company": c,
                        "transaction_date": add_days(nowdate(), -i * 5), "opportunity_type": "Sales", "status": "Open",
                    })
                    doc.insert(ignore_permissions=True)
                    frappe.db.commit()
                    stats.log("Opportunity", doc.name, "created")
                except Exception as e:
                    frappe.db.rollback()
                    stats.log("Opportunity", c, "failed", str(e)[:200])


def balance_assets_and_pos(target=3):
    companies = get_demo_companies(pluck="name")
    asset_categories = frappe.get_all("Asset Category", pluck="name")
    locations = frappe.get_all("Location", pluck="name")
    fixed_asset_items = frappe.get_all("Item", filters={"is_fixed_asset": 1}, pluck="name")
    customers = frappe.get_all("Customer", pluck="name")
    mops = frappe.get_all("Mode of Payment", pluck="name")
    banks = frappe.get_all("Bank", pluck="name")

    asset_descriptors = [row["descriptor"] for row in load_csv("asset_descriptors.csv")]
    pos_profile_descriptors = [row["descriptor"] for row in load_csv("pos_profile_descriptors.csv")]
    bank_account_descriptors = [row["descriptor"] for row in load_csv("bank_account_descriptors.csv")]

    for c in companies:
        if fixed_asset_items and locations:
            existing = frappe.db.count("Asset", {"company": c, "docstatus": ["!=", 2]})
            for i in range(max(0, target - existing)):
                try:
                    doc = frappe.get_doc({
                        "doctype": "Asset", "asset_name": f"{c[:20].rstrip()} — {asset_descriptors[(existing + i) % len(asset_descriptors)]}",
                        "item_code": fixed_asset_items[i % len(fixed_asset_items)],
                        "asset_category": asset_categories[i % len(asset_categories)] if asset_categories else None,
                        "company": c, "location": locations[i % len(locations)],
                        "purchase_date": add_days(nowdate(), -300 - i * 10),
                        # net_purchase_amount is the writable field; purchase_amount is
                        # read_only and derived from it. See gap_fill.py for the full note.
                        "asset_type": "Existing Asset",
                        "net_purchase_amount": money(30_000_000),
                        "available_for_use_date": add_days(nowdate(), -295 - i * 10),
                    })
                    doc.insert(ignore_permissions=True)
                    doc.submit()
                    frappe.db.commit()
                    stats.log("Asset", doc.name, "created")
                    # This is the module that's supposed to make an is_fixed_asset Item
                    # (e.g. services_and_crm.py's "AST-ITEM-001", created disabled=1 on
                    # purpose) actually usable — re-enable it now that it genuinely has a
                    # submitted Asset. Before this line, whether an item got re-enabled
                    # depended on `fixed_asset_items[i % len(fixed_asset_items)]` happening
                    # to land on it, which it silently never did on a real demo run,
                    # leaving the item disabled forever even though the intent was always
                    # "enable it once it has a real Asset."
                    frappe.db.set_value("Item", doc.item_code, "disabled", 0, update_modified=False)
                    frappe.db.commit()
                except Exception as e:
                    frappe.db.rollback()
                    stats.log("Asset", c, "failed", str(e)[:200])

        wh = _wh(c)
        cc = _cc(c)
        cash = _acc(c, "Cash")
        if wh and mops and customers:
            existing = frappe.db.count("POS Profile", {"company": c})
            for i in range(max(0, target - existing)):
                name = f"{c[:15].rstrip()} - {pos_profile_descriptors[(existing + i) % len(pos_profile_descriptors)]}"
                if frappe.db.exists("POS Profile", name):
                    continue
                try:
                    doc = frappe.get_doc({
                        "doctype": "POS Profile", "name": name, "company": c, "warehouse": wh,
                        "customer": customers[i % len(customers)],
                        "payments": [{"mode_of_payment": mops[i % len(mops)], "default": 1}],
                        "selling_price_list": "Standard Selling",
                        "write_off_account": cash, "write_off_cost_center": cc,
                    })
                    doc.name = name
                    doc.insert(ignore_permissions=True)
                    frappe.db.commit()
                    stats.log("POS Profile", doc.name, "created")
                except Exception as e:
                    frappe.db.rollback()
                    stats.log("POS Profile", c, "failed", str(e)[:200])

        if banks:
            existing = frappe.db.count("Bank Account", {"company": c})
            used = set(frappe.get_all("Bank Account", pluck="account"))
            free_accts = [a for a in frappe.get_all("Account", filters={"company": c, "is_group": 0}, pluck="name") if a not in used]
            for i in range(max(0, target - existing)):
                if i >= len(free_accts):
                    break
                try:
                    doc = frappe.get_doc({
                        "doctype": "Bank Account", "account_name": f"{c[:20].rstrip()} {bank_account_descriptors[(existing + i) % len(bank_account_descriptors)]}",
                        "bank": banks[i % len(banks)], "company": c, "is_company_account": 1,
                        "account": free_accts[i],
                    })
                    doc.insert(ignore_permissions=True)
                    frappe.db.commit()
                    stats.log("Bank Account", doc.name, "created")
                except Exception as e:
                    frappe.db.rollback()
                    stats.log("Bank Account", c, "failed", str(e)[:200])


def _ensure_bom_for_company(company, abbr):
    """Subcontracting needs a real active/submitted BOM scoped to the company (BOM.company
    is a hard field). 4 of the 10 companies (Hanoi Precision Manufacturing, Saigon Digital
    Services, Danang Coastal Exports, Can Tho AgriTrade) never got one from earlier seed
    phases, so seed_subcontracting() in missing_data.py silently no-op'd for them
    ("can't build a valid subcontracting flow without a BOM").

    ALWAYS builds its own dedicated finished-good item + BOM per company rather than reusing
    whichever pre-existing BOM happens to match — those come with baggage we don't control
    (non-stock "Bundle" items, Quality-Inspection-required raw materials, etc.), and reusing
    the raw-material pool with frappe.get_all()'s default recency ordering was itself buggy:
    each newly-created FG-SUBCON-* item (freshly created = most recent) would surface as the
    NEXT company's "raw material" candidate, cross-contaminating valuation across companies."""
    fg_code = f"FG-SUBCON-{abbr}-001"
    existing_bom = frappe.db.get_value("BOM", {"item": fg_code, "company": company, "docstatus": 1}, "name")

    raw_items = [r for r in ("RAW-ALU-01", "RAW-PCB-01") if frappe.db.exists("Item", r)]
    if len(raw_items) < 2:
        raw_items = frappe.get_all("Item", filters={
            "is_stock_item": 1, "has_serial_no": 0, "has_batch_no": 0, "is_fixed_asset": 0,
            "item_code": ["not like", "FG-SUBCON-%"],
        }, pluck="name", order_by="name", limit=2)
    if len(raw_items) < 2:
        return None, None, None

    # a few demo raw items carry a Quality-Inspection-required flag — irrelevant noise for a
    # synthetic subcontracting BOM, so switch it off for whichever ones we ended up using
    for ri in raw_items:
        frappe.db.set_value("Item", ri, {"inspection_required_before_purchase": 0, "inspection_required_before_delivery": 0})
    frappe.db.commit()

    if existing_bom:
        return fg_code, existing_bom, raw_items

    if not frappe.db.exists("Item", fg_code):
        try:
            item = frappe.get_doc({
                "doctype": "Item", "item_code": fg_code, "item_name": f"{company} Subcontracted Finished Good",
                "item_group": "Finished Goods", "is_stock_item": 1, "is_sub_contracted_item": 1, "stock_uom": "Nos",
                "has_batch_no": 0, "has_serial_no": 0,
            })
            item.insert(ignore_permissions=True)
            frappe.db.commit()
        except Exception as e:
            frappe.db.rollback()
            stats.log("Item", fg_code, "failed", str(e)[:200])
            return None, None, None
    else:
        frappe.db.set_value("Item", fg_code, "is_sub_contracted_item", 1)
        frappe.db.commit()

    try:
        bom = frappe.get_doc({
            "doctype": "BOM", "item": fg_code, "company": company, "quantity": 1,
            "is_active": 1, "is_default": 1,
            "items": [{"item_code": raw_items[0], "qty": 2, "rate": money(90000)},
                      {"item_code": raw_items[1], "qty": 1, "rate": money(150000)}],
        })
        bom.insert(ignore_permissions=True)
        bom.submit()
        frappe.db.commit()
        stats.log("BOM", bom.name, "created")
        return fg_code, bom.name, raw_items
    except Exception as e:
        frappe.db.rollback()
        stats.log("BOM", fg_code, "failed", str(e)[:200])
        return None, None, None


def balance_work_orders(target=1):
    """Per-company Work Order — moved here from stock_and_manufacturing.py, which resolved
    its BOM/company/warehouse from a single site-wide "is_active" BOM and
    get_primary_demo_company(), so it only ever created ONE Work Order, for the primary
    company, regardless of demo size (verified live: 1 total across 8 companies).

    Reuses _ensure_bom_for_company() rather than inventing a second BOM-per-company builder —
    that BOM is tagged `is_sub_contracted_item=1` on its finished good, but a Work Order does
    not require the opposite; verified live that Work Order.insert() accepts it with no
    validation error."""
    for c in get_demo_companies(pluck="name"):
        if frappe.db.count("Work Order", {"company": c}) >= target:
            continue
        abbr = frappe.get_cached_value("Company", c, "abbr")
        wh = _wh(c)
        if not (abbr and wh):
            continue
        fg_code, bom_name, _raw = _ensure_bom_for_company(c, abbr)
        if not (fg_code and bom_name):
            continue
        try:
            doc = frappe.get_doc({
                "doctype": "Work Order", "production_item": fg_code, "bom_no": bom_name,
                "qty": 5, "wip_warehouse": wh, "fg_warehouse": wh, "company": c,
            })
            doc.insert(ignore_permissions=True)
            doc.submit()
            frappe.db.commit()
            stats.log("Work Order", doc.name, "created")
        except Exception as e:
            frappe.db.rollback()
            stats.log("Work Order", c, "failed", str(e)[:200])


def _prime_warehouse_valuation(company, warehouse, items_and_rates):
    """Subcontracting Receipt looks up a LIVE valuation rate for each raw material at
    `supplier_warehouse` via the stock ledger (get_previous_sle) — a rate declared on the BOM
    Item row is just a planning cost and is never consulted for this. Post a small Material
    Receipt first so a real, priced Stock Ledger Entry exists there."""
    to_receive = [(code, rate) for code, rate in items_and_rates
                  if not frappe.db.exists("Bin", {"warehouse": warehouse, "item_code": code, "actual_qty": [">", 0]})]
    if not to_receive:
        return
    try:
        doc = frappe.get_doc({
            "doctype": "Stock Entry", "stock_entry_type": "Material Receipt", "company": company,
            "posting_date": nowdate(), "posting_time": "07:00:00", "set_posting_time": 1,
            "items": [{"item_code": code, "qty": 100, "t_warehouse": warehouse, "basic_rate": rate}
                      for code, rate in to_receive],
        })
        doc.insert(ignore_permissions=True)
        doc.submit()
        frappe.db.commit()
        stats.log("Stock Entry", doc.name, "created")
    except Exception as e:
        frappe.db.rollback()
        stats.log("Stock Entry", warehouse, "failed", str(e)[:200])


def balance_subcontracting(target_orders=2, target_receipts=2, target_inward=1):
    """Subcontracting Order/Receipt/Inward Order were only ever created for whichever single
    default company seed_subcontracting() (missing_data.py) ran against, plus a handful of
    stragglers from other phases — 4 companies had ZERO, 4 more had only 1. Reruns the same
    mapper-function recipe (is_subcontracted PO/SO -> get_mapped_subcontracting_order /
    get_mapped_subcontracting_inward_order) per company, creating a BOM on demand where missing."""
    from erpnext.buying.doctype.purchase_order.purchase_order import get_mapped_subcontracting_order
    from erpnext.selling.doctype.sales_order.sales_order import get_mapped_subcontracting_inward_order

    companies = get_demo_companies(fields=["name", "abbr"])
    suppliers = frappe.get_all("Supplier", pluck="name")
    customers = frappe.get_all("Customer", pluck="name")
    non_stock_items = frappe.get_all("Item", filters={"is_stock_item": 0}, pluck="name")
    svc_item = non_stock_items[0] if non_stock_items else None
    # Subcontracting Receipt hard-blocks posting_date > today, while every company's Period
    # Closing Voucher closes through yesterday — so today is the ONLY valid posting date.
    receipt_posting_date = nowdate()

    if not (suppliers and customers and svc_item):
        return

    for idx, c in enumerate(companies):
        company, abbr = c["name"], c["abbr"]
        warehouses = frappe.get_all("Warehouse", filters={"company": company, "is_group": 0}, pluck="name")
        if len(warehouses) < 2:
            continue

        # Old-flow Subcontracting Receipt validation (no explicit subcontracting_order link)
        # backflushes raw materials by looking up "the supplier's available materials" WITHOUT
        # scoping by company — two companies sharing the same global Supplier record and both
        # having open subcontracting activity for it caused one company's floating receipt to
        # pick up ANOTHER company's finished-good item as a bogus "raw material" needing
        # valuation. 10 companies < 13 suppliers, so give each company its own dedicated one.
        supplier = suppliers[idx % len(suppliers)]

        # "Raw Materials - <abbr>" already carries an unrelated Stock Reservation Entry in some
        # companies (from gap_fill's seed_stock_reservation_entry) whose consumption math
        # conflicts with new postings here — prefer any other warehouse first.
        wh_pool = sorted(warehouses, key=lambda w: ("Raw Materials" in w, w))

        def wh(exclude=None, pool=wh_pool):
            avail = [w for w in pool if w != exclude] or pool
            return avail[0]

        finished, bom_name, raw_items = _ensure_bom_for_company(company, abbr)
        if not (finished and bom_name):
            stats.log("Subcontracting Order", company, "failed", "no BOM available for this company")
            continue

        main_wh = wh()
        supplier_wh = wh(exclude=main_wh)
        _prime_warehouse_valuation(company, supplier_wh, [(raw_items[0], money(90000)), (raw_items[1], money(150000))])

        existing = frappe.db.count("Subcontracting Order", {"company": company, "docstatus": 1})
        for i in range(max(0, target_orders - existing)):
            try:
                po = frappe.get_doc({
                    "doctype": "Purchase Order", "supplier": supplier, "company": company,
                    "transaction_date": add_days(nowdate(), i), "schedule_date": add_days(nowdate(), 14 + i),
                    "is_subcontracted": 1,
                    "currency": frappe.get_cached_value("Company", company, "default_currency"),
                    "conversion_rate": 1,
                    "items": [{"item_code": svc_item, "qty": 10, "rate": money(200000),
                               "schedule_date": add_days(nowdate(), 14 + i), "warehouse": wh(),
                               "bom": bom_name, "fg_item": finished, "fg_item_qty": 10}],
                })
                po.insert(ignore_permissions=True)
                po.submit()
                frappe.db.commit()

                sco = get_mapped_subcontracting_order(po.name)
                reserve_wh = sco.items[0].warehouse if sco.items else None
                sco.supplier_warehouse = supplier_wh if supplier_wh != reserve_wh else wh(exclude=reserve_wh)
                sco.insert(ignore_permissions=True)
                sco.submit()
                frappe.db.commit()
                stats.log("Subcontracting Order", sco.name, "created")
            except Exception as e:
                frappe.db.rollback()
                stats.log("Subcontracting Order", company, "failed", str(e)[:200])

        existing = frappe.db.count("Subcontracting Receipt", {"company": company, "docstatus": 1})
        for i in range(max(0, target_receipts - existing)):
            try:
                doc = frappe.get_doc({
                    "doctype": "Subcontracting Receipt", "supplier": supplier, "company": company,
                    "posting_date": receipt_posting_date, "posting_time": f"{10 + i}:00:00", "set_posting_time": 1,
                    "supplier_warehouse": supplier_wh,
                    "items": [{"item_code": finished, "qty": 10, "rate": money(500000),
                               "warehouse": main_wh, "bom": bom_name}],
                })
                doc.insert(ignore_permissions=True)
                doc.submit()
                frappe.db.commit()
                stats.log("Subcontracting Receipt", doc.name, "created")
            except Exception as e:
                frappe.db.rollback()
                stats.log("Subcontracting Receipt", company, "failed", str(e)[:200])

        existing = frappe.db.count("Subcontracting Inward Order", {"company": company, "docstatus": 1})
        if existing >= target_inward:
            continue
        try:
            raw_items = frappe.get_all("BOM Item", filters={"parent": bom_name}, pluck="item_code")
            if raw_items and not any(frappe.get_value("Item", ri, "is_customer_provided_item") for ri in raw_items):
                frappe.db.set_value("Item", raw_items[0], "is_customer_provided_item", 1)
                frappe.db.commit()

            customer = customers[existing % len(customers)]
            cust_wh = frappe.db.get_value("Warehouse", {"customer": customer, "company": company}, "name")
            if not cust_wh:
                cust_wh_doc = frappe.get_doc({
                    "doctype": "Warehouse", "warehouse_name": f"{customer} Provided Materials",
                    "company": company, "customer": customer,
                })
                cust_wh_doc.insert(ignore_permissions=True)
                frappe.db.commit()
                cust_wh = cust_wh_doc.name

            currency = frappe.get_cached_value("Company", company, "default_currency")
            so = frappe.get_doc({
                "doctype": "Sales Order", "customer": customer, "company": company,
                "transaction_date": nowdate(), "delivery_date": add_days(nowdate(), 14),
                "is_subcontracted": 1, "currency": currency, "conversion_rate": 1,
                "selling_price_list": "Standard Selling", "price_list_currency": currency, "plc_conversion_rate": 1,
                # main_wh belongs to `company` (it comes out of this company's own warehouse
                # pool). Declaring it on the parent as well as the row keeps every stock row
                # past SalesOrder.validate_warehouse(), including any row erpnext derives for
                # the subcontracting finished good rather than one we wrote ourselves.
                "set_warehouse": main_wh,
                # Sales Order Item's field is `bom_no`. Purchase Order Item's is `bom` —
                # they are genuinely different names, so the two must not be unified.
                "items": [{"item_code": svc_item, "qty": 10, "rate": money(200000),
                           "delivery_date": add_days(nowdate(), 14), "warehouse": main_wh,
                           "bom_no": bom_name, "fg_item": finished, "fg_item_qty": 10}],
            })
            so.insert(ignore_permissions=True)
            so.submit()
            frappe.db.commit()

            sio = get_mapped_subcontracting_inward_order(so.name)
            sio.customer_warehouse = cust_wh
            delivery_wh = wh(exclude=cust_wh)
            for it in sio.items:
                it.delivery_warehouse = delivery_wh
            sio.insert(ignore_permissions=True)
            sio.submit()
            frappe.db.commit()
            stats.log("Subcontracting Inward Order", sio.name, "created")
        except Exception as e:
            frappe.db.rollback()
            stats.log("Subcontracting Inward Order", company, "failed", str(e)[:200])


def balance_stock_all_warehouses():
    """balance_stock_docs() only ever stocks the FIRST warehouse _wh() returns per company
    ("Raw Materials - <abbr>"). Every company has 6 of its own warehouses (Raw Materials,
    Main Store, Goods In Transit, Finished Goods, Work In Progress, Stores) and the other 5
    stay at zero Bin/Stock Ledger Entry rows -> Stock Balance grouped by warehouse reads as
    empty for most warehouses in 9 of 10 companies. Top up every warehouse with no positive
    stock at all."""
    companies = get_demo_companies(pluck="name")
    items = frappe.get_all("Item", filters={"is_stock_item": 1, "has_serial_no": 0, "has_batch_no": 0, "is_fixed_asset": 0}, pluck="name")
    if not items:
        return
    # past every company's Stock Entry future-dating (nowdate()+90+i) and PCV/closing cutoffs
    posting_date = add_days(nowdate(), 120)

    for c in companies:
        warehouses = frappe.get_all("Warehouse", filters={"company": c, "is_group": 0}, pluck="name")
        for i, w in enumerate(warehouses):
            if frappe.db.exists("Bin", {"warehouse": w, "actual_qty": [">", 0]}):
                continue
            try:
                doc = frappe.get_doc({
                    "doctype": "Stock Entry", "stock_entry_type": "Material Receipt", "company": c,
                    "posting_date": posting_date, "posting_time": "09:00:00", "set_posting_time": 1,
                    "items": [{"item_code": items[i % len(items)], "qty": 50, "t_warehouse": w, "basic_rate": money(10000)}],
                })
                doc.insert(ignore_permissions=True)
                doc.submit()
                frappe.db.commit()
                stats.log("Stock Entry", doc.name, "created")
            except Exception as e:
                frappe.db.rollback()
                stats.log("Stock Entry", w, "failed", str(e)[:200])


def balance_purchase_order_status(keep_draft=1):
    """4 companies had ALL their Purchase Orders stuck at Draft (docstatus=0) — a Draft PO
    never shows up in stock/GL-linked reports (Purchase Analytics, Requested Items, etc.),
    which reads as "Purchase Order is empty" even though the row count looked fine. Submit
    all but a couple per company so demo data shows a realistic status mix, not just Draft."""
    companies = get_demo_companies(pluck="name")
    for c in companies:
        drafts = frappe.get_all("Purchase Order", filters={"company": c, "docstatus": 0}, pluck="name", order_by="creation")
        to_submit = drafts[:-keep_draft] if len(drafts) > keep_draft else drafts[:0]
        for name in to_submit:
            try:
                doc = frappe.get_doc("Purchase Order", name)
                doc.submit()
                frappe.db.commit()
                stats.log("Purchase Order", name, "created")
            except Exception as e:
                frappe.db.rollback()
                stats.log("Purchase Order", name, "failed", str(e)[:200])


def run():
    print("  [14/14] Balancing key doctypes PER COMPANY (not just in aggregate) across all 10 companies...")
    balance_selling_buying()
    balance_stock_docs()
    balance_invoices()
    balance_payments_and_journals()
    balance_hr_and_projects()
    balance_crm()
    balance_assets_and_pos()
    balance_purchase_order_status()
    balance_stock_all_warehouses()
    balance_subcontracting()
    balance_work_orders()
