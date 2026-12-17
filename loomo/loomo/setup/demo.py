"""Loomo demo data — setup/teardown.

Deliberately mirrors `erpnext/setup/demo.py` in name, placement and shape, since
this is the file an erpnext developer would look for. What differs is where the data comes from: erpnext reads its own
`erpnext/setup/demo_data/<DocType>.json` fixtures, loomo runs its per-country
seed under `loomo/seed/data/<CC>/`.

Called from `loomo/setup_wizard.py`'s stage (the wizard path) and exposed as
whitelisted methods so demo data can also be loaded/erased from the Desk UI on a
site whose wizard has already completed — that site can never show the wizard
again, so without this there would be no non-CLI way to get demo data at all.
"""

import csv
import time
import os

import frappe
from frappe import _
from frappe.utils import get_url_to_form

from loomo.setup.seed import base

# Written to Global Defaults.demo_company. ERPNext's field holds a single company
# and gates its own "Delete Demo Data" navbar item on
# `frappe.boot.sysdefaults.demo_company`, so we set it to loomo's primary demo
# company to keep that affordance working. The full list of companies we created
# lives in the separate key below, because loomo seeds several per country and
# teardown needs all of them.
DEMO_COMPANIES_KEY = "loomo_demo_companies"

# "queued" | "running" | "done" | "failed". Read by the Desk so a site whose demo data is still
# being built can say so, instead of looking like a seed that produced nothing.
DEMO_STATUS_KEY = "loomo_demo_status"


def set_demo_status(status):
    frappe.db.set_default(DEMO_STATUS_KEY, status or "")


def get_demo_status():
    return frappe.db.get_default(DEMO_STATUS_KEY) or ""


def _read_company_names(country_code, filename):
	"""The company_name column of one seed data file.

	Goes through base.load_csv() rather than opening a path itself. That matters: load_csv now
	reads seed_data_<CC>.json, and this function decides the DEMO COMPANY SCOPE — the list that
	keeps every seeder out of the user's real company. If it read from a different source than
	the seeders do, the scope and the data would disagree, which is the single most damaging way
	this package can fail.
	"""
	try:
		rows = base.load_csv(filename, country=country_code)
	except Exception:
		return []

	return [r["company_name"] for r in rows if r.get("company_name")]


# How many companies each scale seeds. Runtime is dominated by per-company work:
# measured per-module on a fresh JP site, company_balance took 49.8s of 81.7s
# (61%) and gap_fill 12.7s (15%) — both loop every company in scope. So company
# count is the only lever that matters, and cutting it scales almost linearly.
#
# For reference, ERPNext's own demo data is 40 documents on ONE company, which is
# why it feels instant; "as fast as ERPNext" and "as full as the seed" are
# opposing goals.
# companies = how many to seed (0 = all in the CSVs, 8 today).
# skip = seed modules to drop entirely.
DEMO_SCALES = {
	# Closest to ERPNext's own demo-data feel: one company, and the two modules
	# that account for 76% of the runtime dropped.
	"quick": {"companies": 1, "skip": ("company_balance", "gap_fill")},
	"standard": {"companies": 2, "skip": ()},
	"full": {"companies": 0, "skip": ()},
}
# Must match the FIRST option in public/js/setup_wizard.js and loomo.bundle.js. This is the
# fallback for any caller that omits `scale` (bench execute, a stale cached bundle, an API
# call), so a mismatch here silently produces a thinner dataset than the UI promised —
# "standard" caps the demo at 2 companies and every per-company volume scales with that.
DEFAULT_DEMO_SCALE = "full"


def resolve_scale(scale):
	key = str(scale or DEFAULT_DEMO_SCALE).strip().lower()
	return DEMO_SCALES.get(key, DEMO_SCALES[DEFAULT_DEMO_SCALE])


def get_demo_company_names(country, scale=None):
	"""Every company name loomo would create for `country`.

	Reads from the same CSVs the seeder itself uses so the two can never drift.
	Both files matter: foundation.seed_companies() creates companies.csv, and
	gap_fill.py additionally tops the site up from additional_companies.csv. If
	the latter were left out, those extra companies would fall outside the demo
	scope — so scoped modules would skip them AND teardown would leave them
	behind as orphans. Verified live: a VN wizard run created 4 + 4 companies.
	"""
	country_code = validate_country(country)

	names = _read_company_names(country_code, "companies.csv")
	for extra in _read_company_names(country_code, "additional_companies.csv"):
		if extra not in names:
			names.append(extra)

	limit = resolve_scale(scale)["companies"]
	if limit:
		names = names[:limit]

	return names


def validate_country(country):
	"""Never trust the client: the wizard posts an arbitrary string.

	`base.set_current_country` silently ignores anything unrecognised and leaves
	the country at its "VN" default, which would quietly seed the wrong dataset.
	Fail loudly instead.
	"""
	country_code = str(country or "").strip().upper()
	if country_code not in base.SUPPORTED_COUNTRIES:
		frappe.throw(
			_("Unsupported demo data region {0}. Expected one of: {1}").format(
				frappe.bold(country or "(empty)"), ", ".join(base.SUPPORTED_COUNTRIES)
			),
			title=_("Invalid Demo Data Region"),
		)

	return country_code


# TEMPORARY TEST SWITCH — which engine the wizard's demo stage uses.
#
#   "mock" : import loomo/seed/mock_data_<CC>.json only. Fast, master DocTypes only, no
#            transactions. This is for testing that VN / US / JP each load cleanly.
#   "seed" : the full 17-module Python seeder (foundation -> ... -> autogen). The real dataset.
#
# Flip this back to "seed" when the country test is done — "mock" produces NO Sales Orders,
# invoices, stock movements or GL entries, because those are the 153 composite DocTypes the JSON
# deliberately excludes. A site seeded in "mock" mode will look master-complete and
# transaction-empty, which is expected, not a regression.
#   "hybrid" : the transaction-producing seed modules PLUS the mock JSON for the master layer.
#              This is the recommended mode and the default.
DEMO_MODE = "hybrid"

# The seed modules "hybrid" runs, in dependency order. This is a DELIBERATE SUBSET of
# runner.MODULE_NAMES, not the whole list.
#
# Why a subset: the seeder's transaction core is sound — measured on a real run it produced
# Sales Invoice 67/67 submitted, Purchase Invoice 66/66, Payment Entry 40/40, GL Entry 738,
# Stock Ledger Entry 206. What it is NOT good at is breadth: missing_data and gap_fill are where
# the "one row of forty DocTypes" problem lived, they account for most of the noise in a run
# summary, and the mock JSON now covers that master layer far more evenly (878 records across
# 93 DocTypes, three countries).
#
# So: keep the modules that build coherent documents, drop the ones whose job the JSON does
# better. Ordering is dependency ordering, not preference — company_balance MUST come last of
# these because it reads the companies, parties, items and warehouses the earlier ones create.
HYBRID_MODULES = (
    "foundation",       # companies, taxes, payment terms, currency exchange
    "parties",          # customers, suppliers, items, HR
    "stock",            # warehouses, BOMs, workstations
    "commercial",       # quotations, sales/purchase orders
    "accounting",       # invoices, payments, journal entries
    # services runs BEFORE company_balance on purpose: it creates the Projects that
    # _common_fields() attaches to every transaction. company_balance also creates Projects, but
    # at line ~431 — AFTER its own invoice blocks — so on a hybrid run the `project` field came
    # out empty on all 66 Sales Invoices. Measured: 0/66 before this line existed.
    "services",         # projects, tasks, support, quality, SLAs
    "company_balance",  # the per-company transaction bulk — 63% of runtime, and the GL entries
    # AFTER company_balance, which creates each company's Employees; every HR document hangs off
    # those. Does nothing on a site without hrms.
    "hrm",              # leaves, attendance, payroll, expenses, recruitment, performance, tax, tenure
)


def run_mock_import(country):
    """Wizard stage body for DEMO_MODE == "mock".

    `foundation` still runs first, and that is not an oversight. Company is in the generator's
    DENY list — correctly, since a generated Company falls outside base.DEMO_COMPANY_SCOPE — so a
    pure JSON import has NO demo company to link against. Every Company-linked record would then
    either be skipped, or far worse be pointed at the user's REAL company. Running foundation
    creates the demo companies first, so links resolve inside the demo scope where they belong.
    """
    from loomo.setup.seed import import_mock_data

    # ONLY the JSON import. The seed modules are NOT run here.
    #
    # They used to be, and that was a double-execution bug: loomo.setup.setup_wizard already
    # emits one wizard STAGE per entry in HYBRID_MODULES, so by the time this function ran every
    # module had just finished. Running them again cost a second full pass — measured on a real
    # wizard run, company_balance alone took 565s and then the whole set repeated.
    #
    # The second pass was fast only because the seeders are idempotent; on a slower box it is
    # still minutes of pure waste, and it is what pushed the wizard far past any HTTP timeout.
    return import_mock_data.execute(country=country)


def begin_demo_data(country, scale=None):
	"""First of the wizard's demo stages: set up the scope the later stages depend on.

	Split out of setup_demo_data() so the wizard can run ONE STAGE PER SEED MODULE and frappe's
	progress bar actually advances — see loomo.setup.setup_wizard.get_setup_stages for why that
	matters and why this is not a background job.

	Everything this sets is process-global and therefore visible to the stages that follow:
	base.DEMO_COMPANY_SCOPE (so no seeder writes into the user's real company),
	base.MAX_DIMENSIONS, the country, and frappe.local.lang.
	"""
	from loomo.setup.seed import runner

	country_code = validate_country(country)
	set_demo_status("running")

	base.set_current_country(country_code)
	base.set_demo_company_scope(get_demo_company_names(country_code, scale))
	# No Accounting/Inventory Dimensions on this path. Each one queues Custom Field creation
	# across 52 doctypes and publishes a "Creating Dimensions..." modal; at the seed's full 11
	# that is ~570 schema operations still running minutes after the wizard reported success,
	# with a modal covering the Desk — indistinguishable from a hang. Skipping also yields MORE
	# demo data than a partial set does; the measured comparison is in base.MAX_DIMENSIONS.
	base.set_max_dimensions(0)

	# prepare() must NOT be able to kill the demo.
	#
	# It creates the framework masters the seed needs (Genders, Salutations, and erpnext's setup
	# presets). Any exception here propagates out of this wizard TASK, and
	# process_setup_stages catches it, marks the whole wizard failed and abandons every
	# remaining stage (frappe/desk/page/setup_wizard/setup_wizard.py:109-124). With one stage per
	# seed module that means a single failure in the prologue silently costs all sixteen modules —
	# "the wizard finished and almost nothing was created".
	#
	# Observed for real: frappe's own update_genders() uses ignore_if_duplicate, which maps to
	# MySQL 1062 but NOT to sqlite3.IntegrityError, so on a re-run it raised
	# "UNIQUE constraint failed: tabGender.gender" and took the entire seed down from stage one.
	# The original setup_demo_data() had ensure_base_masters() INSIDE its try/except, so this
	# class of failure was only ever logged; splitting the stages lost that protection and this
	# restores it.
	#
	# A prologue failure genuinely degrades the dataset (no Gender -> no Employee), so it is
	# logged loudly rather than ignored — but a degraded seed beats no seed.
	try:
		runner.prepare(country_code)
	except runner.PreflightError:
		# MUST propagate. A preflight failure means the environment cannot produce a dataset at
		# all (schema not migrated, redis down, erpnext missing) — swallowing it is exactly how a
		# server once reported a successful wizard while 500 documents failed and two thirds of
		# the DocTypes stayed empty. Let the wizard fail loudly with the readable message.
		set_demo_status("failed")
		raise
	except Exception:
		frappe.db.rollback()
		frappe.log_error("Loomo: demo prologue (base masters) failed; seeding continues")
		# reset_stats() lives in prepare() and may not have run.
		base.reset_stats()
		if not getattr(frappe.local, "lang", None):
			frappe.local.lang = frappe.db.get_default("lang") or "en"


def run_demo_module(module_name, scale=None):
	"""One wizard stage's worth of work: a single seed module.

	Failures are swallowed per module for the same reason safe_create() swallows per document —
	base.safe_create commits as it goes, so by the time a module raises, most of the seed is
	already durable and letting the exception reach frappe would abort the remaining modules and
	mark the whole wizard failed over one bad module. The failure is logged and counted, and
	finish_demo_data() reports the totals.
	"""
	from loomo.setup.seed import runner

	if module_name in {str(s).strip().lower() for s in resolve_scale(scale)["skip"]}:
		print("  [skip] %s" % module_name)
		return

	try:
		runner.run_module(module_name)
	except Exception:
		frappe.db.rollback()
		frappe.log_error("Loomo: demo module '%s' failed" % module_name)


def finish_demo_data(country, scale=None):
	"""Last of the wizard's demo stages: record state and drop the scope."""
	country_code = validate_country(country)

	try:
		created = [c for c in get_demo_company_names(country_code, scale)
		           if frappe.db.exists("Company", c)]
		if created:
			# Track loomo's own demo state and deliberately leave
			# Global Defaults.demo_company EMPTY — that field gates erpnext's own
			# "Delete Demo Data" navbar item, whose teardown deletes one company and then walks
			# erpnext's own demo_data fixtures. Pointed at loomo's multi-company dataset it
			# would half-delete it. Empty keeps that button hidden; loomo ships its own.
			frappe.db.set_default(DEMO_COMPANIES_KEY, "\n".join(created))

		# In mock mode the absence of companies is not a failure signal the way it is for a full
		# seed — foundation still creates them, but if a country's file produced nothing else the
		# run is "done with no data", not "crashed". Report honestly either way.
		set_demo_status("done" if (created or DEMO_MODE == "mock") else "failed")
		frappe.db.commit()
		frappe.clear_messages()
	finally:
		base.clear_demo_company_scope()
		base.set_max_dimensions(None)  # back to unlimited for any later bench-execute run


def setup_demo_data(country, scale=None, raise_on_failure=False):
	"""Seed loomo's demo dataset for `country`.

	The seed modules resolve "which company do I write into?" from
	Global Defaults.default_company and from every Company on the site. During the
	setup wizard both of those point at the user's REAL company, so we scope the
	run to only the companies loomo creates (see base.set_demo_company_scope).
	Without that scope the seeder writes demo warehouses, a fake bank account,
	opening stock and sample transactions into real company data.
	"""
	from loomo.setup.seed import runner

	country_code = validate_country(country)
	company_names = get_demo_company_names(country_code, scale)
	set_demo_status("running")

	try:
		# ensure_base_masters() is called by runner.run() itself, so every entry point
		# gets it rather than only this one — no need to repeat it here.
		base.set_demo_company_scope(company_names)
		# No Accounting/Inventory Dimensions on this path. Each one queues Custom Field
		# creation across 52 doctypes and publishes a "Creating Dimensions..." modal;
		# at the seed's full 11 that is ~570 schema operations still running minutes
		# after the wizard reported success, with a modal covering the Desk —
		# indistinguishable from a hang. Skipping also yields MORE demo data than a
		# partial set does; the measured comparison is in base.MAX_DIMENSIONS' comment.
		base.set_max_dimensions(0)
		runner.run(country=country_code, skip=resolve_scale(scale)["skip"])

		created = [c for c in company_names if frappe.db.exists("Company", c)]
		if created:
			# Track loomo's own demo state and deliberately leave
			# Global Defaults.demo_company EMPTY. That field gates erpnext's own
			# "Delete Demo Data" navbar item, whose teardown deletes one company and
			# then walks erpnext's own demo_data fixtures — pointed at loomo's
			# multi-company dataset it would half-delete it. Leaving the field empty
			# keeps that button hidden; loomo ships its own Erase Demo Data item.
			frappe.db.set_default(DEMO_COMPANIES_KEY, "\n".join(created))

		set_demo_status("done")
		frappe.clear_messages()
	except Exception:
		set_demo_status("failed")
		# Do NOT roll back here. base.safe_create() commits after every successful
		# insert, so by the time we land in this handler most of the seed is
		# already durable and a rollback would only discard the final, partial
		# transaction while leaving thousands of committed rows behind — a worse
		# state than simply reporting the failure. Teardown is the way back.
		error_log = frappe.log_error("Loomo: failed to create demo data")
		log_demo_data_failed_notification(error_log)
		if raise_on_failure:
			raise
	finally:
		base.clear_demo_company_scope()
		base.set_max_dimensions(None)  # back to unlimited for any later bench-execute run


def ensure_base_masters():
	"""Create the framework masters the seed depends on, before it runs.

	Ordering problem this solves: frappe calls run_setup_success() ->
	install_fixtures.install() only AFTER every stage has finished
	(frappe/desk/page/setup_wizard/setup_wizard.py:144, :199). Genders are created
	there, so during loomo's demo stage no Gender record exists yet and every
	Employee insert fails with "Could not find Gender: Male" — verified on a real
	wizard run, which produced 0 Employees out of 5.

	Both helpers below are idempotent (`ignore_if_duplicate=True`), so calling
	them early is safe and frappe's own later call becomes a no-op. We call only
	these two rather than the whole install(), which also rebuilds global-search
	config and dashboards — work that is about to run anyway.

	The second block covers the standalone `bench execute loomo.setup.seed.runner.run`
	path against a site whose setup wizard never completed. There, NONE of
	erpnext's global presets exist, and the seed degrades in a way that is easy to
	misread as "the data is just thin":

	    * no Warehouse Type "Transit" -> Company.on_update() builds a Transit
	      warehouse, so EVERY Company insert dies with "Could not find Warehouse
	      Type: Transit". safe_create() swallows it, so the run continues with no
	      company in scope at all.
	    * no UOM / Item Group / Address Template -> Items, Customers and Addresses
	      then fail too, and Bank Guarantee / Payment Request / Dunning / Contract
	      all report "nothing to attach to" rather than the actual cause.

	erpnext's `install()` is exactly what its own `stage_fixtures` wizard stage
	calls, so deferring to it keeps this correct as upstream's preset list changes.

	It is gated on a sentinel record rather than on System Settings.setup_complete,
	which is deliberate: during a real wizard run setup_complete is still 0 while
	loomo's stage executes, so gating on it would re-run install() mid-wizard —
	and install() calls update_selling_defaults()/update_buying_defaults(), which
	would overwrite settings the user had just chosen. Checking for the sentinel
	instead means the wizard path (erpnext's stages run first, because
	get_stages_hooks() walks installed apps in install order) skips it entirely.
	"""
	from frappe.desk.page.setup_wizard.install_fixtures import update_genders, update_salutations

	# Guarded individually. Both rely on ignore_if_duplicate, which frappe maps from MySQL error
	# 1062 — it does NOT cover sqlite3.IntegrityError, so on a re-run against a SQLite site
	# update_genders() raises "UNIQUE constraint failed: tabGender.gender" outright. Whatever the
	# backend, these are best-effort prefills: Salutations failing must not cost us Genders, and
	# neither must cost us the ~8500 rows that follow.
	for prefill in (update_genders, update_salutations):
		try:
			prefill()
			frappe.db.commit()
		except Exception:
			frappe.db.rollback()

	if frappe.db.exists("Warehouse Type", "Transit"):
		return

	try:
		from erpnext.setup.setup_wizard.operations.install_fixtures import install

		# install() must be given a country: it does country.replace() while building the
		# Territory presets, so the default None raises AttributeError immediately.
		install(base.get_demo_country_name())

		# install() is only erpnext's `stage_fixtures`. The currency-and-price-list half
		# lives in install_defaults(), which is NOT called here because it also creates a
		# Bank Account and stamps Global Defaults.default_company — state that belongs to
		# the real site, not to demo data. Only the three pieces the seed genuinely needs
		# are taken from it:
		#
		#   1. Global Defaults.default_currency. Without it every document falls back to
		#      erpnext's built-in INR while the seeded companies are VND/USD/JPY, and each
		#      invoice dies with "Party Account <Debtors> currency (VND) and document
		#      currency (INR) should be same" — 20 lost invoices and orders, which then
		#      starve Payment Request / Dunning / Invoice Discounting / Bank Guarantee.
		#   2. Currency.enabled, or the currency cannot be selected at all.
		#   3. The two standard Price Lists. `Standard Selling` is referenced by name by
		#      Item Price, POS Profile and the Sales flows.
		currency = base.get_demo_currency()
		frappe.db.set_value("Currency", currency, "enabled", 1)

		# .save(), NOT set_single_value(): GlobalDefaults.on_update() is what pushes each
		# field into frappe.db.set_default(), and the session default is what a document
		# actually reads when it resolves its own currency. Writing the Single's field
		# directly leaves that default untouched, so every invoice still picked up erpnext's
		# built-in INR — the fix looked applied and changed nothing.
		#
		# default_company is deliberately NOT set here. On the wizard path that field is the
		# user's real company, and the seed must never point at it; every seeder resolves its
		# company through base.get_demo_companies() instead.
		global_defaults = frappe.get_doc("Global Defaults", "Global Defaults")
		global_defaults.default_currency = currency
		global_defaults.country = base.get_demo_country_name()
		global_defaults.save(ignore_permissions=True)

		for price_list, buying, selling in (
			(_("Standard Buying"), 1, 0),
			(_("Standard Selling"), 0, 1),
		):
			if frappe.db.exists("Price List", price_list):
				continue
			frappe.get_doc(
				{
					"doctype": "Price List",
					"price_list_name": price_list,
					"enabled": 1,
					"buying": buying,
					"selling": selling,
					"currency": currency,
				}
			).insert(ignore_permissions=True, ignore_if_duplicate=True)

		frappe.db.commit()
		frappe.clear_cache()
	except Exception:
		# Never let a master-prefill failure abort the run — but do leave a trail, because
		# a silent failure here is what makes the whole dataset look mysteriously thin.
		frappe.db.rollback()
		frappe.log_error("Loomo: could not install erpnext setup presets before seeding")


def log_demo_data_failed_notification(error_log):
	"""Same failure UX as erpnext's demo data: an alert plus a notification
	linking to the Error Log, rather than a hard traceback in the wizard."""
	from frappe.core.doctype.role.role import get_users
	from frappe.desk.doctype.notification_log.notification_log import make_notification_logs

	frappe.msgprint(
		_("Demo data creation failed. Check notifications for more info."),
		alert=True,
		indicator="red",
		realtime=True,
	)

	make_notification_logs(
		{
			"subject": _("Loomo demo data creation failed."),
			"type": "Alert",
			"link": get_url_to_form("Error Log", error_log.name),
		},
		get_users("System Manager"),
	)


@frappe.whitelist()
def create_demo_data(country, scale=None):
	"""Load demo data from the Desk UI, for sites past the setup wizard.

	Runs INLINE, deliberately. Backgrounding this was tried and reverted: a job enqueued onto a
	queue no worker is consuming leaves the caller reporting success against a site with no demo
	data, and worker liveness cannot be trusted from the web process (rq reports a dead worker as
	`state=idle` until its heartbeat TTL lapses — verified on a bench with no worker running).
	Slow and honest beats fast and silently empty.
	"""
	frappe.only_for("System Manager")

	if get_demo_companies():
		frappe.throw(
			_("Demo data already exists. Erase it first before loading a different region."),
			title=_("Demo Data Already Loaded"),
		)

	# Without this a second click enqueues a second concurrent seed against the same companies.
	# Both would then race on the same inserts and each would log the other's rows as
	# "existing" — the exact shape of a run that reports success and produces half a dataset.
	if get_demo_status() in ("queued", "running"):
		frappe.throw(
			_("Demo data is already being generated. Wait for it to finish."),
			title=_("Demo Data In Progress"),
		)

	setup_demo_data(country, scale=scale, raise_on_failure=True)

	return {"status": "ok", "country": validate_country(country)}


def get_demo_companies():
	"""Companies loomo seeded that still exist on the site."""
	stored = frappe.db.get_default(DEMO_COMPANIES_KEY)
	names = [n for n in (stored or "").split("\n") if n]

	return [n for n in names if frappe.db.exists("Company", n)]


def is_demo_active():
	"""Cheap boolean for the navbar conditions — avoids an exists() per company
	on every single boot.

	A queued/running seed counts as active. The companies key is only written at the END of a
	successful run, so without the status check the navbar would keep offering "Load Demo Data"
	for the whole ~90s a background seed is in flight, and a second click would start a
	concurrent one.
	"""
	# Deliberately keyed on the companies list ALONE, not on the status flag. The seed runs inline
	# in a request, so a hard kill — the gunicorn timeout is the realistic one — leaves the status
	# stuck on "running" with no companies recorded. Were that treated as active, the navbar would
	# hide "Load Demo Data" AND offer "Erase Demo Data", which then throws "No Loomo demo data
	# found": a dead end with no way out of the UI. The in-progress guard lives in
	# create_demo_data() instead, where it can be cleared.
	return bool(frappe.db.get_default(DEMO_COMPANIES_KEY))


@frappe.whitelist()
def clear_demo_data():
	"""Erase loomo's demo data.

	Note this does NOT reuse erpnext.setup.demo.clear_demo_data: that function
	deletes exactly one company and then walks erpnext's OWN demo_data JSON
	fixtures to remove masters, so pointed at loomo-seeded data it would delete
	one of several companies and leave the rest, while trying to remove master
	records that were never created. Instead we delete every company loomo
	created, which cascades its transactions via Transaction Deletion Record.
	"""
	frappe.only_for("System Manager")

	companies = get_demo_companies()
	if not companies:
		# Clear a stale in-progress flag rather than only throwing. A seed killed mid-run (the
		# gunicorn timeout) records no companies but leaves status="running", which would
		# otherwise block create_demo_data() forever with no way to reset it from the UI.
		if get_demo_status():
			set_demo_status("")
			return {"status": "ok", "deleted": [], "cleared_stale_status": True}

		frappe.throw(_("No Loomo demo data found on this site."), title=_("Nothing to Erase"))

	default_company = frappe.db.get_single_value("Global Defaults", "default_company")
	deleted = []

	for company in companies:
		if company == default_company:
			# Refuse to delete the site's real company even if it somehow ended up
			# in the demo list — that would take the user's own data with it.
			continue

		create_transaction_deletion_record(company)
		delete_company_masters(company)
		frappe.delete_doc("Company", company, ignore_permissions=True)
		deleted.append(company)

	frappe.db.set_default(DEMO_COMPANIES_KEY, "")
	set_demo_status("")

	if default_company:
		frappe.db.set_default("company", default_company)

	return {"status": "ok", "deleted": deleted}


def delete_company_masters(company):
	"""Remove company-scoped MASTER records so the Company itself can be deleted.

	Transaction Deletion Record only clears *transactions*. Masters that carry a Company link
	survive it and then block `frappe.delete_doc("Company", ...)` with a LinkExistsError, so
	teardown failed outright: measured on a seeded site, "Cannot delete or cancel because Company
	Song Hong Trading JSC is linked with POS Profile Loomo Main Store POS". The user could not
	erase demo data at all, and a failed erase followed by a reload leaves a half state.

	The list is an EXPLICIT ALLOWLIST, and that is a correction of a real mistake: deriving it
	from every Link-to-Company reference in db_schema.json is far too broad. ERPNext's
	Company.on_trash() already cascades the structural masters — Account, Cost Center, Warehouse —
	so sweeping them here deleted a live company's Cost Centers, and because the Company delete
	then still failed on a blocker this function had not handled, the company was left standing
	with no Cost Centers at all. Every subsequent seeded document against it died with
	"Could not find Row #1: Cost Center: Main - <abbr>". A teardown helper must never leave a
	company in a worse state than it found it.

	So: only masters that genuinely block Company deletion AND that ERPNext does not clean up
	itself. Verified blockers on a seeded site, in the order they appeared: POS Profile,
	Bank Account, User Permission.

	Strictly scoped: only rows belonging to `company`, which is never the site's real company
	(the caller skips Global Defaults.default_company).
	"""
	# (doctype, fieldname). User Permission is included because it references Company through a
	# DYNAMIC link (allow="Company", for_value=<name>), so it carries no Link-to-Company field at
	# all and no schema scan of Link references will ever find it.
	BLOCKING_MASTERS = (
		("POS Profile", "company"),
		("Bank Account", "company"),
	)

	removed = []
	targets = list(BLOCKING_MASTERS)

	for doctype, field in targets:
		try:
			if not frappe.db.table_exists(doctype):
				continue
			names = frappe.get_all(doctype, filters={field: company}, pluck="name")
		except Exception:
			continue

		for name in names:
			try:
				frappe.delete_doc(doctype, name, force=True, ignore_permissions=True,
				                  ignore_missing=True, delete_permanently=True)
				# Commit per document. rollback() is TRANSACTION-WIDE, not per-document, so with a
				# single commit at the end of the loop one stubborn row rolled back every
				# successful delete before it — POS Profile really did delete, then got restored
				# by the next failure's rollback, and teardown still died on it. Same reason
				# base.safe_create() commits per insert.
				frappe.db.commit()
				removed.append((doctype, name))
			except Exception:
				# A leftover row that still will not delete is reported by the Company delete
				# that follows; swallowing here keeps one stubborn master from aborting teardown
				# of the other seven companies.
				frappe.db.rollback()

	# hrms records that block the Company delete (Expense Claim Type account rows and the like).
	try:
		from loomo.setup.seed import hrm

		if hrm.hrms_installed():
			removed.extend(hrm.delete_company_data(company))
	except Exception:
		frappe.db.rollback()

	# User Permission points at Company via a dynamic link, so it needs its own query.
	try:
		for name in frappe.get_all("User Permission",
		                          filters={"allow": "Company", "for_value": company},
		                          pluck="name"):
			try:
				frappe.delete_doc("User Permission", name, force=True, ignore_permissions=True,
				                  ignore_missing=True, delete_permanently=True)
				frappe.db.commit()
				removed.append(("User Permission", name))
			except Exception:
				frappe.db.rollback()
	except Exception:
		pass

	return removed


def create_transaction_deletion_record(company):
	"""Delete a company's transactions before deleting the company itself.

	Same approach erpnext uses in its own demo teardown — a Company cannot be
	deleted while submitted documents still link to it.
	"""
	record = frappe.new_doc("Transaction Deletion Record")
	record.company = company
	record.process_in_single_transaction = True
	record.save(ignore_permissions=True)

	record.generate_to_delete_list()
	record.reload()

	record.submit()
	record.start_deletion_tasks()
