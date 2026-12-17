"""Custom File doctype supporting transparent S3 storage."""

import os
import frappe
from frappe import _
from frappe.core.doctype.file.file import (
	FILE_ENCODING_OPTIONS,
	OLE_FILE_SIGNATURE,
	File,
	decode_file_content,
)
from frappe.utils import get_files_path
from loomo.s3.s3_client import get_client, get_config, is_configured
from loomo.s3.storage import key_from_url


class LoomoFile(File):
	"""File doctype override with transparent S3 integration.

	When files are stored in S3, Frappe core's File.get_content() and
	File.get_full_path() fail because file_url is a remote URL (/api/method/...)
	which open() cannot read from disk.

	This class lazily fetches S3 content and provides a valid local filesystem
	path so that features like Chart of Accounts Importer, Data Import, and
	attachment readers work seamlessly.
	"""

	def exists_on_disk(self) -> bool:
		"""Check if file exists locally or can be retrieved from S3.

		Avoids unhandled NoSuchKey exceptions during duplicate check in upload_file.
		"""
		key = key_from_url(self.file_url)
		if key and is_configured():
			local_path = get_files_path(self.file_name, is_private=self.is_private)
			if os.path.exists(local_path):
				return True
			return self._download_from_s3(key, local_path)

		return super().exists_on_disk()

	def get_full_path(self):
		key = key_from_url(self.file_url)
		if key and is_configured():
			local_path = get_files_path(self.file_name, is_private=self.is_private)
			if os.path.exists(local_path):
				return local_path
			if self._download_from_s3(key, local_path):
				return local_path
			return super().get_full_path()

		return super().get_full_path()

	def get_content(self, encodings=None) -> bytes | str:
		key = key_from_url(self.file_url)
		if key and is_configured():
			if self.is_folder:
				frappe.throw(_("Cannot get file contents of a Folder"))

			if self.get("content"):
				self._content = self.content
				if self.decode:
					self._content = decode_file_content(self._content)
					self.decode = False
				return self._content

			local_path = self.get_full_path()
			if not os.path.exists(local_path):
				frappe.throw(_("File not found on storage: {0}").format(self.file_name))

			if encodings is None:
				encodings = FILE_ENCODING_OPTIONS

			with open(local_path, mode="rb") as f:
				self._content = f.read()

			if not self._content.startswith(OLE_FILE_SIGNATURE):
				for encoding in encodings:
					try:
						self._content = self._content.decode(encoding)
						break
					except UnicodeDecodeError:
						continue

			return self._content

		return super().get_content(encodings=encodings)

	def _download_from_s3(self, key: str, local_path: str) -> bool:
		"""Download object from S3 into local_path. Returns True on success, False if missing/failed."""
		try:
			os.makedirs(os.path.dirname(local_path), exist_ok=True)
			cfg = get_config()
			obj = get_client().get_object(Bucket=cfg["bucket"], Key=key)
			with open(local_path, "wb") as f:
				f.write(obj["Body"].read())
			return True
		except Exception:
			# If object does not exist in S3 (NoSuchKey / 404) or download fails,
			# do not crash exists_on_disk() or callers. Return False safely.
			return False
