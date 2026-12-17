"""Post-install / post-migrate aggregator — calls each domain module's self-healing patch.
Kept separate from theme.py/desktop_icons.py/print_formats.py because this
one function doesn't belong to a single concern, it orchestrates several
(matches erpnext's own pattern of a thin top-level entrypoint, e.g.
`erpnext.setup.install.after_install`, that calls into domain-specific
setup functions rather than containing that logic itself)."""

import frappe

from loomo.desktop_icons import repoint_desktop_icons
from loomo.erp.product_flow import ensure_custom_fields as ensure_product_flow_fields
from loomo.erp.sales_flow import ensure_custom_fields as ensure_sales_flow_fields
from loomo.theme import apply_default_desk_theme, create_property_setters


def sync_navbar_items():
    """Push standard_navbar_items into Navbar Settings.

    frappe only syncs these during migrate, so a site that was installed and then driven straight
    through the setup wizard never got loomo's "Load Demo Data" / "Erase Demo Data" entries — the
    menu showed only erpnext's own "Delete Demo Data", which loomo deliberately keeps hidden by
    leaving Global Defaults.demo_company empty. Net effect: no way to load or erase demo data from
    the UI at all. Verified on a real site: the hook had all 3 items, Navbar Settings had 1.
    """
    from frappe.core.doctype.navbar_settings.navbar_settings import sync_standard_items

    sync_standard_items()



# Languages loomo ships a locale/<code>.po for. Japanese has no translation in frappe or erpnext
# at all, so loomo/locale/ja.po carries both apps' strings, not only loomo's own.
SHIPPED_LANGUAGES = ("vi", "ja")


def ensure_languages():
    """Guarantee the Language list is populated and Vietnamese and Japanese are selectable.

    Loomo is a Vietnam-first product and ships locale/vi.po, so a site where "vi" does not exist
    is broken by definition: the Select Language dialog returns "Không có kết quả" for `vi` and the
    shipped translations can never be applied.

    frappe creates these records from frappe/geo/languages.csv via sync_languages(), but only from
    frappe/utils/install.py (frappe's own after_install) and frappe/migrate.py. A site built
    without those completing has an empty or partial Language table — the same class of gap that
    left erpnext's Contact custom fields missing and killed ~500 seeded documents.

    Calling frappe's own function rather than inserting a hand-made "vi" row keeps the whole list
    correct (82 languages) and stays right as upstream's CSV changes. It is idempotent: every row
    is guarded by `if not frappe.db.exists("Language", ...)`.
    """
    from frappe.core.doctype.language.language import sync_languages

    sync_languages()

    # Enabled explicitly: a disabled Language is filtered out of the picker, so it would still be
    # unselectable even though the record exists. frappe/geo/languages.csv ships both disabled.
    for code in SHIPPED_LANGUAGES:
        if frappe.db.exists("Language", code):
            frappe.db.set_value("Language", code, "enabled", 1, update_modified=False)


def compile_shipped_translations():
    """Compile every app's .po files of the shipped languages into sites/assets/locale.

    frappe reads only those compiled .mo files, and they live under sites/, a bind mount the deploy
    never refreshes: on Dev frappe.mo held 5 entries, hrms had none and erpnext's dated from July.
    Every deploy runs migrate, so compiling here keeps them in step with the code without a
    deploy-script change. Only the shipped languages, to keep migrate fast.
    """
    from frappe.gettext.translate import compile_translations
    from frappe.translate import clear_cache

    for code in SHIPPED_LANGUAGES:
        compile_translations(locale=code, force=True)
    clear_cache()


def disable_frappe_mcp():
	"""Keep Frappe's own MCP endpoint switched off.

	Frappe 16.5x ships an MCP server and a patch that turns it on (System Settings.enable_mcp).
	Loomo does not serve MCP, so an endpoint with no policy or audit of its own stays off; it is
	turned off on every migrate. On a Frappe without the setting the value reads as empty and
	nothing happens.
	"""
	if frappe.db.get_single_value("System Settings", "enable_mcp"):
		frappe.db.set_single_value("System Settings", "enable_mcp", 0)


def disable_update_notification():
	"""Keep Frappe's "New updates are available" popup switched off.

	Frappe shows it to System Managers when a newer Frappe/ERPNext/HRMS release exists. Loomo's
	team decides when to take an upstream release, so the popup only confuses users and shows
	upstream product names. Turned off on install and on every migrate, like disable_frappe_mcp.
	"""
	if not frappe.db.get_single_value("System Settings", "disable_system_update_notification"):
		frappe.db.set_single_value("System Settings", "disable_system_update_notification", 1)


def disable_product_suggestion():
	"""Hide frappe's sidebar ads ("Switch to Frappe CRM", "Switch to Helpdesk") on the CRM and
	Support workspaces. The sidebar reads the flag from the defaults, which only a full
	System Settings save writes, so both are set here.
	"""
	if not frappe.db.get_single_value("System Settings", "disable_product_suggestion"):
		frappe.db.set_single_value("System Settings", "disable_product_suggestion", 1)
	if frappe.db.get_default("disable_product_suggestion") != "1":
		frappe.db.set_default("disable_product_suggestion", 1)


def rename_settings_icon():
	"""Show the "ERPNext Settings" desktop icon as "Settings".

	The fixture says label "Settings", but the icon's name comes from its label and a fixture import
	keeps the label of an existing record, so the old text stayed on every site that already had the
	icon. Only the label changes; the record name and its route stay, so links keep working.

	The "Frappe Framework" and "Frappe HR" icons are renamed by translation (translations/en.csv)
	instead: labels are unique ("Framework" is taken by loomo's own icon) and child icons find their
	App icon by label, so changing those labels would break the HR group.
	"""
	if frappe.db.exists("Desktop Icon", "ERPNext Settings") and \
		frappe.db.get_value("Desktop Icon", "ERPNext Settings", "label") != "Settings":
		frappe.db.set_value("Desktop Icon", "ERPNext Settings", "label", "Settings", update_modified=False)


def hide_frappe_support():
	"""Hide frappe's "Frappe Support" entry in the user menu.

	It comes from frappe's standard_navbar_items, so loomo cannot remove it; migrate keeps the
	hidden flag of an item that already exists.
	"""
	for name in frappe.get_all("Navbar Item", filters={"item_label": "Frappe Support", "hidden": 0},
		pluck="name"):
		frappe.db.set_value("Navbar Item", name, "hidden", 1, update_modified=False)
	frappe.clear_cache()


def ensure_hr_masters():
	"""Leave / Expense Claim / Employment Types on a site that has hrms.

	hrms creates these in its own after_install, but a failed or interrupted install leaves them
	empty (seen on dev: all three at 0 while the app showed as installed), and every HR form then
	has nothing to pick. Nothing is created for a doctype that already has rows.
	"""
	from loomo.setup.seed import hrm

	if hrm.hrms_installed():
		hrm.ensure_hr_masters(only_if_empty=True)


def _run_setup(label):
	"""Every step is independent, so one failure must not skip the rest.

	The theme step in particular used to be reachable only via after_migrate, which meant a plain
	`bench install-app loomo` left the reskin inert (see apply_default_desk_theme's docstring).
	If, say, one step fails on a site, the theme must still be applied.
	"""
	for step in (create_property_setters, apply_default_desk_theme, sync_navbar_items, ensure_languages,
	             repoint_desktop_icons, ensure_sales_flow_fields,
	             ensure_product_flow_fields, ensure_hr_masters, disable_frappe_mcp,
	             disable_update_notification, disable_product_suggestion, rename_settings_icon,
	             hide_frappe_support, compile_shipped_translations):
		try:
			step()
			frappe.db.commit()
		except Exception:
			frappe.db.rollback()
			frappe.log_error("Loomo %s: %s failed" % (label, step.__name__))


def after_migrate():
	_run_setup("after_migrate")


def after_install():
	"""Registered as the `after_install` hook.

	Its absence was a real bug, not an omission for brevity: `after_migrate` does NOT run on
	`bench install-app`, so on a fresh install the desk_theme Property Setters were never created
	and no user ever got `desk_theme = "Loomo Light"`. The Desk then rendered
	`data-theme-mode="light"` and every Loomo token — all of which are scoped under
	`[data-theme="loomo light"]` — stayed inert until the user opened the theme switcher by hand.
	"""
	_run_setup("after_install")
