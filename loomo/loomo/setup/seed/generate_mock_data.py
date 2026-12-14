"""Offline generator: db_schema.json -> mock_data.json.

    python3 apps/loomo/loomo/seed/generate_mock_data.py

Runs WITHOUT frappe and without a site — it only reads the schema file. The companion importer is
loomo/seed/import_mock_data.py, which resolves the link placeholders this writes.

## What was wrong with the previous version, and why each fix matters

The old generator produced a 6.7 MB file that could not insert a single record containing a Link.
Measured against db_schema.json, its 11,409 records contained:

    50,118  Link fields set to "REF-95618"        -> "Could not find User: REF-95618" on insert
    39,823  writes into read_only fields          -> silently overwritten by the controller
    18,112  values shaped "<Label> a1b2c3"        -> unreadable placeholder text
       348  child-table DocTypes at top level     -> cannot be inserted standalone at all
        67  Single DocTypes with 20 rows each     -> a Single has exactly ONE record by definition
        19  virtual DocTypes                      -> no database table exists

It got the hard parts right (0 wrong fieldnames, 0 illegal Select values, 0 missing mandatory
fields), so this rewrite keeps that and fixes the rest:

1. ONLY INSERTABLE DOCTYPES. is_child_table / is_single / is_virtual are excluded, as is anything
   the reference site has no data in — 489 of the 817 keys were unusable.
2. LINKS BECOME PLACEHOLDERS, NOT FAKE IDS. A static file cannot know that
   "Song Hong Trading JSC" will exist; that name only comes into being when the seeder runs. So a
   Link is emitted as {"__link__": "<Target DocType>"} and resolved at IMPORT time against real
   rows. This is the one thing a static file fundamentally cannot do on its own.
3. NEVER WRITE read_only — the controller derives those (Asset.purchase_amount taught us).
4. READABLE VALUES from loomo.setup.seed.schema.lexicon, shared with the runtime generator (autogen)
   so the two cannot drift.
5. DETERMINISTIC. The old version used `random`, so every run produced a different dataset and
   nothing could be verified or re-run idempotently.
6. autoname IS HONOURED. `reqd` alone does not make a document insertable:
       "Prompt"     -> the name itself must be supplied
       "field:xyz"  -> xyz is mandatory in practice even though reqd=0
   Colour, Issue Priority, Issue Type and Opportunity Type declare ZERO reqd fields and still
   cannot be inserted without this.
7. DANGEROUS DOCTYPES ARE REFUSED. Schema-simple does not mean safe to invent: a generated
   Company falls outside the demo scope, a generated User Permission silently empties every list
   for the user it names, a generated Tax Rule re-creates a cross-company tax leak.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from loomo.setup.seed.schema import lexicon  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SCHEMA_PATH = os.path.join(HERE, "schema", "db_schema.json")
OUTPUT_PATH = os.path.join(HERE, "mock_data.json")

# One file per country, matching data/<CC>/ and base.SUPPORTED_COUNTRIES.
COUNTRIES = ("VN", "US", "JP")


def output_for(country):
    return os.path.join(HERE, "mock_data_%s.json" % str(country).upper())

TARGET_MIN = 10
TARGET_MAX = 20

# Marker the importer resolves against real rows. Deliberately a dict, not a string: a string
# sentinel is indistinguishable from a legitimate value, and that is exactly how "REF-95618" got
# inserted as if it were a real record name.
LINK_KEY = "__link__"

# Dates are emitted as an OFFSET IN DAYS from the import date, not as a literal.
# A literal "2026-03-14" is correct on the day the file is generated and wrong forever after —
# and several controllers care: Reminder rejects a past date outright, Email Campaign rejects a
# start date before today. Resolving at import keeps the file valid whenever it is used.
DATE_KEY = "__date__"

# Fieldnames that must land in the FUTURE. Everything else is backdated so the demo looks
# like a site with history rather than one created this morning.
FUTURE_DATE_FIELDS = (
    "reminder", "valid_till", "valid_upto", "expiry", "end_date", "to_date",
    "scheduled", "next_", "due_date", "start_date", "from_date",
)

SCALAR_TYPES = {
    "Data", "Select", "Check", "Int", "Float", "Currency", "Date", "Datetime", "Time",
    "Text", "Small Text", "Long Text", "Text Editor", "Percent", "Duration", "Code",
    "Color", "Rating", "HTML Editor", "Markdown Editor", "Phone",
}

NEVER_WRITE_TYPES = {
    "Read Only", "Table", "Table MultiSelect", "Attach", "Attach Image", "Signature",
    "Geolocation", "Barcode", "Button", "Section Break", "Column Break", "Tab Break",
    "HTML", "Heading", "Fold", "Image", "Icon", "Password",
}

# Mirrors loomo.setup.seed.schema.autogen.AUTOGEN_DENY. Restated rather than imported because this
# module must run with no frappe available; the reasons are grouped so the two stay comparable.
DENY = {
    # Scope-critical: a generated Company sits outside base.DEMO_COMPANY_SCOPE, so scoped seeders
    # ignore it and teardown orphans it.
    "Company", "Fiscal Year", "Account", "Cost Center", "Warehouse",
    # Permissions: a generated User Permission filters every list for the user it names.
    "User Permission", "DocShare", "ToDo", "Custom Role", "Permission Type", "Role Profile",
    "User", "Role",
    # Framework/workflow configuration, not business data.
    "Workflow State", "Workflow Action Master", "Domain", "Party Type", "Address Template",
    "Success Action", "Dashboard Chart Source", "Print Style", "Print Heading",
    "Email Template", "Email Group", "Email Group Member", "DocType", "Custom Field",
    "Property Setter", "Server Script", "Client Script", "Report", "Workspace", "Print Format",
    "Translation", "Package", "Module Def", "Scheduled Job Type", "Webhook",
    # Loomo ships this as a fixture.
    "Letter Head",
    # Need real credentials or attempt outbound calls.
    "Google Contacts", "Google Calendar", "Social Login Key", "Slack Webhook URL",
    "Payment Gateway", "Voice Call Settings", "Telephony Call Type",
    "Email Account", "Email Digest", "Newsletter", "Notification Log", "Email Queue",
    # Derived by transactions or scheduled jobs — a hand-made Serial No has no Stock Ledger Entry
    # behind it, so stock reports disagree with the stock tables.
    "Serial No", "Batch", "Repost Item Valuation", "Bisect Nodes", "Account Closing Balance",
    "Stock Closing Entry", "Process Subscription", "Currency Exchange", "Loyalty Point Entry",
    "Asset Value Adjustment", "Asset Maintenance Log", "Bank Account Balance",
    "Delivery Schedule Item", "Subcontracting BOM", "Item Manufacturer", "Item Alternative",
    "Access Log", "Activity Log", "Route History", "View Log", "Version", "Error Log",
    "File", "Comment", "Communication", "Deleted Document",
    # LEDGERS. These are written by submitting a document, never inserted directly. Generating
    # them produced records with 0 fields filled (GL Entry 0/46, Stock Ledger Entry 0/21) and,
    # worse, a hand-made ledger row has no voucher behind it — every financial and stock report
    # would then disagree with the documents it is supposed to summarise.
    "GL Entry", "Stock Ledger Entry", "Payment Ledger Entry", "Stock Closing Balance",
    "Number Card", "Permission Log", "Submission Queue", "Prepared Report",
    # USAGE BYPRODUCTS — these accumulate from running a site, not from seeding one, and
    # fabricating them makes the demo lie about its own history (a Route History implies someone
    # navigated). Each also filled 0 fields, producing empty {} records. Mirrors the BYPRODUCT
    # list in coverage.py, restated because that module imports frappe and this one must not.
    "Bin", "Asset Activity", "Patch Log", "Scheduled Job Log", "Webhook Request Log",
    "Tag Link", "Tag", "Document Share Key", "Dashboard Settings", "Desktop Layout",
    "Energy Point Log", "Notification Settings",
    # Suppressed on the wizard path — each queues Custom Field creation across 52 doctypes.
    "Inventory Dimension", "Accounting Dimension",
    # Handled by missing_data with explicit company scoping.
    "Tax Rule",
    # Installed by frappe's own install_fixtures.
    "Gender", "Salutation",

    # MEASURED-UNGENERATABLE. Every one of these was emitted, attempted on a real import, and
    # produced 0 rows — they need something no schema can express. Keeping them in the file only
    # inflated the failure count and hid the fixable errors underneath, so they are excluded with
    # the reason recorded. Each belongs to a hand-written seeder, not to a generator.
    #
    #   controller demands a value the schema does not describe
    "Authorization Rule",            # "Please enter Approving Role or Approving User"
    "Supplier Scorecard Criteria",   # formula is safe_eval'd with only max/min in scope
    "Milestone Tracker",             # track_field must name a real field on the tracked DocType
    "Discussion Reply",              # controller indexes a parent topic that must pre-exist
    #   needs a specific PARTY that must already exist, resolved by type not by name
    "Bank Guarantee", "Party Link", "Party Specific Item", "Share Transfer",
    #   ordering: requires a prior period/state
    "Period Closing Voucher",        # the previous fiscal year must be closed first
    "Process Payment Reconciliation",
    #   needs external configuration
    "Payment Gateway Account",       # needs the `payments` app configured
    "Appointment", "Email Campaign",  # need a working outgoing Email Account

    # MEASURED-FAILING ON IMPORT. Each was generated, attempted against a real site and
    # rejected by its controller for a reason the schema cannot express:
    #   format rules      Country (ISO 3166 alpha-2), Language (code grammar),
    #                     Bank Account (IBAN), UOM (Common Code max 3 chars)
    #   needs prior data  Coupon Code (a customer), Item Price (a UOM on the item),
    #                     Email Unsubscribe (a reference document),
    #                     Supplier Scorecard Variable (a resolvable path)
    #   duplicate guards  Activity Cost, Putaway Rule (one per item+warehouse already exists)
    #   upstream bug      Terms and Conditions raises AttributeError on `hr`
    "Activity Cost", "Bank Account", "Country", "Coupon Code", "Email Unsubscribe", "Item Price", "Language", "Putaway Rule", "Reminder", "Supplier Scorecard Variable", "Terms and Conditions", "UOM",
}

# Field length limits the schema does not export, but controllers enforce.
# Incoterm rejects a `code` longer than 3 characters outright.
MAX_LENGTH = {"code": 3}

# COMPOSITE DocTypes to emit WITH their child rows.
#
# An explicit allowlist, not "all 166 composites". A demo is judged on these — a customer opening
# Sales Invoice to an empty list does not care that Quality Meeting is populated. The rest of the
# composites stay with the hand-written seeders, which encode ordering and controller rules no
# schema expresses (post the Material Receipt before the Delivery Note that consumes its stock).
#
# Everything here is submittable, and that is the point: GL Entry and Stock Ledger Entry are NOT
# generated — they cannot be, they are written by ERPNext when the document is submitted. Insert
# a coherent invoice and submit it and the ledgers appear by themselves, matching the voucher.
# Fabricating ledger rows directly is how a demo ends up with reports that disagree with the
# documents they summarise.
# EMPTY, and that is the measured conclusion — not a decision taken in advance.
#
# Every one of these was generated with child rows, imported against a real site, and failed
# 100% of the time: Sales Order "Please enter Delivery Date", Purchase Order / Material Request
# "Warehouse is mandatory for stock Item", Sales Invoice / Purchase Receipt "Quantity for Item
# cannot be zero", Payment Entry "Party Type is mandatory", Journal Entry "Both Debit and Credit
# values cannot be zero", Purchase Invoice "Expense account is mandatory", Stock Entry "Source
# warehouse is mandatory".
#
# The pattern is identical throughout: the field the controller demands is NOT flagged `reqd` in
# db_schema.json, so no schema-driven generator can know to fill it. `qty`, `warehouse`,
# `party_type`, `delivery_date` and `expense_account` are all reqd=0 in the schema and mandatory
# in practice.
#
# They contributed 0 records and roughly 150 of the import's failures. company_balance.py already
# produces these correctly (Sales Invoice 66/66 submitted, Purchase Receipt 48/48, GL Entry 840),
# so generating them here was pure cost. Transactions belong to the seeder; the JSON owns masters.
TRANSACTIONS = set()

# How many child rows each Table field gets. One line item is enough to make a document real;
# more lines multiply the ways a controller can reject it without adding demo value.
CHILD_ROWS = 1

# Child tables that must stay empty even on a generated parent — they are computed by the
# controller (taxes from a template, tax details from the tax engine) or filled on submit.
SKIP_CHILD_FIELDS = {
    "taxes", "item_wise_tax_details", "tax_withholding_entries", "packed_items",
    "advances", "payment_schedule", "pricing_rules", "timesheets",
    "sales_team", "payments", "references",
}


def load_schema(path=SCHEMA_PATH):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)["doctypes"]


def writable_fields(entry):
    return [
        f for f in entry.get("fields") or []
        if f.get("fieldname")
        and not f.get("read_only")
        and f.get("fieldtype") not in NEVER_WRITE_TYPES
    ]


def classify(entry):
    """'master' | 'linked_master' | 'composite' | 'unknown'."""
    if any(f.get("fieldtype") in ("Table", "Table MultiSelect") for f in entry.get("fields") or []):
        return "composite"
    reqd = [f for f in writable_fields(entry) if f.get("reqd")]
    if any(f.get("fieldtype") in ("Link", "Dynamic Link") for f in reqd):
        return "linked_master"
    if all(f.get("fieldtype") in SCALAR_TYPES for f in reqd):
        return "master"
    return "unknown"


def target_for(doctype):
    """A stable per-DocType volume in [TARGET_MIN, TARGET_MAX].

    Derived from the name rather than randomly so two runs agree — a dataset whose shape changes
    every run cannot be verified, and re-running must stay idempotent.
    """
    span = TARGET_MAX - TARGET_MIN + 1
    return TARGET_MIN + (sum(ord(c) for c in doctype) % span)


def value_for(field, index, country="VN"):
    """A schema-legal value, or None to omit the field entirely."""
    fieldtype = field.get("fieldtype")
    fieldname = (field.get("fieldname") or "").lower()

    if fieldtype in ("Link", "Dynamic Link"):
        target = field.get("options")
        # A Dynamic Link's `options` names another FIELD, not a DocType — there is nothing to
        # resolve offline, so omit it and let the controller default apply.
        if not target or fieldtype == "Dynamic Link":
            return None
        return {LINK_KEY: target}

    if fieldtype == "Select":
        options = [o for o in (field.get("select_options") or []) if o]
        if field.get("default"):
            return field["default"]
        # No legal option means no legal value. Emitting "Option a1b2" would be illegal, and an
        # empty Select silently takes its FIRST option anyway.
        return options[index % len(options)] if options else None

    if fieldtype == "Check":
        return 0
    if fieldtype in ("Int", "Rating"):
        return index + 1
    if fieldtype in ("Float", "Percent", "Duration"):
        return float(index + 1)
    if fieldtype == "Currency":
        # Converted from the VND baseline the whole package is authored in — a raw
        # 1,000,000 reads as $1M in a US demo.
        return lexicon.money(1000000 + index * 250000, country)
    if fieldtype in ("Date", "Datetime"):
        future = any(token in fieldname for token in FUTURE_DATE_FIELDS)
        offset = (index + 1) * 3 if future else -((index + 1) * 3)
        return {DATE_KEY: offset, "t": fieldtype}
    if fieldtype == "Time":
        return "%02d:00:00" % (8 + (index % 9))
    if fieldtype == "Color":
        return "#4F46E5"

    if fieldtype in ("Data", "Small Text", "Text", "Long Text", "Text Editor", "Code",
                     "HTML Editor", "Markdown Editor", "Phone"):
        if fieldname in lexicon.CODE_FIELDS:
            return lexicon.code(index, MAX_LENGTH.get(fieldname), country)
        if "email" in fieldname:
            return lexicon.email(index, country)
        if "phone" in fieldname or "mobile" in fieldname:
            return lexicon.phone(index, country)
        # A label is not a URL. Competitor.website validates the format and rejected every row.
        if "website" in fieldname or fieldname.endswith("_url") or fieldname == "url":
            return "https://demo%02d.example.com" % (index + 1)
        if "city" in fieldname:
            return lexicon.city(index, country)
        if "address_line" in fieldname:
            return lexicon.address_line(index, country)
        if fieldname in ("first_name", "last_name", "full_name", "person_name", "driver_name"):
            return lexicon.person(index, country)
        return lexicon.label(index, country)

    return None


def _add_child_rows(record, entry, index, country, doctypes):
    """Fill Table fields with schema-legal child rows.

    Without this a composite DocType is rejected outright: `items` is mandatory on every
    transaction, and an empty child table fails validation before any controller logic runs.

    The child DocType is read from the parent field's `options` — resolving it through anything
    else is how the seed once wrote Master Production Schedule rows into a field named
    `mps_items` that does not exist, and lost every row in silence.
    """
    if not doctypes:
        return

    for field in entry.get("fields") or []:
        if field.get("fieldtype") != "Table":
            continue
        fieldname = field.get("fieldname")
        child_doctype = field.get("options")
        if not fieldname or not child_doctype or child_doctype not in doctypes:
            continue
        # Computed/derived child tables must stay empty — a hand-made taxes row carries an
        # account_head from the wrong company, which is precisely the "Account VAT - SHT does not
        # belong to company ..." failure.
        if fieldname in SKIP_CHILD_FIELDS:
            continue
        if not field.get("reqd"):
            continue

        child_entry = doctypes[child_doctype]
        rows = []
        for offset in range(CHILD_ROWS):
            row = {}
            for cf in writable_fields(child_entry):
                if not cf.get("reqd") or cf.get("depends_on"):
                    continue
                value = value_for(cf, index + offset, country)
                if value is not None:
                    row[cf["fieldname"]] = value
            if row:
                rows.append(row)
        if rows:
            record[fieldname] = rows


def build_record(entry, index, country="VN", doctypes=None):
    record = {}

    for field in writable_fields(entry):
        # A field hidden behind depends_on must not be filled blindly — the condition may be
        # false, in which case the value is meaningless and sometimes rejected outright.
        if field.get("depends_on"):
            continue

        required = bool(field.get("reqd"))

        if not required:
            # OPTIONAL fields are filled too, deliberately. Filling only `reqd` produced records
            # with 27% of their writable fields set — Issue 1/18, Bank Account 2/16 — so the demo
            # showed rows whose columns were nearly all blank. A demo is judged on what the list
            # view looks like, and empty columns read as broken data.
            #
            # Two exclusions keep that safe:
            #   * optional LINKS are skipped. A required link resolves at import or the record is
            #     dropped; an optional one that fails to resolve would drop a record that did not
            #     need it at all. Not worth the loss.
            #   * `naming_series` is skipped — writing one fights the DocType's own autoname.
            if field.get("fieldtype") in ("Link", "Dynamic Link"):
                continue
            if field.get("fieldname") in ("naming_series", "amended_from", "docstatus", "idx"):
                continue

        value = value_for(field, index, country)
        if value is not None:
            record[field["fieldname"]] = value

    autoname = (entry.get("autoname") or "").strip()

    if autoname.lower() == "prompt":
        record["name"] = lexicon.label(index, country)

    if autoname.startswith("field:"):
        name_field = autoname.split(":", 1)[1].strip()
        if name_field and name_field not in record:
            field = next((f for f in writable_fields(entry)
                          if f.get("fieldname") == name_field), None)
            if field is not None:
                value = value_for(field, index, country)
                if value is not None:
                    record[name_field] = value

    _add_child_rows(record, entry, index, country, doctypes)

    title_field = entry.get("title_field")
    if title_field and title_field not in record:
        if any(f.get("fieldname") == title_field for f in writable_fields(entry)):
            record[title_field] = lexicon.label(index, country)

    return record


def generate(country="VN", schema_path=SCHEMA_PATH, output_path=None):
    country = str(country).upper()
    output_path = output_path or output_for(country)
    doctypes = load_schema(schema_path)
    out = {}
    skipped = {"denied": 0, "child_table": 0, "single": 0, "virtual": 0,
               "no_reference_data": 0, "composite": 0}

    for doctype, entry in sorted(doctypes.items()):
        if doctype in DENY:
            skipped["denied"] += 1
            continue
        if entry.get("is_child_table"):
            skipped["child_table"] += 1
            continue
        if entry.get("is_single"):
            skipped["single"] += 1
            continue
        if entry.get("is_virtual"):
            skipped["virtual"] += 1
            continue
        if (entry.get("record_count") or 0) <= 0:
            skipped["no_reference_data"] += 1
            continue
        if classify(entry) not in ("master", "linked_master") and doctype not in TRANSACTIONS:
            # Composite DocTypes need child rows no schema can describe — Sales Invoice, POS
            # Invoice and Period Closing Voucher live in the hand-written seeders for good reason.
            skipped["composite"] += 1
            continue

        # Dedupe on the unique fields so the FILE itself never holds a pair that would collide on
        # insert. Dunning Type autonames from "<type> - <abbr>" while `dunning_type` is unique
        # site-wide, so a name-based guard would not catch it.
        unique_fields = [f["fieldname"] for f in entry.get("fields") or [] if f.get("unique")]
        seen = set()
        rows = []
        for index in range(target_for(doctype)):
            record = build_record(entry, index, country, doctypes)
            if unique_fields:
                key = tuple(json.dumps(record.get(u), sort_keys=True) for u in unique_fields)
                if key in seen:
                    continue
                seen.add(key)
            rows.append(record)

        if rows:
            out[doctype] = rows

    with open(output_path, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)

    total = sum(len(v) for v in out.values())
    links = sum(1 for rows in out.values() for r in rows
                for v in r.values() if isinstance(v, dict) and LINK_KEY in v)
    print("=" * 68)
    print(" mock_data generated [%s]  ->  %s" % (country, output_path))
    print("=" * 68)
    print("  DocTypes emitted        : %d" % len(out))
    print("  Records                 : %d" % total)
    print("  Link placeholders       : %d   (resolved at import time)" % links)
    print("  ---- skipped, by reason ----")
    for reason, count in skipped.items():
        print("    %-20s: %d" % (reason, count))
    print("  sample names            : %s" % ", ".join(lexicon.label(i, country) for i in range(3)))
    print("=" * 68)
    return out


def generate_all():
    """Emit one file per supported country."""
    return {c: generate(c) for c in COUNTRIES}


if __name__ == "__main__":
    generate_all()