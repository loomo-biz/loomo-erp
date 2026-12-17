"""Custom `bench` subcommands for loomo — auto-discovered by
`frappe.utils.bench_helper.get_app_commands()` (imports `<app>.commands` and
reads its `commands` list), the same mechanism frappe/erpnext use for their
own commands/ folders (see e.g. apps/frappe/frappe/commands/gettext.py).

Translation tooling, targeting loomo's OWN loomo/locale/<lang>.po — matching
frappe/erpnext's real structure exactly (they ship `<app>/locale/main.pot` +
`<app>/locale/<lang>.po`, compiled to `sites/assets/locale/<lang>/
LC_MESSAGES/<app>.mo`, no `translations/` folder at all). loomo used to ship
a `loomo/translations/vi.csv` (the older, now-frappe/erpnext-abandoned CSV
mechanism) — it was migrated into `loomo/locale/vi.po` (all ~9785 entries)
and the CSV file removed, so loomo follows erpnext's own app-folder structure.

IMPORTANT — never translate by editing apps/frappe or apps/erpnext's own
locale/*.po files directly: upstream frappe and erpnext files are
not edited, so those files stay pristine for clean upstream merges. Ship any new translation in loomo/locale/<lang>.po instead —
since loomo loads after erpnext (required_apps=["erpnext"]) and after
frappe, its own .po/.mo entries can add anything either core app is missing,
without ever touching their files (get_translations_from_apps() merges every
installed app's CSV+MO in install order, later apps winning).

Usage:
    bench --site <site> loomo-extract-untranslated vi loomo/scripts_output/vi_untranslated.csv \\
        --po apps/frappe/frappe/locale/vi.po --po apps/erpnext/erpnext/locale/vi.po

    # ... fill in the msgstr column for rows you want to translate ...

    bench --site <site> loomo-apply-translations vi loomo/scripts_output/vi_untranslated.csv

    # then compile + bust the cache to make it live:
    bench --site <site> compile-po-to-mo --app loomo --locale vi --force
    bench --site <site> clear-cache
"""

import csv
import os

import click
from babel.messages.pofile import read_po
from frappe.commands import get_site, pass_context
from frappe.utils.bench_helper import CliCtxObj


@click.command("loomo-extract-untranslated", help="Loomo: export strings with no translation anywhere (frappe/erpnext/loomo) to a CSV")
@click.argument("lang")
@click.argument("out_csv")
@click.option("--po", "po_paths", multiple=True, required=True, help="Path to a real .po file to source candidate strings from (repeatable) — e.g. apps/frappe/frappe/locale/<lang>.po")
@click.option("--min-length", default=1, help="Skip msgids shorter than this many characters")
@pass_context
def loomo_extract_untranslated(context: CliCtxObj, lang, out_csv, po_paths, min_length):
	import frappe
	import frappe.translate
	from babel.messages.pofile import read_po

	site = get_site(context)
	frappe.init(site)
	frappe.connect()
	try:
		# The live, fully-merged dict (every installed app's CSV + .mo,
		# already-loaded loomo/translations/<lang>.csv included) — this is
		# what actually reaches the UI, so it's the correct "already covered"
		# check, not just "is this specific .po file's own msgstr blank".
		already_translated = frappe.translate.get_all_translations(lang)
	finally:
		frappe.destroy()

	seen = {}
	for po_path in po_paths:
		with open(po_path, encoding="utf-8") as f:
			catalog = read_po(f)

		for message in catalog:
			msgid = message.id
			if isinstance(msgid, (list, tuple)):
				msgid = msgid[0]
			msgid = (msgid or "").strip()
			if not msgid or len(msgid) < min_length:
				continue
			if msgid in already_translated:
				continue
			if msgid in seen:
				continue

			locations = "; ".join(f"{loc[0]}:{loc[1]}" for loc in message.locations)[:200]
			seen[msgid] = {"msgid": msgid, "msgstr": "", "source_files": locations}

	os.makedirs(os.path.dirname(out_csv) or ".", exist_ok=True)
	with open(out_csv, "w", encoding="utf-8", newline="") as f:
		writer = csv.DictWriter(f, fieldnames=["msgid", "msgstr", "source_files"])
		writer.writeheader()
		for row in seen.values():
			writer.writerow(row)

	click.echo(f"Wrote {len(seen)} genuinely-untranslated '{lang}' strings to {out_csv}")
	click.echo(f"(cross-referenced against {len(already_translated)} already-translated strings from every installed app)")


@click.command("loomo-apply-translations", help="Loomo: merge a filled-in translation CSV into loomo's own locale/<lang>.po")
@click.argument("lang")
@click.argument("csv_path")
@pass_context
def loomo_apply_translations(context: CliCtxObj, lang, csv_path):
	from frappe.gettext.translate import get_po_path, write_catalog

	site = get_site(context)
	import frappe

	frappe.init(site)
	try:
		po_path = get_po_path("loomo", lang)
		if not po_path.exists():
			click.echo(f"{po_path} does not exist yet — run `bench create-po-file {lang} --app loomo` first.")
			return

		with open(po_path, "rb") as f:
			catalog = read_po(f)

		merged, skipped = 0, 0
		with open(csv_path, encoding="utf-8") as f:
			reader = csv.DictReader(f)
			for row in reader:
				msgid = (row.get("msgid") or "").strip()
				msgstr = (row.get("msgstr") or "").strip()
				if not msgid or not msgstr:
					skipped += 1
					continue

				existing = catalog.get(msgid)
				if existing:
					existing.string = msgstr
				else:
					catalog.add(msgid, string=msgstr)
				merged += 1

		written_path = write_catalog("loomo", catalog, lang)
	finally:
		frappe.destroy()

	click.echo(f"Merged {merged} translations into {written_path} ({skipped} rows skipped — blank msgid/msgstr)")
	click.echo(f"Run `bench --site {site} compile-po-to-mo --app loomo --locale {lang} --force` "
		f"then `bench --site {site} clear-cache` next to make this live.")


commands = [
	loomo_extract_untranslated,
	loomo_apply_translations,
]
