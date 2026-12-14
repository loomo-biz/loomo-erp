import frappe

from loomo.desktop_icons import LOOMO_ICON_ORIGINAL_APP


@frappe.whitelist()
def switch_theme(theme):
	if theme in ["Loomo Light"]:
		frappe.db.set_value("User", frappe.session.user, "desk_theme", theme)
		# Clear user cache
		frappe.cache.hdel("user_stats", frappe.session.user)
		frappe.clear_document_cache("User", frappe.session.user)


def extend_bootinfo(bootinfo):
	bootinfo["app_name"] = "loomo"
	bootinfo["app_title"] = "Loomo"

	# Read the user's saved theme
	user_theme = frappe.get_cached_value("User", frappe.session.user, "desk_theme")

	# If empty or one of the built-in themes, default to "Loomo Light"
	if not user_theme or user_theme in ("Light", "Dark", "Automatic"):
		bootinfo["desk_theme"] = "Loomo Light"
	else:
		bootinfo["desk_theme"] = user_theme

	# Consumed by loomo.bundle.js's SidebarHeader.build_folder_map patch — see
	# LOOMO_ICON_ORIGINAL_APP's docstring (loomo/desktop_icons.py) for why.
	bootinfo["loomo_icon_original_app"] = LOOMO_ICON_ORIGINAL_APP

	# Gates the Load/Erase Demo Data navbar items (standard_navbar_items in
	# hooks.py). Loomo tracks its own demo state instead of reusing
	# Global Defaults.demo_company, which is what erpnext's own teardown button
	# reads — see the hook's comment for why that must stay empty.
	from loomo.setup.demo import is_demo_active

	bootinfo["loomo_demo_active"] = is_demo_active()

	# The dock rail and the apps screen draw each app's own logo (ERPNext's blue E, Frappe HR's
	# green mark). Loomo is the product, so every app shows Loomo's logo.
	logo = (frappe.get_hooks("app_logo_url", app_name="loomo") or [None])[0]
	if logo:
		for app in bootinfo.get("app_data") or []:
			app["app_logo_url"] = logo


LOOMO_THEME = "Loomo Light"
BUILTIN_THEMES = ("Light", "Dark", "Automatic")


def apply_default_desk_theme():
	"""Persist the Loomo theme onto existing users, then drop the cached bootinfo.

	This is what makes the reskin apply on the FIRST load after an install instead of only after
	the user manually opens the theme switcher.

	The chain that was broken:
	  * Every Loomo token is scoped under `[data-theme="loomo light"]`
	    (public/scss/loomo/light/*.scss).
	  * That attribute is rendered server-side from `desk_theme`
	    (frappe/www/desk.html:2 -> `data-theme-mode="{{ desk_theme.lower() }}"`), and
	    frappe.ui.set_theme() then RE-STAMPS `data-theme` from `data-theme-mode` on every desk
	    load (theme_switcher.js:154-163). So the head_html early-stamp in hooks.py is overwritten
	    on the Desk — whatever `data-theme-mode` says wins.
	  * desk.py:56 takes that value from `boot.get("desk_theme")`, where `boot` is
	    `frappe.sessions.get()` — the CACHED session bootinfo.
	  * A pre-existing user (Administrator on any real site) has `desk_theme = "Light"` stored, so
	    extend_bootinfo's `if not user_theme` fallback never fires for them, and the cached boot
	    keeps serving "light" regardless.

	Toggling the theme by hand worked only because switch_theme() writes a real `desk_theme` value
	AND invalidates that user's document cache — which is precisely the two things done here, for
	every user, at install/migrate time.

	Only built-in themes are overwritten: a user who has deliberately chosen a different Loomo
	theme keeps it.
	"""
	users = frappe.get_all(
		"User",
		filters={"user_type": "System User"},
		fields=["name", "desk_theme"],
	)

	changed = 0
	for user in users:
		if user.desk_theme and user.desk_theme not in BUILTIN_THEMES:
			continue
		# update_modified=False: this is a cosmetic default, not a user edit, and bumping
		# `modified` on every user each migrate invalidates far more cache than it needs to.
		frappe.db.set_value("User", user.name, "desk_theme", LOOMO_THEME, update_modified=False)
		frappe.clear_document_cache("User", user.name)
		changed += 1

	# The load-bearing line. frappe.clear_cache() drops the cached session bootinfo for every
	# user; without it desk.py keeps reading a `boot` built before loomo was installed, and the
	# theme still will not apply until something else invalidates it. clear_cache(doctype="User")
	# — which create_property_setters() already did — only clears the User META, not the boot.
	frappe.clear_cache()

	return changed


def create_property_setters():
	# Create/Update Property Setter for User desk_theme options
	if not frappe.db.exists("Property Setter", {"doc_type": "User", "field_name": "desk_theme", "property": "options"}):
		frappe.get_doc({
			"doctype": "Property Setter",
			"doctype_or_field": "DocField",
			"doc_type": "User",
			"field_name": "desk_theme",
			"property": "options",
			"value": "Loomo Light",
			"property_type": "Select"
		}).insert(ignore_permissions=True)
	else:
		frappe.db.set_value(
			"Property Setter",
			{"doc_type": "User", "field_name": "desk_theme", "property": "options"},
			"value",
			"Loomo Light"
		)

	# Create/Update Property Setter for User desk_theme default
	if not frappe.db.exists("Property Setter", {"doc_type": "User", "field_name": "desk_theme", "property": "default"}):
		frappe.get_doc({
			"doctype": "Property Setter",
			"doctype_or_field": "DocField",
			"doc_type": "User",
			"field_name": "desk_theme",
			"property": "default",
			"value": "Loomo Light",
			"property_type": "Select"
		}).insert(ignore_permissions=True)
	else:
		frappe.db.set_value(
			"Property Setter",
			{"doc_type": "User", "field_name": "desk_theme", "property": "default"},
			"value",
			"Loomo Light"
		)

	frappe.clear_cache(doctype="User")
