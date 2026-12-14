import frappe
from loomo.setup.seed.base import exists, safe_create, stats, load_csv, get_demo_companies, get_primary_demo_company, money

def seed_workstations_and_boms():
    for ws in load_csv("workstations.csv"):
        if not exists("Workstation", ws["workstation_name"]):
            safe_create({"doctype": "Workstation", "workstation_name": ws["workstation_name"], "hour_rate": int(ws["hour_rate"])})
        else:
            stats.log("Workstation", ws["workstation_name"], "existing")

    # BOM for ASM-001
    if exists("Item", "ASM-001") and not exists("BOM", {"item": "ASM-001"}):
        bom_items = [{"item_code": r["item_code"], "qty": int(r["qty"]), "rate": int(r["rate"])}
                     for r in load_csv("bom_asm001_items.csv")]
        # BOM.company is mandatory ("Please select a Company first."); it is not inferred
        # from the item. Never Global Defaults.default_company -- that is the real company.
        safe_create({
            "doctype": "BOM",
            "item": "ASM-001",
            "company": get_primary_demo_company(),
            "quantity": 1,
            "is_active": 1,
            "is_default": 1,
            "items": bom_items
        }, submit=True)

def seed_opening_stock():
    company = get_primary_demo_company()
    warehouse = frappe.get_value("Warehouse", {"company": company, "is_group": 0}, "name")

    if not company or not warehouse:
        return

    items = frappe.get_all("Item", filters={"is_stock_item": 1}, fields=["name", "valuation_rate"], limit=15)
    
    # Check if stock entries already exist for these items
    if not exists("Stock Entry", {"purpose": "Material Receipt", "company": company}):
        stock_items = []
        for it in items:
            rate = it["valuation_rate"] or money(100000)
            stock_items.append({
                "item_code": it["name"],
                "t_warehouse": warehouse,
                "qty": 50,
                "basic_rate": rate
            })
        
        if stock_items:
            safe_create({
                "doctype": "Stock Entry",
                "stock_entry_type": "Material Receipt",
                "purpose": "Material Receipt",
                "company": company,
                "items": stock_items
            }, submit=True)

def seed_assets():
    categories = [row["asset_category_name"] for row in load_csv("asset_categories.csv")]
    for cat in categories:
        if not exists("Asset Category", cat):
            safe_create({"doctype": "Asset Category", "asset_category_name": cat}, ignore_mandatory=True)

def seed_material_requests_and_work_orders():
    company = get_primary_demo_company()
    warehouse = frappe.get_value("Warehouse", {"company": company, "is_group": 0}, "name")
    items = frappe.get_all("Item", filters={"is_stock_item": 1}, fields=["name"], limit=5)
    bom = frappe.get_value("BOM", {"is_active": 1}, "name")

    if not company or not warehouse or not items:
        return

    # Material Requests — one per demo company, cycling through the item list.
    #
    # This used to create exactly ONE Material Request, for the primary company
    # only, so the Material Request list looked empty no matter how many companies
    # the demo had. Only "Purchase" is used: Material Transfer/Issue need existing
    # stock in a source warehouse and would fail for most companies, and a failed
    # insert is silently swallowed into a stats line by safe_create().
    for idx, comp in enumerate(get_demo_companies(pluck="name")):
        comp_warehouse = frappe.get_value("Warehouse", {"company": comp, "is_group": 0}, "name")
        if not comp_warehouse:
            continue
        if exists("Material Request", {"company": comp, "material_request_type": "Purchase"}):
            continue

        schedule = frappe.utils.add_days(frappe.utils.nowdate(), 7 + idx)
        safe_create({
            "doctype": "Material Request",
            "material_request_type": "Purchase",
            "company": comp,
            "schedule_date": schedule,
            "items": [{
                "item_code": items[idx % len(items)]["name"],
                "qty": 20 + idx * 5,
                "schedule_date": schedule,
                "warehouse": comp_warehouse
            }]
        }, submit=True)

    # Work Order — moved to company_balance.balance_work_orders(). `bom` here is a single
    # site-wide BOM (whichever "is_active" one this query happens to return, belonging to
    # ONE company), and `company`/`warehouse` above are both get_primary_demo_company() — so
    # this created exactly one Work Order, always for the primary company, never any other
    # ("stuck at 1", same class as documented in missing_data.py's module docstring).
    # balance_work_orders() instead builds a real per-company BOM via the same
    # _ensure_bom_for_company() that balance_subcontracting() already relies on.

    # Delivery Note
    customer = frappe.get_value("Customer", {}, "name")
    sle = frappe.get_value("Stock Ledger Entry", {"actual_qty": [">", 5]}, ["item_code", "warehouse"], as_dict=True)
    if customer and sle:
        if not exists("Delivery Note", {"customer": customer}):
            safe_create({
                "doctype": "Delivery Note",
                "customer": customer,
                "company": company,
                "posting_date": frappe.utils.nowdate(),
                "items": [{
                    "item_code": sle["item_code"],
                    "qty": 1,
                    "rate": money(1500000),
                    "warehouse": sle["warehouse"]
                }]
            }, submit=True)

    # Purchase Receipt
    supplier = frappe.get_value("Supplier", {}, "name")
    if supplier:
        if not exists("Purchase Receipt", {"supplier": supplier}):
            safe_create({
                "doctype": "Purchase Receipt",
                "supplier": supplier,
                "company": company,
                "posting_date": frappe.utils.nowdate(),
                "items": [{
                    "item_code": items[1]["name"] if len(items) > 1 else items[0]["name"],
                    "qty": 10,
                    "rate": money(500000),
                    "warehouse": warehouse
                }]
            }, submit=True)

def seed_extended_stock_and_manufacturing():
    company = get_primary_demo_company()
    warehouse = frappe.get_value("Warehouse", {"company": company, "is_group": 0}, "name")
    item = frappe.get_value("Item", {"is_stock_item": 1}, "name")
    bom = frappe.get_value("BOM", {"is_active": 1}, "name")

    # Workstation Type
    for wt_row in load_csv("workstation_types.csv"):
        wt = wt_row["workstation_type"]
        if not exists("Workstation Type", wt):
            safe_create({"doctype": "Workstation Type", "workstation_type": wt})

    # Batch
    if item:
        frappe.db.set_value("Item", item, "has_batch_no", 1)
        if not exists("Batch", {"item": item}):
            safe_create({"doctype": "Batch", "batch_id": "BATCH-2026-001", "item": item})

    # Production Plan
    if bom and company:
        bom_item = frappe.db.get_value("BOM", bom, "item")
        if not exists("Production Plan", {"company": company}):
            safe_create({
                "doctype": "Production Plan",
                "company": company,
                "get_items_from": "Sales Order",
                "posting_date": frappe.utils.nowdate(),
                # Production Plan Item marks stock_uom mandatory as well as
                # item_code/bom_no/planned_qty/planned_start_date.
                "po_items": [{
                    "item_code": bom_item,
                    "bom_no": bom,
                    "planned_qty": 20,
                    "stock_uom": frappe.db.get_value("Item", bom_item, "stock_uom"),
                    "planned_start_date": frappe.utils.nowdate()
                }]
            })

    # Pick List — one per demo company, not just the primary one.
    #
    # `company`/`warehouse` above are both resolved from get_primary_demo_company(), so this
    # used to create exactly ONE Pick List regardless of how many demo companies existed —
    # same "stuck at 1" signature documented in missing_data.py's module docstring, just in a
    # different file. `item` can stay a single, shared stock item: Item isn't company-scoped.
    if item:
        for comp in get_demo_companies(pluck="name"):
            comp_warehouse = frappe.get_value("Warehouse", {"company": comp, "is_group": 0}, "name")
            if not comp_warehouse or exists("Pick List", {"company": comp}):
                continue
            safe_create({
                "doctype": "Pick List",
                "company": comp,
                "purpose": "Material Transfer",
                "locations": [{
                    "item_code": item,
                    "qty": 5,
                    "stock_qty": 5,
                    "warehouse": comp_warehouse
                }]
            })

def run():
    print("  [03/06] Seeding Stock, BOMs, Workstations, Assets, Work Orders, Delivery Notes & Production Plans...")
    seed_workstations_and_boms()
    seed_opening_stock()
    seed_assets()
    seed_material_requests_and_work_orders()
    seed_extended_stock_and_manufacturing()
