"""Local copies of S3-stored files, for Frappe code that opens a File by path.

Registered as the `get_file_local_path` hook, which frappe's File.get_full_path() calls (see the
LOOMO block in frappe/frappe/core/doctype/file/file.py). Frappe opens the returned path directly in
get_content(), the chart of accounts importer, data import and the duplicate check of upload_file.
"""

import os

from frappe.utils import get_files_path

from loomo.s3.s3_client import get_client, get_config, is_configured
from loomo.s3.storage import key_from_url


def local_path(file_doc) -> str | None:
	"""Path of a local copy of an S3-stored file, downloaded on first use.

	None when the file is not in S3 or S3 is not configured, so frappe uses its own path. When the
	download fails the path is still returned, with nothing there: exists_on_disk() then reads False
	(upload_file's duplicate check relies on that), where frappe's own path for a download URL would
	throw "Cannot access file path".
	"""
	key = key_from_url(file_doc.file_url)
	if not key or not is_configured():
		return None
	path = get_files_path(file_doc.file_name, is_private=file_doc.is_private)
	if os.path.exists(path):
		return path
	try:
		os.makedirs(os.path.dirname(path), exist_ok=True)
		obj = get_client().get_object(Bucket=get_config()["bucket"], Key=key)
		with open(path, "wb") as f:
			f.write(obj["Body"].read())
	except Exception:
		pass
	return path
