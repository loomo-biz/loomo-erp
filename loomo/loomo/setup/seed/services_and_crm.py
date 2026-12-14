import frappe
from frappe.utils import nowdate, add_days
from loomo.setup.seed.base import exists, safe_create, stats, load_csv, get_default_uom, get_primary_demo_company, money

def seed_projects_and_tasks():
    customers = frappe.get_all("Customer", fields=["name"], limit=5)
    company = get_primary_demo_company()

    if not company:
        return

    projects = [(row["project_name"], row["project_type"]) for row in load_csv("projects.csv")]

    for idx, (p_name, p_type) in enumerate(projects):
        cust_name = customers[idx % len(customers)]["name"] if customers else None
        if not exists("Project", {"project_name": p_name}):
            proj_doc = safe_create({
                "doctype": "Project",
                "project_name": p_name,
                # project_type was read from the CSV and then never used, so every seeded
                # Project had an empty Project Type column.
                "project_type": p_type if frappe.db.exists("Project Type", p_type) else None,
                "customer": cust_name,
                "company": company,
                "status": "Open",
                "expected_start_date": nowdate(),
                "expected_end_date": add_days(nowdate(), 90)
            })

            if proj_doc:
                # Add 3 Tasks per project
                tasks = [
                    f"Requirements Gathering & Architecture Review - {p_name}",
                    f"System Configuration & Customization - {p_name}",
                    f"User Acceptance Testing & Go-Live - {p_name}"
                ]
                for task_subject in tasks:
                    if not exists("Task", {"subject": task_subject}):
                        safe_create({
                            "doctype": "Task",
                            "subject": task_subject,
                            "project": proj_doc.name,
                            "status": "Open",
                            "exp_start_date": nowdate(),
                            "exp_end_date": add_days(nowdate(), 30)
                        })
        else:
            stats.log("Project", p_name, "existing")

def seed_issues_and_tickets():
    customers = frappe.get_all("Customer", fields=["name"], limit=10)
    if not customers:
        return

    issues = [row["subject"] for row in load_csv("issues.csv")]
    raised_by_emails = [row["email"] for row in load_csv("issue_raised_by_emails.csv")]

    for idx, subject in enumerate(issues):
        cust_name = customers[idx % len(customers)]["name"]
        if not exists("Issue", {"subject": subject}):
            safe_create({
                "doctype": "Issue",
                "subject": subject,
                "customer": cust_name,
                "status": "Open" if idx % 2 == 0 else "Closed",
                "priority": "High" if idx % 3 == 0 else "Medium",
                "raised_by": raised_by_emails[idx % len(raised_by_emails)]
            })
        else:
            stats.log("Issue", subject, "existing")

def seed_quality_and_maintenance():
    customers = frappe.get_all("Customer", fields=["name"], limit=5)
    items = frappe.get_all("Item", fields=["name"], limit=5)
    company = get_primary_demo_company()

    if not company:
        return

    # Maintenance Visit
    sp = frappe.get_value("Sales Person", {}, "name")
    if not sp:
        sp_doc = safe_create({"doctype": "Sales Person", "sales_person_name": "Engineer Alpha", "is_group": 0})
        sp = sp_doc.name if sp_doc else None

    if customers and items and sp:
        if not exists("Maintenance Visit", {"customer": customers[0]["name"]}):
            safe_create({
                "doctype": "Maintenance Visit",
                "customer": customers[0]["name"],
                "company": company,
                "mntc_date": nowdate(),
                "completion_status": "Fully Completed",
                # `completion_status` is on the Maintenance Visit PARENT only; the child
                # row (Maintenance Visit Purpose) has no such field — its reqd pair is
                # service_person + work_done.
                "purposes": [{
                    "item_code": items[0]["name"],
                    "service_person": sp,
                    "work_done": "Annual Preventive Maintenance & Sensor Calibration",
                    "work_details": "Calibrated sensors, replaced filters, verified tolerances"
                }]
            })

    # Quality Goal & Procedure
    if not exists("Quality Procedure", "ISO 9001 Incoming Quality Inspection"):
        safe_create({
            "doctype": "Quality Procedure",
            "quality_procedure_name": "ISO 9001 Incoming Quality Inspection",
            "processes": [{
                # Quality Procedure Process's field is `process_description`
                "process_description": "Visual Inspection of Components & Packaging Integrity"
            }]
        })

def seed_extended_projects_support_and_assets():
    company = get_primary_demo_company()
    employee = frappe.get_value("Employee", {}, "name")
    project = frappe.get_value("Project", {}, "name")
    customer = frappe.get_value("Customer", {}, "name")

    # Activity Types
    activities = [row["activity_type"] for row in load_csv("activity_types.csv")]
    for act in activities:
        if not exists("Activity Type", act):
            safe_create({"doctype": "Activity Type", "activity_type": act})

    # Activity Cost
    if employee:
        if not exists("Activity Cost", {"employee": employee}):
            safe_create({"doctype": "Activity Cost", "employee": employee, "activity_type": "Software Development", "billing_rate": money(200000), "costing_rate": money(120000)})

    # Timesheet
    if employee and company:
        if not exists("Timesheet", {"employee": employee}):
            safe_create({
                "doctype": "Timesheet",
                "employee": employee,
                "company": company,
                "time_logs": [{
                    "activity_type": "Software Development",
                    "from_time": f"{nowdate()} 09:00:00",
                    "to_time": f"{nowdate()} 17:00:00",
                    "hours": 8,
                    "project": project
                }]
            }, submit=True)

    # Issue Types & SLAs
    for it_row in load_csv("issue_types.csv"):
        it = it_row["issue_type"]
        if not exists("Issue Type", it):
            safe_create({"doctype": "Issue Type", "name": it})

    # Holiday List & SLA
    hl_name = frappe.get_value("Holiday List", {}, "name")
    if not hl_name:
        hl_doc = safe_create({
            "doctype": "Holiday List",
            "holiday_list_name": "Standard Holidays 2026",
            "from_date": f"{frappe.utils.now_datetime().year}-01-01",
            "to_date": f"{frappe.utils.now_datetime().year}-12-31"
        })
        hl_name = hl_doc.name if hl_doc else None

    # The Holiday List above is created here on purpose — missing_data.seed_support() needs
    # one. The Service Level Agreement, however, is created THERE and not here.
    #
    # This module used to build its own SLA, and it actively broke the good one: every key in
    # its payload was from an older ERPNext (`service_level_agreement_name` is not a field,
    # `service_level`/`document_type`/`sla_fulfilled_on`/`priorities` were all absent), which
    # is why it needed `ignore_mandatory` to insert at all. It also set
    # `default_service_level_agreement` together with an entity, which ERPNext rejects. Worst
    # of all it ran FIRST (this is module 6, missing_data is module 7), so the hollow record
    # it left behind made missing_data's `count("Service Level Agreement") == 0` guard false
    # and suppressed the two correctly-shaped SLAs entirely.

    # Warranty Claim
    if customer:
        item = frappe.get_value("Item", {"is_stock_item": 1}, "name")
        if item and not exists("Warranty Claim", {"customer": customer}):
            safe_create({
                "doctype": "Warranty Claim",
                "customer": customer,
                "company": company,
                "item_code": item,
                "status": "Open",
                "complaint": "Laptop display flickering periodically"
            })

    # Asset
    if company:
        category = frappe.get_value("Asset Category", {}, "name")
        location = frappe.get_value("Location", {}, "name") or "Headquarters"
        if not exists("Location", location):
            safe_create({"doctype": "Location", "location_name": location})

        if category:
            if not exists("Item", "AST-ITEM-001"):
                safe_create({
                    "doctype": "Item",
                    "item_code": "AST-ITEM-001",
                    "item_name": "High-Performance Workstation Server",
                    "item_group": "Products",
                    "stock_uom": get_default_uom(),
                    "is_fixed_asset": 1,
                    "asset_category": category,
                    "is_stock_item": 0,
                    # Starts DISABLED, not enabled: a fixed-asset Item with no Asset record
                    # is a live landmine for a real user — ERPNext blocks any Sales/Purchase
                    # Invoice row against it with "You must select an Asset for Item ...",
                    # and none exists for THIS item yet (see the comment below on why its
                    # Asset is deferred to a later module). `disabled=1` keeps it out of the
                    # standard item-picker query (erpnext/controllers/queries.py:
                    # `tabItem.disabled=0`) until that module actually creates one and
                    # re-enables it. Verified live: an identical un-disabled fixed-asset seed
                    # item ("FA-DEP-EXTRA-005") did exactly this to a real Sales Invoice.
                    "disabled": 1,
                })

            # The fixed-asset ITEM, Location and Asset Category above are seeded here on
            # purpose -- later modules need them. The Asset record itself is NOT created
            # here: gap_fill.py and company_balance.py own Assets and build ~25 of them
            # per run, with a location and category that exist by then.
            #
            # This module is #6 of 15, which is too early. Creating an Asset at this point
            # failed with a bare "unsupported operand type(s) for +: 'NoneType' and 'float'"
            # out of Asset.before_save() -- and the identical payload inserts cleanly once
            # the later modules have run, so it is an ordering problem, not a payload one.
            # A `count == 0` guard meant this only ever fired on that fragile early path,
            # so it could never succeed and always cost one failure line.
            #
            # NOT GUARANTEED: company_balance.balance_assets_and_pos() picks from ALL
            # is_fixed_asset items by `fixed_asset_items[i % len(fixed_asset_items)]`, so
            # whether THIS item ever actually gets an Asset depends on where it lands in
            # that list — verified live on a real demo run: it never did, and the Item sat
            # disabled=0 with zero Assets. That function re-enables the item the moment it
            # succeeds in creating one for it (see the comment there); until then, staying
            # disabled here is correct, not a bug to "fix" by guaranteeing coverage.

def run():
    print("  [06/06] Seeding Projects, Tasks, Support, Quality, Maintenance, SLAs & Assets...")
    seed_projects_and_tasks()
    seed_issues_and_tickets()
    seed_quality_and_maintenance()
    seed_extended_projects_support_and_assets()
