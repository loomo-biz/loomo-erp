"""S3-stored files: upload and download through Frappe (loomo/s3).

Run against a real S3-compatible endpoint (CI starts a SeaweedFS); skipped on a site without one.
"""

import os
import time
from unittest import skipUnless
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from loomo.s3.api import download
from loomo.s3.s3_client import get_client, get_config, is_configured
from loomo.s3.storage import key_from_url

CSV = b"Serial No,Item Code,Warranty Expiry Date,Company\nSN-1,ITEM-1,2028-10-12,Test Co\n"
OUTSIDER = "s3-outsider@example.com"
# TEST-NET-1 (RFC 5737), never routed: the connection is dropped, not refused, as by a firewall.
UNREACHABLE = "http://192.0.2.1:9200"


def _body(response) -> bytes:
	return b"".join(response.response)


@skipUnless(is_configured(), "S3 is not configured for this site")
class TestS3Files(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		if not frappe.db.exists("User", OUTSIDER):
			frappe.get_doc({"doctype": "User", "email": OUTSIDER, "first_name": "Outsider", "send_welcome_email": 0}).insert(
				ignore_permissions=True
			)

	def setUp(self):
		frappe.set_user("Administrator")
		self.files = []

	def tearDown(self):
		frappe.set_user("Administrator")
		for name in self.files:
			if frappe.db.exists("File", name):
				frappe.delete_doc("File", name, ignore_permissions=True, force=True)

	def _file(self, name, content=CSV, private=1):
		doc = frappe.get_doc({"doctype": "File", "file_name": name, "is_private": private, "content": content}).insert()
		self.files.append(doc.name)
		return doc

	def _key(self, doc):
		return key_from_url(doc.file_url)

	def test_a_private_file_is_served_by_frappe_not_redirected(self):
		doc = self._file("s3-test-private.csv")

		response = download(self._key(doc))

		self.assertEqual(response.status_code, 200)
		self.assertEqual(_body(response), CSV)
		self.assertEqual(response.headers["Content-Type"], "text/csv")
		self.assertEqual(response.headers["Content-Length"], str(len(CSV)))
		self.assertEqual(response.headers["Cache-Control"], "private, max-age=3600")
		self.assertTrue(response.headers["Content-Disposition"].startswith("inline;"))
		self.assertNotIn("Location", response.headers)

	def test_a_private_file_is_refused_to_a_guest_and_to_a_user_without_access(self):
		doc = self._file("s3-test-refused.csv")

		for user in ("Guest", OUTSIDER):
			frappe.set_user(user)
			with self.assertRaises(frappe.PermissionError, msg=user):
				download(self._key(doc))

	def test_a_private_file_is_served_to_a_user_it_is_shared_with(self):
		doc = self._file("s3-test-shared.csv")
		frappe.share.add("File", doc.name, OUTSIDER, read=1, notify=0)

		frappe.set_user(OUTSIDER)
		self.assertEqual(_body(download(self._key(doc))), CSV)

	def test_an_unknown_key_is_not_found(self):
		with self.assertRaises(frappe.DoesNotExistError):
			download("no-such-site/private/no-such-file.csv")

	def test_a_public_file_is_served_to_a_guest(self):
		doc = self._file("s3-test-public.csv", private=0)

		frappe.set_user("Guest")
		response = download(self._key(doc))

		self.assertEqual(_body(response), CSV)
		self.assertEqual(response.headers["Cache-Control"], "public, max-age=3600")

	def test_a_file_a_browser_would_run_is_only_a_download(self):
		doc = self._file("s3-test-page.html", content=b"<script>alert(1)</script>")

		self.assertTrue(download(self._key(doc)).headers["Content-Disposition"].startswith("attachment;"))

	def test_a_file_gone_from_s3_is_not_found(self):
		doc = self._file("s3-test-gone.csv")
		get_client().delete_object(Bucket=get_config()["bucket"], Key=self._key(doc))

		with self.assertRaises(frappe.DoesNotExistError):
			download(self._key(doc))

	def test_an_unreachable_s3_fails_the_download_fast_with_a_clear_error(self):
		doc = self._file("s3-test-unreachable.csv")

		started = time.monotonic()
		with patch.dict(os.environ, {"S3_ENDPOINT_URL": UNREACHABLE}):
			with self.assertRaises(frappe.ServiceUnavailableError):
				download(self._key(doc))
		self.assertLess(time.monotonic() - started, 20)

	def test_an_unreachable_s3_fails_the_upload_fast_with_a_message_the_dialog_shows(self):
		started = time.monotonic()
		with patch.dict(os.environ, {"S3_ENDPOINT_URL": UNREACHABLE}):
			# ValidationError answers 417, which the upload dialog shows instead of a 504.
			with self.assertRaises(frappe.ValidationError) as raised:
				self._file("s3-test-upload-down.csv")
		self.assertLess(time.monotonic() - started, 20)
		self.assertIn("File storage is unavailable", str(raised.exception))
		self.assertFalse(frappe.db.exists("File", {"file_name": "s3-test-upload-down.csv"}))
