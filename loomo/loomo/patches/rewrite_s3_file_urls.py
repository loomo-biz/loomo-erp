"""Point File rows written by the old `loomo_s3` app at the merged module.

S3 support used to be a separate app, so every file it stored carries

    /api/method/loomo_s3.api.download?key=...

in `tabFile.file_url`. That string is a *method path*: Frappe resolves it by
importing the module, so once `loomo_s3` is no longer installed the URL 404s and
the attachment becomes unreachable. The bytes in S3 are untouched — only the
pointer is stale.

Rewriting just the route prefix keeps the `?key=` query intact, which is what
actually locates the object, so no file is re-uploaded or moved.

`loomo.s3.storage.key_from_url` and `api._candidate_urls` accept both routes,
so a site that has not run this patch yet still serves its files. This patch is
what makes that fallback stop being load-bearing.
"""

import frappe

from loomo.s3.storage import DOWNLOAD_ROUTE, LEGACY_DOWNLOAD_ROUTE


def execute():
	# "_" is a LIKE wildcard, so the unescaped "loomo_s3" also matched the new
	# "loomo.s3" route and every current row was reported as rewritten.
	legacy_pattern = LEGACY_DOWNLOAD_ROUTE.replace("\\", "\\\\").replace("_", "\\_").replace("%", "\\%")
	rows = frappe.db.sql(
		"""SELECT name, file_url FROM `tabFile` WHERE file_url LIKE %s""",
		(legacy_pattern + "%",),
		as_dict=True,
	)
	if not rows:
		return

	for row in rows:
		frappe.db.set_value(
			"File",
			row.name,
			"file_url",
			DOWNLOAD_ROUTE + row.file_url[len(LEGACY_DOWNLOAD_ROUTE) :],
			update_modified=False,
		)

	frappe.db.commit()
	print(f"loomo.s3: rewrote {len(rows)} File url(s) from loomo_s3 to loomo.s3")
