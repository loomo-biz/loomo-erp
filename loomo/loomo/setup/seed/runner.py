import time
import frappe
from loomo.setup.seed import base


def _module_table():
    """(name, callable) pairs, resolved lazily.

    Imported at call time rather than at module import so that listing the stage names (which the
    wizard does on every setup_complete, demo or not) does not drag in fifteen seed modules.
    """
    from loomo.setup.seed import (
        foundation as m1, parties_and_catalog as m2, stock_and_manufacturing as m3,
        commercial as m4, accounting as m5, services_and_crm as m6,
        extras_quality_assets as m7, extras_stock as m8, missing_data as m9,
        gap_fill as m10, company_balance as m11, extras_crm as m12,
        extras_banking as m13, integrations as m14, platform_extras as m15, hrm as m16,
    )

    return [
        ("foundation", m1.run), ("parties", m2.run), ("stock", m3.run),
        ("commercial", m4.run), ("accounting", m5.run), ("services", m6.run),
        ("quality_assets", m7.run), ("extras_stock", m8.run),
        ("missing", m9.run), ("gap_fill", m10.run), ("company_balance", m11.run),
        ("missing_late", m9.run_late),
        ("crm", m12.run), ("banking", m13.run),
        ("integrations", m14.run), ("platform_extras", m15.run),
        # After company_balance: that is what gives every demo company its Employees. A no-op on a
        # site without hrms.
        ("hrm", m16.run),
        # LAST on purpose. autogen tops every remaining master DocType up to 10-20 rows straight
        # from db_schema.json, so it must see whatever the hand-written seeders produced first —
        # it skips anything already at target, and its Link fields resolve against real records.
        ("autogen", _run_autogen),
    ]


def _run_autogen():
    from loomo.setup.seed.schema import autogen

    autogen.run(country=base.get_current_country())


# Names only — safe to read without importing the seed modules.
MODULE_NAMES = [
    "foundation", "parties", "stock", "commercial", "accounting", "services",
    "quality_assets", "extras_stock", "missing", "gap_fill", "company_balance",
    "missing_late", "crm", "banking", "integrations", "platform_extras", "hrm", "autogen",
]


class PreflightError(Exception):
    """The environment cannot support a seed run. Raised BEFORE anything is written."""


# DocTypes on the seeder's hot path. If the DB table is missing a column the DocType declares,
# the schema was never synced and every document touching that DocType will fail with a bare
# SQL 1054 — which safe_create() swallows into a stats line nobody reads.
_SCHEMA_CANARIES = ("Contact", "Customer", "Supplier", "Item", "Sales Invoice", "Company")


def ensure_erpnext_custom_fields():
    """Verify — and REPAIR — the erpnext custom fields the seed depends on.

    Returns a list of unfixable problems (empty when everything is fine).

    ## Why a real query, not a metadata comparison

    `is_billing_contact` is NOT a field in frappe's contact.json. It is a CUSTOM FIELD that
    erpnext adds to frappe's Contact DocType via
    erpnext.setup.install.create_address_and_contact_custom_fields(), which runs only from
    erpnext's `after_install` — never on migrate.

    So on a site where that step did not run, BOTH the DocType JSON and the DB agree that the
    field does not exist, and any "declared fields vs table columns" check sees nothing wrong.
    An earlier version of this function did exactly that and passed a broken site with a
    confident PASS. Meanwhile erpnext's own party.py queries the column unconditionally
    (accounts/party.py:1056, :1060), so every party-facing document dies with
    `(1054, "Unknown column 'tabContact.is_billing_contact' in 'WHERE'")` — measured: ~500
    documents across 8 companies, plus every GL Entry behind them.

    The only check that cannot be fooled is running the query that actually breaks. So that is
    what this does, and when it breaks it repairs the cause instead of asking a human to know
    about erpnext's install internals.
    """
    def _probe():
        """Reproduce erpnext's own query. Returns None if fine, else the error string."""
        try:
            frappe.get_all("Contact", filters={"is_billing_contact": 1}, limit=1)
            return None
        except Exception as exc:
            return str(exc)[:160]

    error = _probe()
    if not error:
        return []

    # Repairable: erpnext's custom fields were never created on this site. Create them, rather
    # than asking the operator to run an internal erpnext function by hand.
    try:
        from erpnext.setup.install import create_address_and_contact_custom_fields

        create_address_and_contact_custom_fields()
        frappe.db.commit()
        frappe.clear_cache()
        print("  [preflight] created erpnext's custom fields (Contact/Address)")
    except Exception as exc:
        return [
            "erpnext custom field missing (%s) and could not be created: %s. "
            "Run `bench --site <site> execute "
            "erpnext.setup.install.create_address_and_contact_custom_fields`."
            % (error, str(exc)[:80])
        ]

    error = _probe()
    if error:
        return [
            "Contact still lacks a column after creating the custom fields (%s). "
            "Run `bench --site <site> migrate` and try again." % error
        ]

    return []


def preflight():
    """Refuse to seed a broken environment, and say exactly what is broken.

    This exists because of a real incident that cost a full day. On a freshly built server,
    `tabContact` was missing the `is_billing_contact` column — `bench migrate` had not run, so the
    database did not match the DocType. ERPNext's get_party_details() reads that column for EVERY
    party-facing document, so Quotation, Sales Order, Purchase Order, Sales Invoice, Purchase
    Invoice, Delivery Note, Purchase Receipt and Payment Entry ALL failed with
    `(1054, "Unknown column 'tabContact.is_billing_contact' in 'WHERE'")` — roughly 500 documents
    across 8 companies, which also cost every GL Entry and Stock Ledger Entry behind them.

    The masters (Company, Customer, Item, Employee) do not call get_party_details, so they
    succeeded. Coverage came out at 166 covered / 133 empty, `demo_status` was "done", and the
    frappe Error Log was EMPTY — because safe_create() records failures in base.stats and only
    prints them to stdout at the end of the run. On the wizard path that stdout goes to the web
    process log, so the wizard reported success while two thirds of the dataset was missing.

    One second of checking here replaces that. Every condition below is something that produces a
    silently-empty dataset rather than an error.
    """
    problems = []

    if "erpnext" not in frappe.get_installed_apps():
        problems.append("erpnext is not installed on this site: install erpnext before loomo.")

    # Redis queue. A dead queue kills frappe.log_error() itself, so failures during the run
    # cannot even be recorded — which is how a broken run looks like a clean one.
    try:
        from frappe.utils.background_jobs import get_redis_conn

        get_redis_conn().ping()
    except Exception as exc:
        problems.append(
            "Cannot connect to the Redis queue (%s). Run `bench start` and try again."
            % str(exc)[:80]
        )

    problems.extend(ensure_erpnext_custom_fields())

    if problems:
        message = "\n".join("  - %s" % p for p in problems)
        raise PreflightError(
            "The environment is not ready for demo data. NOTHING was written.\n" + message
        )

    return True


def report_failures():
    """Push the run's failures into frappe's Error Log.

    base.stats only ever printed to stdout, so on the wizard path the failures went to the web
    process log and nobody saw them: the wizard said success, demo_status said "done", and the
    Error Log was empty while 500 documents had failed. Anything that fails must be visible from
    the Desk, not only from a terminal.
    """
    if not base.stats.failed:
        return

    seen = {}
    for item in base.stats.details:
        if item["status"] == "failed":
            seen.setdefault((item["doctype"], item["message"][:120]), 0)
            seen[(item["doctype"], item["message"][:120])] += 1

    lines = ["%d errors of %d kinds:" % (base.stats.failed, len(seen))]
    for (doctype, message), count in sorted(seen.items(), key=lambda kv: -kv[1]):
        lines.append("  [%s] x%d  %s" % (doctype, count, message))

    try:
        frappe.log_error(
            title="Loomo demo data: %d errors while creating" % base.stats.failed,
            message="\n".join(lines),
        )
    except Exception:
        # A dead redis takes log_error down with it — the very case preflight() guards. Nothing
        # more we can do here, and it must not mask the seed's own result.
        pass


def prepare(country="VN"):
    """The seed prologue, shared by the CLI entry point (run) and the staged wizard path
    (loomo.setup.demo.begin_demo_data). Idempotent.

    Runs preflight() FIRST — before a single row is written. A broken environment must stop the
    run with a readable message, not produce a two-thirds-empty dataset that reports success.
    """
    preflight()

    base.set_current_country(str(country or "VN").upper())
    base.reset_stats()

    # Every entry point needs this, not just the wizard one: without Warehouse Type "Transit" no
    # Company can be created at all (Company.on_update() builds a Transit warehouse), and without
    # Gender no Employee can. Both are erpnext/frappe setup-wizard masters, so a `bench execute`
    # run against a site whose wizard never completed used to lose all four companies to a
    # swallowed "Could not find Warehouse Type: Transit" and then produce a near-empty dataset.
    from loomo.setup.demo import ensure_base_masters

    ensure_base_masters()

    # frappe.local.lang must be set before any Currency field is validated. frappe's
    # get_locale_value() (frappe/locale.py) only binds its local `value` inside `if lang:` and then
    # unconditionally returns `value or ...`, so with an unset lang it raises UnboundLocalError from
    # get_number_format() -> get_field_precision(). Asset hits this in validate_precision(), and the
    # failure surfaces downstream as a bare "unsupported operand type(s) for +: 'NoneType' and
    # 'float'" in before_save(), which points nowhere near the real cause. A `bench execute` run has
    # no user language, so set it here. (Cannot be fixed upstream: apps/frappe is never edited.)
    if not getattr(frappe.local, "lang", None):
        frappe.local.lang = frappe.db.get_default("lang") or "en"


def run_module(name):
    """Run exactly one seed module by name. Used by the staged wizard path.

    Assumes prepare() has already run in this process and that the demo company scope is set.
    """
    for module_name, fn in _module_table():
        if module_name != name:
            continue
        started = time.time()
        fn()
        frappe.db.commit()
        print("  [%s] %.2fs" % (name, time.time() - started))
        return True

    return False


def _publish(done, total, label):
    """Per-module progress for the client.

    Frappe's setup wizard only publishes `setup_task` ONCE PER STAGE — the publish call sits
    outside the task loop (frappe/desk/page/setup_wizard/setup_wizard.py:103-107). loomo
    contributed a single stage holding a single ~90s task, so the wizard's bar advanced to
    "Creating demo data" and then sat frozen for the whole seed. That is the entire mechanism
    behind "it waits a very long time": the work was not just slow, it was unobservable.

    So the seeder reports its own progress. `frappe.publish_progress` is used rather than a
    second `setup_task` event because emitting `setup_task` from here would fight frappe's own
    stage counter and move the bar backwards.
    """
    try:
        frappe.publish_progress(
            percent=(done * 100.0 / total) if total else 0,
            title="Creating demo data",
            description=label,
        )
    except Exception:
        # Progress is cosmetic. A missing socketio/redis must never abort a seed run.
        pass


def run(module=None, country="VN", skip=None):
    """
    Main entry point for Loomo Demo Data Seeder.
    Usage:
        bench --site <site> execute loomo.setup.seed.runner.run --kwargs '{"country": "US"}'

    `skip` drops named modules. Measured per-module on a fresh JP site:
    company_balance 49.8s of 81.7s (61%) and gap_fill 12.7s (15%) — together 76% of
    the runtime, both looping every company in scope. Skipping those two is how the
    "quick" demo scale approaches ERPNext's own demo-data speed.

    NOT whitelisted. This writes thousands of documents across a site, so it must
    not be reachable over HTTP by any logged-in user. It used to carry a bare
    @frappe.whitelist() with no permission guard. The supported entry points are
    this function via `bench execute`, the setup-wizard stage
    (loomo.setup.setup_wizard.get_setup_stages), and loomo.setup.demo.create_demo_data —
    the last of which is whitelisted but gated on frappe.only_for("System Manager")
    and scoped so it cannot write into the site's real company.
    """
    country_code = str(country or "VN").upper()
    start_time = time.time()

    # Single prologue, shared with the staged wizard path (loomo.setup.demo.begin_demo_data). Keeping
    # two copies is how the two entry points drift, and this package has already paid for that
    # once — see the note on missing_data._run_steps.
    prepare(country_code)

    print("\n==================================================================")
    print(f" 🚀 LOOMO DEMO DATASET GENERATOR - COUNTRY: [{country_code}]")
    print("==================================================================\n")

    skipped = {str(s).strip().lower() for s in (skip or [])}
    # Order is a dependency order, not a preference:
    #   * extras_quality_assets before missing_data — it creates the Vehicles, Quality
    #     Inspection Parameter Groups and Asset Shift Factors that missing_data consumes.
    #     missing_data._vehicle() reuses an existing Vehicle, so running it first is what
    #     gets the Delivery Trip a fully-specified vehicle instead of a minimal stand-in.
    #   * extras_stock before missing_data — its Address cap of 3 is deliberately under
    #     missing_data's `count("Address") < 6` guard, so that guard still fires.
    #   * extras_banking MUST come after company_balance, not before. company_balance is what
    #     creates the per-company Bank Accounts and the bulk of the Sales/Purchase Invoices,
    #     and extras_banking reads both — Bank Transaction takes its currency from the Account
    #     linked to a Bank Account, and Payment Request / Dunning / Invoice Discounting all
    #     need open invoices. Run earlier and those seeders find nothing and log skips.
    #     This is safe for balances: of the eleven banking doctypes only Payment Order and
    #     Dunning are submitted with any accounting meaning, and neither writes GL entries
    #     (Dunning has no on_submit at all).
    #   * extras_crm anywhere after commercial — Contracts/Appointments/Email Campaigns write
    #     no GL, but Contract's Dynamic Link wants real submitted documents to point at.
    #   * missing_data runs TWICE, by design. Its provider half (Branch, Employee Group,
    #     Quality Inspection Parameters, POS Profile) has to precede gap_fill, while three of
    #     its steps consume Assets and submitted invoices that only exist after
    #     company_balance. See the comment above missing_data.EARLY_STEPS — those steps were
    #     guarded on "does an Asset exist", so at #9 they skipped in silence and ten doctypes
    #     stayed empty with no error anywhere in the run summary.
    #
    # Entries are (name, callable), not (name, module): "missing_late" is a second entry point
    # into an existing module rather than a module of its own. Lives in _module_table() so the
    # setup wizard can turn each entry into its OWN stage — frappe reports progress once per
    # stage, so the granularity of that list is the granularity of the wizard's progress bar.
    modules = _module_table()

    # Per-module elapsed time is printed unconditionally. The only timings this package had were
    # recorded by hand into REWRITE_PLAN.md once, against one country, and were already stale;
    # a run that reports its own profile is how "which module is slow" stops being folklore.
    selected = [
        (name, fn)
        for name, fn in modules
        if not (module and module != name) and name not in skipped
    ]
    timings = []
    for name, _fn in modules:
        if name in skipped:
            print(f"  [skip] {name}")

    try:
        for index, (name, fn) in enumerate(selected):
            _publish(index, len(selected), name)
            started = time.time()
            fn()
            timings.append((round(time.time() - started, 2), name))

        _publish(len(selected), len(selected), "done")
        frappe.db.commit()

    except Exception as e:
        frappe.db.rollback()
        print(f"\n❌ SEEDING INTERRUPTED WITH ERROR: {e}\n")
        raise e

    elapsed = round(time.time() - start_time, 2)

    print("\n==================================================================")
    print(" 🎉 SEEDING COMPLETED SUCCESSFULLY!")
    print(f" ⏱️  Time Elapsed: {elapsed} seconds")
    print("------------------------------------------------------------------")
    print(f"   - Created New Records : {base.stats.created}")
    print(f"   - Already Existing    : {base.stats.existing}")
    print(f"   - Failed / Skipped    : {base.stats.failed}")
    print("------------------------------------------------------------------")
    print("   Slowest modules:")
    for seconds, name in sorted(timings, reverse=True)[:6]:
        share = (seconds / elapsed * 100) if elapsed else 0
        print(f"     {name:<18} {seconds:>7.2f}s  ({share:.0f}%)")
    print("==================================================================\n")

    report_failures()

    if base.stats.failed > 0:
        print("⚠️ Failures / Warnings Detail:")
        for item in base.stats.details:
            if item["status"] == "failed":
                print(f"  • [{item['doctype']}] {item['name']}: {item['message']}")
        print()
