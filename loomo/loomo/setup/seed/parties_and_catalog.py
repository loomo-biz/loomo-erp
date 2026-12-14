import frappe
from loomo.setup.seed.base import exists, safe_create, stats, load_csv, get_primary_demo_company, get_demo_companies, get_demo_territory, get_demo_country_name, money

def seed_items():
    items = load_csv("items.csv")

    for item in items:
        code = item["item_code"]
        if not exists("Item", code):
            safe_create({
                "doctype": "Item",
                "item_code": code,
                "item_name": item["item_name"],
                "item_group": item["item_group"],
                "stock_uom": item["stock_uom"],
                "standard_rate": int(item["standard_rate"]),
                "valuation_rate": int(item["valuation_rate"]),
                "is_stock_item": int(item["is_stock_item"]),
            })
            # Add Item Price
            if not exists("Item Price", {"item_code": code, "price_list": "Standard Selling"}):
                safe_create({
                    "doctype": "Item Price",
                    "item_code": code,
                    "price_list": "Standard Selling",
                    "price_list_rate": int(item["standard_rate"]),
                    "selling": 1
                })
        else:
            stats.log("Item", code, "existing")

def seed_customers_and_suppliers():
    customers = [row["customer_name"] for row in load_csv("customers.csv")]
    suppliers = [row["supplier_name"] for row in load_csv("suppliers.csv")]

    for cust in customers:
        if not exists("Customer", cust):
            safe_create({"doctype": "Customer", "customer_name": cust, "customer_group": "Commercial", "territory": get_demo_territory()})
        else:
            stats.log("Customer", cust, "existing")

    for supp in suppliers:
        if not exists("Supplier", supp):
            safe_create({"doctype": "Supplier", "supplier_name": supp, "supplier_group": "Hardware", "country": get_demo_country_name()})
        else:
            stats.log("Supplier", supp, "existing")

def seed_employees_and_hr():
    company = get_primary_demo_company()
    if not company:
        return

    # Departments & Designations
    depts = [row["department_name"] for row in load_csv("departments.csv")]
    desigs = [row["designation_name"] for row in load_csv("designations.csv")]

    for d in depts:
        if not exists("Department", {"department_name": d, "company": company}):
            safe_create({"doctype": "Department", "department_name": d, "company": company})

    for d in desigs:
        if not exists("Designation", d):
            safe_create({"doctype": "Designation", "designation_name": d})

    # Employees, each with a matching User.
    #
    # Nothing in the seed package used to create a User at all, so a freshly seeded site had
    # exactly one System User: Administrator. Six separate places read the User list and every
    # one of them quietly degraded, which is why a whole cluster of doctypes stayed empty
    # while the reference site (where users had been added by hand) had data:
    #
    #   Asset Maintenance / Asset Maintenance Log  - the task rows need an assignable user
    #   ToDo                                       - only ever created by assignment
    #   Voice Call Settings                        - one per real user
    #   Email Group Member                         - needs a real address, not "Administrator"
    #   Asset Maintenance Team                     - members are users
    #
    # Administrator specifically cannot stand in: its `name` is "Administrator" while its
    # `email` is admin@example.com, and erpnext's assign_tasks() maps name -> email and then
    # links the ToDo by NAME, so it fails with "Could not find Allocated To". A normal User's
    # name IS its email, so the round-trip is stable.
    #
    # send_welcome_email=0 is essential: creating a User otherwise tries to send real mail.
    # No password is set, on purpose -- a seeded password is a shipped credential, and the
    # admin can set one per user.
    for emp in load_csv("employees.csv"):
        name, email, dept, desig = emp["employee_name"], emp["email"], emp["department"], emp["designation"]
        first = name.split()[0]
        last = " ".join(name.split()[1:])
        dept_name = frappe.get_value("Department", {"department_name": dept}, "name")

        if not exists("User", email):
            safe_create({
                "doctype": "User",
                "email": email,
                "first_name": first,
                "last_name": last,
                "enabled": 1,
                "user_type": "System User",
                "send_welcome_email": 0,
                "roles": [{"role": r} for r in ("Employee", "Projects User")
                          if frappe.db.exists("Role", r)],
            })

        if not exists("Employee", {"employee_name": name}):
            emp_doc = safe_create({
                "doctype": "Employee",
                "first_name": first,
                "last_name": last,
                "company": company,
                "status": "Active",
                "gender": "Male" if "Van" in name else "Female",
                "date_of_birth": "1992-05-15",
                "date_of_joining": "2023-01-10",
                "department": dept_name,
                "designation": desig,
                "company_email": email,
                # Links the Employee to its User so HR/assignment flows resolve.
                "user_id": email if frappe.db.exists("User", email) else None,
            })

def seed_crm_and_employees():
    leads = [(row["lead_name"], row["email"], row["company_name"]) for row in load_csv("leads.csv")]
    # NOT the `company` loop variable below — that is the LEAD's employer name from the CSV.
    # Opportunity.company is mandatory and must be one of ours.
    demo_company = get_primary_demo_company()

    for lead_name, email, company in leads:
        if not exists("Lead", {"email_id": email}):
            lead_doc = safe_create({
                "doctype": "Lead",
                "lead_name": lead_name,
                "email_id": email,
                "company_name": company,
                "status": "Open"
            })
            if lead_doc and not exists("Opportunity", {"party_name": lead_doc.name}):
                safe_create({
                    "doctype": "Opportunity",
                    "opportunity_from": "Lead",
                    "party_name": lead_doc.name,
                    "company": demo_company,
                    "status": "Open",
                    "opportunity_type": "Sales"
                })
        else:
            stats.log("Lead", lead_name, "existing")

def seed_pricing_and_promotions():
    company = get_primary_demo_company()
    customer = frappe.get_value("Customer", {}, "name")
    item = frappe.get_value("Item", {"is_stock_item": 1}, "name")

    # Price Lists
    for pl_row in load_csv("price_lists.csv"):
        pl, currency = pl_row["price_list_name"], pl_row["currency"]
        if not exists("Price List", pl):
            safe_create({
                "doctype": "Price List",
                "price_list_name": pl,
                "currency": currency,
                "selling": 1 if "Selling" in pl else 0,
                "buying": 1 if "Buying" in pl else 0
            })

    # Pricing Rules — "Item Code" rules apply to the first available stock item at seed
    # time (no fixed item code in the source data), filled in from `item` above.
    rules = [
        (r["title"], r["apply_on"], r["apply_value"] or item, int(r["discount_percentage"]))
        for r in load_csv("pricing_rules.csv")
    ]

    for title, apply_on, apply_value, discount in rules:
        if apply_value and not exists("Pricing Rule", {"title": title}):
            rule_doc = {
                "doctype": "Pricing Rule",
                "title": title,
                "apply_on": apply_on,
                "selling": 1,
                "buying": 0,
                "price_or_product_discount": "Price",
                "rate_or_discount": "Discount Percentage",
                "discount_percentage": discount,
                "company": company
            }
            if apply_on == "Item Group":
                rule_doc["item_groups"] = [{"item_group": apply_value}]
            elif apply_on == "Item Code":
                rule_doc["items"] = [{"item_code": apply_value}]
            elif apply_on == "Customer":
                rule_doc["customers"] = [{"customer": apply_value}]
            safe_create(rule_doc)

    # Coupon Codes
    for code_row in load_csv("coupon_codes.csv"):
        code = code_row["coupon_code"]
        if not exists("Coupon Code", code):
            safe_create({
                "doctype": "Coupon Code",
                "coupon_name": code,
                "coupon_code": code,
                "coupon_type": "Promotional"
            })

    # Blanket Order
    if customer and item and company:
        if not exists("Blanket Order", {"customer": customer, "blanket_order_type": "Selling"}):
            safe_create({
                "doctype": "Blanket Order",
                "blanket_order_type": "Selling",
                "customer": customer,
                "company": company,
                "from_date": frappe.utils.nowdate(),
                "to_date": frappe.utils.add_days(frappe.utils.nowdate(), 365),
                "items": [{
                    "item_code": item,
                    "qty": 500,
                    "rate": money(15000000)
                }]
            }, submit=True)

def seed_extended_crm_and_buying():
    company = get_primary_demo_company()
    customer = frappe.get_value("Customer", {}, "name")
    supplier = frappe.get_value("Supplier", {}, "name")
    item = frappe.get_value("Item", {"is_stock_item": 1}, "name")

    # Campaign & Sales Partner
    if not exists("Campaign", "Digital Transformation 2026"):
        safe_create({"doctype": "Campaign", "campaign_name": "Digital Transformation 2026"})

    territory = get_demo_territory()
    if not exists("Sales Partner", "Viettien Distribution Partner"):
        safe_create({"doctype": "Sales Partner", "partner_name": "Viettien Distribution Partner", "commission_rate": 5, "territory": territory})

    # Loyalty Program
    if not exists("Loyalty Program", "Loomo VIP Rewards"):
        safe_create({
            "doctype": "Loyalty Program",
            "loyalty_program_name": "Loomo VIP Rewards",
            "auto_opt_in": 1,
            "from_date": frappe.utils.nowdate(),
            "collection_rules": [{
                "tier_name": "Silver Tier",
                "collection_factor": money(100000),
                "min_spent": 0
            }]
        })

    # Prospect
    if not exists("Prospect", "Dong Do Innovation Lab"):
        safe_create({"doctype": "Prospect", "company_name": "Dong Do Innovation Lab",
                     "company": get_primary_demo_company()})

    # Item Manufacturer
    if item:
        # Manufacturer.autoname is `field:short_name`, so the record's name IS
        # short_name — passing an explicit "name" is silently ignored. Keep the two
        # in sync or the Item Manufacturer below fails with
        # "Could not find Manufacturer: ...".
        if not exists("Manufacturer", "Loomo Components"):
            safe_create({"doctype": "Manufacturer", "short_name": "Loomo Components",
                         "full_name": "Loomo Components Division"})
        if not exists("Item Manufacturer", {"item_code": item}):
            safe_create({"doctype": "Item Manufacturer", "item_code": item, "manufacturer": "Loomo Components", "manufacturer_part_no": "PART-9901"})

    # Request for Quotation & Supplier Quotation — one pair per demo company.
    #
    # Both guards used to check `{"supplier": supplier}` where `supplier` is
    # `frappe.get_value("Supplier", {}, "name")` (global, same value every call) and `company`
    # was always get_primary_demo_company() — so company #1's RFQ/Supplier Quotation for that
    # one global supplier satisfied the exists() check for every other company too, and this
    # ran once total regardless of demo size. Scoping the guard on `company` and looping over
    # every demo company (item/supplier can stay global — neither is company-scoped in
    # ERPNext) fixes both the single-run limitation and the wrong-field guard at once.
    if supplier and item:
        for comp in get_demo_companies(pluck="name"):
            if exists("Request for Quotation", {"company": comp}):
                continue
            stock_uom = frappe.db.get_value("Item", item, "stock_uom") or "Nos"
            rfq_warehouse = frappe.get_value("Warehouse", {"company": comp, "is_group": 0}, "name")
            if not rfq_warehouse:
                continue
            rfq_doc = safe_create({
                "doctype": "Request for Quotation",
                "company": comp,
                "transaction_date": frappe.utils.nowdate(),
                "suppliers": [{"supplier": supplier}],
                "items": [{
                    "item_code": item,
                    "qty": 50,
                    # Request for Quotation Item marks BOTH `uom` and `stock_uom` mandatory.
                    "uom": stock_uom,
                    "stock_uom": stock_uom,
                    "conversion_factor": 1,
                    "schedule_date": frappe.utils.add_days(frappe.utils.nowdate(), 14),
                    "warehouse": rfq_warehouse
                }]
            }, submit=True)

            if rfq_doc and not exists("Supplier Quotation", {"company": comp}):
                safe_create({
                    "doctype": "Supplier Quotation",
                    "supplier": supplier,
                    "company": comp,
                    "transaction_date": frappe.utils.nowdate(),
                    # Supplier Quotation Item is a stock row too: "Row #1: Warehouse is
                    # mandatory for stock Item X" without it. Same warehouse as the RFQ.
                    "items": [{
                        "item_code": item,
                        "qty": 50,
                        "rate": money(12000000),
                        "warehouse": rfq_warehouse,
                        "request_for_quotation": rfq_doc.name
                    }]
                }, submit=True)

def run():
    print("  [02/06] Seeding Parties, Customers, Suppliers, Catalog, HR, CRM & RFQs...")
    seed_items()
    seed_customers_and_suppliers()
    seed_crm_and_employees()
    seed_employees_and_hr()
    seed_pricing_and_promotions()
    seed_extended_crm_and_buying()
