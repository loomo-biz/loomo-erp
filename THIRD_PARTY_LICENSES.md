# Third-party licences

LOOMO ERP Community Edition is licensed under GPL-3.0-only (see [LICENSE](LICENSE)). It includes or
depends on the third-party components below, each under its own licence. Full licence texts are in
the `licenses/` folder or in each component's own directory.

## Bundled upstream source

This repository includes the Frappe Framework (MIT), ERPNext (GPL-3.0) and Frappe HR (GPL-3.0).
Packages that come from these upstream projects are not listed here; check them in the upstream
repositories. Each upstream's own licence file and notices are kept unchanged in its directory.

## Added by LOOMO (not in upstream)

Only packages that LOOMO adds on top of upstream.

| Package | Ecosystem | Licence | Used for |
|---|---|---|---|
| boto3 | Python | Apache-2.0 | S3-compatible attachment storage (`loomo.s3`) |

## Assets

| Asset | Path | Origin | Licence |
|---|---|---|---|
| Desktop icons (solid, subtle; 84 files) | `loomo/public/icons/desktop_icons/` | Frappe Framework and ERPNext desktop icons, recoloured (`erpnext`, `framework`, `my_workspaces`, `taxes` from an earlier Frappe version) | MIT (Frappe) / GPL-3.0 (ERPNext) |
| Images (logo, favicon, splash) | `loomo/public/images/` | LOOMO brand assets | LOOMO trademark, not licensed under GPL-3.0 (see [NOTICE.md](NOTICE.md)) |
| Fonts: Inter, Poppins, JetBrains Mono | not bundled: loaded from Google Fonts (`loomo/public/scss/loomo/fonts.scss`) | Google Fonts | OFL-1.1 |

## Runtime software used by the Docker setup (not bundled)

These are pulled as container images when you run Docker Compose. They are not part of this
repository and each one keeps its own licence.

| Software | Image / source | Licence |
|---|---|---|
| Python | `python:3.14-slim-trixie` | PSF-2.0 (base image: Debian, various) |
| MariaDB | `mariadb:10.6` | GPL-2.0 |
| Redis | `redis:7.2-alpine` *(pin to 7.2.x or earlier; see note)* | BSD-3-Clause |
| wkhtmltopdf | `wkhtmltox 0.12.6.1-3` (downloaded in Dockerfile) | LGPL-3.0 |

> **Redis note:** Redis 7.2.x and earlier are BSD-3-Clause. Redis 7.4 is RSALv2/SSPLv1, which is
> not an open-source licence, and Redis 8.0+ adds an AGPLv3 option. `redis:7-alpine` currently
> resolves to 7.4, so pin `redis:7.2-alpine` (or use Valkey, BSD-3-Clause) in `compose.yaml`.
