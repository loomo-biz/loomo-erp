"""S3 connection built from environment, then site config."""

import os
import re

import frappe

DEFAULT_REGION = "us-east-1"

# frappe's own set (File.save_file_on_filesystem) plus "&" and "+", which would
# break the ?key= query string that file_url carries unencoded.
UNSAFE_KEY_CHARS = re.compile(r"[/\\%?#&+]")

# An unreachable S3 must fail a request fast with a clear error. botocore's defaults (60 s per
# connect, several retries) held an upload past the 120 s gateway timeout, so the user saw a 504
# and "the file might be corrupted" instead.
CONNECT_TIMEOUT = 5
READ_TIMEOUT = 30
MAX_ATTEMPTS = 2


def _setting(env_var: str, key: str, default=None):
	"""Environment wins, then site_config.json, then the default.

	Same precedence frappe core uses for its own settings (see FRAPPE_DB_HOST in
	frappe/config.py), so a container can be configured entirely through env
	vars while a bare-metal bench keeps using site_config.json.
	"""
	value = os.environ.get(env_var)
	if value not in (None, ""):
		return value

	value = frappe.get_site_config().get(key)
	return default if value in (None, "") else value


def _as_bool(value, default: bool) -> bool:
	if isinstance(value, bool):
		return value
	if value is None:
		return default
	return str(value).strip().lower() in ("1", "true", "yes", "on")


def is_configured() -> bool:
	"""S3 is opt-in per site: without a bucket, files stay on the local disk (see storage.py)."""
	return bool(_setting("S3_BUCKET", "s3_bucket"))


def get_config() -> dict:
	bucket = _setting("S3_BUCKET", "s3_bucket")
	if not bucket:
		frappe.throw("S3 bucket is not configured (env S3_BUCKET or s3_bucket in site_config.json)")

	return {
		"bucket": bucket,
		"endpoint_url": _setting("S3_ENDPOINT_URL", "s3_endpoint_url"),
		"region": _setting("S3_REGION", "s3_region", DEFAULT_REGION),
		"access_key": _setting("S3_ACCESS_KEY_ID", "s3_access_key_id"),
		"secret_key": _setting("S3_SECRET_ACCESS_KEY", "s3_secret_access_key"),
		# MinIO/SeaweedFS/Ceph need path style; AWS S3 needs virtual.
		"path_style": _as_bool(_setting("S3_PATH_STYLE", "s3_path_style"), True),
		"prefix": _setting("S3_PREFIX", "s3_prefix", ""),
	}


def get_client():
	# Built per call, not cached: one worker process serves several sites in
	# turn, and each site has its own bucket and credentials.
	#
	# boto3 is imported here, not at module level: this module is imported by the
	# File hooks and by a migrate patch on every site, and a site without S3 must
	# not need boto3 installed. Production's deploy runs no pip install, so a
	# top-level import failed its migrate with "No module named 'boto3'".
	import boto3
	from botocore.client import Config

	cfg = get_config()

	return boto3.client(
		"s3",
		endpoint_url=cfg["endpoint_url"],
		aws_access_key_id=cfg["access_key"],
		aws_secret_access_key=cfg["secret_key"],
		region_name=cfg["region"],
		config=Config(
			signature_version="s3v4",
			s3={"addressing_style": "path" if cfg["path_style"] else "virtual"},
			connect_timeout=CONNECT_TIMEOUT,
			read_timeout=READ_TIMEOUT,
			retries={"mode": "standard", "max_attempts": MAX_ATTEMPTS},
		),
	)


def is_missing_object(exc: Exception) -> bool:
	"""True when S3 answered that the object does not exist."""
	from botocore.exceptions import ClientError

	return isinstance(exc, ClientError) and exc.response.get("Error", {}).get("Code") in ("NoSuchKey", "404")


def build_key(file_name: str, is_private: bool) -> str:
	"""Object key: <prefix>/<site>/<private|public>/<file_name>.

	The site segment matters because several sites on one bench commonly share
	a bucket; without it, same-named files from different sites collide.
	`file_name` already carries a content-hash suffix added by Frappe.
	"""
	cfg = get_config()
	scope = "private" if is_private else "public"
	name = UNSAFE_KEY_CHARS.sub("_", file_name)
	parts = [p for p in (cfg["prefix"], frappe.local.site, scope, name) if p]
	return "/".join(parts)
