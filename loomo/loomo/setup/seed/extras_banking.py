"""
Loomo Extras — Banking / Treasury / Receivables Seeder

Rebuilds the eleven banking-side doctypes that ship with ERPNext but arrive
completely empty on a fresh install, so Accounting → Banking and the
receivables workflow read as configured rather than broken:

    Bank Account Type        master list behind Bank Account.account_type
    Bank Account Subtype     master list behind Bank Account.account_subtype
    Cheque Print Template    one per bank in the country's banks.csv
    Bank Transaction Rule    auto-classification rules for imported statements
    Bank Transaction         imported statement lines, submitted, unreconciled
    Bank Guarantee           against real Sales / Purchase Orders, submitted
    Payment Request          Inward vs Sales Invoices, Outward vs Purchase Invoices
    Payment Order            one per Outward Payment Request, submitted
    Invoice Discounting      drafts against real open Sales Invoices
    Dunning Type             per company, one flagged default
    Dunning                  submitted, against genuinely overdue payment schedules

Notes on the tricky ones — these are the rules that actually bite:

* Bank Transaction.validate_currency() compares the transaction currency with
  the *account currency of the Account linked to the Bank Account*, and throws
  if they differ. company_balance.py attaches whatever free Account it finds to
  a Bank Account (Debtors, Cash, Employee Advances …), so the currency is read
  off that Account rather than assumed to be the company default. If the linked
  Account carries no account_currency the field is left unset instead of
  guessed, because `currency != None` also throws.

* Bank Transaction Rule.rule_name IS the record name (autoname
  `field:rule_name`), so the rule set is site-unique and is created for the
  primary demo company only — a second company would collide on every name.
  `priority` is mandatory but BankTransactionRule.before_insert() assigns the
  next free number per company, and before_insert runs before _validate(), so
  it is deliberately NOT passed. classify_as drives extra mandatory fields:
  "Payment Entry" needs party_type + party + account, "Bank Entry" with a
  single account needs `account`. "Transfer" appears to need neither, but an
  empty Select falls back to its first option, so bank_entry_type becomes
  "Single Account" and validate() applies the account/company check to it too —
  every rule therefore gets an account belonging to its own company.

* Bank Guarantee.validate() requires a customer OR a supplier, and on_submit()
  additionally requires bank_guarantee_number, name_of_beneficiary and bank —
  none of which the JSON marks mandatory. The amount is taken from the
  referenced order's grand_total and therefore must NOT go through money():
  the order was created by an earlier seed phase and is already denominated in
  the demo currency. Only the CSV-supplied literals are VND baseline.

* Payment Request.validate_payment_request_amount() rejects a request whose
  amount exceeds the reference document's own open amount, and submitting an
  Inward request sends a real email unless mute_email is set. Requests are
  raised for 90% of the outstanding amount (a realistic part payment, and
  safely inside the ceiling) with mute_email=1. `naming_series` is mandatory
  and has no JSON default, so it is passed explicitly. Invoices are used as
  the reference rather than Orders on purpose: Sales/Purchase Order are the
  advance_payment_*_doctypes, so submitting against them would rewrite the
  order's advance payment status.

* Payment Order.update_payment_status() reads `payment_request` off each
  reference row (not reference_name) when payment_order_type is
  "Payment Request", so that column has to be populated or submit raises.
  Following ERPNext's own make_payment_order(), reference_doctype/name point at
  the INVOICE and payment_request carries the request.

* Invoice Discounting stays in draft: submitting it writes GL entries and flips
  the Sales Invoice to "Discounted"/is_discounted, which would silently rewrite
  data the rest of the seed owns. Its six mandatory Account links have no
  equivalent in a stock chart of accounts (there is no leaf Bank account — only
  the "Bank Accounts" group), so every account is resolved by
  root_type/account_type with a name hint and a fallback, never by name.

* Dunning.validate_same_currency() throws unless the dunning currency equals
  each referenced invoice's currency, so there is one Dunning per invoice.
  Overdue payments are restricted to payment schedules due in the last 180
  days: interest is outstanding * rate/100/365 * overdue_days, and the demo
  contains invoices with due dates years in the past that would otherwise
  produce a dunning amount larger than the invoice.

* Dunning Type carries unique=1 on `dunning_type`, so despite `company` being
  mandatory the value is unique SITE-WIDE and the CSV cannot be replayed per
  company — later companies die on IntegrityError 1062. One row per name,
  attached to the primary demo company, and exactly one is_default=1 because
  Sales Invoice.create_dunning() resolves the default with frappe.db.exists().
"""
import re

import frappe
from frappe.utils import add_days, flt, nowdate

from loomo.setup.seed import base
from loomo.setup.seed.base import (
    exists,
    get_country_config,
    get_demo_companies,
    get_primary_demo_company,
    load_csv,
    money,
    safe_create,
)

# Payment schedules older than this are ignored when building Dunnings, see
# module docstring.
MAX_OVERDUE_DAYS = 180


def _free_number(fieldname, prefix, start_idx, doctype="Bank Guarantee"):
    """First `<prefix><5-digit>` value not already taken by `fieldname` on `doctype`.

    For unique fields whose doctype autonames from a series: the record name cannot be used
    as the idempotency key, so a stable-looking index can still collide across runs.
    """
    i = int(start_idx) + 1
    while frappe.db.exists(doctype, {fieldname: "%s%05d" % (prefix, i)}):
        i += 1
    return "%s%05d" % (prefix, i)

_ACCOUNT_CACHE = {}


# --- helpers -----------------------------------------------------------------


def _companies():
    """Demo companies with their abbreviation, in a stable order."""
    rows = get_demo_companies(fields=["name", "abbr"])
    return sorted(rows, key=lambda r: r.get("name") or "")


def _company_names():
    return [r["name"] for r in _companies()]


def _accounts(company):
    if company not in _ACCOUNT_CACHE:
        _ACCOUNT_CACHE[company] = frappe.get_all(
            "Account",
            filters={"company": company, "is_group": 0},
            fields=["name", "account_name", "account_type", "root_type", "account_currency"],
            order_by="name",
        )
    return _ACCOUNT_CACHE[company]


def _pick_account(company, root_type=None, account_type=None, hint=None):
    """A real leaf Account on this company, matched loosely.

    Never matched by full name: "Bank Charges - L" only exists in the stock
    chart of accounts, and a VN/US/JP company installed from a localised CoA
    template has different account names entirely. Order of preference is
    hint+type, then type, then root_type.
    """
    pool = _accounts(company)
    if not pool:
        return None

    def matches(row, use_hint):
        if root_type and row.get("root_type") != root_type:
            return False
        if account_type and (row.get("account_type") or "") != account_type:
            return False
        if use_hint and hint:
            return hint.lower() in (row.get("account_name") or "").lower()
        return True

    if hint:
        for row in pool:
            if matches(row, True):
                return row["name"]
    for row in pool:
        if matches(row, False):
            return row["name"]

    # Nothing matched account_type; relax to root_type only.
    if account_type and root_type:
        for row in pool:
            if row.get("root_type") == root_type:
                return row["name"]
    return None


def _cash_or_bank_account(company):
    return (
        _pick_account(company, account_type="Bank")
        or _pick_account(company, account_type="Cash")
        or _pick_account(company, root_type="Asset")
    )


def _cost_center(company):
    cc = frappe.get_cached_value("Company", company, "cost_center")
    if cc and frappe.db.exists("Cost Center", cc):
        return cc
    return frappe.get_value("Cost Center", {"company": company, "is_group": 0}, "name")


def _bank_accounts_by_company():
    companies = _company_names()
    if not companies:
        return {}
    out = {}
    for row in frappe.get_all(
        "Bank Account",
        filters={"company": ("in", companies)},
        fields=["name", "company", "bank", "account"],
        order_by="name",
    ):
        out.setdefault(row["company"], []).append(row)
    return out


def _bank_names():
    """The country's banks, primary first — banks.csv is already per-country."""
    names = [(r.get("bank_name") or "").strip() for r in load_csv("banks.csv")]
    names = [n for n in names if n]
    primary = get_country_config().get("primary_bank")
    if primary in names:
        names.remove(primary)
        names.insert(0, primary)
    return names


def _existing_banks():
    """Bank records that really exist, in banks.csv order — a Link needs one."""
    return [n for n in _bank_names() if frappe.db.exists("Bank", n)]


def _language():
    for code in ("en", "en-US"):
        if frappe.db.exists("Language", code):
            return code
    return frappe.get_value("Language", {"enabled": 1}, "name")


def _bank_mode_of_payment():
    return (
        frappe.get_value("Mode of Payment", {"type": "Bank", "enabled": 1}, "name")
        or frappe.get_value("Mode of Payment", {"enabled": 1}, "name")
        or frappe.get_value("Mode of Payment", {}, "name")
    )


def _demo_party(doctype):
    """One Customer / Supplier to hang a rule or a statement line on."""
    filters = {"disabled": 0} if doctype == "Customer" else {"disabled": 0}
    return frappe.get_value(doctype, filters, "name") or frappe.get_value(doctype, {}, "name")


def _demo_parties(doctype, limit=12):
    return frappe.get_all(doctype, filters={"disabled": 0}, pluck="name", order_by="name", limit=limit)


def _example_email(party_name, fallback="accounts"):
    """Only @example.com addresses ever leave this seeder."""
    slug = re.sub(r"[^a-z0-9]+", ".", (party_name or "").lower()).strip(".")
    return "%s@example.com" % (slug or fallback)


def _open_invoices(doctype, limit=40):
    """Submitted invoices with something still outstanding, oldest name first."""
    companies = _company_names()
    if not companies:
        return []
    party_field = "customer" if doctype == "Sales Invoice" else "supplier"
    fields = [
        "name",
        "company",
        party_field,
        "outstanding_amount",
        "currency",
        "conversion_rate",
        "posting_date",
        "party_account_currency",
    ]
    if doctype == "Sales Invoice":
        fields.append("debit_to")
    return frappe.get_all(
        doctype,
        filters={"docstatus": 1, "company": ("in", companies), "outstanding_amount": (">", 0)},
        fields=fields,
        order_by="name",
        limit=limit,
    )


def _party_currency_amount(inv):
    """Open amount expressed the way ERPNext's get_amount() expresses it."""
    amount = flt(inv.get("outstanding_amount"))
    party_currency = inv.get("party_account_currency")
    currency = inv.get("currency")
    if party_currency and currency and party_currency != currency:
        amount = amount / (flt(inv.get("conversion_rate")) or 1)
    return amount


# --- seeders -----------------------------------------------------------------


def seed_bank_account_types():
    for row in load_csv("bank_account_types.csv"):
        account_type = (row.get("account_type") or "").strip()
        if not account_type:
            continue
        if exists("Bank Account Type", account_type):
            base.stats.log("Bank Account Type", account_type, "existing")
            continue
        safe_create({"doctype": "Bank Account Type", "account_type": account_type})


def seed_bank_account_subtypes():
    for row in load_csv("bank_account_subtypes.csv"):
        subtype = (row.get("account_subtype") or "").strip()
        if not subtype:
            continue
        if exists("Bank Account Subtype", subtype):
            base.stats.log("Bank Account Subtype", subtype, "existing")
            continue
        safe_create({"doctype": "Bank Account Subtype", "account_subtype": subtype})


def seed_cheque_print_templates():
    """One template per bank in the country's banks.csv.

    The record name IS bank_name, so hardcoding "MB Bank" (as the deleted bulk
    script did) puts a Vietnamese cheque layout on a US or JP demo.
    """
    banks = _bank_names()
    layouts = load_csv("cheque_print_templates.csv")
    if not banks or not layouts:
        return

    float_fields = (
        "cheque_width",
        "cheque_height",
        "starting_position_from_top_edge",
        "acc_pay_dist_from_top_edge",
        "acc_pay_dist_from_left_edge",
        "date_dist_from_top_edge",
        "date_dist_from_left_edge",
        "payer_name_from_top_edge",
        "payer_name_from_left_edge",
        "amt_in_words_from_top_edge",
        "amt_in_words_from_left_edge",
        "amt_in_word_width",
        "amt_in_words_line_spacing",
        "amt_in_figures_from_top_edge",
        "amt_in_figures_from_left_edge",
        "acc_no_dist_from_top_edge",
        "acc_no_dist_from_left_edge",
        "signatory_from_top_edge",
        "signatory_from_left_edge",
    )

    for idx, bank_name in enumerate(banks):
        if exists("Cheque Print Template", bank_name):
            base.stats.log("Cheque Print Template", bank_name, "existing")
            continue

        layout = layouts[idx % len(layouts)]
        doc = {
            "doctype": "Cheque Print Template",
            "bank_name": bank_name,
            "cheque_size": (layout.get("cheque_size") or "Regular").strip(),
            "is_account_payable": 1 if str(layout.get("is_account_payable") or "1").strip() in ("1", "true", "True") else 0,
            "message_to_show": (layout.get("message_to_show") or "Acc. Payee").strip(),
        }
        for field in float_fields:
            if layout.get(field):
                doc[field] = float(layout[field])
        safe_create(doc)


def seed_bank_transaction_rules():
    """Statement auto-classification rules, primary demo company only.

    rule_name is the record name, so a second company would collide on every
    single row.
    """
    company = get_primary_demo_company()
    if not company:
        base.stats.log("Bank Transaction Rule", "Doc", "failed", "no demo company in scope")
        return

    party_cache = {}

    for row in load_csv("bank_transaction_rules.csv"):
        rule_name = (row.get("rule_name") or "").strip()
        classify_as = (row.get("classify_as") or "").strip()
        if not rule_name or not classify_as:
            continue
        if exists("Bank Transaction Rule", rule_name):
            base.stats.log("Bank Transaction Rule", rule_name, "existing")
            continue

        condition_value = (row.get("condition_value") or "").strip()
        if not condition_value:
            base.stats.log(
                "Bank Transaction Rule",
                rule_name,
                "failed",
                "description_rules is a mandatory child table and needs at least one condition value",
            )
            continue

        account = None
        if row.get("account_root_type") or row.get("account_type") or row.get("account_hint"):
            account = _pick_account(
                company,
                root_type=(row.get("account_root_type") or "").strip() or None,
                account_type=(row.get("account_type") or "").strip() or None,
                hint=(row.get("account_hint") or "").strip() or None,
            )

        doc = {
            "doctype": "Bank Transaction Rule",
            "rule_name": rule_name,
            "transaction_type": (row.get("transaction_type") or "Any").strip(),
            "classify_as": classify_as,
            "company": company,
            "rule_description": (row.get("rule_description") or "").strip(),
            # CSV literals are VND baseline; thresholds are real money.
            "min_amount": money(float(row.get("min_amount") or 0)),
            "max_amount": money(float(row.get("max_amount") or 0)),
            "description_rules": [
                {
                    "check": (row.get("condition_check") or "Contains").strip(),
                    "value": condition_value,
                }
            ],
            # priority is mandatory but before_insert() assigns the next free
            # number per company, and that runs before _validate().
        }

        # `bank_entry_type` has no JSON default, but it is a Select and Frappe falls back to
        # the FIRST option ("Single Account") for an empty Select on insert. validate() then
        # runs its company check for ANY doc whose bank_entry_type == "Single Account",
        # regardless of classify_as — so a "Transfer" rule, which sets neither the type nor an
        # account, reached `get_cached_value("Account", None, "company")` -> None != company
        # -> "Account company does not match with the rule company." Give every rule an
        # account of its own company so the check can only ever pass.
        if not account:
            account = _cash_or_bank_account(company)
        if account:
            doc["account"] = account

        if classify_as == "Bank Entry":
            doc["bank_entry_type"] = (row.get("bank_entry_type") or "Single Account").strip()
            if doc["bank_entry_type"] == "Single Account" and not account:
                base.stats.log(
                    "Bank Transaction Rule",
                    rule_name,
                    "failed",
                    "'Bank Entry' with a single account requires `account`, and no matching Account exists on %s" % company,
                )
                continue
            doc["account"] = account
        elif classify_as == "Payment Entry":
            party_kind = (row.get("party_kind") or "").strip().lower()
            party_type = {"customer": "Customer", "supplier": "Supplier"}.get(party_kind)
            if not party_type:
                base.stats.log(
                    "Bank Transaction Rule",
                    rule_name,
                    "failed",
                    "'Payment Entry' requires party_type/party — CSV column party_kind is empty",
                )
                continue
            if party_type not in party_cache:
                party_cache[party_type] = _demo_party(party_type)
            party = party_cache[party_type]
            if not party or not account:
                base.stats.log(
                    "Bank Transaction Rule",
                    rule_name,
                    "failed",
                    "'Payment Entry' requires party_type + party + account; missing %s"
                    % ("party" if not party else "account"),
                )
                continue
            doc["party_type"] = party_type
            doc["party"] = party
            doc["account"] = account
        elif account:
            # "Transfer" needs nothing extra, but a contra account reads better.
            doc["account"] = account

        safe_create(doc)


def seed_bank_transactions():
    """Imported statement lines, spread over the demo companies' bank accounts."""
    bank_accounts = _bank_accounts_by_company()
    if not bank_accounts:
        base.stats.log(
            "Bank Transaction", "Doc", "failed", "no Bank Account exists on any demo company to attach a statement line to"
        )
        return

    rows = load_csv("bank_transactions.csv")
    if not rows:
        return

    flat = []
    for company in sorted(bank_accounts):
        for ba in bank_accounts[company]:
            flat.append(ba)
    if not flat:
        return

    customers = _demo_parties("Customer")
    suppliers = _demo_parties("Supplier")
    today = nowdate()

    for idx, row in enumerate(rows):
        ba = flat[idx % len(flat)]
        prefix = (row.get("reference_prefix") or "BTN").strip()
        reference_number = "%s-%04d" % (prefix, idx + 1)
        if exists("Bank Transaction", {"bank_account": ba["name"], "reference_number": reference_number}):
            base.stats.log("Bank Transaction", reference_number, "existing")
            continue

        # validate_currency() compares against the linked Account's currency —
        # NOT the company default. An Account with no account_currency must be
        # left alone, because `currency != None` throws too.
        currency = None
        if ba.get("account"):
            currency = frappe.get_cached_value("Account", ba["account"], "account_currency") or None
        else:
            currency = frappe.get_cached_value("Company", ba["company"], "default_currency") or None

        # CSV amounts are VND baseline.
        amount = money(float(row.get("amount") or 0))
        if amount <= 0:
            continue
        direction = (row.get("direction") or "deposit").strip().lower()

        doc = {
            "doctype": "Bank Transaction",
            "naming_series": "ACC-BTN-.YYYY.-",
            "date": add_days(today, -int(row.get("days_ago") or 1)),
            "bank_account": ba["name"],
            "company": ba["company"],
            "description": (row.get("description") or "").strip(),
            "reference_number": reference_number,
            "transaction_type": (row.get("transaction_type") or "").strip(),
            "deposit": amount if direction == "deposit" else 0,
            "withdrawal": amount if direction != "deposit" else 0,
        }
        if currency:
            doc["currency"] = currency

        party_kind = (row.get("party_kind") or "").strip().lower()
        if party_kind == "customer" and customers:
            doc["party_type"] = "Customer"
            doc["party"] = customers[idx % len(customers)]
        elif party_kind == "supplier" and suppliers:
            doc["party_type"] = "Supplier"
            doc["party"] = suppliers[idx % len(suppliers)]
        if doc.get("party"):
            doc["bank_party_name"] = doc["party"]

        safe_create(doc, submit=True)


def seed_bank_guarantees():
    """Receiving guarantees against Sales Orders, Providing against Purchase Orders."""
    companies = _company_names()
    if not companies:
        base.stats.log("Bank Guarantee", "Doc", "failed", "no demo company in scope")
        return

    rows = load_csv("bank_guarantees.csv")
    if not rows:
        return

    pools = {
        "Receiving": frappe.get_all(
            "Sales Order",
            filters={"docstatus": 1, "company": ("in", companies)},
            fields=["name", "company", "customer", "grand_total", "project"],
            order_by="name",
            limit=20,
        ),
        "Providing": frappe.get_all(
            "Purchase Order",
            filters={"docstatus": 1, "company": ("in", companies)},
            fields=["name", "company", "supplier", "grand_total"],
            order_by="name",
            limit=20,
        ),
    }
    order_doctype = {"Receiving": "Sales Order", "Providing": "Purchase Order"}

    bank_accounts = _bank_accounts_by_company()
    banks = _existing_banks()
    today = nowdate()
    year = str(today)[:4]

    for idx, row in enumerate(rows):
        bg_type = (row.get("bg_type") or "Receiving").strip()
        pool = pools.get(bg_type) or []
        if not pool:
            base.stats.log(
                "Bank Guarantee",
                "%s #%s" % (bg_type, idx + 1),
                "failed",
                "no submitted %s on a demo company to guarantee" % order_doctype.get(bg_type, "order"),
            )
            continue

        order = pool.pop(0)
        ref_doctype = order_doctype[bg_type]
        if exists("Bank Guarantee", {"reference_doctype": ref_doctype, "reference_docname": order["name"]}):
            base.stats.log("Bank Guarantee", order["name"], "existing")
            continue

        # The order's grand_total is ALREADY in the demo currency — it was
        # written by an earlier seed phase. money() here would divide twice.
        amount = flt(order.get("grand_total"))
        if amount <= 0:
            base.stats.log("Bank Guarantee", order["name"], "failed", "referenced order has a zero grand total")
            continue

        start_date = add_days(today, -int(row.get("start_days_ago") or 30))
        validity = int(row.get("validity") or 365)
        party_name = order.get("customer") or order.get("supplier")

        ba_list = bank_accounts.get(order["company"]) or []
        bank_account = ba_list[idx % len(ba_list)]["name"] if ba_list else None
        bank = None
        if bank_account:
            bank = frappe.get_cached_value("Bank Account", bank_account, "bank")
        if not bank and banks:
            bank = banks[idx % len(banks)]

        doc = {
            "doctype": "Bank Guarantee",
            "bg_type": bg_type,
            "reference_doctype": ref_doctype,
            "reference_docname": order["name"],
            "amount": amount,
            "start_date": start_date,
            "validity": validity,
            "end_date": add_days(start_date, validity),
            "more_information": (row.get("more_information") or "").strip(),
            # on_submit() throws without all three of these.
            # `bank_guarantee_number` is unique=1 while autoname is a series, so the guard on
            # (reference_doctype, reference_docname) above does NOT protect it. A row index is
            # the wrong key: the order `pool` is rebuilt each run, so on a re-run row 0 can pop
            # a different order and reuse a number already held by the first run's guarantee —
            # IntegrityError on a field nothing checked. Take the next genuinely free number.
            "bank_guarantee_number": _free_number("bank_guarantee_number", "BG%s" % year, idx),
            "name_of_beneficiary": party_name,
            "bank": bank,
            "margin_money": flt(amount * float(row.get("margin_percent") or 0) / 100, 2),
            "charges": flt(amount * float(row.get("charges_percent") or 0) / 100, 2),
            "fixed_deposit_number": "FD%s%05d" % (year, idx + 1),  # not unique, index is fine
        }
        # validate() requires one of these two.
        if bg_type == "Receiving":
            doc["customer"] = order.get("customer")
            if order.get("project"):
                doc["project"] = order["project"]
        else:
            doc["supplier"] = order.get("supplier")

        if bank_account:
            doc["bank_account"] = bank_account

        if not doc.get("bank"):
            # Submitting without a bank throws; keep it as a draft instead of
            # losing the record entirely.
            safe_create(doc)
        else:
            safe_create(doc, submit=True)


def seed_payment_requests():
    """Inward requests against Sales Invoices, Outward against Purchase Invoices."""
    rows = load_csv("payment_requests.csv")
    if not rows:
        return

    pools = {
        "Inward": ("Sales Invoice", "customer", "Customer", _open_invoices("Sales Invoice")),
        "Outward": ("Purchase Invoice", "supplier", "Supplier", _open_invoices("Purchase Invoice")),
    }
    if not pools["Inward"][3] and not pools["Outward"][3]:
        base.stats.log(
            "Payment Request", "Doc", "failed", "no submitted invoice with an outstanding amount on any demo company"
        )
        return

    bank_accounts = _bank_accounts_by_company()
    mode_of_payment = _bank_mode_of_payment()

    for idx, row in enumerate(rows):
        ptype = (row.get("payment_request_type") or "Inward").strip()
        ref_doctype, party_field, party_type, pool = pools.get(ptype, pools["Inward"])
        if not pool:
            base.stats.log(
                "Payment Request",
                "%s #%s" % (ptype, idx + 1),
                "failed",
                "no open %s left on a demo company to request payment against" % ref_doctype,
            )
            continue

        inv = pool.pop(0)
        if exists("Payment Request", {"reference_doctype": ref_doctype, "reference_name": inv["name"]}):
            base.stats.log("Payment Request", inv["name"], "existing")
            continue

        # Deliberately below the open amount: validate_payment_request_amount()
        # rejects anything above it, and a part payment is realistic anyway.
        amount = flt(_party_currency_amount(inv) * 0.9, 2)
        if amount <= 0:
            base.stats.log("Payment Request", inv["name"], "failed", "outstanding amount rounds to zero")
            continue

        party = inv.get(party_field)
        ba_list = bank_accounts.get(inv["company"]) or []
        doc = {
            "doctype": "Payment Request",
            # Mandatory with no JSON default.
            "naming_series": "ACC-PRQ-.YYYY.-",
            "payment_request_type": ptype,
            "transaction_date": inv.get("posting_date") or nowdate(),
            "party_type": party_type,
            "party": party,
            "reference_doctype": ref_doctype,
            "reference_name": inv["name"],
            "grand_total": amount,
            "currency": inv.get("currency"),
            "company": inv["company"],
            "cost_center": _cost_center(inv["company"]),
            "subject": (row.get("subject") or "").strip(),
            "message": (row.get("message") or "").strip(),
            "email_to": _example_email(party),
            # Inward requests email the party on submit unless this is set.
            "mute_email": 1,
        }
        if mode_of_payment:
            doc["mode_of_payment"] = mode_of_payment
        if ba_list:
            doc["bank_account"] = ba_list[idx % len(ba_list)]["name"]

        safe_create(doc, submit=True)


def seed_payment_orders():
    """One Payment Order per Outward Payment Request, mirroring make_payment_order()."""
    companies = _company_names()
    if not companies:
        base.stats.log("Payment Order", "Doc", "failed", "no demo company in scope")
        return

    requests = frappe.get_all(
        "Payment Request",
        filters={
            "payment_request_type": "Outward",
            "company": ("in", companies),
            "docstatus": ("!=", 2),
        },
        fields=[
            "name",
            "company",
            "party",
            "grand_total",
            "mode_of_payment",
            "bank_account",
            "reference_doctype",
            "reference_name",
        ],
        order_by="name",
        limit=12,
    )
    if not requests:
        base.stats.log(
            "Payment Order", "Doc", "failed", "no Outward Payment Request exists to build a payment order from"
        )
        return

    bank_accounts = _bank_accounts_by_company()
    today = nowdate()
    made = 0

    for idx, pr in enumerate(requests):
        if made >= 6:
            break
        if exists("Payment Order Reference", {"payment_request": pr["name"]}):
            base.stats.log("Payment Order", pr["name"], "existing")
            continue

        ba_list = bank_accounts.get(pr["company"]) or []
        if not ba_list:
            base.stats.log(
                "Payment Order",
                pr["name"],
                "failed",
                "company_bank_account is mandatory and %s has no Bank Account" % pr["company"],
            )
            continue
        ba = ba_list[idx % len(ba_list)]

        amount = flt(pr.get("grand_total"))
        if amount <= 0:
            base.stats.log("Payment Order", pr["name"], "failed", "payment request has a zero grand total")
            continue

        reference = {
            # ERPNext's own mapper points these at the invoice, not the request.
            "reference_doctype": pr.get("reference_doctype"),
            "reference_name": pr.get("reference_name"),
            "amount": amount,
            "supplier": pr.get("party"),
            # update_payment_status() reads THIS field on submit, not reference_name.
            "payment_request": pr["name"],
            "bank_account": pr.get("bank_account") or ba["name"],
        }
        if pr.get("mode_of_payment"):
            reference["mode_of_payment"] = pr["mode_of_payment"]
        if ba.get("account"):
            reference["account"] = ba["account"]

        doc = {
            "doctype": "Payment Order",
            "naming_series": "PMO-",
            "company": pr["company"],
            "payment_order_type": "Payment Request",
            "party": pr.get("party"),
            "posting_date": today,
            "company_bank_account": ba["name"],
            "company_bank": ba.get("bank"),
            "account": ba.get("account"),
            "references": [reference],
        }
        if safe_create(doc, submit=True):
            made += 1


def seed_invoice_discountings():
    """Drafts against real open Sales Invoices — see docstring on why not submitted."""
    invoices = _open_invoices("Sales Invoice", limit=60)
    if not invoices:
        base.stats.log(
            "Invoice Discounting", "Doc", "failed", "no submitted Sales Invoice with an outstanding amount on a demo company"
        )
        return

    rows = load_csv("invoice_discountings.csv")
    if not rows:
        return

    by_company = {}
    for inv in invoices:
        if exists("Discounted Invoice", {"sales_invoice": inv["name"]}):
            continue
        by_company.setdefault(inv["company"], []).append(inv)
    companies = sorted(by_company)
    if not companies:
        base.stats.log("Invoice Discounting", "Doc", "existing", "every open Sales Invoice is already discounted")
        return

    today = nowdate()
    cursor = 0

    for row in rows:
        need = max(1, int(row.get("invoice_count") or 1))

        company = None
        for _ in range(len(companies)):
            candidate = companies[cursor % len(companies)]
            cursor += 1
            if len(by_company.get(candidate) or []) >= need:
                company = candidate
                break
        if not company:
            break

        picked = [by_company[company].pop(0) for _ in range(need)]

        receivable = _pick_account(company, account_type="Receivable") or picked[0].get("debit_to")
        bank_account = _cash_or_bank_account(company)
        short_term_loan = (
            _pick_account(company, root_type="Liability", hint="loan")
            or _pick_account(company, root_type="Liability", hint="overdraft")
            or _pick_account(company, root_type="Liability")
        )
        bank_charges_account = _pick_account(company, root_type="Expense", hint="bank charges") or _pick_account(
            company, root_type="Expense"
        )

        missing = [
            label
            for label, value in (
                ("short_term_loan", short_term_loan),
                ("bank_account", bank_account),
                ("bank_charges_account", bank_charges_account),
                ("accounts_receivable_credit", receivable),
            )
            if not value
        ]
        if missing:
            base.stats.log(
                "Invoice Discounting",
                company,
                "failed",
                "chart of accounts on %s has no usable account for: %s" % (company, ", ".join(missing)),
            )
            continue

        loan_start = add_days(today, -int(row.get("start_days_ago") or 7))
        doc = {
            "doctype": "Invoice Discounting",
            "posting_date": today,
            "company": company,
            "loan_start_date": loan_start,
            "loan_period": int(row.get("loan_period") or 30),
            # CSV literal is VND baseline.
            "bank_charges": money(float(row.get("bank_charges") or 0)),
            "short_term_loan": short_term_loan,
            "bank_account": bank_account,
            "bank_charges_account": bank_charges_account,
            "accounts_receivable_credit": receivable,
            "accounts_receivable_discounted": receivable,
            "accounts_receivable_unpaid": receivable,
            "invoices": [
                {
                    "sales_invoice": inv["name"],
                    "customer": inv.get("customer"),
                    "posting_date": inv.get("posting_date"),
                    # validate_invoices() throws if this exceeds the real
                    # outstanding, so it is copied verbatim.
                    "outstanding_amount": flt(inv.get("outstanding_amount")),
                    "debit_to": inv.get("debit_to"),
                }
                for inv in picked
            ],
        }
        safe_create(doc)


def seed_dunning_types():
    """One Dunning Type per NAME, site-wide — not one per company.

    `dunning_type` carries `unique: 1` in the DocType, so the value is unique across the
    whole table no matter what the record is named. Replaying the CSV per company therefore
    cannot work: the first company succeeds and every later one dies on
    IntegrityError(1062, "Duplicate entry 'First Reminder' for key 'dunning_type'").
    `company` is still mandatory, so each type is simply attached to the primary demo
    company. Sales Invoice.create_dunning() looks the default up with a bare
    frappe.db.exists(), so exactly one row site-wide may carry is_default.
    """
    companies = _companies()
    if not companies:
        base.stats.log("Dunning Type", "Doc", "failed", "no demo company in scope")
        return

    rows = load_csv("dunning_types.csv")
    if not rows:
        return

    language = _language()
    company_row = companies[0]
    company = company_row["name"]
    income_account = _pick_account(company, root_type="Income", hint="interest") or _pick_account(
        company, root_type="Income"
    )
    cost_center = _cost_center(company)
    default_taken = bool(frappe.db.get_value("Dunning Type", {"is_default": 1}, "name"))

    for row in rows:
        dunning_type = (row.get("dunning_type") or "").strip()
        if not dunning_type:
            continue
        # Guard on the unique FIELD, not on the record name: a row created under a
        # different name would still collide.
        if frappe.db.exists("Dunning Type", {"dunning_type": dunning_type}):
            base.stats.log("Dunning Type", dunning_type, "existing")
            continue

        wants_default = str(row.get("is_default") or "0").strip() in ("1", "true", "True")
        is_default = 1 if (wants_default and not default_taken) else 0

        doc = {
            "doctype": "Dunning Type",
            "dunning_type": dunning_type,
            "company": company,
            # A fee is money; the rate is a percentage and must NOT be converted.
            "dunning_fee": money(float(row.get("dunning_fee") or 0)),
            "rate_of_interest": float(row.get("rate_of_interest") or 0),
            "is_default": is_default,
        }
        if income_account:
            doc["income_account"] = income_account
        if cost_center:
            doc["cost_center"] = cost_center
        if language and (row.get("body_text") or row.get("closing_text")):
            doc["dunning_letter_text"] = [
                {
                    "language": language,
                    "is_default_language": 1,
                    "body_text": (row.get("body_text") or "").strip(),
                    "closing_text": (row.get("closing_text") or "").strip(),
                }
            ]

        if safe_create(doc) and is_default:
            default_taken = True


def seed_dunnings():
    """One Dunning per invoice with a genuinely overdue payment schedule row."""
    companies = _company_names()
    if not companies:
        base.stats.log("Dunning", "Doc", "failed", "no demo company in scope")
        return

    today = nowdate()
    schedules = frappe.get_all(
        "Payment Schedule",
        filters={
            "parenttype": "Sales Invoice",
            "docstatus": 1,
            "outstanding": (">", 0),
            # Interest is proportional to overdue_days; the demo contains
            # invoices due years ago that would dwarf the invoice itself.
            "due_date": ("between", [add_days(today, -MAX_OVERDUE_DAYS), add_days(today, -1)]),
        },
        fields=[
            "name",
            "parent",
            "due_date",
            "outstanding",
            "payment_amount",
            "invoice_portion",
            "payment_term",
            "description",
            "paid_amount",
            "discounted_amount",
            "mode_of_payment",
        ],
        order_by="due_date",
        limit=60,
    )
    if not schedules:
        base.stats.log(
            "Dunning",
            "Doc",
            "failed",
            "no Sales Invoice payment schedule is overdue within the last %s days" % MAX_OVERDUE_DAYS,
        )
        return

    parents = list({s["parent"] for s in schedules})
    invoices = {
        inv["name"]: inv
        for inv in frappe.get_all(
            "Sales Invoice",
            filters={"name": ("in", parents), "company": ("in", companies)},
            fields=["name", "company", "customer", "currency", "conversion_rate"],
        )
    }
    if not invoices:
        base.stats.log("Dunning", "Doc", "failed", "no overdue Sales Invoice belongs to a demo company")
        return

    rows_by_invoice = {}
    for s in schedules:
        if s["parent"] in invoices:
            rows_by_invoice.setdefault(s["parent"], []).append(s)

    dunning_types_all = frappe.get_all(
        "Dunning Type",
        fields=["name", "dunning_fee", "rate_of_interest"],
        order_by="name",
    )
    accounts_by_company = {}
    made = 0

    for invoice_name in sorted(rows_by_invoice):
        if made >= 8:
            break
        inv = invoices[invoice_name]
        if exists("Overdue Payment", {"sales_invoice": invoice_name}):
            base.stats.log("Dunning", invoice_name, "existing")
            continue

        company = inv["company"]
        # Dunning Types are NOT filtered by company, on purpose.
        #
        # Dunning Type.autoname() is f"{dunning_type} - {company_abbr}", which reads as
        # "one set per company" — but `dunning_type` carries unique=1, so the same label
        # cannot exist twice site-wide however the record is named. The types are therefore
        # one shared set (the reference site likewise has 10 Dunning Types across 8
        # companies), and filtering by company left every company except the one they happen
        # to be attached to with nothing to reference.
        #
        # Dunning itself does not require the type's company to match — it only copies the
        # fee and interest rate, which are company-neutral. The two fields that ARE
        # company-specific, income_account and cost_center, are resolved below against the
        # INVOICE's own company rather than taken off the type.
        if not dunning_types_all:
            base.stats.log(
                "Dunning", invoice_name, "failed", "no Dunning Type exists to base a dunning on"
            )
            continue
        dt = dict(dunning_types_all[made % len(dunning_types_all)])
        if company not in accounts_by_company:
            accounts_by_company[company] = (
                _pick_account(company, root_type="Income", hint="interest")
                or _pick_account(company, root_type="Income"),
                _cost_center(company),
            )
        dt["income_account"], dt["cost_center"] = accounts_by_company[company]

        overdue_payments = []
        for s in rows_by_invoice[invoice_name]:
            overdue_payments.append(
                {
                    "sales_invoice": invoice_name,
                    "payment_schedule": s["name"],
                    "payment_term": s.get("payment_term"),
                    "description": s.get("description"),
                    "due_date": s.get("due_date"),
                    "mode_of_payment": s.get("mode_of_payment"),
                    "invoice_portion": flt(s.get("invoice_portion")),
                    "payment_amount": flt(s.get("payment_amount")),
                    "outstanding": flt(s.get("outstanding")),
                    "paid_amount": flt(s.get("paid_amount")),
                    "discounted_amount": flt(s.get("discounted_amount")),
                }
            )

        doc = {
            "doctype": "Dunning",
            "naming_series": "DUNN-.MM.-.YY.-",
            "company": company,
            "posting_date": today,
            "customer": inv["customer"],
            # validate_same_currency() throws unless these match exactly.
            "currency": inv.get("currency"),
            "conversion_rate": flt(inv.get("conversion_rate")) or 1,
            "dunning_type": dt["name"],
            # Already converted when the Dunning Type was created; converting
            # again would divide twice.
            "dunning_fee": flt(dt.get("dunning_fee")),
            "rate_of_interest": flt(dt.get("rate_of_interest")),
            "overdue_payments": overdue_payments,
        }
        if dt.get("income_account"):
            doc["income_account"] = dt["income_account"]
        if dt.get("cost_center"):
            doc["cost_center"] = dt["cost_center"]

        if safe_create(doc, submit=True):
            made += 1


def run():
    print("  [extras:banking] Account types, cheque templates, statement rules & lines, guarantees, payment requests/orders, discounting, dunning...")
    seed_bank_account_types()
    seed_bank_account_subtypes()
    seed_cheque_print_templates()
    seed_bank_transaction_rules()
    seed_bank_transactions()
    seed_bank_guarantees()
    seed_payment_requests()
    seed_payment_orders()
    seed_invoice_discountings()
    seed_dunning_types()
    seed_dunnings()
