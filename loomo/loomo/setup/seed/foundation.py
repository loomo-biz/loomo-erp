import frappe
from frappe.utils import getdate, nowdate

from loomo.setup.seed.base import (
    exists,
    safe_create,
    stats,
    load_csv,
    get_country_config,
    get_demo_companies,
    get_primary_demo_company,
)

def seed_companies():
    """Create EVERY demo company here, at module 1 — both CSVs, not just companies.csv.

    The extra companies used to be created by gap_fill, which is module 10. Four modules that
    run before it loop over the demo companies to spread data across them
    (stock_and_manufacturing, extras_quality_assets, extras_stock, and this one), so they only
    ever saw HALF the companies and produced half the rows. That is why Material Request came
    out at 4 against the reference site's 15 even at `full` scale: one request per company,
    but only four companies existed when that seeder ran.
    
    demo.get_demo_company_names() already reads both files to build the demo scope, so
    creating both here is also what makes the code and the scope agree — previously the scope
    listed 8 companies while only 4 existed for most of the run.
    """
    companies = load_csv("companies.csv")
    for extra in load_csv("additional_companies.csv"):
        if extra.get("company_name") not in [c.get("company_name") for c in companies]:
            companies.append(extra)

    for c in companies:
        if not exists("Company", c["company_name"]):
            safe_create({"doctype": "Company", **c})
        else:
            stats.log("Company", c["company_name"], "existing")

def seed_fiscal_years():
    """Create calendar fiscal years around the current one.

    Two things this deliberately does NOT do:

    - It does not hardcode a year range. The old `range(2010, 2027)` produced no
      Fiscal Year at all from Jan 2027 onward, which silently breaks every later
      module that looks one up.
    - It does not create a year that would overlap an existing one. ERPNext's
      Fiscal Year.validate_overlap() throws when two years overlap and neither is
      restricted to specific companies, which is exactly what happens on a site
      the setup wizard just created with a NON-calendar fiscal year (e.g. Apr-Mar).
      Before, that raised on every insert and got swallowed into a "failed" stat,
      leaving the seed running on inconsistent year values.
    """
    current_year = getdate(nowdate()).year
    existing_ranges = [
        (fy.year_start_date, fy.year_end_date)
        for fy in frappe.get_all("Fiscal Year", fields=["year_start_date", "year_end_date"])
    ]

    for y in range(current_year - 15, current_year + 2):
        name = str(y)
        if exists("Fiscal Year", name):
            stats.log("Fiscal Year", name, "existing")
            continue

        start, end = getdate(f"{y}-01-01"), getdate(f"{y}-12-31")
        if any(start <= other_end and other_start <= end for other_start, other_end in existing_ranges):
            stats.log("Fiscal Year", name, "existing", "Overlaps an existing fiscal year — skipped")
            continue

        if safe_create({
            "doctype": "Fiscal Year",
            "year": name,
            "year_start_date": f"{y}-01-01",
            "year_end_date": f"{y}-12-31"
        }):
            existing_ranges.append((start, end))

def seed_groups_and_territories():
    for row in load_csv("groups_and_territories.csv"):
        doctype, name = row["doctype"], row["name"]
        if not exists(doctype, name):
            safe_create({"doctype": doctype, doctype.lower().replace(" ", "_") + "_name": name, "is_group": 0})
        else:
            stats.log(doctype, name, "existing")

def seed_warehouses_and_costs():
    companies = get_demo_companies(fields=["name", "abbr"])
    warehouse_types = [row["warehouse_name"] for row in load_csv("warehouse_types.csv")]
    modes_of_payment = load_csv("modes_of_payment.csv")

    for comp in companies:
        name = comp["name"]
        abbr = comp["abbr"]

        # Warehouses
        for wh in warehouse_types:
            wh_name = f"{wh} - {abbr}"
            if not exists("Warehouse", wh_name):
                safe_create({
                    "doctype": "Warehouse",
                    "warehouse_name": wh,
                    "company": name,
                    "is_group": 0
                })
            else:
                stats.log("Warehouse", wh_name, "existing")

        # Modes of Payment
        for mop in modes_of_payment:
            if not exists("Mode of Payment", mop["mode_of_payment"]):
                safe_create({"doctype": "Mode of Payment", **mop})
            else:
                stats.log("Mode of Payment", mop["mode_of_payment"], "existing")

def seed_taxes_and_payment_terms():
    company = get_primary_demo_company()

    # Tax Categories
    for row in load_csv("tax_categories.csv"):
        if not exists("Tax Category", row["title"]):
            safe_create({"doctype": "Tax Category", **row})

    # Payment Terms
    for pt in load_csv("payment_terms.csv"):
        if not exists("Payment Term", pt["payment_term_name"]):
            safe_create({
                "doctype": "Payment Term",
                "payment_term_name": pt["payment_term_name"],
                "credit_days": int(pt["credit_days"]),
                "invoice_portion": int(pt["invoice_portion"]),
            })

    # Payment Terms Template
    if not exists("Payment Terms Template", "Standard 30 Days Credit"):
        safe_create({
            "doctype": "Payment Terms Template",
            "template_name": "Standard 30 Days Credit",
            "terms": [{
                "payment_term": "Net 30 Days",
                "invoice_portion": 100,
                "credit_days": 30
            }]
        })

    # Banks & Bank Accounts
    banks = [row["bank_name"] for row in load_csv("banks.csv")]
    for b in banks:
        if not exists("Bank", b):
            safe_create({"doctype": "Bank", "bank_name": b})

    # The operating bank account follows the selected country — a US or JP demo
    # must not end up with a Vietcombank account, which is what the previous
    # hardcoded "VCB Main Account" / bank "Vietcombank" produced for every region.
    cfg = get_country_config()
    if company and not exists("Bank Account", {"company": company, "account_name": cfg["bank_account_name"]}):
        account = frappe.get_value("Account", {"company": company, "account_type": "Bank", "is_group": 0}, "name")
        safe_create({
            "doctype": "Bank Account",
            "account_name": cfg["bank_account_name"],
            "bank": cfg["primary_bank"],
            "company": company,
            "account": account,
            "bank_account_no": cfg["bank_account_no"]
        })

def seed_terms_brands_and_exchange_rates():
    # Brands
    for row in load_csv("brands.csv"):
        if not exists("Brand", row["brand"]):
            safe_create({"doctype": "Brand", **row})

    # Terms and Conditions
    for tc in load_csv("terms_and_conditions.csv"):
        if not exists("Terms and Conditions", tc["title"]):
            safe_create({"doctype": "Terms and Conditions", **tc})

    # Currency Exchange — rates follow the selected country's base currency
    # instead of always seeding USD->VND.
    for from_currency, to_currency, rate in get_country_config()["exchange_rates"]:
        if exists("Currency Exchange", {
            "from_currency": from_currency,
            "to_currency": to_currency,
            "date": nowdate(),
        }):
            continue

        safe_create({
            "doctype": "Currency Exchange",
            "from_currency": from_currency,
            "to_currency": to_currency,
            "date": nowdate(),
            "exchange_rate": rate,
            "for_buying": 1,
            "for_selling": 1
        })

def run():
    print("  [01/06] Seeding Foundation, Taxes, Payment Terms, Brands & Currency Exchange...")
    seed_companies()
    seed_fiscal_years()
    seed_groups_and_territories()
    seed_warehouses_and_costs()
    seed_taxes_and_payment_terms()
    seed_terms_brands_and_exchange_rates()
