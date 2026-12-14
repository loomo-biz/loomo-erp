"""Download route: Frappe checks permission, then serves the bytes it reads from S3."""

import mimetypes
import os
from urllib.parse import quote

import frappe
from frappe import _
from frappe.core.doctype.access_log.access_log import make_access_log
from frappe.core.doctype.file.utils import find_file_by_url
from frappe.utils.response import FORCE_DOWNLOAD_EXTENSIONS
from werkzeug.wrappers import Response

from loomo.s3.s3_client import get_client, get_config, is_missing_object
from loomo.s3.storage import DOWNLOAD_ROUTE, LEGACY_DOWNLOAD_ROUTE, key_from_url

CHUNK_SIZE = 64 * 1024


@frappe.whitelist(allow_guest=True)
def download(key: str | None = None) -> Response:
	"""Serve an S3-stored file after checking permission.

	The bytes go through Frappe rather than a redirect to a presigned S3 URL: S3 is reachable only
	inside the deployment's network (a firewall usually admits only the containers), so a
	browser sent there timed out, and the bucket stays off the internet.

	allow_guest is needed for public files (website logos and images); private
	files are still gated below, per file rather than per session.
	"""
	if not key:
		raise frappe.PermissionError(_("Missing file key"))

	urls = _candidate_urls(key)
	if not frappe.db.exists("File", {"file_url": ["in", urls]}):
		raise frappe.DoesNotExistError(_("File not found"))

	file_doc = _downloadable_file(urls)
	if not file_doc:
		raise frappe.PermissionError(_("Not permitted"))

	if file_doc.is_private:
		make_access_log(doctype="File", document=file_doc.name, file_type=os.path.splitext(file_doc.file_name)[1][1:])

	s3_key = key_from_url(file_doc.file_url)
	try:
		obj = get_client().get_object(Bucket=get_config()["bucket"], Key=s3_key)
	except Exception as exc:
		if is_missing_object(exc):
			raise frappe.DoesNotExistError(_("File not found")) from exc
		frappe.log_error(title="loomo.s3: download failed", message=f"key={s3_key}\n{frappe.get_traceback()}")
		frappe.throw(_("File storage is unavailable. Please try again later."), exc=frappe.ServiceUnavailableError)

	return _file_response(file_doc, obj)


def _file_response(file_doc, obj) -> Response:
	# The headers frappe's send_private_file gives a file on disk: the type from the name, and the
	# types a browser would run (svg, html...) only as a download.
	filename = file_doc.file_name
	as_attachment = os.path.splitext(filename)[1].lower() in FORCE_DOWNLOAD_EXTENSIONS
	headers = {
		"Content-Type": mimetypes.guess_type(filename)[0] or "application/octet-stream",
		"Content-Disposition": f"{'attachment' if as_attachment else 'inline'}; filename*=UTF-8''{quote(filename)}",
		"X-Content-Type-Options": "nosniff",
		# A shared cache (Cloudflare) must never hand one user's private file to another.
		"Cache-Control": "private, max-age=3600" if file_doc.is_private else "public, max-age=3600",
	}
	if obj.get("ContentLength") is not None:
		headers["Content-Length"] = str(obj["ContentLength"])

	return Response(_stream(obj["Body"]), headers=headers, direct_passthrough=True)


def _stream(body):
	# In chunks, so a large file is never held whole in a worker's memory.
	try:
		yield from body.iter_chunks(CHUNK_SIZE)
	finally:
		body.close()


def _candidate_urls(key: str) -> list[str]:
	# Looked up by file_url, not file_name: two files can share a name, but the
	# key carries site and private/public scope so the URL is unique.
	# New rows hold the key as-is; rows written before that hold it percent-encoded,
	# and a row the patch has not rewritten yet still holds the old route.
	return [
		f"{route}?key={value}"
		for value in dict.fromkeys((key, quote(key, safe="")))
		for route in (DOWNLOAD_ROUTE, LEGACY_DOWNLOAD_ROUTE)
	]


def _downloadable_file(urls: list[str]):
	"""The first File row for these URLs the user may read, by frappe's own rule for a private file
	on disk (download_private_file): its owner, a share, or read access to a document it is attached
	to. File.validate_private_file_access does not fit here: it skips the row it is called on, so a
	file with a single row passed for every signed-in user.
	"""
	for url in urls:
		if file_doc := find_file_by_url(url):
			return file_doc

	return None
