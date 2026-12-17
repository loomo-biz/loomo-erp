"""Generic, schema-driven seeder for master DocTypes.

    bench --site <site> execute loomo.setup.seed.schema.master_gen.plan
    bench --site <site> execute loomo.setup.seed.schema.master_gen.run --kwargs "{'country':'VN'}"

## The design decision that matters

Structure comes from the schema; VALUES come from a CSV. The generator never invents a
human-facing name.

That is deliberate. A generator that fills a Data field by itself produces "Prospective Co 3"
/ "{Company} Asset 2" — which is exactly the counter-style naming that had to be cleaned out
of this package by hand. So instead:

    * the schema decides WHICH fields are needed (reqd, minus read_only, minus child tables)
    * data/[<CC>/]<snake_case_doctype>.csv decides WHAT the values are
    * a DocType with no CSV is REPORTED, not guessed at

`plan()` prints the exact filename and column list each uncovered DocType needs. That turns
"sometimes complete, sometimes missing" into a finite, visible list of files to write, which
is the actual fix for coverage being accidental.

## What it will not do

Only `master` and `linked_master` DocTypes (see registry.classify). Anything with a child
table is left to the hand-written seeders in the modules: the schema cannot express what a
controller will accept, and this package has the scars to prove it — a Supplier Scorecard
Criteria formula is safe_eval'd with only max/min in scope, a Period Closing Voucher needs
the previous year closed first, a POS Invoice must be paid to the cent.

It also never writes into the site's real company: every Company link resolves through
base.get_demo_companies().
"""

import os

import frappe

from loomo.setup.seed import base
from loomo.setup.seed.base import get_demo_companies, load_csv, money, safe_create, stats
from loomo.setup.seed.schema import registry

# Even among master DocTypes, these are framework/permission plumbing rather than demo data.
DENY = {
    "User", "Role", "Role Profile", "Custom Role", "DocType", "Custom Field",
    "Property Setter", "Server Script", "Client Script", "Report", "Dashboard Chart",
    "Workspace", "Print Format", "Translation", "Package", "Module Def",
    "Email Account", "Email Digest", "Newsletter", "Notification Log", "Email Queue",
    "Scheduled Job Type", "Webhook", "Access Log", "Activity Log", "Route History",
    "View Log", "Version", "Error Log", "File", "Comment", "Communication",
}

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")


def csv_name(doctype):
    return doctype.lower().replace(" ", "_").replace("-", "_") + ".csv"


def csv_exists(doctype, country=None):
    """Is there curated data for `doctype`?

    Checks the seed_data_<CC>.json bundle, not the filesystem. The CSVs it used to stat are gone —
    the seed data is JSON now, matching erpnext/setup/demo_data/. The bundle is still keyed by the
    old "<snake_case>.csv" names, so csv_name() is unchanged and every caller keeps working.
    """
    cc = (country or base.get_current_country() or "").upper()
    bundle = base._load_bundle(cc) or {}
    return csv_name(doctype) in bundle


def candidates():
    """Master / linked_master DocTypes the reference has data in, minus everything excluded.

    coverage.SKIP is imported rather than duplicated. Two lists that both decide "should this
    be seeded" WILL drift, and then the coverage ledger and this planner disagree about what
    is missing — which is precisely how coverage stops being trustworthy. One source.
    """
    from loomo.setup.seed.schema.coverage import SKIP

    out = []
    for name, d in registry.real_doctypes().items():
        if (d.get("record_count") or 0) <= 0:
            continue
        if name in DENY or name in SKIP:
            continue
        if registry.classify(name) in ("master", "linked_master"):
            out.append(name)
    return sorted(out)


def _link_target_value(target_doctype):
    """An existing record of `target_doctype`, demo-scoped where that matters."""
    if not target_doctype:
        return None
    if target_doctype == "Company":
        names = get_demo_companies(pluck="name")
        return names[0] if names else None
    try:
        return frappe.get_value(target_doctype, {}, "name")
    except Exception:
        return None


def _fill(doctype, row, index):
    """Build a document dict from one CSV row plus schema-derived defaults.

    CSV columns win. Anything mandatory the CSV does not provide is derived: a Select takes a
    legal option (never a made-up string), a Link takes an existing record, a Currency goes
    through money() so VN/US/JP stay sane, and a Date is anchored to today.
    """
    doc = {"doctype": doctype}
    provided = {k: (v or "").strip() for k, v in row.items() if k and v is not None}

    for f in registry.writable_fields(doctype):
        fn, ft = f["fieldname"], f.get("fieldtype")

        if fn in provided and provided[fn] != "":
            value = provided[fn]
            if ft == "Currency":
                doc[fn] = money(float(value))
            elif ft in ("Int", "Check"):
                doc[fn] = int(float(value))
            elif ft in ("Float", "Percent", "Duration"):
                doc[fn] = float(value)
            else:
                doc[fn] = value
            continue

        if not f.get("reqd"):
            continue
        # A field hidden behind depends_on must not be filled blindly — the condition may be
        # false, in which case the value would be meaningless (and sometimes rejected).
        if f.get("depends_on"):
            continue

        if ft == "Select":
            opts = registry.select_options(doctype, fn)
            doc[fn] = f.get("default") or (opts[index % len(opts)] if opts else None)
        elif ft in ("Link", "Dynamic Link"):
            doc[fn] = _link_target_value(f.get("options"))
        elif ft == "Currency":
            doc[fn] = money(1_000_000)
        elif ft in ("Int", "Float", "Percent"):
            doc[fn] = 1
        elif ft == "Check":
            doc[fn] = 0
        elif ft in ("Date", "Datetime"):
            doc[fn] = frappe.utils.nowdate()
        elif ft == "Time":
            doc[fn] = "09:00:00"
        # Anything else mandatory and unprovided is left out on purpose: inserting a
        # placeholder string into a human-facing field is how counter-style names got in.

    return doc


def _already_there(doctype, doc):
    """Idempotency keyed on the UNIQUE field, not on the record name.

    Bank Guarantee is why: it autonames from a series while `bank_guarantee_number` is
    unique, so a name-based guard passes and the insert dies on IntegrityError 1062.
    """
    for fn in registry.unique_fields(doctype):
        if doc.get(fn) and frappe.db.exists(doctype, {fn: doc[fn]}):
            return True
    return False


def run(country="VN", target=10, only=None):
    """Seed every master DocType that has a CSV. Reports the ones that do not."""
    base.set_current_country(str(country).upper())
    made = skipped_no_csv = 0

    for doctype in candidates():
        if only and doctype != only:
            continue
        if not frappe.db.table_exists(doctype):
            continue
        if not csv_exists(doctype, country):
            skipped_no_csv += 1
            continue

        try:
            rows = load_csv(csv_name(doctype))
        except Exception as e:
            stats.log(doctype, "csv", "failed", str(e)[:150])
            continue

        existing = frappe.db.count(doctype)
        for index, row in enumerate(rows):
            if existing + index >= target:
                break
            doc = _fill(doctype, row, index)
            if _already_there(doctype, doc):
                stats.log(doctype, str(list(row.values())[:1]), "existing")
                continue
            if safe_create(doc):
                made += 1

    print("  [schema:master_gen] created %d record(s); %d DocType(s) have no data file yet"
          % (made, skipped_no_csv))
    return {"created": made, "without_csv": skipped_no_csv}


def plan():
    """Print what each uncovered master DocType needs, as a finite TODO list.

    This is the output that replaces "scan the DB and patch whatever looks empty".
    """
    rows = []
    for doctype in candidates():
        if not frappe.db.table_exists(doctype):
            continue
        current = frappe.db.count(doctype)
        ref = registry.reference_count(doctype)
        if current >= max(2, ref // 5):
            continue  # already at a comparable volume
        cols = [f["fieldname"] for f in registry.required_fields(doctype)]
        rows.append((ref - current, doctype, current, ref, csv_name(doctype),
                     csv_exists(doctype), cols))

    rows.sort(reverse=True)
    print("\n==================================================================")
    print(" MASTER DOCTYPES BELOW REFERENCE VOLUME")
    print(" reference: %s" % registry.meta_source())
    print("==================================================================")
    print(" %-34s %5s %5s %-7s %s" % ("DocType", "here", "ref", "csv?", "required columns"))
    print("------------------------------------------------------------------")
    for _gap, doctype, cur, ref, fname, has_csv, cols in rows:
        print(" %-34s %5d %5d %-7s %s" % (
            doctype, cur, ref, "yes" if has_csv else "MISSING", ",".join(cols) or "(none)"))
    print("------------------------------------------------------------------")
    print(" %d DocType(s) below a fifth of reference volume; %d need a data/<name>.csv"
          % (len(rows), sum(1 for r in rows if not r[5])))
    print("==================================================================\n")
    return [(r[1], r[4], r[5]) for r in rows]
