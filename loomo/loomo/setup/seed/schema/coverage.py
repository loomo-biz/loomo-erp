"""Measure demo-data coverage against the reference site, with every gap accounted for.

    bench --site <site> execute loomo.setup.seed.schema.coverage.report

Why this exists: the seed's run summary can say "0 failed" while ten DocTypes are empty,
because a seeder that finds no data to work with logs a skip — or nothing at all — rather
than an error. That is how "the data is missing a lot but there are no errors" happens. The
run summary reports what was ATTEMPTED; this reports what EXISTS.

Every DocType the reference has data in must end up in exactly one bucket:

    covered      has rows here too
    gap          reference has rows, this site does not, and that is a defect
    skipped      deliberately not seeded, with the reason recorded below
    absent       the DocType does not exist here (its app is not installed)

An unexplained gap is a bug. A skip without a reason is not allowed — that is the whole
point, so `SKIP` maps to a string and nothing else.
"""

import frappe

from loomo.setup.seed.schema import registry

# --- deliberately not seeded -------------------------------------------------------------
#
# These accumulate from USING a site, not from seeding one. Fabricating them would make the
# demo lie about its own history: a Route History implies someone navigated, an Access Log
# implies someone logged in. The reference site has thousands of these purely because it has
# been used for weeks.
BYPRODUCT = (
    "Scheduled Job Log", "Route History", "Webhook Request Log", "Activity Log",
    "Access Log", "View Log", "Document Share Key", "Dashboard Settings",
    "Desktop Layout", "Tag", "Tag Link", "Custom Role", "Energy Point Log",
    "Notification Settings", "Prepared Report", "Error Log", "Version",
    "Comment", "Communication", "File", "Deleted Document", "Submission Queue",
)

# Seeding these would attempt real outbound mail or need real SMTP credentials.
UNSAFE_TO_SEED = ("Email Account", "Email Digest", "Email Queue", "Email Unsubscribe",
                  "Newsletter", "Notification Log")

SKIP = {}
for _dt in BYPRODUCT:
    SKIP[_dt] = "usage byproduct — accumulates from real use, not from seeding"
for _dt in UNSAFE_TO_SEED:
    SKIP[_dt] = "would send real email or needs real SMTP credentials"
SKIP["Payment Gateway Account"] = (
    "needs the `payments` app, which is not installed on the demo site"
)

# Suppressed on the WIZARD path only, by demo.setup_demo_data -> base.set_max_dimensions(0).
# Each Accounting Dimension enqueues Custom Field creation across 52 doctypes and publishes a
# "Creating Dimensions..." progress modal; at the seed's full set that is ~570 schema
# operations still running minutes after the wizard reports success, with a modal covering the
# Desk. Measured: skipping them yields MORE demo data than a partial set, because partial
# dimensions create Accounting Dimension Filters that then reject the seed's own transactions.
# A standalone `runner.run` does populate them.
WIZARD_ONLY_SKIP = {
    "Accounting Dimension": "suppressed on the wizard path — see base.MAX_DIMENSIONS",
    "Accounting Dimension Filter": "depends on Accounting Dimension, suppressed with it",
    "Inventory Dimension": "suppressed on the wizard path — see base.MAX_DIMENSIONS",
}


def classify_site(site_counts=None):
    """-> {'covered': [...], 'gap': [...], 'skipped': [...], 'absent': [...]}

    Each entry is (doctype, module, reference_count, current_count).
    """
    buckets = {"covered": [], "gap": [], "skipped": [], "absent": []}

    for name, d in registry.real_doctypes().items():
        ref = d.get("record_count") or 0
        if ref <= 0:
            continue

        try:
            exists = frappe.db.table_exists(name)
        except Exception:
            exists = False
        if not exists:
            buckets["absent"].append((name, d.get("module"), ref, None))
            continue

        cur = frappe.db.count(name)
        row = (name, d.get("module"), ref, cur)
        # On a site whose wizard ran, the dimension doctypes were suppressed on purpose; on a
        # standalone run they were not, so an empty one there IS a defect.
        wizard_ran = frappe.db.get_single_value("System Settings", "setup_complete")
        if name in WIZARD_ONLY_SKIP and wizard_ran and not cur:
            buckets["skipped"].append(row)
        elif name in SKIP:
            buckets["skipped"].append(row)
        elif cur > 0:
            buckets["covered"].append(row)
        else:
            buckets["gap"].append(row)

    return buckets


def report():
    """Print the ledger. Non-zero `gap` is the number that matters."""
    b = classify_site()
    total = sum(len(v) for v in b.values())

    print("\n==================================================================")
    print(" LOOMO DEMO DATA COVERAGE")
    print(" reference: %s" % registry.meta_source())
    print("==================================================================")
    print("  DocTypes with data on the reference : %d" % total)
    print("  covered here                        : %d" % len(b["covered"]))
    print("  deliberately skipped                : %d" % len(b["skipped"]))
    print("  DocType absent (app not installed)  : %d" % len(b["absent"]))
    print("  UNEXPLAINED GAPS                    : %d" % len(b["gap"]))
    print("------------------------------------------------------------------")

    if b["gap"]:
        print("\n  Unexplained gaps — each of these is a defect, not a decision:")
        for name, mod, ref, _cur in sorted(b["gap"], key=lambda r: (-r[2], r[0])):
            print("    %-38s %-14s reference=%d" % (name, mod, ref))

    if b["absent"]:
        print("\n  Absent DocTypes:")
        for name, mod, ref, _ in sorted(b["absent"]):
            print("    %-38s %-14s reference=%d  (%s)" % (name, mod, ref, SKIP.get(name, "?")))

    # A covered-but-far-thinner DocType is worth seeing: it is not a gap, but it is where the
    # demo will look sparse next to the reference.
    thin = [r for r in b["covered"] if r[3] < max(2, r[2] // 5)]
    if thin:
        print("\n  Covered but under a fifth of the reference volume:")
        for name, mod, ref, cur in sorted(thin, key=lambda r: (r[3] - r[2]))[:25]:
            print("    %-38s %6d here vs %6d reference" % (name, cur, ref))

    print("==================================================================\n")
    return {k: len(v) for k, v in b.items()}
