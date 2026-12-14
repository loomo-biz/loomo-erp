"""
Loomo Comprehensive Missing Data Seeder - v3 (fully schema-corrected)
All 45 remaining empty DocTypes addressed with verified field names.
"""
import frappe
from frappe.utils import nowdate, add_days, now_datetime
from loomo.setup.seed.base import exists, safe_create, stats, load_csv, get_primary_demo_company, get_country_config, get_default_uom, get_demo_currency, get_demo_country_name, get_demo_territory, money, limit_dimensions


# The company the current step is seeding for.
#
# This module used to be a "make one row of every empty DocType" pass — its own docstring says
# "All 45 remaining empty DocTypes addressed". _company() returned get_primary_demo_company(),
# i.e. ALWAYS the first demo company, every step ran exactly once, and every guard was a
# site-wide `frappe.db.count(X) == 0`. So it produced precisely one row of ~40 DocTypes no matter
# how many companies the demo had, which is the whole mechanism behind the "stuck at exactly 1"
# class: Budget 1, Landed Cost Voucher 1, Loyalty Point Entry 1, Asset Maintenance Log 1,
# Work Order 1, Timesheet 1, ... measured against 12-18 apiece on the reference site.
#
# It satisfied the coverage ledger (which only asked "is this DocType non-empty?") while leaving
# the demo visibly empty. That is why "0 gaps" and "the data is missing" were both true.
#
# _run_steps() now walks the demo companies and sets this for each, so a step that writes
# company-scoped data writes it once per company. Steps whose DocTypes have no company field are
# unaffected — their guards use a target count instead (see _need).
_CURRENT_COMPANY = None


def _company():
    return _CURRENT_COMPANY or get_primary_demo_company()


def _need(doctype, target=1, company=None, scoped=True):
    """True while `doctype` is still below `target` rows in the relevant scope.

    Replaces the `frappe.db.count(X) == 0` idiom. The scope comes from the SCHEMA: if the
    DocType has a `company` field the count is filtered to the company being seeded, so each
    company gets its own rows; if it does not, the count is site-wide and `target` is what
    produces volume.

    Pass scoped=False for a DocType that HAS a company field but should still be seeded once
    site-wide (a shared template, say).
    """
    company = company or _company()
    filters = {}
    if scoped and company:
        from loomo.setup.seed.schema import registry

        if registry.is_company_scoped(doctype):
            filters["company"] = company

    try:
        return frappe.db.count(doctype, filters) < target
    except Exception:
        # An unknown DocType (app not installed) must skip, not abort the step.
        return False

def _warehouse():
    c = _company()
    return frappe.get_value("Warehouse", {"company": c, "is_group": 0}, "name")

def _non_serial_items(limit=10):
    return frappe.get_all("Item",
        filters={"is_stock_item": 1, "has_serial_no": 0, "has_batch_no": 0},
        fields=["name", "valuation_rate"], limit=limit)

def _item():
    rows = _non_serial_items(1)
    return rows[0]["name"] if rows else None

def _customer():
    return frappe.get_value("Customer", {}, "name")

def _supplier():
    return frappe.get_value("Supplier", {}, "name")

def _employee():
    # Scoped to the company being seeded, falling back to any active Employee. Employee carries a
    # mandatory `company`, and several consumers (Timesheet, Activity Cost, Asset custodian,
    # maintenance assignment) validate that it matches theirs.
    return (frappe.get_value("Employee", {"status": "Active", "company": _company()}, "name")
            or frappe.get_value("Employee", {"status": "Active"}, "name"))

def _account(company, account_type):
    return frappe.get_value("Account",
        {"company": company, "account_type": account_type, "is_group": 0}, "name")

def _fiscal_year():
    return frappe.get_value("Fiscal Year",
        {"year_start_date": ["<=", nowdate()], "year_end_date": [">=", nowdate()]}, "name")

def _non_stock_item():
    return frappe.get_value("Item", {"is_stock_item": 0, "disabled": 0}, "name")


def _expense_account(company):
    """A non-group P&L account usable as a difference/write-off head."""
    return (_account(company, "Depreciation")
            or _account(company, "Expense Account")
            or frappe.get_value("Account",
                                {"company": company, "root_type": "Expense", "is_group": 0}, "name"))


def _group_warehouse(company):
    """Parent (group) warehouse — what `parent_warehouse` fields expect."""
    return (frappe.get_value("Warehouse", {"company": company, "is_group": 1}, "name")
            or _warehouse())


def _city():
    """(city, pincode) for the selected country — never a hardcoded Vietnamese city."""
    cities = get_country_config()["cities"]
    return cities[0] if cities else ("Central District", "00000")


def _party_address(party_type, party):
    """Return the name of an Address LINKED to the party, creating one if needed.

    Delivery Stop.address is a Link to Address, not free text — passing a street
    string produced `Could not find Row #1: Address Name: ...`. Addresses are also
    seeded further down this file (seed_buying_extras), but that runs *after*
    seed_stock_extras, so on a fresh site none exist yet at Delivery Trip time.
    """
    if not party:
        return None

    linked = frappe.get_all("Dynamic Link",
                            filters={"parenttype": "Address", "link_doctype": party_type,
                                     "link_name": party},
                            pluck="parent", limit=1)
    if linked:
        return linked[0]

    city, pin = _city()
    doc = safe_create({"doctype": "Address", "address_title": "%s - %s" % (party, city),
                       "address_type": "Billing", "address_line1": "Business District " + city,
                       "city": city, "country": get_demo_country_name(), "pincode": pin,
                       "links": [{"link_doctype": party_type, "link_name": party}]})
    return doc.name if doc else None


def _vehicle(company):
    """Delivery Trip.vehicle is mandatory and nothing else in the seed creates one."""
    existing_vehicle = frappe.get_value("Vehicle", {}, "name")
    if existing_vehicle:
        return existing_vehicle

    fuel_uom = frappe.db.exists("UOM", "Litre") or frappe.get_value("UOM", {}, "name")
    doc = safe_create({"doctype": "Vehicle", "license_plate": "DEMO-VAN-01",
                       "make": "Generic", "model": "Delivery Van",
                       "last_odometer": 42000, "fuel_type": "Diesel", "uom": fuel_uom,
                       "acquisition_date": add_days(nowdate(), -400),
                       "vehicle_value": money(600000000), "company": company})
    return doc.name if doc else None


def _person_names(count):
    """Country-appropriate person names, reused from the Employees the seed already
    created, so no Vietnamese personal name is hardcoded here."""
    names = frappe.get_all("Employee", filters={"status": "Active"},
                           pluck="employee_name", limit=count)
    names = [n for n in names if n]
    while len(names) < count:
        names.append("Founding Shareholder %d" % (len(names) + 1))
    return names[:count]


# 0. ORG STRUCTURE
#
# Branch and Employee Group were reported as 0-record because nothing in the whole seed
# package ever created them — missing_data only registered *Accounting Dimensions* for
# Branch, not Branch records. gap_fill (which runs after this module) needs Employee Groups
# to seed Incoming Call Settings, so they must exist by the end of this module.
def seed_org_structure():
    cities = get_country_config()["cities"]

    for city, _pin in cities:
        branch_name = "%s Branch" % city
        if not exists("Branch", branch_name):
            safe_create({"doctype": "Branch", "branch": branch_name})

    # The group names come from the same data/employee_groups.csv that gap_fill reads, so the
    # two modules cannot produce two parallel sets of groups meaning the same thing. This
    # module runs first and is the one that attaches members; gap_fill's own creation loop
    # then finds every group already present and skips it, while still keeping that module
    # runnable on its own (runner.run(module="gap_fill")).
    employees = frappe.get_all("Employee", filters={"status": "Active"},
                               fields=["name", "employee_name", "user_id"], limit=30)
    groups = [row["employee_group_name"] for row in load_csv("employee_groups.csv")]
    for idx, group_name in enumerate(groups):
        if exists("Employee Group", group_name):
            continue
        members = employees[idx::len(groups)][:3] if employees else []
        safe_create({"doctype": "Employee Group", "employee_group_name": group_name,
                     "employee_list": [{"employee": e["name"],
                                        "employee_name": e.get("employee_name"),
                                        "user_id": e.get("user_id")} for e in members]})


# 1. QUALITY
def seed_quality():
    item = _item()
    customer = _customer()

    for tmpl_val in ["Product Quality Survey", "Service Satisfaction Survey", "Delivery Quality Survey"]:
        if not exists("Quality Feedback Template", tmpl_val):
            safe_create({"doctype": "Quality Feedback Template", "template": tmpl_val,
                         # Quality Feedback Template Parameter has exactly one field:
                         # `parameter`. There is no `type`.
                         "parameters": [{"parameter": "Overall Rating"},
                                        {"parameter": "Responsiveness"},
                                        {"parameter": "Product Condition on Arrival"}]})
    tmpl_name = frappe.get_value("Quality Feedback Template", {}, "name")

    for goal_val, freq in [
        ("Zero Defect Rate Q3 2026", "Monthly"),
        ("Customer CSAT Above 90 percent", "Monthly"),
        ("On-Time Delivery Above 95 percent", "Quarterly"),
    ]:
        if not exists("Quality Goal", goal_val):
            safe_create({"doctype": "Quality Goal", "goal": goal_val, "frequency": freq,
                         "objectives": [{"objective": goal_val, "uom": "Nos", "target": "95"}]})
    goal = frappe.get_value("Quality Goal", {}, "name")

    if _need("Quality Meeting", 8):
        agendas = [row["agenda"] for row in load_csv("quality_meeting_agendas.csv")]
        for i in range(3):
            safe_create({"doctype": "Quality Meeting", "status": "Open",
                         "agenda":  [{"agenda": agendas[i % len(agendas)]}],
                         "minutes": [{"minute": "Assign corrective actions"}]})

    if goal and _need("Quality Review", 8):
        for _ in range(3):
            safe_create({"doctype": "Quality Review", "goal": goal,
                         "reviews": [{"objective": "Defect rate", "target": "0.5",
                                      "review": "0.3", "status": "Passed"}]})

    review = frappe.get_value("Quality Review", {}, "name")
    if customer and tmpl_name and not exists("Quality Feedback", {"document_name": customer}):
        safe_create({"doctype": "Quality Feedback", "template": tmpl_name,
                     "document_type": "Customer", "document_name": customer,
                     "parameters": [{"parameter": "Overall Rating", "rating": 4}]})

    if review:
        for cp in ["Corrective", "Preventive"]:
            if not exists("Quality Action", {"corrective_preventive": cp}):
                safe_create({"doctype": "Quality Action", "review": review,
                             "corrective_preventive": cp, "status": "Open",
                             "resolutions": [{"responsible": "Administrator",
                                              "resolution": "Investigate " + cp.lower()}]})

    procedure = frappe.get_value("Quality Procedure", {}, "name")
    if procedure:
        for nc_subject in ["PCB moisture damage Batch 2026-05", "Display backlight defect laptop units",
                            "Assembly alignment tolerance exceeded"]:
            if not exists("Non Conformance", {"subject": nc_subject}):
                # Non Conformance has no `date` field; its reqd set is subject/procedure/status.
                d = {"doctype": "Non Conformance", "subject": nc_subject,
                     "status": "Open", "procedure": procedure}
                if item:
                    d["item_code"] = item
                safe_create(d)

    # Quality Inspection Parameter records are NOT shipped by ERPNext's install fixtures.
    # With none present, `qip_names` was empty and the whole Quality Inspection Template /
    # Quality Inspection block below was skipped, leaving both doctypes at 0 records.
    for qip in ["Visual Appearance", "Dimensional Accuracy", "Weight Tolerance",
                "Functional Test", "Packaging Integrity", "Moisture Content"]:
        if not exists("Quality Inspection Parameter", qip):
            safe_create({"doctype": "Quality Inspection Parameter", "parameter": qip})

    # Quality Inspection Template's child table field is "item_quality_inspection_parameter",
    # and each row's "specification" is a Link to an existing Quality Inspection Parameter (not free text).
    qip_names = frappe.get_all("Quality Inspection Parameter", limit=2, pluck="name")
    if qip_names:
        for tmpl2 in ["Incoming Goods Inspection", "In-Process Quality Check", "Final Acceptance Test"]:
            if not exists("Quality Inspection Template", tmpl2):
                safe_create({"doctype": "Quality Inspection Template",
                             "quality_inspection_template_name": tmpl2,
                             "item_quality_inspection_parameter": [
                                 {"specification": s, "value": "OK", "numeric": 0} for s in qip_names]})


def seed_quality_inspection_late():
    """Split out of seed_quality() (EARLY_STEPS): it needs a submitted Purchase Receipt for
    THIS company, and those only exist once company_balance.balance_stock_docs() has run —
    which is LATE (module [14/14]). Run early, this found either no Purchase Receipt at all
    for most companies, or (worse, before Purchase Receipt was itself made company-scoped)
    always the same single global one — either way this doctype stayed stuck at 1 row across
    every demo company. `run_late()` exists for exactly this class of ordering dependency
    (see its own docstring); this doctype was simply never moved into it."""
    item = _item()
    qi_tmpl = frappe.get_value("Quality Inspection Template", {}, "name")
    qip_names = frappe.get_all("Quality Inspection Parameter", limit=2, pluck="name")
    if not (item and qi_tmpl and _need("Quality Inspection", 3)):
        return
    tmpl_specs = frappe.db.sql(
        """SELECT specification FROM `tabItem Quality Inspection Parameter`
           WHERE parent=%s AND parenttype='Quality Inspection Template' LIMIT 3""",
        qi_tmpl, as_dict=True)
    specs = [r["specification"] for r in tmpl_specs] if tmpl_specs else qip_names
    # Company-scoped: Quality Inspection carries `company`, and referencing another company's
    # Purchase Receipt is what capped this at the first company's single row.
    pr_name = frappe.get_value("Purchase Receipt",
                               {"docstatus": 1, "company": _company()}, "name")
    if specs and pr_name:
        # Three separate corrections, each of which alone left this at 0 records:
        #  * the child table on Quality Inspection is `readings` (Quality Inspection
        #    Reading) — `item_quality_inspection_parameter` is the *Template's* table,
        #    so passing it left readings empty,
        #  * with no readings inspect_and_set_status() never runs and the mandatory
        #    `status` field stays blank,
        #  * validate_inspection_required() throws for a Purchase Receipt reference
        #    unless the Item has inspection_required_before_purchase.
        pr_item = frappe.get_value("Purchase Receipt Item",
                                   {"parent": pr_name, "item_code": item}, "item_code")
        if not pr_item:
            pr_item = frappe.get_value("Purchase Receipt Item", {"parent": pr_name}, "item_code")
        if pr_item:
            if not frappe.db.get_value("Item", pr_item, "inspection_required_before_purchase"):
                frappe.db.set_value("Item", pr_item, "inspection_required_before_purchase", 1)
                frappe.db.commit()
            safe_create({"doctype": "Quality Inspection", "inspection_type": "Incoming",
                         "reference_type": "Purchase Receipt", "reference_name": pr_name,
                         "item_code": pr_item, "quality_inspection_template": qi_tmpl,
                         "sample_size": 5, "inspected_by": "Administrator",
                         "status": "Accepted", "report_date": nowdate(),
                         "readings": [{"specification": s, "value": "OK",
                                       "reading_value": "OK", "numeric": 0,
                                       "status": "Accepted"} for s in specs]})


# 2. MANUFACTURING EXTRAS
def seed_manufacturing_extras():
    company = _company()
    item = _item()
    ws = frappe.get_value("Workstation", {}, "name") or "Assembly Line Alpha"

    # Operation has no "operation_name" field — autoname is Prompt, so `name` IS the label.
    for op_name in ["Component Sourcing", "Assembly Integration", "Quality Testing", "Packaging"]:
        if not exists("Operation", op_name):
            safe_create({"doctype": "Operation", "name": op_name})
    op = frappe.get_value("Operation", {}, "name")

    for rt_name in ["Standard Assembly Routing", "Fast-Track Production", "Quality-First Routing"]:
        if not exists("Routing", rt_name):
            safe_create({"doctype": "Routing", "routing_name": rt_name,
                         "operations": [{"operation": op, "workstation": ws,
                                         "time_in_mins": 60}] if op else []})

    work_order = frappe.get_value("Work Order", {"status": ["!=", "Completed"]}, "name")
    if work_order and op and _need("Job Card", 1):
        safe_create({"doctype": "Job Card", "work_order": work_order, "operation": op,
                     "workstation": ws, "company": company, "posting_date": nowdate(),
                     "for_quantity": 5})

    items = _non_serial_items(5)
    parent_wh = _group_warehouse(company)
    leaf_wh = _warehouse()

    # `from_date` is mandatory on the PARENT Master Production Schedule, not only on the
    # child rows — and the child table is `items` (Master Production Schedule Item);
    # `mps_items` is not a field on this doctype so those rows were silently dropped.
    if item and _need("Master Production Schedule", 1):
        safe_create({"doctype": "Master Production Schedule", "company": company,
                     "posting_date": nowdate(),
                     "from_date": nowdate(), "to_date": add_days(nowdate(), 60),
                     "parent_warehouse": parent_wh,
                     "items": [{"item_code": it["name"], "warehouse": leaf_wh,
                                "planned_qty": 100, "uom": "Nos",
                                "delivery_date": add_days(nowdate(), 30 * (idx + 1))}
                               for idx, it in enumerate(items[:3])]})

    # Sales Forecast in v16 is warehouse/demand driven: mandatory fields are
    # selected_items (a Table MultiSelect of Sales Forecast Item), parent_warehouse,
    # from_date, demand_number and frequency. It has NO customer / item_code /
    # fiscal_year / territory / uom fields at all, which is why every previous attempt
    # failed on `selected_items, parent_warehouse`.
    if items and parent_wh and _need("Sales Forecast", 3):
        for idx, freq in enumerate(["Monthly", "Monthly", "Weekly"]):
            picked = [items[(idx + n) % len(items)]["name"] for n in range(min(2, len(items)))]
            demand_number = 6
            start = add_days(nowdate(), -30 * idx)
            forecast_rows = []
            for code in picked:
                for period in range(demand_number):
                    step = 30 if freq == "Monthly" else 7
                    forecast_rows.append({"item_code": code, "uom": "Nos",
                                          "warehouse": leaf_wh,
                                          "delivery_date": add_days(start, step * (period + 1)),
                                          "demand_qty": 10 + period})
            safe_create({"doctype": "Sales Forecast", "company": company,
                         "posting_date": nowdate(), "from_date": start,
                         "parent_warehouse": parent_wh, "frequency": freq,
                         "demand_number": demand_number, "status": "Planned",
                         # demand_qty is reqd on Sales Forecast Item, including the
                         # Table MultiSelect rows.
                         "selected_items": [{"item_code": code, "demand_qty": 10}
                                            for code in picked],
                         "items": forecast_rows})

    # `operator` (Employee) and `stop_reason` are mandatory; stop_reason is a Select and
    # only accepts one of the doctype's own options — "Scheduled Maintenance" is not one
    # of them, and `reason` is not a field on this doctype.
    operator = _employee()
    if ws and operator and _need("Downtime Entry", 8):
        safe_create({"doctype": "Downtime Entry", "naming_series": "DT-", "workstation": ws,
                     "from_time": nowdate() + " 08:00:00", "to_time": nowdate() + " 09:30:00",
                     "operator": operator, "stop_reason": "Unplanned machine maintenance",
                     "remarks": "Preventive maintenance overran the planned window"})

    # Item Lead Time is a capacity/lead-time model, not a supplier agreement: it has no
    # `supplier`, `lead_time`, `manufacturing_time` or `delivery_time` field at all — every
    # key the old payload passed was invented. autoname is `field:item_code`, so the record's
    # name IS the item code and one row per item is the natural unit.
    if items and _need("Item Lead Time", 8):
        for idx, it in enumerate(items[:3]):
            if exists("Item Lead Time", it["name"]):
                continue
            shift_hours = 8
            workstations = 2 + idx
            safe_create({
                "doctype": "Item Lead Time",
                "item_code": it["name"],
                "stock_uom": frappe.db.get_value("Item", it["name"], "stock_uom"),
                "purchase_time": 7 + idx,
                "buffer_time": 2,
                "no_of_shift": 1,
                "shift_time_in_hours": shift_hours,
                "no_of_workstations": workstations,
                "manufacturing_time_in_mins": 45 + idx * 15,
                "total_workstation_time": shift_hours * 60 * workstations,
                "daily_yield": 95,
            })


# 3. SUBCONTRACTING
#
# ERPNext v16's subcontracting model is NOT "put the finished good directly in the
# order" — the finished good is is_sub_contracted_item=1 and referenced via `fg_item`
# on a *service* (non-stock) item row, with `bom` pointing at the finished good's BOM.
# Subcontracting Order/Inward Order must then be built with the official mapper
# (get_mapped_subcontracting_order / get_mapped_subcontracting_inward_order) from an
# already-submitted, is_subcontracted=1 Purchase Order / Sales Order — building the
# child docs by hand skips required linkage fields (purchase_order_item/sales_order_item,
# subcontracting_conversion_factor) and always fails validation.
def seed_subcontracting():
    from erpnext.buying.doctype.purchase_order.purchase_order import get_mapped_subcontracting_order
    from erpnext.selling.doctype.sales_order.sales_order import get_mapped_subcontracting_inward_order

    company = _company()
    supplier = _supplier()
    customer = _customer()
    warehouses = frappe.get_all("Warehouse", filters={"company": company, "is_group": 0}, pluck="name")
    items = _non_serial_items(5)
    if not (company and supplier and warehouses and items):
        return

    def wh(exclude=None):
        pool = [w for w in warehouses if w != exclude] or warehouses
        return pool[0]

    bom_row = frappe.get_value("BOM", {"is_active": 1, "docstatus": 1}, ["item", "name"], as_dict=True)
    finished = bom_row["item"] if bom_row else items[0]["name"]
    bom_name = bom_row["name"] if bom_row else None
    if not bom_name:
        return  # can't build a valid subcontracting flow without a BOM for the finished good

    frappe.db.set_value("Item", finished, "is_sub_contracted_item", 1)
    frappe.db.commit()

    non_stock = _non_stock_item()
    if not non_stock:
        svc_code = "SVC-SUBCON-001"
        if not exists("Item", svc_code):
            safe_create({"doctype": "Item", "item_code": svc_code,
                         "item_name": "Subcontracting Service", "item_group": "Services",
                         "stock_uom": get_default_uom(), "is_stock_item": 0})
        non_stock = svc_code

    if not exists("Subcontracting BOM", {"finished_good": finished}):
        safe_create({"doctype": "Subcontracting BOM", "finished_good": finished,
                     "finished_good_qty": 1, "finished_good_bom": bom_name,
                     "service_item": non_stock, "service_item_qty": 1, "service_item_uom": "Nos"})

    # --- Subcontracting Order: via a fresh is_subcontracted Purchase Order + official mapper ---
    if not exists("Subcontracting Order", {"supplier": supplier}):
        try:
            po = frappe.get_doc({
                "doctype": "Purchase Order", "supplier": supplier, "company": company,
                "transaction_date": nowdate(), "schedule_date": add_days(nowdate(), 14),
                "is_subcontracted": 1,
                "currency": frappe.get_cached_value("Company", company, "default_currency"),
                "conversion_rate": 1,
                # Purchase Order Item's field is `bom`; Sales Order Item's is `bom_no`.
                # They are genuinely different names — do not "unify" them.
                "items": [{"item_code": non_stock, "qty": 10, "rate": money(200000),
                           "schedule_date": add_days(nowdate(), 14), "warehouse": wh(),
                           "bom": bom_name, "fg_item": finished, "fg_item_qty": 10}],
            })
            po.insert(ignore_permissions=True)
            po.submit()
            frappe.db.commit()

            sco = get_mapped_subcontracting_order(po.name)
            reserve_wh = sco.items[0].warehouse if sco.items else None
            sco.supplier_warehouse = wh(exclude=reserve_wh)
            sco.insert(ignore_permissions=True)
            sco.submit()
            frappe.db.commit()
            stats.log("Subcontracting Order", sco.name, "created")
        except Exception as e:
            frappe.db.rollback()
            stats.log("Subcontracting Order", "Doc", "failed", str(e))

    # --- Subcontracting Receipt: needs the finished good's own bom on the item row ---
    if not exists("Subcontracting Receipt", {"supplier": supplier}):
        safe_create({"doctype": "Subcontracting Receipt", "supplier": supplier, "company": company,
                     "posting_date": nowdate(),
                     "items": [{"item_code": finished, "qty": 10, "rate": money(500000),
                                "warehouse": wh(), "bom": bom_name}]})

    # --- Subcontracting Inward Order: needs a customer-owned Warehouse + a customer-provided
    # raw material in the BOM, via a fresh is_subcontracted Sales Order + official mapper ---
    if customer and not exists("Subcontracting Inward Order", {"company": company}):
        try:
            raw_items = frappe.get_all("BOM Item", filters={"parent": bom_name}, pluck="item_code")
            if raw_items and not any(frappe.get_value("Item", ri, "is_customer_provided_item") for ri in raw_items):
                frappe.db.set_value("Item", raw_items[0], "is_customer_provided_item", 1)
                frappe.db.commit()

            cust_wh = frappe.db.get_value("Warehouse", {"customer": customer}, "name")
            if not cust_wh:
                cust_wh_doc = frappe.get_doc({
                    "doctype": "Warehouse", "warehouse_name": f"{customer} Provided Materials",
                    "company": company, "customer": customer,
                })
                cust_wh_doc.insert(ignore_permissions=True)
                frappe.db.commit()
                cust_wh = cust_wh_doc.name

            so = frappe.get_doc({
                "doctype": "Sales Order", "customer": customer, "company": company,
                "transaction_date": nowdate(), "delivery_date": add_days(nowdate(), 14),
                "is_subcontracted": 1,
                "currency": frappe.get_cached_value("Company", company, "default_currency"),
                "conversion_rate": 1, "selling_price_list": "Standard Selling",
                "price_list_currency": frappe.get_cached_value("Company", company, "default_currency"),
                "plc_conversion_rate": 1,
                "items": [{"item_code": non_stock, "qty": 10, "rate": money(200000),
                           "delivery_date": add_days(nowdate(), 14), "warehouse": wh(),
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
            stats.log("Subcontracting Inward Order", "Doc", "failed", str(e))


# 4. SUPPORT
def seed_support():
    company = _company()
    customer = _customer()
    items = _non_serial_items(3)
    if not (company and customer and items):
        return
    item = items[0]["name"]

    # Service Level Agreement, in the shape v16 actually has. The previous payload was from
    # an older ERPNext and every single key in it was wrong, which is why this needed
    # `ignore_mandatory` and a try-both-and-hope loop to insert anything at all:
    #   * there is no `service_level_agreement_name` field — `service_level` (Data, reqd) is
    #     the label, and autoname is `format:SLA-{document_type}-{service_level}`.
    #   * `support_and_resolution` is a table of **Service Day** (workday/start_time/end_time),
    #     NOT of priorities. The priority rows belong in `priorities` (Service Level Priority),
    #     so every response/resolution row was being silently dropped — same failure mode as
    #     the `mps_items` bug: an unknown child-table key raises nothing and inserts nothing.
    #   * Service Level Priority has no `response_time_period`/`resolution_time_period`;
    #     `response_time` (reqd) and `resolution_time` are **Duration** fields, i.e. seconds.
    #   * `document_type` and `sla_fulfilled_on` are both mandatory and were absent entirely.
    # ServiceLevelAgreement.validate() throws "Track Service Level Agreement is not enabled in
    # Support Settings" before checking anything else, and that Single ships disabled — so the
    # toggle has to come first or every SLA fails no matter how correct its payload is.
    if not frappe.db.get_single_value("Support Settings", "track_service_level_agreement"):
        frappe.db.set_single_value("Support Settings", "track_service_level_agreement", 1)
        frappe.db.commit()

    hl = frappe.get_value("Holiday List", {}, "name")
    if hl and _need("Service Level Agreement", 5):
        workdays = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
        service_days = [{"workday": d, "start_time": "09:00:00", "end_time": "18:00:00"}
                        for d in workdays]
        priorities = [
            {"priority": "High",   "response_time": 1 * 3600, "resolution_time": 8 * 3600,
             "default_priority": 0},
            {"priority": "Medium", "response_time": 4 * 3600, "resolution_time": 24 * 3600,
             "default_priority": 1},
            {"priority": "Low",    "response_time": 8 * 3600, "resolution_time": 72 * 3600,
             "default_priority": 0},
        ]
        # Only ONE SLA per document_type may carry default_service_level_agreement, so the
        # second is entity-scoped to a Customer rather than a second default.
        for sla_data in [
            {"doctype": "Service Level Agreement", "service_level": "Standard Support",
             "document_type": "Issue", "default_service_level_agreement": 1, "enabled": 1,
             "apply_sla_for_resolution": 1, "holiday_list": hl,
             "start_date": nowdate(), "end_date": add_days(nowdate(), 365),
             "support_and_resolution": service_days, "priorities": priorities,
             "sla_fulfilled_on": [{"status": "Resolved"}, {"status": "Closed"}]},
            {"doctype": "Service Level Agreement", "service_level": "Enterprise 24x7",
             "document_type": "Issue", "default_service_level_agreement": 0, "enabled": 1,
             "apply_sla_for_resolution": 1, "entity_type": "Customer", "entity": customer,
             "holiday_list": hl,
             "start_date": nowdate(), "end_date": add_days(nowdate(), 365),
             "support_and_resolution": [dict(d, start_time="00:00:00", end_time="23:59:59")
                                        for d in service_days],
             "priorities": priorities,
             "sla_fulfilled_on": [{"status": "Resolved"}, {"status": "Closed"}]},
        ]:
            safe_create(sla_data)

    sp = frappe.get_value("Sales Person", {}, "name") or "Administrator"
    # MUST be scoped by `company`, not `customer`: _customer() (line 72) is unscoped —
    # `frappe.get_value("Customer", {}, "name")` always returns the SAME first Customer
    # regardless of which company _run_steps() is currently seeding for. Guarding on that
    # global customer meant company #1's Maintenance Schedule satisfied the exists() check
    # for every other company too, so this stayed at exactly 1 row site-wide however many
    # demo companies existed — same "stuck at 1" signature as the module docstring's list.
    if not exists("Maintenance Schedule", {"company": company}):
        safe_create({"doctype": "Maintenance Schedule", "customer": customer, "company": company,
                     "transaction_date": nowdate(),
                     "items": [{"item_code": item, "start_date": nowdate(),
                                "end_date": add_days(nowdate(), 365), "periodicity": "Yearly",
                                "no_of_visits": 1, "sales_person": sp}]})

    serial_item = frappe.get_value("Item", {"is_stock_item": 1, "has_serial_no": 1}, "name")
    if not serial_item:
        frappe.db.set_value("Item", item, "has_serial_no", 1)
        serial_item = item
    if _need("Serial No", 5):
        for i in range(1, 6):
            sn = "SN-%s-2026-%04d" % (serial_item[:8], i)
            if not exists("Serial No", sn):
                # Serial No has no `purchase_date` — the date field is `posting_date`.
                safe_create({"doctype": "Serial No", "serial_no": sn, "item_code": serial_item,
                             "company": company, "posting_date": nowdate(),
                             "warranty_expiry_date": add_days(nowdate(), 365)})


# 5. ASSETS EXTENDED
def seed_assets_extended():
    company = _company()
    asset = frappe.get_value("Asset", {"company": company}, "name")
    if not asset:
        return
    asset_doc = frappe.get_doc("Asset", asset)
    from_loc = asset_doc.location or "Headquarters"

    team_name = "Facility Maintenance Alpha Team"
    if not exists("Asset Maintenance Team", team_name):
        users = frappe.get_all("User", filters={"user_type": "System User", "enabled": 1},
                               fields=["name"], limit=2)
        mgr = users[0]["name"] if users else "Administrator"
        member = users[1]["name"] if len(users) > 1 else mgr
        role = (frappe.get_value("Role", {"name": ["in", ["System Manager", "Manufacturing User"]]}, "name")
                or "System Manager")
        safe_create({"doctype": "Asset Maintenance Team", "maintenance_team_name": team_name,
                     "company": company, "maintenance_manager": mgr,
                     "maintenance_team_members": [{"team_member": member, "maintenance_role": role}]})

    team = frappe.get_value("Asset Maintenance Team", {}, "name")

    # asset_name field is a Link to Asset (its primary key)
    # maintenance tasks need assign_to (User link) to pass validation
    team_members = frappe.db.sql(
        """SELECT team_member FROM `tabMaintenance Team Member`
           WHERE parent=%s LIMIT 2""", team, as_dict=True)
    # A Maintenance Team Member row can reference a User that does not exist on this site
    # (erpnext's own fixtures leave admin@example.com behind), and Asset Maintenance Task's
    # `assign_to` is a hard Link — "Could not find Allocated To: admin@example.com". Verify
    # it before use instead of trusting the team row.
    # assign_to must be a User whose NAME IS its email address.
    #
    # erpnext's assign_tasks() (asset_maintenance.py:72) does
    #     team_member = frappe.db.get_value("User", assign_to_member, "email")
    # and then hands that value to assign_to.add() as the ToDo's `allocated_to`, which is a
    # Link to User BY NAME. For every normal user name == email so the round-trip is
    # harmless, but "Administrator" resolves to admin@example.com — a value no User is named
    # after — and the whole Asset Maintenance insert dies with
    # "Could not find Allocated To: admin@example.com". A Maintenance Team Member row can
    # also point at a User that no longer exists. So require both: the user exists, and its
    # name survives the name->email round-trip.
    def _assignable(user):
        return bool(
            user
            and frappe.db.exists("User", user)
            and frappe.db.get_value("User", user, "email") == user
        )

    assign_user = team_members[0]["team_member"] if team_members else None
    if not _assignable(assign_user):
        assign_user = frappe.get_value(
            "User",
            {"enabled": 1, "user_type": "System User", "name": ["like", "%@%"]},
            "name",
        )
    if not _assignable(assign_user):
        assign_user = None
    # validate() throws "Row #N: Please assign task to a member." when a task has no
    # assign_to, so with no assignable User there is nothing to create — say so instead of
    # inserting a doc that cannot pass validation.
    if team and not assign_user and _need("Asset Maintenance", 1):
        stats.log("Asset Maintenance", "Doc", "failed",
                  "no enabled System User whose name is its own email address — erpnext's "
                  "assign_tasks() maps the user name to its email and links the ToDo by name")
    if team and assign_user and _need("Asset Maintenance", 1):
        safe_create({"doctype": "Asset Maintenance",
                     "asset_name": asset,
                     "maintenance_team": team, "company": company,
                     "asset_maintenance_tasks": [
                         {"maintenance_task": "Clean fan and vents",
                          "maintenance_type": "Preventive Maintenance",
                          "maintenance_status": "Planned",
                          "periodicity": "Monthly", "start_date": nowdate(),
                          "next_due_date": add_days(nowdate(), 30),
                          "assign_to": assign_user},
                         {"maintenance_task": "Battery health check",
                          "maintenance_type": "Calibration",
                          "maintenance_status": "Planned",
                          "periodicity": "Quarterly", "start_date": nowdate(),
                          "next_due_date": add_days(nowdate(), 90),
                          "assign_to": assign_user},
                     ]})

    am = frappe.get_value("Asset Maintenance", {}, "name")
    if am and _need("Asset Maintenance Log", 1):
        # Asset Maintenance Log links to the Asset *Maintenance* record, not to the Asset:
        # there is no `asset` field, and `asset_name` / `description` are Read Only (fetched
        # from the parent), so passing them is pointless. `task` is what identifies the row.
        # `task` is a Link to Asset Maintenance Task, which is a CHILD table (istable=1),
        # so the value has to be the child row's `name` hash, not its `maintenance_task` label.
        task = frappe.get_value("Asset Maintenance Task",
                                {"parent": am, "parenttype": "Asset Maintenance"}, "name")
        safe_create({"doctype": "Asset Maintenance Log", "asset_maintenance": am,
                     "task": task,
                     "completion_date": nowdate(), "maintenance_status": "Completed",
                     "actions_performed": "Routine preventive maintenance completed"})

    # Was hardcoded "Branch Office Ho Chi Minh" — a Vietnamese city name in a US/JP demo.
    branch_cities = get_country_config()["cities"]
    to_loc = "%s Branch Office" % (branch_cities[-1][0] if branch_cities else "Regional")
    if not exists("Location", to_loc):
        safe_create({"doctype": "Location", "location_name": to_loc})
    # AssetMovement.validate() throws "Draft asset cannot be transferred", so the movement
    # needs a SUBMITTED asset — `asset` above is whichever Asset was found first and is
    # usually still a draft. Pick a submitted one, and skip with a reason if none exists.
    submitted_asset = frappe.get_value("Asset", {"docstatus": 1, "company": company}, "name")
    if _need("Asset Movement", 1):
        if not submitted_asset:
            stats.log("Asset Movement", "Doc", "failed",
                      "no submitted Asset on %s to transfer" % company)
        else:
            safe_create({"doctype": "Asset Movement", "company": company, "purpose": "Transfer",
                         "transaction_date": nowdate(),
                         "assets": [{"asset": submitted_asset, "source_location": from_loc,
                                     "target_location": to_loc}]})

    if _need("Asset Repair", 1):
        safe_create({"doctype": "Asset Repair", "asset": asset,
                     "asset_name": asset_doc.asset_name, "failure_date": nowdate(),
                     "description": "Display panel intermittent blackout",
                     # the field is `repair_cost`, not `cost`
                     "repair_status": "Pending", "company": company,
                     "repair_cost": money(2500000)})

    # difference_account is mandatory (a Link to Account). Use the company's own
    # depreciation/expense head — never a literal account name.
    diff_account = _expense_account(company)
    if diff_account and _need("Asset Value Adjustment", 1):
        gross = asset_doc.purchase_amount or money(45000000)
        safe_create({"doctype": "Asset Value Adjustment", "asset": asset, "company": company,
                     "date": nowdate(), "current_asset_value": gross,
                     "new_asset_value": gross * 0.85,
                     "difference_account": diff_account,
                     "cost_center": frappe.get_value("Cost Center",
                                                     {"company": company, "is_group": 0}, "name")})

    if _need("Asset Capitalization", 1):
        # erpnext's validate_target_asset() rejects any target whose asset_type is not
        # "Composite Asset" ("Target Asset ... needs to be composite asset"), and the
        # target must still be a draft belonging to the same company and the same Item.
        # The seeded assets are ordinary submitted assets, so a dedicated draft composite
        # asset is created here. `capitalization_method` no longer exists in v16.
        asset_item_code = frappe.db.get_value("Asset", asset, "item_code")
        stock_items_for_cap = _non_serial_items(3)
        target_asset = frappe.db.get_value("Asset", {"company": company,
                                                     "asset_type": "Composite Asset",
                                                     "docstatus": 0}, "name")
        composite_loc = (from_loc if exists("Location", from_loc) else
                         (to_loc if exists("Location", to_loc)
                          else frappe.get_value("Location", {}, "name")))
        if not target_asset and asset_item_code and composite_loc:
            composite_name = "WIP Composite Asset - %s" % asset_item_code
            composite = safe_create({"doctype": "Asset", "asset_name": composite_name,
                                     "item_code": asset_item_code, "company": company,
                                     "location": composite_loc, "purchase_date": nowdate(),
                                     "asset_type": "Composite Asset", "asset_quantity": 1,
                                     "calculate_depreciation": 0,
                                     "asset_owner": "Company"})
            target_asset = composite.name if composite else None

        cap_warehouse = _warehouse()
        if not (target_asset and asset_item_code and stock_items_for_cap and cap_warehouse):
            stats.log("Asset Capitalization", "Doc", "existing",
                      "No draft Composite Asset could be created for company %s "
                      "(fixed-asset item, location or warehouse missing), and erpnext "
                      "requires the target asset to be a draft composite asset" % company)
        else:
            safe_create({"doctype": "Asset Capitalization", "company": company,
                         "posting_date": nowdate(), "posting_time": "12:00:00",
                         "target_asset": target_asset,
                         "target_item_code": asset_item_code,
                         "stock_items": [{"item_code": it["name"], "warehouse": cap_warehouse,
                                          "stock_qty": 1, "stock_uom": "Nos"}
                                         for it in stock_items_for_cap[:2]]})


# 6. STOCK EXTRAS
def seed_stock_extras():
    company = _company()
    warehouse = _warehouse()
    customer = _customer()
    supplier = _supplier()
    items = _non_serial_items(10)
    if not (company and warehouse and items):
        return
    item = items[0]["name"]

    for code, desc in [("8471.30.00", "Portable digital automatic data processing machines"),
                       ("8473.30.00", "Parts and accessories for data processing machines"),
                       ("8443.99.00", "Parts of printers and printing devices")]:
        if not exists("Customs Tariff Number", code):
            safe_create({"doctype": "Customs Tariff Number",
                         # the field is `description`, not `item_description`
                         "tariff_number": code, "description": desc})

    driver = frappe.get_value("Driver", {}, "name")
    if not driver:
        emp = _employee()
        if emp:
            try:
                dr = frappe.get_doc({"doctype": "Driver", "full_name": "Demo Delivery Driver",
                                     "employee": emp})
                dr.flags.ignore_mandatory = True
                dr.insert(ignore_permissions=True)
                frappe.db.commit()
                driver = dr.name
            except Exception:
                frappe.db.rollback()
    # Delivery Stop.address is a LINK to an Address record — the old literal
    # "123 Main St Hanoi" was both free text and a hardcoded Vietnamese city, so link
    # validation threw `Could not find Row #1: Address Name: ...`. `vehicle` is also
    # mandatory on Delivery Trip and nothing else in the seed creates one.
    if driver and _need("Delivery Trip", 1):
        dn = frappe.get_value("Delivery Note", {"company": company}, "name")
        stop_address = _party_address("Customer", customer)
        vehicle = _vehicle(company)
        if not (vehicle and stop_address):
            stats.log("Delivery Trip", "Doc", "existing",
                      "delivery_stops and vehicle are both mandatory; no Address could be "
                      "resolved for the customer" if vehicle else
                      "vehicle is mandatory and no Vehicle could be created")
        else:
            safe_create({"doctype": "Delivery Trip", "company": company, "driver": driver,
                         "vehicle": vehicle,
                         "departure_time": nowdate() + " 08:00:00",
                         "delivery_stops": [{"delivery_note": dn, "customer": customer,
                                             "address": stop_address}]})

    # `territory` is mandatory on Installation Note — get_demo_territory() resolves a
    # Territory that actually exists on this site (never the literal country name).
    if customer and _need("Installation Note", 1):
        safe_create({"doctype": "Installation Note", "customer": customer, "company": company,
                     "territory": get_demo_territory(), "inst_date": nowdate(),
                     "items": [{"item_code": item, "qty": 2}]})

    # Item Alternative — must enable allow_alternative_item on the source item first
    if len(items) >= 2:
        alt_src = items[0]["name"]
        alt_dst = items[1]["name"]
        if not frappe.db.get_value("Item", alt_src, "allow_alternative_item"):
            frappe.db.set_value("Item", alt_src, "allow_alternative_item", 1)
            frappe.db.commit()
        if not exists("Item Alternative", {"item_code": alt_src, "alternative_item_code": alt_dst}):
            safe_create({"doctype": "Item Alternative", "item_code": alt_src,
                         "alternative_item_code": alt_dst, "two_way": 0})

    # Resolve the receipt FIRST, then take its supplier — not the other way round.
    #
    # This was `get_value("Purchase Receipt", {"supplier": _supplier()})` with no company filter,
    # so it returned company #1's receipt for every company and companies 2..8 all died with
    # "Purchase Receipt MAT-PRE-... is linked to company <A>. Please select a document belonging
    # to company <B>" — Landed Cost Voucher stayed at 1 row.
    #
    # Adding `company` to that filter alone was NOT enough, and the reason is worth recording:
    # `_supplier()` returns the first supplier site-wide, and there is no guarantee that supplier
    # has a receipt in *this* company, so the lookup then matched nothing and the row was skipped
    # in silence instead of failing loudly. Selecting the receipt by company and reading the
    # supplier off it cannot disagree with itself.
    pr_row = frappe.db.get_value("Purchase Receipt",
                                 {"company": company, "docstatus": 1},
                                 ["name", "supplier"], as_dict=True)
    if pr_row and _need("Landed Cost Voucher", 1):
        safe_create({"doctype": "Landed Cost Voucher", "company": company,
                     "posting_date": nowdate(), "distribute_charges_based_on": "Amount",
                     "purchase_receipts": [{"receipt_document_type": "Purchase Receipt",
                                            "receipt_document": pr_row.name,
                                            "supplier": pr_row.supplier,
                                            "posting_date": nowdate(), "grand_total": money(1000000)}],
                     "taxes": [{"description": "Import Duty", "amount": money(50000),
                                "expense_account": _account(company, "Tax") or ""}]})

    # Packing Slip.items is mandatory, and each row must carry `dn_detail` — the *name* of
    # a Delivery Note Item row on the (draft) Delivery Note — with qty <= (qty - packed_qty).
    # Only one row is packed per slip because calculate_net_total_pkg() throws when the
    # rows do not all share the same weight_uom.
    dn2 = frappe.get_value("Delivery Note", {"company": company, "docstatus": 0}, "name")
    if dn2 and _need("Packing Slip", 8):
        dn_rows = frappe.get_all("Delivery Note Item", filters={"parent": dn2},
                                 fields=["name", "item_code", "qty", "packed_qty", "stock_uom"],
                                 order_by="idx asc")
        packable = [r for r in dn_rows if (r.get("qty") or 0) - (r.get("packed_qty") or 0) > 0]
        if not packable:
            stats.log("Packing Slip", "Doc", "existing",
                      "Draft Delivery Note %s has no item row with unpacked qty remaining" % dn2)
        else:
            row = packable[0]
            remaining = (row["qty"] or 0) - (row.get("packed_qty") or 0)
            safe_create({"doctype": "Packing Slip", "delivery_note": dn2,
                         "from_case_no": 1, "to_case_no": 1,
                         "items": [{"item_code": row["item_code"], "qty": remaining,
                                    "stock_uom": row.get("stock_uom"),
                                    "dn_detail": row["name"]}]})

    for bundle_code, bundle_name in [("PKG-OFFICE-001", "Office Starter Bundle"),
                                      ("PKG-TECH-001", "Tech Professional Bundle")]:
        if not exists("Item", bundle_code):
            safe_create({"doctype": "Item", "item_code": bundle_code, "item_name": bundle_name,
                         "item_group": "Products", "stock_uom": get_default_uom(),
                         "is_stock_item": 0})
        if not exists("Product Bundle", bundle_code):
            safe_create({"doctype": "Product Bundle", "new_item_code": bundle_code,
                         "items": [{"item_code": items[i % len(items)]["name"], "qty": 1}
                                   for i in range(min(3, len(items)))]})

    ship_acct = frappe.get_value("Account", {"company": company, "root_type": "Expense", "is_group": 0}, "name")
    ship_cc = frappe.get_value("Cost Center", {"company": company, "is_group": 0}, "name")
    if ship_acct and ship_cc:
        for rule_name, calc in [("Standard Flat Rate Shipping", "Fixed"),
                                 ("Weight-Based Express Shipping", "Net Weight")]:
            if not exists("Shipping Rule", rule_name):
                safe_create({"doctype": "Shipping Rule", "label": rule_name,
                             "shipping_rule_type": "Selling", "calculate_based_on": calc,
                             "shipping_amount": money(50000), "company": company,
                             "account": ship_acct, "cost_center": ship_cc,
                             "conditions": [{"from_value": 0, "to_value": money(999999), "shipping_amount": money(50000)}]})

    if _need("Stock Reconciliation", 1):
        opening_acct = (frappe.get_value("Account", {"company": company, "account_type": "Temporary",
                                                      "is_group": 0}, "name")
                        or frappe.get_value("Account", {"company": company, "root_type": "Asset",
                                                         "is_group": 0}, "name"))
        recon_items = [{"item_code": it["name"], "warehouse": warehouse,
                        "qty": 25, "valuation_rate": it.get("valuation_rate") or money(100000)}
                       for it in items[:5]]
        if recon_items:
            safe_create({"doctype": "Stock Reconciliation", "company": company,
                         "purpose": "Opening Stock", "posting_date": nowdate(),
                         "expense_account": opening_acct or "", "items": recon_items})


def _foreign_currency(company_currency):
    """A currency the company does NOT report in.

    Taken from COUNTRY_CONFIG's exchange_rates, whose from_currency is by construction the
    non-local side of the pair (USD for VN and JP, EUR for US), so this needs no second table and
    cannot drift from the Currency Exchange rows foundation.py creates.
    """
    for from_currency, to_currency, _rate in get_country_config().get("exchange_rates") or []:
        for candidate in (from_currency, to_currency):
            if candidate and candidate != company_currency:
                return candidate

    return "USD" if company_currency != "USD" else "EUR"


def _ensure_fx_account(company, company_currency):
    """Give `company` one non-group account denominated in a foreign currency.

    Every country chart-of-accounts template is single-currency, so a seeded company had no such
    account and Exchange Rate Revaluation had nothing to work on. Parented under the company's
    Bank group where one exists, because Account.validate() requires a group parent in the same
    company and a Bank-type leaf is what a foreign currency account actually is.
    """
    currency = _foreign_currency(company_currency)
    if not currency or not frappe.db.exists("Currency", currency):
        return None

    account_name = "%s Foreign Currency Account" % currency
    existing = frappe.db.exists("Account", {"company": company, "account_name": account_name})
    if existing:
        return existing

    parent = (frappe.get_value("Account", {"company": company, "is_group": 1,
                                           "account_type": "Bank"}, "name")
              or frappe.get_value("Account", {"company": company, "is_group": 1,
                                              "root_type": "Asset"}, "name"))
    if not parent:
        return None

    # Enabling the currency is required before any Currency field validates against it.
    frappe.db.set_value("Currency", currency, "enabled", 1)

    doc = safe_create({"doctype": "Account", "account_name": account_name,
                       "parent_account": parent, "company": company,
                       "account_type": "Bank", "account_currency": currency,
                       "is_group": 0})
    return doc.name if doc else None


# 7. INVOICING / ACCOUNTING EXTRAS
def seed_invoicing_extras():
    company = _company()
    if not company:
        return
    year = now_datetime().year
    fy = _fiscal_year() or str(year)

    # "Project" and "Cost Center" are built-in accounting dimensions already — ERPNext
    # rejects creating a *custom* Accounting Dimension for them ("Not allowed to create
    # accounting dimension for X"). Use other standalone doctypes instead.
    # Skipped on the wizard/UI path — each dimension queues Custom Field creation
    # across 52 doctypes and pops a "Creating Dimensions..." modal for minutes.
    # See base.SKIP_SCHEMA_HEAVY.
    for dim in limit_dimensions(["Branch", "Territory", "Sales Person", "Customer Group"]):
        if frappe.db.exists("DocType", dim) and not exists("Accounting Dimension", {"document_type": dim}):
            safe_create({"doctype": "Accounting Dimension", "document_type": dim, "label": dim,
                         "fieldname": "dimension_" + dim.lower().replace(" ", "_")})

    if _need("Accounting Period", 1):
        # Three reasons this produced 0 records, and the third is an ERPNext bug:
        #  * validate_dates() rejects an end_date after today, and "<year>-12-31" is in
        #    the future for most of the year — so use the *previous* calendar year.
        #  * closed_documents is a mandatory child table. Filling it with closed=1 would make
        #    validate_accounting_period_on_doc_save() reject every later seeded document dated
        #    inside the period (gap_fill and company_balance both post back-dated documents), so
        #    the rows are created OPEN (closed=0): mandatory-complete without blocking the seed.
        #  * AccountingPeriod.bootstrap_doctypes_for_closing() CANNOT BE CALLED. Its helper
        #    get_doctypes_for_closing() returns a list of plain dicts
        #    ({"document_type": ..., "closed": 1} — accounting_period.py:91) and the caller then
        #    reads `doctype_for_closing.document_type` as an ATTRIBUTE (:103). Every call raises
        #    `AttributeError: 'dict' object has no attribute 'document_type'`. The seeder swallowed
        #    it into one stats line, which is why this looked like an unattempted DocType rather
        #    than a broken one. apps/erpnext is never edited, so build the child rows here from
        #    the same `period_closing_doctypes` hook the upstream helper reads.
        closing_doctypes = frappe.get_hooks("period_closing_doctypes") or []
        try:
            ap = frappe.get_doc({
                "doctype": "Accounting Period",
                "period_name": "FY %d" % (year - 1),
                "start_date": "%d-01-01" % (year - 1),
                "end_date": "%d-12-31" % (year - 1),
                "company": company,
                "closed_documents": [{"document_type": dt, "closed": 0}
                                     for dt in closing_doctypes],
            })
            ap.insert(ignore_permissions=True, ignore_if_duplicate=True)
            frappe.db.commit()
            stats.log("Accounting Period", ap.name, "created")
        except Exception as e:
            frappe.db.rollback()
            stats.log("Accounting Period", "FY %d" % (year - 1), "failed", str(e)[:200])

    for fb in ["GAAP Reporting Book", "Management Reporting Book", "Tax Reporting Book"]:
        if not exists("Finance Book", fb):
            safe_create({"doctype": "Finance Book", "finance_book_name": fb})

    months = ["January","February","March","April","May","June",
              "July","August","September","October","November","December"]
    # Percentages must sum to EXACTLY 100 — 8.33*12 = 99.96 fails validation, so the
    # last month absorbs the rounding remainder.
    even_pcts = [8.33] * 11 + [8.37]
    for md_name, pcts in [("Even Monthly Distribution", even_pcts),
                           ("Q4-Heavy Revenue Pattern", [5,5,7,7,8,8,8,8,10,10,12,12])]:
        if not exists("Monthly Distribution", md_name):
            safe_create({"doctype": "Monthly Distribution", "distribution_id": md_name,
                         "fiscal_year": fy,
                         "percentages": [{"month": months[i], "percentage_allocation": pcts[i]}
                                         for i in range(12)]})

    cc = frappe.get_value("Cost Center", {"company": company, "is_group": 0}, "name")
    ea = frappe.get_value("Account", {"company": company, "root_type": "Expense",
                                       "is_group": 0}, "name")
    # v16's Budget holds `account` + `budget_amount` on the PARENT and has no `accounts`
    # child table and no `fiscal_year` field. Passing the old shape left budget_amount
    # unset, and validate_budget_amount() does `if self.budget_amount <= 0` — hence
    # `'<=' not supported between instances of 'NoneType' and 'int'`.
    # The account must be a non-group Profit-and-Loss account of the same company, and the
    # Fiscal Year must be one the company is allowed to use.
    budget_fy = _fiscal_year()
    budget_account = frappe.get_value("Account", {"company": company, "root_type": "Expense",
                                                  "is_group": 0, "report_type": "Profit and Loss"},
                                      "name") or ea
    if cc and budget_account and budget_fy and _need("Budget", 1):
        # validate_existing_expenses() throws "Budget Limit Exceeded" when already-posted
        # GL entries beat the allocation, so the allocation is floored above actual spend.
        spent = frappe.db.sql("""SELECT COALESCE(SUM(debit) - SUM(credit), 0)
                                 FROM `tabGL Entry`
                                 WHERE account=%s AND cost_center=%s AND is_cancelled=0""",
                              (budget_account, cc))
        spent = float(spent[0][0]) if spent and spent[0] and spent[0][0] else 0.0
        safe_create({"doctype": "Budget", "company": company, "budget_against": "Cost Center",
                     "cost_center": cc,
                     "from_fiscal_year": budget_fy, "to_fiscal_year": budget_fy,
                     "distribution_frequency": "Monthly", "distribute_equally": 1,
                     "account": budget_account,
                     "budget_amount": max(money(5000000000), round(spent * 1.25) + 1),
                     "applicable_on_booking_actual_expenses": 1,
                     "action_if_annual_budget_exceeded": "Warn",
                     "action_if_accumulated_monthly_budget_exceeded": "Warn"})

    parent_cc = frappe.get_value("Cost Center", {"company": company, "is_group": 1}, "name")
    if parent_cc and cc and _need("Cost Center Allocation", 1):
        # valid_from must be AFTER the last GL Entry posted against main_cost_center
        safe_create({"doctype": "Cost Center Allocation", "main_cost_center": parent_cc,
                     "valid_from": add_days(nowdate(), 30),
                     "allocation_percentages": [{"cost_center": cc, "percentage": 100.0}]})

    st = frappe.get_value("Sales Taxes and Charges Template", {"company": company}, "name")
    pt = frappe.get_value("Purchase Taxes and Charges Template", {"company": company}, "name")
    # `company` on a Tax Rule is MANDATORY for correctness, even though the DocType lets it be
    # blank — and leaving it blank is the cause of
    #     "Row #1: Account VAT - SHT does not belong to company Can Tho AgriTrade".
    #
    # The chain: `st`/`pt` are templates scoped to THIS company, but the Tax Rule itself carried no
    # company. ERPNext's tax-rule matcher treats a blank company as "applies to every company"
    # (erpnext/accounts/doctype/tax_rule/tax_rule.py), so a Sales Order for Can Tho AgriTrade
    # matched the rule created for Song Hong Trading and pulled in SHT's template — whose
    # account_head is `VAT - SHT`. accounts_controller then rejects the row, and because the rule
    # is applied automatically it broke transactions the seeder never explicitly gave taxes to.
    # That is why the error looked like it came from nowhere.
    #
    # NOTE: Tax Rule has NO `title` field — db_schema.json gives it
    # autoname "ACC-TAX-RULE-.YYYY.-.#####" and no title at all. The old code passed
    # `title=<tax_rule_title>`, which frappe silently discards on an unknown fieldname, so the
    # "one rule per country" intent never existed either; there was simply one auto-named rule.
    # The guard is therefore on (company, tax_type), which is what actually identifies a rule.
    #
    # Setting `company` also fixes the "Tax Rule Conflicts with ACC-TAX-RULE-..." failures: two
    # rules with identical filters and no company are duplicates to ERPNext's conflict check,
    # so companies 2..8 could not create theirs at all.
    for tax_type, template, field in (("Sales", st, "sales_tax_template"),
                                      ("Purchase", pt, "purchase_tax_template")):
        if not template:
            continue
        if exists("Tax Rule", {"company": company, "tax_type": tax_type}):
            continue
        safe_create({"doctype": "Tax Rule", "company": company, "tax_type": tax_type,
                     field: template, "use_for_shopping_cart": 0})

    twc_account = _account(company, "Tax") or ea
    for twc_name, rate in get_country_config()["withholding_categories"]:
        if not exists("Tax Withholding Category", twc_name) and twc_account:
            doc = frappe.get_doc({"doctype": "Tax Withholding Category", "name": twc_name,
                         "category_name": twc_name, "tax_deduction_basis": "Gross Total",
                         "rates": [{"from_date": "%d-01-01" % year, "to_date": "%d-12-31" % year,
                                    "tax_withholding_rate": rate, "single_threshold": money(1000000),
                                    "cumulative_threshold": money(10000000)}],
                         "accounts": [{"company": company, "account": twc_account}]})
            doc.name = twc_name
            try:
                doc.insert(ignore_permissions=True, ignore_if_duplicate=True)
                frappe.db.commit()
                stats.log("Tax Withholding Category", doc.name, "created")
            except Exception as e:
                frappe.db.rollback()
                stats.log("Tax Withholding Category", twc_name, "failed", str(e))

    cash = _account(company, "Cash")
    # naming_series is mandatory but the field carries no options of its own — the client
    # script fills it from Journal Entry's own naming_series options
    # (journal_entry_template.get_naming_series), so do the same server-side.
    je_series = (frappe.get_meta("Journal Entry").get_field("naming_series").options or "").split("\n")
    je_series = next((s for s in je_series if s.strip()), "ACC-JV-.YYYY.-")
    if cash and ea and _need("Journal Entry Template", 1):
        for jt_name in ["Office Expense Template", "Travel Expense Template",
                         "Marketing Expense Template"]:
            if not exists("Journal Entry Template", jt_name):
                # Journal Entry Template Account has no debit/credit fields — only
                # account / party_type / party / cost_center / project.
                safe_create({"doctype": "Journal Entry Template", "template_title": jt_name,
                             "voucher_type": "Journal Entry", "company": company,
                             "naming_series": je_series, "is_opening": "No",
                             "accounts": [{"account": ea, "cost_center": cc},
                                          {"account": cash, "cost_center": cc}]})

    if _need("Exchange Rate Revaluation", 1):
        # `accounts` is mandatory, and a revaluation row is only meaningful for an account
        # denominated in a currency other than the company's own.
        company_currency = frappe.get_cached_value("Company", company, "default_currency")
        # A country's chart-of-accounts template is single-currency, so measured on a seeded VN
        # site ALL 94 accounts were VND and this branch logged "nothing to revalue" every time —
        # Exchange Rate Revaluation was reported as an unexplained gap for a precondition the seed
        # never created. Create the foreign-currency account first. It is realistic demo data in
        # its own right (an exporter holding a USD account) and it is what makes the DocType
        # reachable at all.
        _ensure_fx_account(company, company_currency)
        fx_accounts = frappe.get_all(
            "Account",
            filters={"company": company, "is_group": 0,
                     "account_currency": ["not in", [company_currency, ""]]},
            fields=["name", "account_currency"], limit=3)
        if not fx_accounts:
            stats.log("Exchange Rate Revaluation", "Doc", "existing",
                      "Company %s has no non-group account denominated in a currency other "
                      "than %s, so there is nothing to revalue" % (company, company_currency))
        else:
            err_rows = []
            for acc in fx_accounts:
                fx_rate = 1.0
                try:
                    from erpnext.setup.utils import get_exchange_rate
                    fx_rate = float(get_exchange_rate(acc["account_currency"],
                                                      company_currency, nowdate()) or 1.0)
                except Exception:
                    fx_rate = 1.0
                balance_fx = money(1000000) / (fx_rate or 1.0)
                old_base = balance_fx * fx_rate
                new_rate = round(fx_rate * 1.02, 6)
                err_rows.append({
                    "account": acc["name"], "account_currency": acc["account_currency"],
                    "balance_in_account_currency": balance_fx,
                    "current_exchange_rate": fx_rate,
                    "balance_in_base_currency": old_base,
                    "new_exchange_rate": new_rate,
                    "new_balance_in_account_currency": balance_fx,
                    "new_balance_in_base_currency": balance_fx * new_rate,
                })
            safe_create({"doctype": "Exchange Rate Revaluation", "company": company,
                         "posting_date": nowdate(), "accounts": err_rows})

    # Lower Deduction Certificate is India-specific (fetches Supplier.pan, an India-only
    # regional field). This site has no India regional fields on Supplier, so the query
    # itself throws `Unknown column 'pan'` before validation even runs — not fixable by
    # seeding data, it needs the India regional fixtures/customizations installed.
    stats.log("Lower Deduction Certificate", "Doc", "failed",
              "India-only regional doctype — Supplier.pan field does not exist on this site")

    # Period Closing Voucher is created by gap_fill.seed_period_and_stock_closing(), not here.
    #
    # The payload that used to live here omitted `fiscal_year`, which is mandatory AND is
    # dereferenced by validate_start_and_end_date() before the mandatory check ever runs:
    #     self.fy_start_date, self.fy_end_date = frappe.db.get_value("Fiscal Year", self.fiscal_year, [...])
    # With fiscal_year unset that get_value returns None and the row dies on
    # "cannot unpack non-iterable NoneType object" — an error message that says nothing about
    # the actual cause.
    #
    # Even with the field added this is the wrong place for it: check_if_previous_year_closed()
    # requires the PREVIOUS year to be closed first, and gap_fill is the module that builds
    # that bridge-closing chain per company (and closes through yesterday rather than today,
    # so back-dated receipts stay possible). One owner, with the full chain.

    # Shareholder.company is mandatory and `share_type` is not a field on Shareholder.
    # Without company set, Share Transfer's folio_no_validation() throws
    # "The shareholder does not belong to this company". Names come from the Employees the
    # seed already created, so no Vietnamese personal name is hardcoded for a US/JP demo.
    if frappe.db.count("Shareholder", {"company": company}) < 4:
        for sh_name in _person_names(4):
            if not exists("Shareholder", {"title": sh_name, "company": company}):
                safe_create({"doctype": "Shareholder", "title": sh_name, "company": company})

    share_type = ("Equity" if frappe.db.exists("Share Type", "Equity")
                  else frappe.get_value("Share Type", {}, "name"))
    if not share_type:
        st_doc = safe_create({"doctype": "Share Type", "title": "Equity"})
        share_type = st_doc.name if st_doc else None

    shareholders = frappe.get_all("Shareholder",
                                  filters={"company": company, "is_company": 0},
                                  pluck="name", limit=2)
    eq_acct = frappe.get_value("Account", {"company": company, "root_type": "Equity",
                                           "is_group": 0}, "name")
    asset_acct = (_account(company, "Bank") or _account(company, "Cash")
                  or frappe.get_value("Account", {"company": company, "root_type": "Asset",
                                                  "is_group": 0}, "name"))
    if (len(shareholders) >= 2 and eq_acct and asset_acct and share_type
            and _need("Share Transfer", 1)):
        # A "Transfer" requires the seller to ALREADY hold the shares (share_exists() must
        # return "Complete"), and holdings are only created by a *submitted* Share Transfer.
        # So issue the shares from the company shareholder first, then move a slice on.
        issued = []
        for idx, holder in enumerate(shareholders):
            first_no = 1 + idx * 1000
            doc = safe_create({"doctype": "Share Transfer", "transfer_type": "Issue",
                               "share_type": share_type, "date": nowdate(), "company": company,
                               "to_shareholder": holder,
                               "from_no": first_no, "to_no": first_no + 999, "no_of_shares": 1000,
                               "rate": money(10000),
                               "equity_or_liability_account": eq_acct,
                               "asset_account": asset_acct}, submit=True)
            if doc:
                issued.append(holder)

        if len(issued) >= 2:
            # folio_no_validation() compares each side's folio_no against the form values,
            # so read back the folio numbers the Issue entries assigned.
            from_folio = frappe.db.get_value("Shareholder", issued[0], "folio_no")
            to_folio = frappe.db.get_value("Shareholder", issued[1], "folio_no")
            safe_create({"doctype": "Share Transfer", "transfer_type": "Transfer",
                         "share_type": share_type, "date": nowdate(), "company": company,
                         "from_shareholder": issued[0], "from_folio_no": from_folio,
                         "to_shareholder": issued[1], "to_folio_no": to_folio,
                         "from_no": 1, "to_no": 300, "no_of_shares": 300,
                         "rate": money(10000),
                         "equity_or_liability_account": eq_acct}, submit=True)

    if _need("Subscription Plan", 6):
        for plan_name, interval, price in [("Basic Monthly SaaS", "Month", money(990000)),
                                            ("Pro Annual SaaS", "Year", money(9900000)),
                                            ("Enterprise Custom", "Month", money(4990000))]:
            code = "SVC-" + plan_name[:12].replace(" ", "-")
            if not exists("Item", code):
                safe_create({"doctype": "Item", "item_code": code, "item_name": plan_name,
                             "item_group": "Services", "stock_uom": get_default_uom(),
                             "is_stock_item": 0})
            if not exists("Subscription Plan", plan_name):
                safe_create({"doctype": "Subscription Plan", "plan_name": plan_name, "item": code,
                             "price_determination": "Fixed Rate", "cost": price,
                             "currency": get_demo_currency(), "billing_interval": interval, "billing_interval_count": 1})

    sp = frappe.get_value("Subscription Plan", {}, "name")
    cust = _customer()
    if sp and cust and _need("Subscription", 1):
        safe_create({"doctype": "Subscription", "party_type": "Customer", "party": cust,
                     # the field is `start_date`, not `start`; `generate_invoice_at` is reqd
                     "company": company, "start_date": nowdate(),
                     "generate_invoice_at": "End of the current subscription period",
                     "plans": [{"plan": sp, "qty": 1}]})


# 8. BUYING EXTRAS
def seed_buying_extras():
    company = _company()
    supplier = _supplier()
    customer = _customer()

    if _need("Address", 12):
        for party_type, party_name in [("Customer", customer), ("Supplier", supplier)]:
            if not party_name: continue
            for city, pin in get_country_config()["cities"]:
                addr_title = "%s - %s" % (party_name, city)
                # Address autonames to "<title>-<address_type>", so a name-based guard
                # never matched and every re-run tried to insert a duplicate.
                if not exists("Address", {"address_title": addr_title, "address_type": "Billing"}):
                    safe_create({"doctype": "Address", "address_title": addr_title,
                                 "address_type": "Billing", "address_line1": "Business District " + city,
                                 "city": city, "country": get_demo_country_name(), "pincode": pin,
                                 "links": [{"link_doctype": party_type, "link_name": party_name}]})

    items = _non_serial_items(5)
    ig = frappe.get_all("Item Group", filters={"is_group": 0}, fields=["name"], limit=3)
    for scheme_name, apply_on in [("Bulk Order Discount Q3", "Item Code"),
                                   ("VIP Customer Discount", "Item Group")]:
        if not exists("Promotional Scheme", scheme_name):
            safe_create({"doctype": "Promotional Scheme", "name": scheme_name,
                         # Promotional Scheme has no `apply_discount_on` — that field lives on
                         # Pricing Rule. Its own reqd set is just apply_on + company.
                         "apply_on": apply_on, "mixed_conditions": 0,
                         "company": company, "selling": 1,
                         "price_discount_slabs": [{"min_qty": 10, "discount_percentage": 5,
                                                   "rule_description": "Bulk >= 10 units"}],
                         "items": [{"item_code": items[0]["name"]}] if items and apply_on == "Item Code" else [],
                         "item_groups": [{"item_group": ig[0]["name"]}] if ig and apply_on == "Item Group" else []})

    # Supplier Scorecard Criteria / Supplier Scorecard / Supplier Scorecard Period are
    # deliberately NOT seeded here — gap_fill.seed_supplier_scorecards() owns the whole
    # chain. Both modules grew a version of it and only one can win: validate_criteria_weights()
    # demands the weights on a Scorecard total exactly 100, so two independent criteria sets
    # in the same table is a trap, and a Scorecard built from set A next to nine built from
    # set B is incoherent demo data. gap_fill's version is the one to keep — it loads the
    # formulas from data/supplier_scorecard_criteria.csv, cross-checks every {placeholder}
    # against the LIVE Supplier Scorecard Variable table before inserting, and builds the
    # Period through erpnext's own make_supplier_scorecard() mapper (which is what fills the
    # `variables` child table that get_eval_statement() needs).


# 9. SELLING EXTRAS
def seed_selling_extras():
    company = _company()
    customer = _customer()

    prog_name = "Loomo Loyalty Gold"
    if not exists("Loyalty Program", prog_name):
        # the lowest (first) tier's min_spent MUST be 0 — customers must be in a tier
        # from the moment they enrol.
        safe_create({"doctype": "Loyalty Program", "loyalty_program_name": prog_name,
                     "loyalty_program_type": "Single Tier Program",
                     "conversion_factor": 1000, "expiry_duration": 365,
                     "from_date": nowdate(), "auto_opt_in": 1,
                     # Loyalty Program Collection has no `loyalty_points`; the points a tier
                     # earns are derived from collection_factor. reqd = tier_name + factor.
                     "collection_rules": [{"tier_name": "Gold", "collection_factor": 100,
                                           "min_spent": 0}]})

    lp = frappe.get_value("Loyalty Program", {}, "name")
    # Same correction as the Landed Cost Voucher lookup: pick the invoice by COMPANY and take the
    # customer off it, rather than filtering by a globally-chosen `_customer()` that may have no
    # invoice in this company. Filtering on both at once matched nothing for companies 2..8, so
    # Loyalty Point Entry was skipped silently and stayed at 1 row.
    inv_row = frappe.db.get_value("Sales Invoice",
                                  {"company": company, "docstatus": 1},
                                  ["name", "customer"], as_dict=True)
    inv = inv_row.name if inv_row else None
    customer = inv_row.customer if inv_row else customer
    if lp and customer and inv and _need("Loyalty Point Entry", 1):
        # `invoice` is a Dynamic Link, so its mandatory companion `invoice_type` (a Link to
        # DocType) has to be set first — otherwise "Invoice Type must be set first".
        safe_create({"doctype": "Loyalty Point Entry", "loyalty_program": lp,
                     "loyalty_program_tier": "Gold", "customer": customer, "company": company,
                     "invoice_type": "Sales Invoice", "invoice": inv,
                     "loyalty_points": 1500, "purchase_amount": money(1500000),
                     "expiry_date": add_days(nowdate(), 365), "posting_date": nowdate()})

    # POS Profile has no "pos_profile_name" field — autoname is Prompt, `name` IS the label.
    pos_name = "Loomo Main Store POS"
    cash = _account(company, "Cash")
    wh   = _warehouse()
    selling_pl = frappe.get_value("Price List", {"selling": 1}, "name") or "Standard Selling"
    write_off_cc = frappe.get_value("Cost Center", {"company": company, "is_group": 0}, "name")
    # A Mode of Payment that actually has a default account for THIS company —
    # POS Opening Entry's validate_payment_method_account() rejects anything else.
    pos_mop = (frappe.db.get_value("Mode of Payment Account",
                                   {"company": company, "default_account": ["is", "set"]},
                                   "parent")
               or "Cash")
    if cash and not exists("POS Profile", pos_name):
        safe_create({"doctype": "POS Profile", "name": pos_name, "company": company,
                     "currency": get_demo_currency(), "write_off_account": cash, "write_off_cost_center": write_off_cc,
                     "account_for_change_amount": cash, "selling_price_list": selling_pl,
                     "income_account": _account(company, "Income Account"), "warehouse": wh,
                     # POS Payment Method only has mode_of_payment + default; the account
                     # comes from the Mode of Payment Account for this company.
                     "payments": [{"mode_of_payment": pos_mop, "default": 1}]})

    # Only the POS Profile is created here. The POS Opening Entry -> POS Invoice ->
    # POS Closing Entry -> POS Invoice Merge Log cycle belongs to gap_fill.seed_pos_cycle(),
    # which runs after this module and does it properly: it flips POS Settings.invoice_type
    # to "POS Invoice" (POSInvoice hard-throws otherwise), attaches the invoices through the
    # real `pos_invoices` child table, and pays the document's own computed total.
    #
    # Seeding a bare Opening+Closing pair here would actively HURT that: gap_fill treats any
    # profile that already has a Closing Entry as a completed cycle and skips it, so this
    # profile would end up with an empty closing that consolidates nothing while the richer
    # chain moves on to another profile. It also consumed one of gap_fill's target slots.


# 10. PROJECTS EXTRAS
def seed_projects_extras():
    for tmpl_name in ["Standard ERP Implementation", "Infrastructure Rollout",
                       "Software Development Sprint"]:
        if not exists("Project Template", tmpl_name):
            task_doc = frappe.get_value("Task", {}, "name")
            safe_create({"doctype": "Project Template", "name": tmpl_name,
                         "tasks": [{"task": task_doc}] if task_doc else []})

    project = frappe.get_value("Project", {}, "name")
    if project and _need("Project Update", 8):
        # Project Update's only fields are project (reqd) / date / time / sent / users —
        # there is no `notes`, `completion_percent` or `review_status`, so the three progress
        # sentences this used to carry had nowhere to go and are dropped rather than faked.
        # Each update is simply dated a different day so the timeline reads correctly.
        for i in range(3):
            upd_date = add_days(nowdate(), -(30 - i * 10))
            if not exists("Project Update", {"project": project, "date": upd_date}):
                safe_create({"doctype": "Project Update", "project": project,
                             "date": upd_date, "time": "17:00:00", "sent": 0})


# 11. WEBSITE / HELP
def seed_website():
    categories = [("Getting Started", "Setting up your account"),
                  ("Stock and Inventory", "Managing items and stock"),
                  ("Sales and CRM", "Quotations, orders, invoices"),
                  ("Finance and Accounting", "Ledgers, journals and tax"),
                  ("HR and Payroll", "Employee management and payslips")]
    for cat_name, cat_desc in categories:
        if not exists("Help Category", cat_name):
            # the field is `category_description`, not `description`
            safe_create({"doctype": "Help Category", "category_name": cat_name,
                         "category_description": cat_desc, "published": 1})
    cat = frappe.get_value("Help Category", {}, "name")
    articles = [
        ("How to Create Your First Sales Order", "Step-by-step guide to creating a sales order."),
        ("Setting Up Chart of Accounts",
         "Configure your accounting chart for a %s setup." % get_demo_currency()),
        ("Managing Warehouse Stock Levels", "Best practices for stock reconciliation."),
        ("Creating and Submitting Purchase Invoices", "Walkthrough of the purchase invoice workflow."),
        ("Employee Leave Management", "Configure leave policies and approval workflows."),
    ]
    for title, content in articles:
        if not exists("Help Article", title):
            safe_create({"doctype": "Help Article", "title": title, "category": cat,
                         "content": "<p>" + content + "</p>", "published": 1})


# 12. USER PERMISSIONS
#
# DELIBERATELY DISABLED. `apply_to_all_doctypes=1` User Permission scoped to only 2 of
# the 6 seeded Companies means every list view across the whole system silently filters
# out the other 4 companies' records for that user — including Administrator (it matches
# user_type="System User", enabled=1). On a demo/dev site whose entire point is to show
# rich seeded data across every module, that reads as "most pages are empty" even though
# the rows are all there in the DB. Do not re-enable this without excluding Administrator
# and dropping apply_to_all_doctypes.
def seed_user_permissions():
    pass


# MASTER RUN
# This module is both a PROVIDER and a CONSUMER, and the two halves cannot run at the same
# point in the pipeline.
#
# Providers must run before gap_fill: it needs the Branch / Employee Group / Quality
# Inspection Parameter masters created here, and without them several of its own blocks are
# gated off. So this module sits at #9, ahead of gap_fill (#10) and company_balance (#11).
#
# But three steps CONSUME the transactional data those later modules produce, and at #9 that
# data does not exist yet:
#
#   Assets Extended   needs Assets            - created by gap_fill (#10) / company_balance (#11)
#   Stock Extras      needs Delivery Notes,
#                     Sales Orders with stock - mostly from company_balance (#11)
#   Invoicing         needs submitted invoices - mostly from company_balance (#11)
#
# They were guarded on "does an Asset/Delivery Note exist", so they did not fail — they
# skipped in total silence, and the run summary showed no error at all while Asset
# Maintenance, Asset Maintenance Log, Asset Repair, Asset Value Adjustment, Asset
# Capitalization, Packing Slip, Serial and Batch Bundle, Stock Reservation Entry, Accounting
# Period and Exchange Rate Revaluation all stayed empty. A silent skip is the worst failure
# mode here precisely because the run looks clean.
#
# Hence two entry points: run() at #9, run_late() after company_balance.
EARLY_STEPS = [
    ("Org Structure (Branch, Employee Group)",                     seed_org_structure),
    ("Quality (Goals, Actions, Inspections, Feedback, NC)",        seed_quality),
    ("Manufacturing (Routing, Job Card, MPS, Forecast, Downtime)", seed_manufacturing_extras),
    ("Subcontracting (BOM, Order, Receipt, Inward)",               seed_subcontracting),
    ("Support (SLA, Maintenance Schedule, Serial No)",             seed_support),
    ("Buying (Address, Promotional Scheme)",                       seed_buying_extras),
    # Selling stays early: it creates the POS Profile that gap_fill's POS cycle consumes.
    ("Selling (Loyalty, POS Profile)",                             seed_selling_extras),
    ("Projects (Template, Update)",                                seed_projects_extras),
    ("Website (Help Category, Help Article)",                      seed_website),
    ("User Permissions",                                           seed_user_permissions),
]

LATE_STEPS = [
    ("Assets Extended (Maintenance, Log, Movement, Repair, Adj)",  seed_assets_extended),
    ("Stock Extras (Tariff, Trip, Packing, Bundle, Shipping, SR)", seed_stock_extras),
    ("Invoicing (AP, Budget, Finance Book, Tax, Share, Sub)",      seed_invoicing_extras),
    ("Quality Inspection (needs company_balance's Purchase Receipts)", seed_quality_inspection_late),
]


def _run_steps(steps):
    """Run every step once per demo company.

    Previously this ran each step exactly once, against get_primary_demo_company(). Every
    company-scoped DocType in this module therefore ended up with a single row regardless of the
    demo's size, while the per-company modules around it produced 8x as much — which is what made
    the demo look half-populated in exactly the areas this module owns (assets, budgets, stock
    extras, invoicing extras).

    The guards inside each step are what keep this bounded: once a DocType has reached its target
    for a company the step is a few counts and no inserts, so the added cost for a company whose
    data already exists is queries, not writes.
    """
    global _CURRENT_COMPANY

    from loomo.setup.seed.base import get_demo_companies

    companies = get_demo_companies(pluck="name") or [None]

    try:
        for company in companies:
            _CURRENT_COMPANY = company
            for label, fn in steps:
                try:
                    print("    -> [%s] %s" % (company or "site", label))
                    fn()
                    frappe.db.commit()
                except Exception as e:
                    frappe.db.rollback()
                    print("    WARNING [%s / %s]: %s" % (company, label, str(e)[:150]))
    finally:
        # Must not leak into gap_fill / company_balance, which resolve their own company.
        _CURRENT_COMPANY = None


def run():
    print("\n  [EXTRA] Seeding all missing DocTypes across all workspaces...")
    _run_steps(EARLY_STEPS)


def run_late():
    """The steps that need gap_fill / company_balance to have run first."""
    print("\n  [EXTRA-LATE] Seeding doctypes that depend on transactional data...")
    _run_steps(LATE_STEPS)
