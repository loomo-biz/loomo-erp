"""Handlers for the File doctype's write_file / delete_file_data_content hooks."""

import os
from urllib.parse import parse_qs, urlparse

import frappe
from frappe.utils import get_files_path

from loomo.s3.s3_client import build_key, get_client, get_config, is_configured

# Must stay under one of frappe's URL_PREFIXES ("http://", "https://",
# "/api/method/") so File.is_remote_file returns True and core stops reading
# the file from disk.
DOWNLOAD_ROUTE = "/api/method/loomo.s3.api.download"

# The route this code used while S3 support was the separate `loomo_s3` app.
# Existing File rows still carry it, so every reader accepts both. New uploads
# only ever write DOWNLOAD_ROUTE; the patch in loomo/patches/ rewrites the old
# rows, and this constant is what makes the window between deploy and patch
# harmless.
LEGACY_DOWNLOAD_ROUTE = "/api/method/loomo_s3.api.download"


def upload_to_s3(file_doc):
	"""Store content on S3 and return the same shape as save_file_on_filesystem.

	file_url points back at Frappe rather than straight at S3. Pointing at S3
	would drop Frappe's permission check on private files, and a presigned URL
	expires while file_url is stored forever.

	A site with no bucket configured keeps Frappe's own disk storage, so the app
	can be deployed before S3 exists for that site.
	"""
	if not is_configured():
		return file_doc.save_file_on_filesystem()

	cfg = get_config()
	key = build_key(file_doc.file_name, file_doc.is_private)

	try:
		get_client().put_object(
			Bucket=cfg["bucket"],
			Key=key,
			Body=file_doc._content,
			ContentType=file_doc.content_type or "application/octet-stream",
		)
	except Exception:
		# frappe.throw answers 417, which the upload dialog shows as is; any other error reaches the
		# user as "Server error during upload. The file might be corrupted.".
		frappe.log_error(title="loomo.s3: upload failed", message=f"key={key}\n{frappe.get_traceback()}")
		frappe.throw(frappe._("File storage is unavailable. Please try again later."))

	# Unencoded, like frappe's own /private/files/... urls: the desk encodes
	# file_url itself, so encoding it here would encode it twice.
	file_doc.file_url = f"{DOWNLOAD_ROUTE}?key={key}"

	# Also cache content to local disk so immediate reads don't need a roundtrip to S3
	local_path = get_files_path(file_doc.file_name, is_private=file_doc.is_private)
	try:
		os.makedirs(os.path.dirname(local_path), exist_ok=True)
		content = file_doc._content
		if isinstance(content, str):
			content = content.encode()
		with open(local_path, "wb") as f:
			f.write(content)
	except Exception:
		pass

	return {"file_name": file_doc.file_name, "file_url": file_doc.file_url}


def delete_from_s3(file_doc, only_thumbnail: bool = False):
	key = key_from_url(file_doc.file_url)
	if not key:
		# Stored on disk (no bucket when it was uploaded, or before S3 was enabled):
		# the hook replaces frappe's own delete, so do what frappe would have done.
		file_doc.delete_file_from_filesystem(only_thumbnail=only_thumbnail)
		return

	# Also delete local cached copy if present
	local_path = get_files_path(file_doc.file_name, is_private=file_doc.is_private)
	if os.path.exists(local_path):
		try:
			os.remove(local_path)
		except OSError:
			pass

	if not is_configured():
		frappe.log_error(
			title="loomo.s3: S3 object left behind",
			message=f"key={key}\nfile={file_doc.name}\nS3 is no longer configured for this site.",
		)
		return

	try:
		get_client().delete_object(Bucket=get_config()["bucket"], Key=key)
	except Exception:
		# An object already gone from S3 must not block deleting the record,
		# or the user ends up with a File they cannot remove.
		frappe.log_error(
			title="loomo.s3: failed to delete object",
			message=f"key={key}\nfile={file_doc.name}\n{frappe.get_traceback()}",
		)


def key_from_url(file_url: str | None) -> str | None:
	"""Return the S3 key, or None for files this app does not own."""
	if not file_url:
		return None
	if not file_url.startswith((DOWNLOAD_ROUTE, LEGACY_DOWNLOAD_ROUTE)):
		return None

	return parse_qs(urlparse(file_url).query).get("key", [None])[0]
