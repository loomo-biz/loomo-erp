import frappe

from loomo.hrm.desktop_icons import HR_ICONS, HR_ORIGINAL_APP

LOOMO_DESKTOP_ICONS = [
	"Selling", "Accounts Setup", "Assets", "Banking", "Budget", "Buying",
	"ERPNext Settings", "Financial Reports", "Invoicing", "Manufacturing",
	"Organization", "Payments", "Projects", "Quality", "Share Management",
	"Stock", "Subcontracting", "Subscription", "Taxes",
	"CRM", "Support", "ERPNext",
	"Automation", "Build", "Data", "Email", "Integrations", "Printing",
	"System", "Users", "Website",
	"Framework",
	*HR_ICONS,
]


LOOMO_ICON_ORIGINAL_APP = {
	"Selling": "erpnext", "Accounts Setup": "erpnext", "Assets": "erpnext",
	"Banking": "erpnext", "Budget": "erpnext", "Buying": "erpnext",
	"ERPNext Settings": "erpnext", "Financial Reports": "erpnext",
	"Invoicing": "erpnext", "Manufacturing": "erpnext", "Organization": "erpnext",
	"Payments": "erpnext", "Projects": "erpnext", "Quality": "erpnext",
	"Share Management": "erpnext", "Stock": "erpnext", "Subcontracting": "erpnext",
	"Subscription": "erpnext", "Taxes": "erpnext",
	"CRM": "erpnext", "Support": "erpnext", "ERPNext": "erpnext",
	"Automation": "frappe", "Build": "frappe", "Data": "frappe", "Email": "frappe",
	"Integrations": "frappe", "Printing": "frappe", "System": "frappe",
	"Users": "frappe", "Website": "frappe",
	"Framework": "frappe",
	**{label: HR_ORIGINAL_APP for label in HR_ICONS},
}


def repoint_desktop_icons():
	"""Idempotent SAFETY NET, not the primary fix — the primary fix is the
	on-disk fixture file at loomo/desktop_icon/<scrub(label)>.json for every
	label above (app: "loomo", modeled on the original erpnext/frappe file).

	Discovered the hard way (2026-07-23): a bare `frappe.db.set_value(...,
	"app", "loomo")` with NO matching file is actively unsafe, not just
	"the DB way of doing it" — `apps/frappe/frappe/model/sync.py`'s
	`remove_orphan_entities()` runs on every `bench migrate` and, for every
	"app-level entity" (Desktop Icon is one), checks whether
	`<frappe.get_app_path(record.app)>/desktop_icon/<scrub(name)>.json` exists;
	if not, it DELETES the record outright (not just resets its `app` field).
	A DB-only repoint survives until the next full `bench migrate`, at which
	point it gets silently destroyed — this happened for real on this exact
	site (all 28 originally-repointed icons were deleted in one migrate,
	verified via `frappe.get_all("Desktop Icon", ...)` before/after). The
	fixture file is what makes `remove_orphan_entities()` find a match and
	leave the record alone. This function now only re-wins the rare case where
	a record exists but its `app` field drifted back (e.g. a fresh install
	before its first migrate has synced the loomo fixture files yet) —
	clear_desktop_icons_cache() still needs to run either way."""
	for label in LOOMO_DESKTOP_ICONS:
		if frappe.db.exists("Desktop Icon", label) and \
			frappe.db.get_value("Desktop Icon", label, "app") != "loomo":
			frappe.db.set_value("Desktop Icon", label, "app", "loomo", update_modified=False)
	for label in HR_ICONS:
		if frappe.db.exists("Desktop Icon", label) and frappe.db.get_value("Desktop Icon", label, "parent_icon"):
			frappe.db.set_value("Desktop Icon", label, "parent_icon", "", update_modified=False)
	try:
		from frappe.desk.doctype.desktop_icon.desktop_icon import clear_desktop_icons_cache
		clear_desktop_icons_cache()
	except Exception:
		pass
