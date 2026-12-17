import frappe
from frappe.utils import nowdate, add_days
from loomo.setup.seed.base import exists, safe_create, stats, load_csv, get_primary_demo_company, money

def seed_invoices():
    company = get_primary_demo_company()
    customers = frappe.get_all("Customer", fields=["name"], limit=10)
    suppliers = frappe.get_all("Supplier", fields=["name"], limit=10)
    items = frappe.get_all("Item", fields=["name", "standard_rate", "valuation_rate"], limit=5)

    if not company or not items:
        return

    # Sales Invoices — posting dates spread backwards, so roughly the older third falls past
    # its own due date.
    #
    # These were all dated today with due_date = today + 15, which made every receivable
    # current: the AR ageing report showed a single bucket and nothing was ever overdue. That
    # is unrealistic on its own, and it also made Dunning unreachable — extras_banking looks
    # for a Sales Invoice payment schedule that is genuinely past due and correctly found
    # none, so the doctype stayed empty however the search window was widened.
    for idx, cust in enumerate(customers):
        posting = add_days(nowdate(), -12 * idx)
        due = add_days(posting, 15)
        if not exists("Sales Invoice", {"customer": cust["name"], "posting_date": posting}):
            safe_create({
                "doctype": "Sales Invoice",
                "customer": cust["name"],
                "company": company,
                "posting_date": posting,
                "set_posting_time": 1,
                "due_date": due,
                "items": [{
                    "item_code": items[0]["name"],
                    "qty": (idx % 4) + 1,
                    "rate": items[0]["standard_rate"] or money(2000000)
                }]
            }, submit=True)

    # Purchase Invoices
    for idx, supp in enumerate(suppliers):
        if not exists("Purchase Invoice", {"supplier": supp["name"], "posting_date": nowdate()}):
            safe_create({
                "doctype": "Purchase Invoice",
                "supplier": supp["name"],
                "company": company,
                "posting_date": nowdate(),
                "due_date": add_days(nowdate(), 15),
                "items": [{
                    "item_code": items[1]["name"] if len(items) > 1 else items[0]["name"],
                    "qty": (idx % 5) + 2,
                    "rate": items[1]["valuation_rate"] if len(items) > 1 and items[1]["valuation_rate"] else money(800000)
                }]
            }, submit=True)

def seed_journal_entries():
    company = get_primary_demo_company()
    if not company:
        return

    cash_account = frappe.get_value("Account", {"company": company, "account_type": "Cash", "is_group": 0}, "name")
    exp_account = frappe.get_value("Account", {"company": company, "account_type": "Expense Account", "is_group": 0}, "name")

    remarks = [row["remark"] for row in load_csv("journal_entry_remarks.csv")]
    if cash_account and exp_account:
        for idx in range(3):
            remark = remarks[idx % len(remarks)]
            if not exists("Journal Entry", {"user_remark": remark}):
                safe_create({
                    "doctype": "Journal Entry",
                    "voucher_type": "Journal Entry",
                    "company": company,
                    "posting_date": nowdate(),
                    "user_remark": remark,
                    "accounts": [
                        {"account": exp_account, "debit_in_account_currency": money(500000) * (idx + 1)},
                        {"account": cash_account, "credit_in_account_currency": money(500000) * (idx + 1)},
                    ]
                }, submit=True)

def run():
    print("  [05/06] Seeding Invoices, Payments & Journal Entries...")
    seed_invoices()
    seed_journal_entries()
