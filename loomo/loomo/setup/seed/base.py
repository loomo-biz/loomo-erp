import csv
import json
import os

import frappe

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
CURRENT_COUNTRY = "VN"

SUPPORTED_COUNTRIES = ("VN", "US", "JP")

# Per-country facts that are single values rather than lists, so they belong here
# rather than in a one-row CSV. Row-shaped data (companies, customers, items, …)
# stays in data/<CC>/*.csv and is picked up automatically by load_csv().
#
# `country` must match ERPNext's own Country doctype names exactly — it is what
# drives the chart-of-accounts template and tax fixtures for a Company.
COUNTRY_CONFIG = {
    "VN": {
        "country": "Vietnam",
        "currency": "VND",
        "primary_bank": "Vietcombank",
        "bank_account_name": "VCB Main Account",
        "bank_account_no": "1019283746501",
        # (from_currency, to_currency, rate)
        "exchange_rates": [("USD", "VND", 25400)],
        "tax_rule_title": "Standard VAT 10%",
        "withholding_categories": [
            ("PIT Personal Income Tax 10pct", 10),
            ("CIT Corporate Income Tax 20pct", 20),
            ("WHT Contractor 5pct", 5),
        ],
        # Divisor from the VND baseline the shared CSVs and code literals are
        # written in. 1 for VN itself.
        "money_divisor": 1,
        "cities": [("Hanoi", "100000"), ("Ho Chi Minh City", "700000"), ("Da Nang", "550000")],
    },
    "US": {
        "country": "United States",
        "currency": "USD",
        "primary_bank": "JPMorgan Chase",
        "bank_account_name": "Chase Operating Account",
        "bank_account_no": "483920175503",
        "exchange_rates": [("EUR", "USD", 1.08)],
        # No VAT in the United States — sales tax is state-level.
        "tax_rule_title": "State Sales Tax - Taxable",
        "withholding_categories": [
            ("Backup Withholding 24pct", 24),
            ("Foreign Contractor Withholding 30pct", 30),
        ],
        "money_divisor": 25400,
        "cities": [("New York", "10001"), ("Chicago", "60601"), ("San Francisco", "94105")],
    },
    "JP": {
        "country": "Japan",
        "currency": "JPY",
        "primary_bank": "MUFG Bank",
        "bank_account_name": "MUFG Main Account",
        "bank_account_no": "0012843755",
        "exchange_rates": [("USD", "JPY", 157)],
        "tax_rule_title": "Standard Consumption Tax 10%",
        "withholding_categories": [
            ("Income Withholding 10.21pct", 10.21),
            ("Non-Resident Withholding 20.42pct", 20.42),
        ],
        # 25400 VND per USD / 157 JPY per USD.
        "money_divisor": 25400 / 157,
        "cities": [("Tokyo", "100-0001"), ("Osaka", "530-0001"), ("Nagoya", "460-0001")],
    },
}


def get_country_config(country=None):
    code = str(country or CURRENT_COUNTRY).upper()
    return COUNTRY_CONFIG.get(code, COUNTRY_CONFIG["VN"])


def get_demo_country_name():
    """ERPNext Country doctype name for the selected region."""
    return get_country_config()["country"]


def get_demo_currency():
    return get_country_config()["currency"]


def money(vnd_amount):
    """Convert a VND-baseline amount to the selected country's currency.

    Every hardcoded money literal in this package was originally written in
    Vietnamese dong (a laptop at 25,000,000). Those numbers are absurd read as
    USD or JPY, so amounts go through here. Results are rounded to a natural
    price point rather than left as raw converted values like 984.25 — and never
    to a fraction, because several callers do int() on these.
    """
    divisor = get_country_config()["money_divisor"]
    if divisor == 1:
        return int(vnd_amount)

    value = vnd_amount / divisor
    if value < 100:
        return max(1, int(round(value)))
    if value < 10_000:
        return int(round(value / 10) * 10)
    return int(round(value / 100) * 100)


def get_demo_territory():
    """A Territory that actually exists on this site.

    The seed used to hardcode territory="Vietnam", which made every Customer
    insert fail with "Could not find Territory: Vietnam" on a US or JP demo —
    and since Sales Orders need customers, that cascaded to zero sales
    documents. Verified live: a US run produced 0 Customers before this fix.
    """
    country = get_demo_country_name()
    if frappe.db.exists("Territory", country):
        return country

    leaf = frappe.get_value("Territory", {"is_group": 0}, "name")
    return leaf or frappe.get_value("Territory", {}, "name") or "All Territories"


def set_current_country(country_code):
    global CURRENT_COUNTRY
    if country_code and str(country_code).upper() in ["VN", "US", "JP"]:
        CURRENT_COUNTRY = str(country_code).upper()


def get_current_country():
    return CURRENT_COUNTRY


# --- Company scope -----------------------------------------------------------
#
# The seed modules resolve "which company do I write into?" in two ways, ~35
# times across 11 files: frappe.get_all("Company", ...) for every company, and
# Global Defaults.default_company for "the" company.
#
# Both are wrong when the seeder runs from the setup wizard. At that point the
# wizard has ALREADY created the user's real company and pointed
# default_company at it, so an unscoped seeder writes demo warehouses, fake bank
# accounts, opening stock and sample transactions straight into real company
# data. That is not recoverable by deleting a demo company afterwards.
#
# So the seeder gets an explicit scope. When set (the wizard path), every
# company lookup is confined to the companies loomo itself created. When unset,
# behaviour is unchanged from before — a bare
# `bench execute loomo.setup.seed.runner.run` on a scratch dev site still seeds
# everything it finds, which is what that workflow has always relied on.
DEMO_COMPANY_SCOPE = []


# --- Schema-heavy records -----------------------------------------------------
#
# Creating an Accounting Dimension is not a normal insert: ERPNext's
# Accounting Dimension.on_update() enqueues make_dimension_in_accounting_doctypes
# to the "long" queue with enqueue_after_commit=True, and that job adds a Custom
# Field to **52 doctypes** (frappe.get_hooks("accounting_dimension_doctypes")) —
# each one an uncached get_meta + a schema change + frappe.clear_cache(doctype=…)
# + frappe.publish_progress(title="Creating Dimensions...").
#
# Seeding ~11 dimensions therefore queues ~570 schema operations that keep
# running for minutes AFTER the wizard has already reported success, and those
# progress events pop a "Creating Dimensions..." modal over the Desk that looks
# exactly like a hung setup. Observed live on a real run.
#
# The wizard/UI path creates NO dimensions. `None` = unlimited (bench execute),
# `0` = none.
#
# Capping at 2 instead of skipping was tried and measured WORSE, not just for the
# modal but for the data itself. Three runs of the JP dataset on identical fresh
# sites:
#
#                     skip    cap=2   uncapped(11)
#   Journal Entry       40        0            45
#   Stock Entry         86       48            95
#   GL Entry           328      172           360
#   Stock Ledger Entry 156      118           172
#
# Creating a couple of dimensions also creates Accounting Dimension Filters
# ("Allow" with no permitted values), and partially-dimensioned accounting
# doctypes then reject the seed's own transactions — so a half-measure loses more
# documents than skipping outright. Skip is both faster and yields more data.
MAX_DIMENSIONS = None


def set_max_dimensions(limit):
    global MAX_DIMENSIONS
    MAX_DIMENSIONS = limit


def limit_dimensions(rows):
    """Trim dimension rows: None = unlimited, 0 = none, N = first N."""
    if MAX_DIMENSIONS is None:
        return list(rows)
    return list(rows)[: max(0, int(MAX_DIMENSIONS))]


def set_demo_company_scope(company_names):
    global DEMO_COMPANY_SCOPE
    DEMO_COMPANY_SCOPE = [c for c in (company_names or []) if c]


def clear_demo_company_scope():
    global DEMO_COMPANY_SCOPE
    DEMO_COMPANY_SCOPE = []


def get_demo_companies(fields=None, pluck=None):
    """Scope-aware replacement for frappe.get_all("Company", ...).

    Mirrors the two call shapes the seed modules actually use:
        get_demo_companies(pluck="name")
        get_demo_companies(fields=["name", "abbr"])
    """
    filters = {"name": ("in", DEMO_COMPANY_SCOPE)} if DEMO_COMPANY_SCOPE else {}

    if pluck:
        return frappe.get_all("Company", filters=filters, pluck=pluck)

    return frappe.get_all("Company", filters=filters, fields=fields or ["name"])


def get_primary_demo_company():
    """Scope-aware replacement for the
    `Global Defaults.default_company or any Company` idiom.

    Inside the wizard this MUST NOT fall through to default_company, because
    that is the user's real company.
    """
    if DEMO_COMPANY_SCOPE:
        return frappe.db.exists("Company", DEMO_COMPANY_SCOPE[0]) and DEMO_COMPANY_SCOPE[0]

    return frappe.db.get_single_value("Global Defaults", "default_company") or frappe.get_value(
        "Company", {}, "name"
    )


def get_default_uom():
    """A UOM that actually exists on this site, for Item.stock_uom.

    `stock_uom` is mandatory and the DocType carries NO default, so an Item dict that omits
    it fails with "[Item, <code>]: stock_uom, uom" — which safe_create() swallows into one
    stats line, taking every Product Bundle / Subscription Plan / Asset that referenced the
    item down with it. Resolved against the live UOM table rather than hardcoding "Nos",
    because the UOM presets come from erpnext's add_uom_data() and the set is not guaranteed.
    """
    for candidate in ("Nos", "Unit", "Each", "Numbers"):
        if frappe.db.exists("UOM", candidate):
            return candidate

    return frappe.get_value("UOM", {"enabled": 1}, "name") or frappe.get_value("UOM", {}, "name")


# Consolidated per-country data, keyed by the original CSV filename. Loaded once per country and
# cached — 102 call sites would otherwise each re-read from disk.
_BUNDLE_CACHE = {}


def _load_bundle(code):
    """seed_data_<CC>.json, or None when it has not been generated."""
    if code in _BUNDLE_CACHE:
        return _BUNDLE_CACHE[code]

    path = os.path.join(os.path.dirname(__file__), "seed_data_%s.json" % code)
    data = None
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except Exception:
            # A corrupt bundle must not take the whole seed down — the CSVs are still there.
            data = None

    _BUNDLE_CACHE[code] = data
    return data


def load_csv(filename, country=None):
    """Rows for `filename`, from the consolidated bundle if present, else the CSV on disk.

    The bundle (seed_data_<CC>.json, built by bundle_seed_data.py) is keyed by the SAME filename
    every caller already passes, so consolidating 90+ CSVs into one file per country changed this
    function and nothing else — the 102 call sites are untouched.

    The CSV fallback is deliberate, not vestigial: the CSVs remain the editable source (a human
    curating company names wants a spreadsheet), and a checkout without a generated bundle must
    still seed. Precedence inside the bundle already accounts for data/<CC>/ overriding
    data/, because bundle_seed_data.build() applies it at build time.
    """
    code = str(country or CURRENT_COUNTRY).upper()

    bundle = _load_bundle(code)
    if bundle and filename in bundle:
        return list(bundle[filename])

    country_path = os.path.join(DATA_DIR, code, filename)
    if os.path.exists(country_path):
        path = country_path
    else:
        path = os.path.join(DATA_DIR, filename)
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


class SeederStats:
    def __init__(self):
        self.created = 0
        self.existing = 0
        self.failed = 0
        self.details = []

    def log(self, doctype, name, status, message=""):
        if status == "created":
            self.created += 1
        elif status == "existing":
            self.existing += 1
        else:
            self.failed += 1
        self.details.append({"doctype": doctype, "name": name, "status": status, "message": message})


stats = SeederStats()


def reset_stats():
    global stats
    stats = SeederStats()


def exists(doctype, filters):
    try:
        return frappe.db.exists(doctype, filters)
    except Exception:
        return None


def safe_create(doc_dict, submit=False, ignore_mandatory=False):
    """
    Safely creates a Frappe document.
    Prevents crashing on duplicates or minor schema validation errors.
    """
    doctype = doc_dict.get("doctype")
    name_field = doc_dict.get("name") or doc_dict.get("company_name") or doc_dict.get("item_code") or doc_dict.get("customer_name") or doc_dict.get("supplier_name") or "Doc"

    try:
        doc = frappe.get_doc(doc_dict)
        if ignore_mandatory:
            doc.flags.ignore_mandatory = True
        doc.insert(ignore_permissions=True, ignore_if_duplicate=True)
        if submit and hasattr(doc, "submit") and doc.docstatus == 0:
            doc.submit()
        frappe.db.commit()
        stats.log(doctype, doc.name, "created")
        return doc
    except frappe.DuplicateEntryError:
        frappe.db.rollback()
        stats.log(doctype, name_field, "existing", "Duplicate entry")
        return None
    except Exception as e:
        frappe.db.rollback()
        stats.log(doctype, name_field, "failed", str(e))
        return None
