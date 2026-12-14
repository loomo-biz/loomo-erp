"""Schema-driven bulk generator — fills every master DocType to a realistic volume.

    bench --site <site> execute loomo.setup.seed.schema.autogen.plan
    bench --site <site> execute loomo.setup.seed.schema.autogen.run --kwargs "{'country':'VN'}"

## What this is for

`master_gen.py` is the strict generator: structure from the schema, VALUES from a CSV, and a
DocType with no CSV is reported rather than guessed at. That rule exists for a good reason — it
is what keeps `"Prospective Co 3"` and `"{Company} Asset 2"` out of the dataset.

But it also means 100+ DocTypes stay at 0-1 rows until somebody hand-writes 100+ CSVs, which is
why the demo still looked empty. This module closes that gap WITHOUT reintroducing counter names:
values come from a curated Vietnamese business lexicon combined deterministically, so the output
reads like `"Bạch Đằng Kỹ Thuật"` / `"Cửu Long Vận Tải"`, never `"Thing 1"`, `"Thing 2"`.

CSV still wins where one exists — this only fills what nothing else covers.

## The rules it must not break (each one learned the hard way in this package)

* Never write into the site's real company. Every Company link resolves through
  base.get_demo_companies(); a blank company field does NOT mean "all companies", it means
  frappe fills in the user's default company — that is exactly how a demo Tax Rule ended up
  attached to the real company pointing at a demo tax template.
* Idempotency is keyed on the UNIQUE field, not the record name (Dunning Type autonames from
  "<type> - <abbr>" while `dunning_type` is unique site-wide).
* Never write a `read_only` field — the controller derives it (Asset.purchase_amount).
* Never invent a value for a mandatory field hidden behind `depends_on`.
* A Select takes a legal option, never a made-up string; an empty Select silently takes its
  FIRST option, which is how every "Transfer" Bank Transaction Rule became "Single Account".
"""

import frappe

from loomo.setup.seed import base
from loomo.setup.seed.base import get_demo_companies, money, safe_create, stats
from loomo.setup.seed.schema import registry
from loomo.setup.seed.schema.master_gen import DENY, csv_exists

# How many rows each generated DocType should end up with. The user-facing requirement is
# "10-20 per table"; the exact number varies per DocType so the dataset does not look stamped out.
TARGET_MIN = 10
TARGET_MAX = 20

# --- the lexicon -------------------------------------------------------------------------
#
# Two pools combined by index give len(A) x len(B) distinct, human-plausible names — 320 here,
# far more than any DocType needs, so nothing ever falls back to a numeric suffix. Pool A is
# Vietnamese place/brand names, pool B is a business qualifier. Deterministic: the same index
# always yields the same name, so re-running is idempotent against the unique-field guard.
_PLACE = [
    "Trường Sơn", "Bạch Đằng", "Hồng Hà", "Cửu Long", "Lam Sơn", "Đông Đô",
    "Thăng Long", "Phú Mỹ", "An Bình", "Tân Cảng", "Vạn Xuân", "Kim Liên",
    "Bến Nghé", "Chí Linh", "Hải Vân", "Sông Đà", "Ba Đình", "Mê Linh",
    "Nhật Tân", "Yên Bái",
]
_QUALIFIER = [
    "Thương Mại", "Kỹ Thuật", "Dịch Vụ", "Sản Xuất", "Vận Tải", "Xây Dựng",
    "Công Nghệ", "Phân Phối", "Đầu Tư", "Cơ Khí", "Logistics", "Nông Sản",
    "Điện Tử", "Hàng Hải", "Xuất Nhập Khẩu", "Tư Vấn",
]

# Fieldnames that are codes/abbreviations rather than prose — a Vietnamese phrase with spaces and
# diacritics is wrong there (and often fails validation or produces an ugly autoname).
_CODE_FIELDS = {"abbr", "abbreviation", "code", "short_name", "series", "prefix", "symbol"}


def _label(index):
    """A distinct, human-plausible name for `index`. Never a bare counter."""
    place = _PLACE[index % len(_PLACE)]
    qualifier = _QUALIFIER[(index // len(_PLACE)) % len(_QUALIFIER)]
    return "%s %s" % (place, qualifier)


def _code(index):
    """An uppercase code, derived from the same lexicon so it stays correlated with the label."""
    place = _PLACE[index % len(_PLACE)]
    qualifier = _QUALIFIER[(index // len(_PLACE)) % len(_QUALIFIER)]
    initials = "".join(word[0] for word in place.split())
    return ("%s%s" % (initials, qualifier[:2])).upper()


def _target_for(doctype):
    """A per-DocType volume in [TARGET_MIN, TARGET_MAX], stable across runs.

    Derived from the name rather than random so two runs agree — base.py forbids randomness for
    the same reason the workflow scripts do: a seeder that produces a different shape every run
    cannot be verified.
    """
    span = TARGET_MAX - TARGET_MIN + 1
    return TARGET_MIN + (sum(ord(c) for c in doctype) % span)


def _link_value(target_doctype, index):
    """An existing record of `target_doctype`, demo-scoped where that matters."""
    if not target_doctype:
        return None

    if target_doctype == "Company":
        names = get_demo_companies(pluck="name")
        return names[index % len(names)] if names else None

    try:
        if not frappe.db.table_exists(target_doctype):
            return None
        # Spread across available targets instead of always picking the first, so generated rows
        # do not all hang off one parent.
        rows = frappe.get_all(target_doctype, pluck="name", limit=25)
    except Exception:
        return None

    return rows[index % len(rows)] if rows else None


def _value_for(doctype, field, index):
    """A schema-legal value for one mandatory field."""
    fieldtype = field.get("fieldtype")
    fieldname = field.get("fieldname")

    if fieldtype == "Select":
        options = registry.select_options(doctype, fieldname)
        # Explicit default first: an unset Select silently takes its FIRST option, and that is how
        # every "Transfer" Bank Transaction Rule silently became a "Single Account" one.
        if field.get("default"):
            return field["default"]
        return options[index % len(options)] if options else None

    if fieldtype in ("Link", "Dynamic Link"):
        return _link_value(field.get("options"), index)

    if fieldtype == "Currency":
        return money(1_000_000 + (index * 250_000))

    if fieldtype in ("Int", "Float", "Percent", "Duration", "Rating"):
        return index + 1

    if fieldtype == "Check":
        return 0

    if fieldtype == "Date":
        return frappe.utils.add_days(frappe.utils.nowdate(), -(index * 3))

    if fieldtype == "Datetime":
        return frappe.utils.add_to_date(frappe.utils.now_datetime(), days=-(index * 3))

    if fieldtype == "Time":
        return "%02d:00:00" % (8 + (index % 9))

    if fieldtype == "Color":
        return "#4F46E5"

    if fieldtype in ("Data", "Small Text", "Text", "Long Text", "Text Editor", "Code",
                     "HTML Editor", "Markdown Editor"):
        if fieldname in _CODE_FIELDS:
            return _code(index)
        if fieldname and "email" in fieldname:
            # @example.com only: never a real company domain.
            return "demo%d@example.com" % (index + 1)
        if fieldname and ("phone" in fieldname or "mobile" in fieldname):
            return "090%07d" % (1000000 + index)
        return _label(index)

    if fieldtype == "Phone":
        return "090%07d" % (1000000 + index)

    return None


def _build(doctype, index):
    """A document dict for `doctype` at `index`, filling only what the schema demands."""
    doc = {"doctype": doctype}

    for field in registry.writable_fields(doctype):
        if not field.get("reqd"):
            continue
        # A field hidden behind depends_on must not be filled blindly — the condition may be
        # false, in which case the value is meaningless and sometimes rejected outright.
        if field.get("depends_on"):
            continue

        value = _value_for(doctype, field, index)
        if value is not None:
            doc[field["fieldname"]] = value

    # `reqd` alone is NOT enough to make a document insertable, and the schema already carries the
    # missing half in `autoname`. Two patterns account for most generation failures:
    #
    #   autoname "Prompt"     -> the NAME itself must be supplied, or the insert dies with
    #                            "Please set the document name". Colour, Issue Priority,
    #                            Issue Type and Opportunity Type all declare ZERO reqd fields
    #                            and still cannot be inserted without this.
    #   autoname "field:xyz"  -> `xyz` is mandatory in practice even though reqd=0, because the
    #                            record is NAMED from it. Finance Book, Market Segment,
    #                            Opportunity Lost Reason, Bank Account Type/Subtype all fail with
    #                            "<Label> is required" for exactly this reason.
    autoname = (registry.get(doctype) or {}).get("autoname") or ""

    if autoname.strip().lower() == "prompt":
        doc["name"] = _label(index)

    if autoname.startswith("field:"):
        name_field = autoname.split(":", 1)[1].strip()
        if name_field and name_field not in doc:
            field = next((f for f in registry.writable_fields(doctype)
                          if f.get("fieldname") == name_field), None)
            if field is not None:
                value = _value_for(doctype, field, index)
                if value is not None:
                    doc[name_field] = value

    # A DocType with a title field but no mandatory name field still needs a readable title,
    # otherwise the list view shows a bare autoname series.
    title_field = (registry.get(doctype) or {}).get("title_field")
    if title_field and title_field not in doc:
        if any(f.get("fieldname") == title_field for f in registry.writable_fields(doctype)):
            doc[title_field] = _label(index)

    return doc


def _already_there(doctype, doc):
    """Idempotency keyed on the UNIQUE field, not the record name."""
    for fieldname in registry.unique_fields(doctype):
        if doc.get(fieldname) and frappe.db.exists(doctype, {fieldname: doc[fieldname]}):
            return True
    return False


# --- what the generator must NEVER touch --------------------------------------------------
#
# `master`/`linked_master` means "the schema fully describes its fields". It does NOT mean
# "safe to invent rows for". Everything below is schema-simple and would generate cleanly, and
# every one of them would cause a real defect. This list is the difference between a generator
# that fills the demo and one that breaks it.
AUTOGEN_DENY = {
    # Scope-critical. A generated Company is outside base.DEMO_COMPANY_SCOPE, so every scoped
    # seeder ignores it AND teardown orphans it — and it would sit in the user's site looking
    # like real data. Same class of damage as writing into the real company.
    "Company", "Fiscal Year", "Account", "Cost Center", "Warehouse",

    # Permissions. A generated User Permission silently filters every list for the user it names
    # — this is precisely the failure that makes the Desk look empty while the tables are full.
    "User Permission", "DocShare", "ToDo", "Custom Role", "Permission Type", "Role Profile",

    # Framework/workflow configuration, not business data. Generating these corrupts real
    # behaviour (a stray Workflow State can block document transitions site-wide).
    "Workflow State", "Workflow Action Master", "Domain", "Party Type", "Address Template",
    "Success Action", "Dashboard Chart Source", "Print Style", "Print Heading",
    "Email Template", "Email Group", "Email Group Member",

    # Loomo SHIPS these as fixtures (see loomo-print-email-theming / loomo-branding). Generated
    # rows would compete with the branded ones and win by sort order.
    "Letter Head",

    # Need real credentials or would attempt outbound calls.
    "Google Contacts", "Google Calendar", "Social Login Key", "Slack Webhook URL",
    "Payment Gateway", "Voice Call Settings", "Telephony Call Type",

    # DERIVED — these are produced by transactions or scheduled jobs, never inserted directly.
    # A hand-made Serial No or Batch is not backed by any Stock Ledger Entry, so stock reports
    # disagree with the stock tables.
    "Serial No", "Batch", "Repost Item Valuation", "Bisect Nodes", "Account Closing Balance",
    "Stock Closing Entry", "Process Subscription", "Currency Exchange", "Loyalty Point Entry",
    "Asset Value Adjustment", "Asset Maintenance Log", "Bank Account Balance",
    "Delivery Schedule Item", "Subcontracting BOM", "Item Manufacturer", "Item Alternative",

    # Deliberately suppressed on the wizard path — each one queues Custom Field creation across
    # 52 doctypes (~570 schema operations). See base.MAX_DIMENSIONS.
    "Inventory Dimension", "Accounting Dimension",

    # Correctly handled by missing_data with explicit company scoping. Generating these without
    # a company is what attached a demo tax template to the user's real company.
    "Tax Rule",

    # Created by frappe's own install_fixtures; duplicating them corrupts the standard set.
    "Gender", "Salutation",
}


def candidates(include_with_csv=False):
    """Master / linked_master DocTypes worth generating.

    coverage.SKIP is imported rather than duplicated — two lists that both decide "should this be
    seeded" WILL drift, and then the ledger and the generator disagree about what is missing.
    """
    from loomo.setup.seed.schema.coverage import SKIP

    out = []
    for name, meta in registry.real_doctypes().items():
        if (meta.get("record_count") or 0) <= 0:
            continue
        if name in DENY or name in SKIP or name in AUTOGEN_DENY:
            continue
        if registry.classify(name) not in ("master", "linked_master"):
            continue
        # A DocType that already has a curated CSV is master_gen's job; real values beat
        # generated ones every time.
        if not include_with_csv and csv_exists(name):
            continue
        out.append(name)

    return sorted(out)


def run(country="VN", limit=None, only=None):
    """Fill every generatable master DocType up to its target volume."""
    base.set_current_country(str(country).upper())

    made = attempted = touched = 0
    for doctype in candidates():
        if only and doctype != only:
            continue
        try:
            if not frappe.db.table_exists(doctype):
                continue
            current = frappe.db.count(doctype)
        except Exception:
            continue

        target = _target_for(doctype)
        if current >= target:
            continue

        touched += 1
        created_here = 0
        consecutive_failures = 0
        # `index` walks past `target` on purpose: rows rejected by a controller must not consume
        # the quota, or a DocType with one bad value silently stops short. master_gen has this
        # bug (it counts attempts, not successes) and it is why some DocTypes ended one row shy.
        for index in range(target * 3):
            if current + created_here >= target:
                break
            # Give up on a DocType the schema cannot satisfy instead of grinding out its whole
            # quota. When a controller demands something no schema expresses (an Approving Role,
            # a Customer that must pre-exist), EVERY attempt fails identically — the first run
            # burned 1674 attempts to create 267 rows. Failing fast keeps the run honest and the
            # failure list readable.
            if consecutive_failures >= 3:
                stats.log(doctype, "(autogen)", "existing",
                          "skipped after 3 consecutive failures — needs a hand-written seeder")
                break
            attempted += 1
            doc = _build(doctype, index)
            if _already_there(doctype, doc):
                continue
            if safe_create(doc):
                created_here += 1
                made += 1
                consecutive_failures = 0
            else:
                consecutive_failures += 1

        if limit and made >= limit:
            break

    print("  [schema:autogen] %d DocType(s) topped up, %d record(s) created (%d attempts)"
          % (touched, made, attempted))
    return {"doctypes": touched, "created": made, "attempted": attempted}


def plan():
    """Print what WOULD be generated, without writing anything."""
    rows = []
    for doctype in candidates():
        try:
            if not frappe.db.table_exists(doctype):
                continue
            current = frappe.db.count(doctype)
        except Exception:
            continue
        target = _target_for(doctype)
        if current >= target:
            continue
        reqd = [f["fieldname"] for f in registry.required_fields(doctype)]
        rows.append((target - current, doctype, current, target, registry.classify(doctype), reqd))

    rows.sort(reverse=True)
    print("\n==================================================================")
    print(" AUTOGEN PLAN — schema-driven master fill")
    print(" reference: %s" % registry.meta_source())
    print("==================================================================")
    print(" %-38s %5s %6s  %s" % ("DocType", "here", "target", "class"))
    print("------------------------------------------------------------------")
    for _gap, doctype, current, target, klass, _reqd in rows:
        print(" %-38s %5d %6d  %s" % (doctype, current, target, klass))
    print("------------------------------------------------------------------")
    print(" %d DocType(s) below target; sample names: %s"
          % (len(rows), ", ".join(_label(i) for i in range(3))))
    print("==================================================================\n")
    return [r[1] for r in rows]
