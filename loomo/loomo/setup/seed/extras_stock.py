"""
Loomo Extras — Stock / Logistics / Shop-Floor Seeder

Fills six doctypes that ship with ERPNext but arrive completely empty on a fresh
install, so their list views read as "this module is broken" rather than
"nothing has happened yet":

    Shipment Parcel Template   reusable parcel dimensions
    Putaway Rule               per-warehouse capacity for an item
    Plant Floor                shop-floor dashboards for Manufacturing
    BOM Creator                multi-level BOM drafts (the BOM design tool)
    Shipment                   outbound/inbound freight bookings
    Party Specific Item        per-party item restrictions used by link queries

A deleted bulk script used to produce these on the reference site and got most
of them wrong; the wrong values are called out below so they are not repeated.

Notes on the tricky ones:

* Putaway Rule.validate_warehouse_and_company() throws unless the Warehouse
  belongs to the rule's Company, so the warehouse is always resolved as
  (warehouse_name, company) — the CSV stores the bare warehouse_name ("Stores"),
  never the abbr-suffixed docname ("Stores - L"). validate_capacity() also
  throws when capacity is below the stock already sitting in that warehouse, and
  the seed's own opening-stock entry puts 50 units of every stock item into one,
  so capacity is lifted above the Bin balance when needed. `capacity` is a
  QUANTITY, not money — no money(). The deleted script also left `uom` as
  "Abampere" on every rule (the alphabetically-first UOM); uom here is the
  item's own stock_uom with conversion_factor 1.

* Plant Floor autonames on field:floor_name, so floor names must be unique
  site-wide — they are distributed across companies rather than repeated per
  company, and each floor gets a warehouse belonging to its own company (the
  deleted script pointed every floor at one company while linking other
  companies' warehouses).

* BOM Creator autonames on "prompt", which means `name` must be supplied in the
  dict (frappe.model.naming only clears doc.name for non-prompt autonames).
  Its items table is a flattened TREE: a row whose `fg_item` is not the
  document's own item_code is a component of a sub-assembly, and
  BOMCreator.validate_items() throws "set Parent Row No" unless that row points
  at the 1-based idx of the earlier row that introduced the sub-assembly. Those
  parent_row_no values are computed here from CSV order, so the parent row of a
  sub-assembly must appear before its children in bom_creator_trees.csv.
  BOM Creators are deliberately left as DRAFTS: on_submit() enqueues
  create_boms() on the "short" queue, which would build real BOMs in the
  background after the seeder has already reported success and would collide
  with the BOM stock_and_manufacturing.py already submits for ASM-001.
  validate_finished_good() also rejects a non-phantom BOM for a non-stock item,
  so service items are skipped.

* Shipment needs BOTH a pickup and a delivery Address (both Link fields are
  mandatory). Party Addresses are created by missing_data.seed_buying_extras,
  but that module guards on `frappe.db.count("Address") < 6`, so this module
  creates at most 3 Company Addresses — few enough that it can never disable
  that guard whatever order the runner calls the modules in. Delivery parties
  are picked only from parties that already have an Address; when none do (this
  module running before missing_data) the shipment falls back to an
  inter-company transfer between two Company Addresses, which always exists.
  on_submit() throws without parcel rows or with value_of_goods == 0, and
  validate_weight() throws on a zero-weight parcel, so every shipment carries a
  parcel row copied from its Shipment Parcel Template. Parcel length/width/
  height/weight are DIMENSIONS, not money — only value_of_goods goes through
  money().

* Party Specific Item.validate() throws on an exact duplicate of
  (party_type, party, restrict_based_on, based_on_value), which is also the
  idempotency key here. Party names are country-specific, so the CSV stores an
  INDEX into the demo customers/suppliers/groups rather than a name, and Brand
  values are resolved from the site (brands.csv differs per country too).
"""

import frappe
from frappe.utils import add_days, flt, nowdate

from loomo.setup.seed import base
from loomo.setup.seed.base import (
    exists,
    get_country_config,
    get_demo_companies,
    get_demo_country_name,
    get_demo_currency,
    load_csv,
    money,
    safe_create,
)

# Ceiling on Addresses this module may create. missing_data.seed_buying_extras
# only creates its party Addresses when the site has fewer than 6, so staying
# under that keeps this module order-independent.
MAX_COMPANY_ADDRESSES = 3


# --- helpers -----------------------------------------------------------------


def _companies(limit=3):
    """Demo companies in a STABLE order.

    get_demo_companies() inherits frappe.get_all's default `modified desc`
    ordering, which changes between runs — and the company a Putaway Rule lands
    in is part of that rule's identity, so an unstable order would make a second
    run create the same rule again in a different company's warehouse instead of
    matching the exists() guard.
    """
    return sorted(get_demo_companies(pluck="name"))[: max(1, int(limit))]


def _warehouse(company, warehouse_name=None):
    """Leaf Warehouse of `company` named `warehouse_name`, else any leaf of it.

    Warehouse docnames carry the company abbr ("Stores - L"), so the CSVs hold
    the bare warehouse_name and the company supplies the rest.
    """
    if not company:
        return None

    if warehouse_name:
        found = frappe.get_value(
            "Warehouse",
            {"company": company, "warehouse_name": warehouse_name, "is_group": 0},
            "name",
        )
        if found:
            return found

    return frappe.get_value("Warehouse", {"company": company, "is_group": 0}, "name")


def _linked_addresses(party_type, party, limit=3):
    """Addresses already linked to the party. Never creates one."""
    if not party:
        return []
    return frappe.get_all(
        "Dynamic Link",
        filters={"parenttype": "Address", "link_doctype": party_type, "link_name": party},
        pluck="parent",
        order_by="parent asc",
        limit=limit,
    )


def _linked_address(party_type, party):
    """First Address already linked to the party, or None."""
    found = _linked_addresses(party_type, party, limit=1)
    return found[0] if found else None


def _address_display(address_name):
    """Rendered address for Shipment's read-only Text Editor blocks.

    Purely cosmetic — the Link field is what matters — so a failure to render
    (missing Address Template) must not lose the shipment.
    """
    if not address_name:
        return None
    try:
        from frappe.contacts.doctype.address.address import get_address_display

        return get_address_display(address_name)
    except Exception:
        return None


def _addressed_parties(party_type, filename, name_field):
    """[(party, address)] for demo parties that already have an Address.

    Parties come from the demo CSVs rather than frappe.get_all(<party_type>) so
    a wizard run can never point a demo shipment at one of the user's real
    customers. Every linked Address is listed, not just the first — the seed
    gives one party several city Addresses, and using all of them is what stops
    ten shipments from all going to the same door.
    """
    pairs = []
    try:
        rows = load_csv(filename)
    except OSError:
        return pairs

    for row in rows:
        party = (row.get(name_field) or "").strip()
        if not party or not exists(party_type, party):
            continue
        for address in _linked_addresses(party_type, party):
            pairs.append((party, address))
    return pairs


def _company_pickup_points(limit=MAX_COMPANY_ADDRESSES):
    """[(company, address)] to ship FROM, creating the Address if missing.

    A Company Address is correct ERP data in its own right (ERPNext's
    get_shipping_address() needs one), and it is the only address this module
    can guarantee exists.
    """
    points = []
    cities = get_country_config().get("cities") or []

    for idx, company in enumerate(_companies(limit)):
        address = _linked_address("Company", company)
        if address:
            points.append((company, address))
            continue

        city, pincode = cities[idx % len(cities)] if cities else ("Central District", "00000")
        title = "%s - %s Depot" % (company, city)

        # Address autonames to "<title>-<address_type>" (with a numeric suffix on
        # collision), so the guard is on the fields, not on a predicted name.
        found = frappe.get_value(
            "Address", {"address_title": title, "address_type": "Shipping"}, "name"
        )
        if found:
            points.append((company, found))
            continue

        doc = safe_create({
            "doctype": "Address",
            "address_title": title,
            "address_type": "Shipping",
            "address_line1": "Logistics Park, " + city,
            "city": city,
            "pincode": pincode,
            "country": get_demo_country_name(),
            "is_shipping_address": 1,
            # ERPNextAddress.update_company_address() sets is_your_company_address
            # from this link, and validate_reference() throws without it.
            "links": [{"link_doctype": "Company", "link_name": company}],
        })
        if doc:
            points.append((company, doc.name))

    return points


def _parcel_row(template_name, count):
    """A Shipment Parcel row, sized from its template.

    Shipment.validate_weight() throws on weight <= 0 and get_total_weight()
    ignores rows with count <= 0, so both are floored.
    """
    dims = None
    if template_name and exists("Shipment Parcel Template", template_name):
        dims = frappe.db.get_value(
            "Shipment Parcel Template",
            template_name,
            ["length", "width", "height", "weight"],
            as_dict=True,
        )

    if not dims:
        # Generic carton, so a missing template never costs the shipment.
        dims = frappe._dict({"length": 30, "width": 21, "height": 14, "weight": 1.1})

    return {
        # Dimensions and weight, NOT money.
        "length": flt(dims.length) or 30,
        "width": flt(dims.width) or 21,
        "height": flt(dims.height) or 14,
        "weight": flt(dims.weight) or 0.5,
        "count": max(1, int(count or 1)),
    }


# --- seeders -----------------------------------------------------------------


def seed_shipment_parcel_templates():
    """Reusable parcel sizes. Dimensions are unit-less floats in ERPNext (the
    doctype has no UOM field), so they stay in one shared CSV."""
    for row in load_csv("shipment_parcel_templates.csv"):
        name = (row.get("parcel_template_name") or "").strip()
        if not name:
            continue
        if exists("Shipment Parcel Template", name):
            base.stats.log("Shipment Parcel Template", name, "existing")
            continue

        safe_create({
            "doctype": "Shipment Parcel Template",
            "parcel_template_name": name,
            "length": flt(row.get("length")),
            "width": flt(row.get("width")),
            "height": flt(row.get("height")),
            "weight": flt(row.get("weight")),
        })


def seed_putaway_rules():
    companies = _companies(3)
    if not companies:
        base.stats.log("Putaway Rule", "Doc", "failed", "no demo company in scope to own a warehouse")
        return

    for idx, row in enumerate(load_csv("putaway_rules.csv")):
        item_code = (row.get("item_code") or "").strip()
        if not item_code:
            continue

        item = frappe.db.get_value("Item", item_code, ["stock_uom", "is_stock_item"], as_dict=True)
        if not item:
            base.stats.log("Putaway Rule", item_code, "failed", "Item %s does not exist on this site" % item_code)
            continue
        if not item.is_stock_item:
            base.stats.log(
                "Putaway Rule", item_code, "failed",
                "Item %s is not a stock item — warehouse capacity is meaningless for it" % item_code,
            )
            continue

        company = companies[idx % len(companies)]
        warehouse = _warehouse(company, (row.get("preferred_warehouse") or "").strip())
        if not warehouse:
            base.stats.log("Putaway Rule", item_code, "failed", "no leaf Warehouse for company %s" % company)
            continue

        # The controller's own identity for a rule.
        if exists("Putaway Rule", {"item_code": item_code, "warehouse": warehouse}):
            base.stats.log("Putaway Rule", "%s @ %s" % (item_code, warehouse), "existing")
            continue

        capacity = flt(row.get("capacity")) or 100
        balance = flt(frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": warehouse}, "actual_qty"))
        if capacity <= balance:
            # validate_capacity(): capacity must exceed the stock already there.
            capacity = balance * 2

        safe_create({
            "doctype": "Putaway Rule",
            "item_code": item_code,
            "warehouse": warehouse,
            "company": company,
            "capacity": capacity,
            "priority": max(1, int(flt(row.get("priority")) or 1)),
            "uom": item.stock_uom,
            "stock_uom": item.stock_uom,
            "conversion_factor": 1,
        })


def seed_plant_floors():
    companies = _companies(4)
    if not companies:
        base.stats.log("Plant Floor", "Doc", "failed", "no demo company in scope")
        return

    for idx, row in enumerate(load_csv("plant_floors.csv")):
        floor_name = (row.get("floor_name") or "").strip()
        if not floor_name:
            continue
        if exists("Plant Floor", floor_name):
            base.stats.log("Plant Floor", floor_name, "existing")
            continue

        company = companies[idx % len(companies)]
        safe_create({
            "doctype": "Plant Floor",
            "floor_name": floor_name,
            "company": company,
            "warehouse": _warehouse(company, (row.get("preferred_warehouse") or "").strip()),
        })


def seed_bom_creators():
    companies = _companies(4)
    if not companies:
        base.stats.log("BOM Creator", "Doc", "failed", "no demo company in scope")
        return

    # Grouped in CSV order: parent rows must precede their children.
    trees = {}
    order = []
    for row in load_csv("bom_creator_trees.csv"):
        bom_name = (row.get("bom_name") or "").strip()
        if not bom_name:
            continue
        if bom_name not in trees:
            trees[bom_name] = []
            order.append(bom_name)
        trees[bom_name].append(row)

    for idx, bom_name in enumerate(order):
        rows = trees[bom_name]
        if exists("BOM Creator", bom_name):
            base.stats.log("BOM Creator", bom_name, "existing")
            continue

        top_item = (rows[0].get("fg_item") or "").strip()
        wanted = {top_item}
        for row in rows:
            wanted.add((row.get("item_code") or "").strip())
            wanted.add((row.get("fg_item") or "").strip())

        missing = sorted(code for code in wanted if code and not exists("Item", code))
        if not top_item or missing:
            base.stats.log(
                "BOM Creator", bom_name, "failed",
                "missing Item(s) %s" % (", ".join(missing) or top_item or "?"),
            )
            continue

        # validate_finished_good(): a non-phantom BOM Creator needs a stock item.
        if not frappe.db.get_value("Item", top_item, "is_stock_item"):
            base.stats.log(
                "BOM Creator", bom_name, "failed",
                "finished good %s is not a stock item (non-phantom BOM Creator requires one)" % top_item,
            )
            continue

        company = companies[idx % len(companies)]
        # Company's own currency keeps conversion_rate at 1 — the deleted bulk
        # script put VND on USD companies.
        currency = frappe.db.get_value("Company", company, "default_currency") or get_demo_currency()

        items = []
        row_no_of_item = {}
        broken = None
        for row in rows:
            item_code = (row.get("item_code") or "").strip()
            fg_item = (row.get("fg_item") or "").strip() or top_item
            stock_uom = frappe.db.get_value("Item", item_code, "stock_uom")

            child = {
                "item_code": item_code,
                "fg_item": fg_item,
                # A component quantity, not money.
                "qty": flt(row.get("qty")) or 1,
                "uom": stock_uom,
                "stock_uom": stock_uom,
                "conversion_factor": 1,
            }

            if fg_item != top_item:
                parent_row_no = row_no_of_item.get(fg_item)
                if not parent_row_no:
                    broken = fg_item
                    break
                # validate_items() throws without this; set_reference_id() turns
                # it into the child row's fg_reference_id.
                child["parent_row_no"] = str(parent_row_no)

            items.append(child)
            # 1-based idx of the row that introduced this item as a sub-assembly.
            row_no_of_item.setdefault(item_code, len(items))

        if broken:
            base.stats.log(
                "BOM Creator", bom_name, "failed",
                "sub-assembly %s is used before it is introduced — reorder bom_creator_trees.csv" % broken,
            )
            continue

        safe_create({
            "doctype": "BOM Creator",
            # autoname is "prompt": the name must be supplied.
            "name": bom_name,
            "item_code": top_item,
            "qty": 1,
            "uom": frappe.db.get_value("Item", top_item, "stock_uom"),
            "company": company,
            "currency": currency,
            "conversion_rate": 1,
            "rm_cost_as_per": "Valuation Rate",
            "default_warehouse": _warehouse(company, "Stores"),
            "items": items,
        })  # Left as a draft on purpose — see the module docstring.


def seed_shipments():
    pickups = _company_pickup_points()
    if not pickups:
        base.stats.log(
            "Shipment", "Doc", "failed",
            "no demo company with an Address — Shipment.pickup_address_name is mandatory",
        )
        return

    pools = {
        "Customer": _addressed_parties("Customer", "customers.csv", "customer_name"),
        "Supplier": _addressed_parties("Supplier", "suppliers.csv", "supplier_name"),
    }
    used = {"Customer": 0, "Supplier": 0}

    for idx, row in enumerate(load_csv("shipments.csv")):
        description = (row.get("description_of_content") or "").strip()
        if not description:
            continue
        # Shipment autonames to SHIPMENT-.##### so the content line is the key.
        if exists("Shipment", {"description_of_content": description}):
            base.stats.log("Shipment", description[:40], "existing")
            continue

        pickup_company, pickup_address = pickups[idx % len(pickups)]

        delivery_type = (row.get("delivery_to_type") or "Customer").strip()
        pool = pools.get(delivery_type) or []
        if pool:
            party, delivery_address = pool[used[delivery_type] % len(pool)]
            used[delivery_type] += 1
        else:
            # Nothing of that type has an Address yet — ship between branches
            # instead of dropping the record.
            others = [p for p in pickups if p[0] != pickup_company]
            if not others:
                base.stats.log(
                    "Shipment", description[:40], "failed",
                    "no %s with an Address and only one company Address to ship between" % delivery_type,
                )
                continue
            delivery_type = "Company"
            party, delivery_address = others[idx % len(others)]

        doc = {
            "doctype": "Shipment",
            "pickup_from_type": "Company",
            "pickup_company": pickup_company,
            "pickup": pickup_company,
            "pickup_address_name": pickup_address,
            "delivery_to_type": delivery_type,
            "delivery_to": party,
            "delivery_address_name": delivery_address,
            # The only money value on a Shipment.
            "value_of_goods": money(int(flt(row.get("value_of_goods")))),
            "pickup_date": add_days(nowdate(), int(flt(row.get("days_ahead")) or 1)),
            "pickup_from": (row.get("pickup_from") or "09:00:00").strip(),
            "pickup_to": (row.get("pickup_to") or "17:00:00").strip(),
            "shipment_type": (row.get("shipment_type") or "Goods").strip(),
            "pickup_type": (row.get("pickup_type") or "Pickup").strip(),
            "pallets": (row.get("pallets") or "No").strip(),
            "description_of_content": description,
            "shipment_parcel": [
                _parcel_row((row.get("parcel_template") or "").strip(), row.get("parcel_count"))
            ],
        }
        # delivery_company / delivery_customer / delivery_supplier
        doc["delivery_%s" % delivery_type.lower()] = party

        pickup_display = _address_display(pickup_address)
        if pickup_display:
            doc["pickup_address"] = pickup_display
        delivery_display = _address_display(delivery_address)
        if delivery_display:
            doc["delivery_address"] = delivery_display

        template = (row.get("parcel_template") or "").strip()
        if template and exists("Shipment Parcel Template", template):
            doc["parcel_template"] = template

        carrier = (row.get("carrier") or "").strip()
        if carrier:
            doc["carrier"] = carrier
            doc["service_provider"] = carrier
        carrier_service = (row.get("carrier_service") or "").strip()
        if carrier_service:
            doc["carrier_service"] = carrier_service

        incoterm = (row.get("incoterm") or "").strip()
        # Incoterm records are created by erpnext's after_install, keyed by code.
        if incoterm and exists("Incoterm", incoterm):
            doc["incoterm"] = incoterm

        # on_submit() throws without parcels or with value_of_goods == 0.
        wants_submit = str(row.get("submit") or "0").strip() in ("1", "true", "True")
        submit = bool(wants_submit and doc["value_of_goods"])

        safe_create(doc, submit=submit)


def seed_party_specific_items():
    groups = load_csv("groups_and_territories.csv")
    pools = {
        "Customer": [(r.get("customer_name") or "").strip() for r in load_csv("customers.csv")],
        "Supplier": [(r.get("supplier_name") or "").strip() for r in load_csv("suppliers.csv")],
        "Customer Group": [
            (r.get("name") or "").strip() for r in groups if (r.get("doctype") or "").strip() == "Customer Group"
        ],
        "Supplier Group": [
            (r.get("name") or "").strip() for r in groups if (r.get("doctype") or "").strip() == "Supplier Group"
        ],
    }
    # Brand names are country-specific (data/<CC>/brands.csv), so they are read
    # back off the site rather than hardcoded.
    brands = frappe.get_all("Brand", pluck="name", order_by="name")

    for idx, row in enumerate(load_csv("party_specific_items.csv")):
        party_type = (row.get("party_type") or "").strip()
        basis = (row.get("restrict_based_on") or "").strip()
        if not party_type or not basis:
            continue

        pool = [p for p in (pools.get(party_type) or []) if p]
        party = None
        if pool:
            start = int(flt(row.get("party_index")))
            # Walk forward so a short demo dataset still yields a valid party.
            for offset in range(len(pool)):
                candidate = pool[(start + offset) % len(pool)]
                if exists(party_type, candidate):
                    party = candidate
                    break
        if not party:
            base.stats.log(
                "Party Specific Item", "%s / %s" % (party_type, basis), "failed",
                "no demo %s exists on this site to restrict" % party_type,
            )
            continue

        value = (row.get("based_on_value") or "").strip()
        if not value and basis == "Brand":
            value = brands[idx % len(brands)] if brands else ""
        if not value or not exists(basis, value):
            base.stats.log(
                "Party Specific Item", "%s / %s" % (party_type, basis), "failed",
                "no %s named '%s' on this site" % (basis, value or "<none>"),
            )
            continue

        # Same tuple the controller treats as a duplicate.
        filters = {
            "party_type": party_type,
            "party": party,
            "restrict_based_on": basis,
            "based_on_value": value,
        }
        if exists("Party Specific Item", filters):
            base.stats.log("Party Specific Item", "%s / %s" % (party, value), "existing")
            continue

        safe_create({"doctype": "Party Specific Item", **filters})


def run():
    print("  [extras:stock] Parcel templates, putaway rules, plant floors, BOM Creators, shipments, party item filters...")
    seed_shipment_parcel_templates()
    seed_putaway_rules()
    seed_plant_floors()
    seed_bom_creators()
    seed_shipments()
    seed_party_specific_items()
