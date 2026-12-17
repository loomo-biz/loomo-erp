"""Print the combined runtime dependencies of the bench apps, one requirement per line.

The image installs these in their own layer, before the app source is copied, so a code change
reuses that layer instead of downloading every package again. Only [project].dependencies is read:
it is exactly what `pip install -e apps/<app>` would have pulled in.

Usage: list-requirements.py <apps-dir> <app-folder> [<app-folder> ...]
"""

import re
import sys
import tomllib
from pathlib import Path


def normalise(name: str) -> str:
	return re.sub(r"[-_.]+", "-", name).lower()


def main() -> None:
	apps_dir = Path(sys.argv[1])
	apps = sys.argv[2:]
	projects = {}
	for app in apps:
		pyproject = apps_dir / app / "pyproject.toml"
		if pyproject.exists():
			projects[app] = tomllib.loads(pyproject.read_text())["project"]
	# An app depending on another bench app (erpnext -> frappe) is installed from source later. By
	# package name: a folder may be named differently (apps/erp holds erpnext).
	own = {normalise(app) for app in apps} | {normalise(p["name"]) for p in projects.values()}

	requirements = set()
	for project in projects.values():
		for dep in project.get("dependencies", []):
			name = re.split(r"[\s<>=!~;\[@(]", dep, maxsplit=1)[0]
			if normalise(name) not in own:
				requirements.add(dep.strip())

	print("\n".join(sorted(requirements, key=str.lower)))


if __name__ == "__main__":
	main()
