import frappe
from frappe.utils import nowdate, add_days
from loomo.setup.seed.company_balance import _common_fields
from loomo.setup.seed.base import exists, safe_create, stats, get_primary_demo_company, money

def seed_sales_quotations():
    customers = frappe.get_all("Customer", fields=["name"], limit=10)
    items = frappe.get_all("Item", filters={"is_sales_item": 1}, fields=["name", "standard_rate"], limit=5)
    company = get_primary_demo_company()

    if not customers or not items or not company:
        return

    for idx, cust in enumerate(customers):
        if not exists("Quotation", {"transaction_date": nowdate(), "party_name": cust["name"]}):
            q_items = []
            for it in items[:2]:
                q_items.append({
                    "item_code": it["name"],
                    "qty": (idx % 3) + 1,
                    "rate": it["standard_rate"] or money(1000000)
                })
            safe_create({
                "doctype": "Quotation",
                "quotation_to": "Customer",
                "party_name": cust["name"],
                "company": company,
                "transaction_date": nowdate(),
                "valid_till": add_days(nowdate(), 30),
                "items": q_items
            })

def seed_sales_and_purchase_orders():
    customers = frappe.get_all("Customer", fields=["name"], limit=8)
    suppliers = frappe.get_all("Supplier", fields=["name"], limit=8)
    items = frappe.get_all("Item", fields=["name", "standard_rate", "valuation_rate"], limit=5)
    company = get_primary_demo_company()

    if not company or not items:
        return

    # Both SalesOrder.validate_warehouse() and PurchaseOrder's own row validation throw for
    # any is_stock_item row with no warehouse ("Source warehouse required for stock item X" /
    # "Row #1: Warehouse is mandatory for stock Item X"), and safe_create() turns that into a
    # single stats line -- so every order here was being lost silently. Set it on the row AND
    # as `set_warehouse` on the parent: get_item_warehouse_() falls back to the parent value
    # for any row erpnext derives itself rather than one written here.
    warehouse = frappe.get_value("Warehouse", {"company": company, "is_group": 0}, "name")

    # Sales Orders
    for idx, cust in enumerate(customers):
        if not exists("Sales Order", {"customer": cust["name"], "transaction_date": nowdate()}):
            so_items = [{
                "item_code": items[0]["name"],
                "qty": 2 + idx,
                "rate": items[0]["standard_rate"] or money(1500000),
                "warehouse": warehouse,
                "delivery_date": add_days(nowdate(), 7)
            }]
            safe_create({
                "doctype": "Sales Order",
                **_common_fields(company, "Đơn bán hàng", idx),
                "customer": cust["name"],
                "company": company,
                "transaction_date": nowdate(),
                "delivery_date": add_days(nowdate(), 7),
                "set_warehouse": warehouse,
                "items": so_items
            }, submit=True)

    # Purchase Orders
    for idx, supp in enumerate(suppliers):
        if not exists("Purchase Order", {"supplier": supp["name"], "transaction_date": nowdate()}):
            po_items = [{
                "item_code": items[1]["name"] if len(items) > 1 else items[0]["name"],
                "qty": 10 + idx,
                "rate": items[1]["valuation_rate"] if len(items) > 1 and items[1]["valuation_rate"] else money(500000),
                "warehouse": warehouse,
                "schedule_date": add_days(nowdate(), 14)
            }]
            safe_create({
                "doctype": "Purchase Order",
                **_common_fields(company, "Đơn mua hàng", idx),
                "supplier": supp["name"],
                "company": company,
                "transaction_date": nowdate(),
                "schedule_date": add_days(nowdate(), 14),
                "set_warehouse": warehouse,
                "items": po_items
            }, submit=True)

def seed_pos_profile():
    company = get_primary_demo_company()
    warehouse = frappe.get_value("Warehouse", {"company": company, "is_group": 0}, "name")
    write_off_account = frappe.get_value("Account", {"company": company, "account_type": "Expense Account", "is_group": 0}, "name")
    cash_account = frappe.get_value("Account", {"company": company, "account_type": "Cash", "is_group": 0}, "name")

    if company and warehouse and cash_account:
        if not exists("POS Profile", "Main Store POS"):
            safe_create({
                "doctype": "POS Profile",
                "name": "Main Store POS",
                "company": company,
                "warehouse": warehouse,
                "write_off_account": write_off_account or cash_account,
                "write_off_cost_center": frappe.get_value("Cost Center", {"company": company}, "name"),
                "payments": [{
                    "mode_of_payment": "Cash",
                    "default": 1
                }]
            })

def run():
    print("  [04/06] Seeding Quotations, Sales Orders, Purchase Orders & POS...")
    seed_sales_quotations()
    seed_sales_and_purchase_orders()
    seed_pos_profile()
