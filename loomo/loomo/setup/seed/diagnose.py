"""One command that answers "why is the demo data wrong?".

    bench --site <site> execute loomo.setup.seed.diagnose.run

    or from the browser, logged in as System Manager:
    /api/method/loomo.setup.seed.diagnose.run

## Why this exists

Diagnosing a bad seed run took a full day once, and every wrong turn came from looking in a place
that could not hold the answer:

  * the wizard said "success"          -> it reports what was ATTEMPTED, not what exists
  * `demo_status` said "done"          -> only means the final stage ran
  * the frappe Error Log was EMPTY     -> safe_create() recorded failures in base.stats and only
                                          printed them to stdout, which on the wizard path goes to
                                          the web process log that nobody reads
  * `bench list-apps` showed all apps  -> it reads DB rows, it does not check that assets are served

The real cause was a single missing column (`tabContact.is_billing_contact`, because `bench
migrate` had not run) which killed all 8 party-facing DocTypes and, with them, every GL Entry.

So this checks the four independent layers that each fail silently, in the order a problem
actually propagates: environment -> assets -> what was recorded -> what exists.
"""

import os

import frappe


def _line(label, value, ok=None):
    mark = "" if ok is None else ("  OK" if ok else "  <-- PROBLEM")
    return "  %-34s %s%s" % (label, value, mark)


def collect():
    """Structured result, so the UI can render it and the CLI can print it."""
    from loomo.setup import demo
    from loomo.setup.seed import runner

    out = {"environment": [], "assets": [], "recorded": [], "actual": [], "verdict": []}

    # --- 1. Environment: the layer that produces a silently-empty dataset -----------------
    try:
        runner.preflight()
        out["environment"].append(("preflight", "PASS", True))
    except runner.PreflightError as exc:
        for problem in str(exc).split("\n")[1:]:
            if problem.strip():
                out["environment"].append(("preflight", problem.strip(" -"), False))
    except Exception as exc:
        out["environment"].append(("preflight", "could not run: %s" % str(exc)[:90], False))

    # --- 2. Assets: bench list-apps cannot see this ---------------------------------------
    # A missing symlink means loomo's setup_wizard.js returns 404, so erpnext's own demo
    # checkbox is never removed and the user ticks the WRONG one — the wizard then runs
    # erpnext's demo, not loomo's, and loomo's stage never fires.
    assets = os.path.join(frappe.local.sites_path, "assets", "loomo")
    js = os.path.join(assets, "js", "setup_wizard.js")
    out["assets"].append(("symlink sites/assets/loomo", "present" if os.path.exists(assets) else "MISSING — run `bench build --app loomo`", os.path.exists(assets)))
    out["assets"].append(("setup_wizard.js (demo checkbox)", "present" if os.path.exists(js) else "MISSING", os.path.exists(js)))
    out["assets"].append(("loomo in installed apps", "present" if "loomo" in frappe.get_installed_apps() else "MISSING", "loomo" in frappe.get_installed_apps()))

    # --- 3. What the run RECORDED --------------------------------------------------------
    status = demo.get_demo_status()
    companies = demo.get_demo_companies()
    out["recorded"].append(("demo_status", status or "(never run)", bool(status)))
    out["recorded"].append(("demo companies recorded", str(len(companies)), bool(companies)))

    errors = frappe.get_all(
        "Error Log",
        filters={"method": ["like", "%Loomo%"]},
        fields=["method", "creation"],
        order_by="creation desc",
        limit=5,
    )
    out["recorded"].append(("Loomo Error Log", "%d records" % len(errors), True))
    for e in errors:
        out["recorded"].append(("  %s" % str(e.creation)[:19], (e.method or "")[:70], None))

    # --- 4. What ACTUALLY exists — the only layer that cannot lie ------------------------
    # Transactions first: they are what a demo is judged on, and what dies when the schema is
    # out of sync. Masters surviving while transactions are zero is the signature of that bug.
    for doctype in ("Company", "Customer", "Item", "Sales Order", "Sales Invoice",
                    "Delivery Note", "Payment Entry", "GL Entry", "Stock Ledger Entry"):
        try:
            if not frappe.db.table_exists(doctype):
                out["actual"].append((doctype, "table does not exist", False))
                continue
            count = frappe.db.count(doctype)
            out["actual"].append((doctype, str(count), count > 0))
        except Exception as exc:
            out["actual"].append((doctype, "error: %s" % str(exc)[:60], False))

    # --- Verdict --------------------------------------------------------------------------
    env_bad = [p for _, p, ok in out["environment"] if ok is False]
    asset_bad = [p for _, p, ok in out["assets"] if ok is False]
    gl = dict((d, v) for d, v, _ in out["actual"]).get("GL Entry", "0")

    if env_bad:
        out["verdict"].append("ENVIRONMENT not ready. Fix the items above first, or the seed fails silently.")
    elif asset_bad:
        out["verdict"].append("ASSET missing. Loomo's demo checkbox does not show in the wizard; users will tick ERPNext's instead.")
    elif not companies:
        out["verdict"].append("The seed has never run, or it ran without creating any company.")
    elif gl in ("0", "table does not exist"):
        out["verdict"].append(
            "Companies exist but GL Entry = 0: documents could not be submitted. "
            "See the Error Log above. SQL error 1054 means the schema is out of sync: run `bench migrate`."
        )
    else:
        out["verdict"].append("No problem found. If the UI is still empty, check the selected company and User Permissions.")

    return out


@frappe.whitelist()
def run():
    """Print the report and return it. Whitelisted so the UI can call it too."""
    frappe.only_for("System Manager")

    out = collect()
    titles = {
        "environment": "1. ENVIRONMENT  (the layer that gives an empty dataset reported as success)",
        "assets": "2. ASSETS  (bench list-apps cannot see this layer)",
        "recorded": "3. WHAT THE RUN RECORDED  (a report of what was ATTEMPTED)",
        "actual": "4. WHAT ACTUALLY EXISTS  (the only layer that cannot lie)",
    }

    print("\n" + "=" * 72)
    print(" LOOMO DEMO DATA — DIAGNOSIS")
    print("=" * 72)
    for key in ("environment", "assets", "recorded", "actual"):
        print("\n" + titles[key])
        print("-" * 72)
        for label, value, ok in out[key]:
            print(_line(label, value, ok))
    print("\n" + "=" * 72)
    for v in out["verdict"]:
        print(" => " + v)
    print("=" * 72 + "\n")

    return out
