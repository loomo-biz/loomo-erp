#!/usr/bin/env python3
"""Verify an S3 endpoint before pointing Frappe at it.

Runs standalone; touches no site. Catches a wrong region or addressing style
while it is still cheap, instead of when a user uploads a file.

    python3 check_s3.py --endpoint https://s3.company.com --bucket loomo-prod \
        --access-key ... --secret-key ... --region ap-southeast-1 --path-style

For real AWS S3, drop --endpoint and --path-style.
"""

from __future__ import annotations

import argparse
import sys
import uuid

try:
	import boto3
	from botocore.client import Config
	from botocore.exceptions import ClientError
except ImportError:
	sys.exit("boto3 is missing. Install it with: pip install boto3")

KEY = f"__loomo_s3_healthcheck__/{uuid.uuid4().hex}.txt"
BODY = b"loomo.s3 connectivity check"


def main() -> int:
	ap = argparse.ArgumentParser()
	ap.add_argument("--endpoint", default=None, help="omit for real AWS S3")
	ap.add_argument("--bucket", required=True)
	ap.add_argument("--access-key", required=True)
	ap.add_argument("--secret-key", required=True)
	ap.add_argument("--region", default="us-east-1")
	ap.add_argument("--path-style", action="store_true", help="MinIO/SeaweedFS/Ceph")
	args = ap.parse_args()

	s3 = boto3.client(
		"s3",
		endpoint_url=args.endpoint,
		aws_access_key_id=args.access_key,
		aws_secret_access_key=args.secret_key,
		region_name=args.region,
		config=Config(
			signature_version="s3v4",
			s3={"addressing_style": "path" if args.path_style else "virtual"},
		),
	)

	failed = 0

	def step(label, fn):
		nonlocal failed
		try:
			result = fn()
			print(f"  ok    {label}")
			return result
		except ClientError as e:
			err = e.response.get("Error", {})
			print(f"  FAIL  {label}  [{err.get('Code', '?')}] {err.get('Message', '')}")
			failed += 1
		except Exception as e:  # noqa: BLE001 - network errors matter here too
			print(f"  FAIL  {label}  {type(e).__name__}: {e}")
			failed += 1
		return None

	print(f"Checking bucket '{args.bucket}' at {args.endpoint or 'AWS S3'}\n")

	step("bucket reachable", lambda: s3.head_bucket(Bucket=args.bucket))
	step("put_object", lambda: s3.put_object(Bucket=args.bucket, Key=KEY, Body=BODY))

	got = step("get_object", lambda: s3.get_object(Bucket=args.bucket, Key=KEY)["Body"].read())
	if got is not None and got != BODY:
		print("  FAIL  content read back differs from what was written")
		failed += 1

	step("delete_object", lambda: s3.delete_object(Bucket=args.bucket, Key=KEY))

	print()
	if failed:
		print(f"FAILED - {failed} error(s). Do not update site_config.json yet.")
		return 1

	print("All checks passed. Safe to update site_config.json.")
	return 0


if __name__ == "__main__":
	raise SystemExit(main())
