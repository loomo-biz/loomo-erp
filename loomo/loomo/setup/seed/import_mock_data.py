"""Import mock_data.json, resolving its link placeholders against real records.

    bench --site <site> execute loomo.setup.seed.import_mock_data.execute

## Why this is not a plain json -> db_insert loop

The previous version called `doc.db_insert()`, which writes the row straight to the table and
skips naming, validation, child-table handling and every controller hook. That produces rows that
LOOK present in a list view but are structurally invalid: no GL entries behind an invoice, no
Stock Ledger Entry behind a receipt, links pointing at nothing. It also swallowed every exception
(the failure print was commented out), so a run that inserted nothing still reported success —
the same "0 failed while the data is missing" pattern the whole seed package has been fighting.

So this uses a real `insert()`, and it reports what failed.

## Link resolution is the whole point

`generate_mock_data.py` cannot know the name of a record that does not exist yet — "Song Hong
Trading JSC" only comes into being when the seeder runs. It therefore emits

    {"__link__": "Customer"}

and this module swaps that for an actual Customer at import time. A record whose mandatory link
cannot be resolved is SKIPPED, not inserted with a dangling reference: the old file's 50,118
"REF-95618" values are exactly what happens otherwise.
"""

import json
import os

import frappe

from loomo.setup.seed.base import get_demo_companies
from loomo.setup.seed.generate_mock_data import DATE_KEY, LINK_KEY

# Cache so a 200-record import does not run one query per link field.
_link_cache = {}


# --- field-aware resolution, borrowed from the hand-written seeders -----------------------
#
# The schema says `debit_to` is a Link to Account. It does NOT say it must be a RECEIVABLE
# account belonging to this document's company — and that gap is why every generated Sales
# Invoice failed while Quotation and Delivery Note (which need no accounts) went through.
#
# company_balance.py already solved this, correctly, and its helpers are reused verbatim rather
# than reimplemented. Two copies of "which account does a Sales Invoice debit?" would drift, and
# this package has paid for that kind of drift repeatedly.
#
# fieldname -> callable(company) returning a real, company-owned record.
def _field_resolvers():
    from loomo.setup.seed import company_balance as cb

    def account_of_type(*types):
        def resolve(company):
            for account_type in types:
                found = cb._acc(company, account_type)
                if found:
                    return found
            return None
        return resolve

    return {
        # Party control accounts — the ones that made invoices unbuildable.
        "debit_to": account_of_type("Receivable"),
        "credit_to": account_of_type("Payable"),
        "income_account": account_of_type("Income Account", "Sales"),
        "expense_account": account_of_type("Cost of Goods Sold", "Expense Account"),
        # Payment Entry's non-party side MUST be Cash/Bank — _any_acc() returns Debtors, and a
        # Pay entry against a Receivable then demands a Customer. 0 of 40 could submit.
        "paid_from": cb._cash_acc,
        "paid_to": cb._cash_acc,
        "cost_center": cb._cc,
        # DELIBERATELY NOT MAPPED, after measuring: a broader map made things worse, not better.
        # Adding "account" -> _cash_acc and every warehouse variant took inserts from 897 down to
        # 666 and failures from 454 up to 685, because those fieldnames appear on DocTypes where
        # a cash account or a stock warehouse is the wrong answer — the generic schema resolver
        # was already picking better values. Only fields whose meaning is unambiguous across
        # every DocType that has them belong here.
    }


_resolvers = {}


def _company_scoped(target_doctype):
    """Does `target_doctype` carry a `company` field? Answered from the schema."""
    from loomo.setup.seed.schema import registry

    try:
        return registry.is_company_scoped(target_doctype)
    except Exception:
        return False


def _resolve_link(target_doctype, index, company=None):
    """An existing record of `target_doctype`, scoped to `company` where that applies."""
    if target_doctype == "Company":
        # NEVER the user's real company. A blank company field does not mean "all companies" —
        # frappe fills in the session default, which is how a demo Tax Rule ended up attached to
        # the real company pointing at a demo tax template.
        names = get_demo_companies(pluck="name")
        return names[index % len(names)] if names else None

    # THE company filter is what makes transactions possible at all. Without it the resolver
    # returns the first Account/Warehouse/Cost Center on the site — belonging to some other
    # company — and the controller rejects the document with
    #   "Account VAT - SHT does not belong to company Can Tho AgriTrade"
    #   "Warehouse Raw Materials - KCE does not belong to Company Loomo Japan KK"
    # Both were observed on real runs. A Sales Invoice needs its debit_to, income_account,
    # cost_center and warehouse ALL to belong to its own company.
    scope = company if (company and _company_scoped(target_doctype)) else None
    cache_key = (target_doctype, scope)

    if cache_key not in _link_cache:
        try:
            if not frappe.db.table_exists(target_doctype):
                _link_cache[cache_key] = []
            else:
                filters = {"company": scope} if scope else {}
                _link_cache[cache_key] = frappe.get_all(
                    target_doctype, filters=filters, pluck="name", limit=50
                )
        except Exception:
            _link_cache[cache_key] = []

    rows = _link_cache[cache_key]
    if not rows and scope:
        # Nothing in this company — fall back to unscoped rather than dropping the record, but
        # only for DocTypes where that cannot cross companies (the scoped lookup already failed).
        return _resolve_link(target_doctype, index, company=None)

    return rows[index % len(rows)] if rows else None


def _materialise(record, index, company=None):
    """Replace every {"__link__": ...} with a real name, recursing into child rows.

    Returns None if a mandatory link cannot resolve — the generator only emits reqd fields, so a
    record missing one would fail validation anyway. Dropping it beats inserting a dangling
    reference; the old file's 50,118 "REF-95618" values are what happens otherwise.
    """
    # Resolve `company` FIRST so every other link in the record can be filtered by it. Order
    # matters: a dict preserves insertion order, but `company` is not always the first key.
    if company is None:
        raw_company = record.get("company")
        if isinstance(raw_company, dict) and LINK_KEY in raw_company:
            company = _resolve_link(raw_company[LINK_KEY], index)
        elif isinstance(raw_company, str):
            company = raw_company

    if not _resolvers:
        _resolvers.update(_field_resolvers())

    out = {}
    for field, value in record.items():
        if isinstance(value, dict) and DATE_KEY in value:
            # Resolve relative to TODAY, so the file never goes stale.
            when = frappe.utils.add_days(frappe.utils.nowdate(), value[DATE_KEY])
            out[field] = ("%s 09:00:00" % when) if value.get("t") == "Datetime" else when
        elif isinstance(value, dict) and LINK_KEY in value:
            # Field-aware resolution FIRST. The schema knows the target DocType; only these
            # helpers know which record of that DocType the controller will accept.
            resolved = None
            resolver = _resolvers.get(field)
            if resolver and company:
                try:
                    resolved = resolver(company)
                except Exception:
                    resolved = None
            if not resolved:
                resolved = _resolve_link(value[LINK_KEY], index, company)
            if not resolved:
                return None
            out[field] = resolved
        elif isinstance(value, list):
            # Child rows inherit the parent's company — that is the whole point of resolving it
            # up front.
            rows = []
            for offset, child in enumerate(value):
                if not isinstance(child, dict):
                    continue
                built = _materialise(child, index + offset, company)
                if built is None:
                    return None
                rows.append(built)
            out[field] = rows
        else:
            out[field] = value
    return out


def execute(country="VN"):
    """Import the per-country file, e.g. mock_data_VN.json.

    One file per country rather than one shared file: currency amounts are pre-converted from the
    VND baseline (a raw 1,000,000 reads as $1M in a US demo), and cities/person names/phone
    formats are localised. The country codes match base.SUPPORTED_COUNTRIES and data/<CC>/.
    """
    country = str(country or "VN").upper()
    # os.path.dirname(__file__), NOT frappe.get_app_path(): get_app_path runs every path segment
    # through scrub(), which LOWERCASES it — so "mock_data_VN.json" was looked up as
    # "mock_data_vn.json" and never found, on every country.
    here = os.path.dirname(os.path.abspath(__file__))
    file_path = os.path.join(here, "mock_data_%s.json" % country)
    if not os.path.exists(file_path):
        # Fall back to the legacy single-file name so an older checkout still imports.
        legacy = os.path.join(here, "mock_data.json")
        if os.path.exists(legacy):
            file_path = legacy
        else:
            print("%s not found: run `python3 generate_mock_data.py` first." % file_path)
            return

    with open(file_path, encoding="utf-8") as fh:
        mock_data = json.load(fh)

    _link_cache.clear()
    inserted = skipped_unresolved = failed = 0
    failures = {}

    for doctype, records in mock_data.items():
        if not frappe.db.exists("DocType", doctype):
            continue
        try:
            if not frappe.db.table_exists(doctype):
                continue
        except Exception:
            continue

        try:
            submittable = bool(frappe.get_meta(doctype).is_submittable)
        except Exception:
            submittable = False

        for index, record in enumerate(records):
            payload = _materialise(record, index)
            if payload is None:
                skipped_unresolved += 1
                continue

            payload["doctype"] = doctype
            try:
                doc = frappe.get_doc(payload)
                # A REAL insert: naming, validation and controller hooks all run. Anything that
                # cannot survive that is not data we want in the demo.
                doc.insert(ignore_permissions=True, ignore_if_duplicate=True)
                if submittable:
                    # SUBMIT is what produces GL Entry and Stock Ledger Entry. They are never
                    # generated into the JSON — they are written by ERPNext from the voucher, so
                    # they always agree with it. A draft invoice posts nothing, which is exactly
                    # why 7 of 8 companies once had empty financial reports despite a healthy
                    # Sales Invoice row count.
                    doc.submit()
                # Commit per document so one bad record's rollback cannot discard the good ones
                # before it — rollback() is transaction-wide, not per-document.
                frappe.db.commit()
                inserted += 1
            except Exception as e:
                frappe.db.rollback()
                failed += 1
                failures.setdefault(doctype, str(e)[:140])

    print("\n" + "=" * 68)
    print(" IMPORT MOCK DATA")
    print("=" * 68)
    print("  Created                    : %d" % inserted)
    print("  Skipped (link not found)   : %d" % skipped_unresolved)
    print("  Failed                     : %d  (%d DocTypes)" % (failed, len(failures)))
    if failures:
        print("  ---- errors by DocType ----")
        for doctype, message in sorted(failures.items())[:25]:
            print("    [%s] %s" % (doctype, message))
    print("=" * 68 + "\n")
    verify(mock_data)
    return {"inserted": inserted, "skipped": skipped_unresolved, "failed": failed}


def audit(min_rows=5, worst=40):
    """Field-level fill audit across every DocType that has demo data.

        bench --site <site> execute loomo.setup.seed.import_mock_data.audit

    verify() answers "does this DocType have rows?". That is not the same question as "does it
    LOOK populated", and the difference is what a customer actually sees: Employee had 40 rows
    but only 5 with an email, so the list view showed a column of blanks.

    Patching that one field on sight would have been the wrong fix — it is one instance of a
    class. This sweeps every writable field of every populated DocType and reports the fill rate,
    so the whole class is visible at once and can be fixed deliberately instead of accidentally.

    Read-only and layout fields are excluded (the controller owns those), as are fields behind
    depends_on, which are legitimately empty when their condition is false.
    """
    from loomo.setup.seed.schema import registry

    skip_types = {
        "Section Break", "Column Break", "Tab Break", "HTML", "Button", "Heading", "Fold",
        "Image", "Icon", "Table", "Table MultiSelect", "Attach", "Attach Image", "Signature",
        "Geolocation", "Barcode", "Password", "Read Only",
        # A Check field holding 0 is SET, not empty — `is_cancelled = 0` is the correct value for
        # every live row. Counting those as gaps put `disabled`, `is_cancelled` and `seen` at the
        # top of the first run and buried the real findings.
        "Check",
    }

    # Business DocTypes only. The first run was dominated by DocType/Report/Property Setter
    # (framework internals) and GL Entry / Stock Ledger Entry / Payment Ledger Entry (written by
    # the controller, so their empty optional columns are correct). Reusing the generator's DENY
    # keeps "what counts as demo data" defined in exactly one place.
    from loomo.setup.seed.generate_mock_data import DENY

    findings = []
    scanned = 0
    for doctype in sorted(registry.real_doctypes()):
        if doctype in DENY:
            continue
        try:
            if not frappe.db.table_exists(doctype):
                continue
            total = frappe.db.count(doctype)
        except Exception:
            continue
        if total < min_rows:
            continue

        fields = [
            f for f in (registry.get(doctype) or {}).get("fields") or []
            if f.get("fieldname")
            and not f.get("read_only")
            and not f.get("depends_on")
            and f.get("fieldtype") not in skip_types
        ]
        if not fields:
            continue
        scanned += 1

        for field in fields:
            fieldname = field["fieldname"]
            try:
                filled = frappe.db.count(doctype, {fieldname: ["is", "set"]})
            except Exception:
                continue
            pct = 100 * filled // total
            # Only mandatory-ish or business-meaningful emptiness is interesting; a wholly empty
            # optional field on a DocType nobody looks at is noise.
            if filled == 0:
                findings.append((pct, doctype, fieldname, filled, total, field.get("reqd")))

    findings.sort(key=lambda r: (-r[4], r[1], r[2]))

    print("\n" + "=" * 74)
    print(" FIELD FILL AUDIT   (DocTypes with >= %d rows)" % min_rows)
    print("=" * 74)
    print("  DocTypes scanned         : %d" % scanned)
    print("  Fields completely EMPTY  : %d" % len(findings))
    print("  ---- worst, by row count ----")
    print("  %-30s %-28s %8s" % ("DocType", "field", "rows"))
    for _pct, doctype, fieldname, _filled, total, reqd in findings[:worst]:
        print("  %-30s %-28s %8d%s" % (doctype, fieldname, total, "  (reqd!)" if reqd else ""))
    print("=" * 74 + "\n")
    return findings


def verify(mock_data=None, country="VN"):
    """Compare what the file promised against what the site actually has.

    Run counts, not intentions. This package's recurring failure mode is a seeder reporting
    "0 failed" while DocTypes sit empty — the run summary reports what was ATTEMPTED, this
    reports what EXISTS. Anything the file contains but the database does not is a real gap.
    """
    from loomo.setup.seed.schema import registry

    if mock_data is None:
        here = os.path.dirname(os.path.abspath(__file__))
        path = os.path.join(here, "mock_data_%s.json" % str(country).upper())
        with open(path, encoding="utf-8") as fh:
            mock_data = json.load(fh)

    empty, thin, ok = [], [], 0
    for doctype, records in mock_data.items():
        try:
            if not frappe.db.table_exists(doctype):
                continue
            current = frappe.db.count(doctype)
        except Exception:
            continue
        promised = len(records)
        if current == 0:
            empty.append((doctype, promised))
        elif current < promised:
            thin.append((doctype, current, promised))
        else:
            ok += 1

    print("=" * 68)
    print(" VERIFY vs SCHEMA   (reference: %s)" % registry.meta_source())
    print("=" * 68)
    print("  DocTypes in the file          : %d" % len(mock_data))
    print("  At or above the promised count: %d" % ok)
    print("  Has data but too few          : %d" % len(thin))
    print("  EMPTY (in file, not in DB)     : %d" % len(empty))
    if empty:
        print("  ---- empty ----")
        for doctype, promised in sorted(empty)[:25]:
            print("    %-42s promised %d, got 0" % (doctype, promised))
    print("=" * 68 + "\n")
    return {"ok": ok, "thin": len(thin), "empty": len(empty)}
