# Installing LOOMO ERP Community Edition

LOOMO ERP is Frappe Framework 16, ERPNext 16 and Frappe HR with the `loomo` app on top. This
repository is a complete bench `apps/` folder: `frappe/`, `erp/` (ERPNext), `hrms/` and `loomo/`.
Nothing else has to be downloaded from another source repository.

There are two ways to install it:

- **[Docker Compose](#docker-compose)**: the quickest way to a running system. One command builds the
  image, creates the site and starts every service.
- **[Bench](#bench)**: the classic Frappe setup on a Linux machine, for development or for servers
  you manage yourself.

## Values you must choose

The repository ships no passwords, keys or certificates, and nothing below has a default. Choose them
yourself and keep them safe.

| Value | Used for | Where |
|---|---|---|
| Site name | The site's name, e.g. `erp.example.com` | Docker: `SITE_NAME`. Bench: `bench new-site` |
| MariaDB root password | Creating the site's database | Docker: `DB_ROOT_PASSWORD`. Bench: your MariaDB server |
| Administrator password | The first sign-in to the desk | Docker: `ADMIN_PASSWORD`. Bench: `bench new-site --admin-password` |
| Published address and ports | Where the desk and the realtime server listen | Docker: `WEB_BIND`, `WEB_PORT`, `SOCKETIO_PORT` |
| TLS certificate and key | HTTPS in front of the desk | Your reverse proxy. Never reuse a key from another system |
| S3 credentials (optional) | Storing attachments in S3-compatible storage | [S3 attachment storage](#s3-attachment-storage-optional) |

Each site also gets its own `encryption_key`, generated when the site is created and stored in
`sites/<site>/site_config.json`. Frappe uses it to encrypt passwords saved in the database: back it up
with the database, or those passwords cannot be read after a restore.

## Docker Compose

**You need:** a Linux machine (amd64) with Docker Engine and the Compose plugin, at least 4 CPU cores,
8 GB of memory and 20 GB of free disk.

1. Get the source and create the settings file:

   ```bash
   git clone https://github.com/loomo-biz/loomo-erp.git
   cd loomo-erp
   cp docker/.env.example docker/.env
   ```

2. Fill in every value in `docker/.env` (see the comments in the file and
   [Values you must choose](#values-you-must-choose)). For a test on your own machine, `WEB_BIND=127.0.0.1`,
   `WEB_PORT=8000` and `SOCKETIO_PORT=9000` are typical. Compose refuses to start while a value is empty.

3. Build and start:

   ```bash
   docker compose -f docker/compose.yaml --env-file docker/.env up -d --build
   ```

   The first build takes about 20 minutes: it installs the Python and JavaScript dependencies and builds
   the assets. The `configurator` service then creates the site, installs ERPNext, HRMS and loomo, and
   exits; the other services start after it.

4. Open `http://<server>:<WEB_PORT>` and sign in as `Administrator` with `ADMIN_PASSWORD`. Any host name
   or IP address that is not a site name opens the site named in `SITE_NAME`. Change the Administrator
   password from the desk afterwards.

**What runs:** MariaDB 10.6, two Redis 7.2 instances (cache and queue), the web server, the realtime
(socket.io) server, a scheduler and a background worker. The database and Redis are not published on
the host. Data lives in the Docker volumes `sites`, `logs`, `mariadb` and `redis-queue`.

**Day to day** (run from the repository folder):

| Task | Command |
|---|---|
| Status | `docker compose -f docker/compose.yaml --env-file docker/.env ps` |
| Logs | `docker compose -f docker/compose.yaml --env-file docker/.env logs -f backend` |
| Stop / start | `docker compose -f docker/compose.yaml --env-file docker/.env down`, then `up -d` |
| Update | `git pull`, then `up -d --build`: the `configurator` migrates the site before the services start |
| Backup | `docker compose -f docker/compose.yaml --env-file docker/.env exec backend bench --site <site> backup --with-files` |

Backups are written to `sites/<site>/private/backups` in the `sites` volume; copy them off the server
with `docker compose cp`. `down -v` deletes the volumes, and with them the site and its database.

**HTTPS:** put a reverse proxy with your own certificate in front of `WEB_PORT`, and route `/socket.io`
to `SOCKETIO_PORT`. Publish the ports on `127.0.0.1` only once the proxy is in place.

If the first start fails half way (for example the database was not reachable), fix the cause and run
`up -d` again: a site that was not fully created is created again from scratch.

## Bench

These steps were verified on a clean Ubuntu 24.04 (amd64). Run them as a normal user with `sudo`
rights, not as root.

1. System packages, MariaDB and Redis:

   ```bash
   sudo apt-get update
   sudo apt-get install -y git curl build-essential pkg-config libmariadb-dev mariadb-server \
     mariadb-client redis-server libffi-dev libssl-dev fontconfig libxrender1 libxext6 xfonts-75dpi xfonts-base
   ```

2. wkhtmltopdf with patched Qt, which Frappe uses to print PDFs:

   ```bash
   curl -fsSLO https://github.com/wkhtmltopdf/packaging/releases/download/0.12.6.1-3/wkhtmltox_0.12.6.1-3.jammy_amd64.deb
   sudo apt-get install -y ./wkhtmltox_0.12.6.1-3.jammy_amd64.deb
   ```

3. Node.js 24 and Yarn 1, which build the assets:

   ```bash
   curl -fsSL https://nodejs.org/dist/v24.24.0/node-v24.24.0-linux-x64.tar.xz | sudo tar -xJ -C /usr/local --strip-components=1
   sudo npm install -g yarn
   ```

4. A password for the MariaDB root user, which Frappe uses to create the site's database (replace
   `<db-root-password>`):

   ```bash
   sudo mariadb -e "ALTER USER 'root'@'localhost' IDENTIFIED VIA mysql_native_password USING PASSWORD('<db-root-password>'); FLUSH PRIVILEGES;"
   ```

5. Python 3.14, which Frappe 16 requires, and the Bench CLI, both through [uv](https://docs.astral.sh/uv/):

   ```bash
   curl -LsSf https://astral.sh/uv/install.sh | sh
   export PATH="$HOME/.local/bin:$PATH"
   uv python install 3.14
   uv tool install --python 3.14 frappe-bench==5.31.1
   ```

6. The bench, with this repository as its `apps/` folder. ERPNext sits in `apps/erp`, so the apps are
   installed folder by folder rather than with `bench setup requirements`:

   ```bash
   mkdir loomo-bench && cd loomo-bench
   git clone https://github.com/loomo-biz/loomo-erp.git apps
   uv venv --python 3.14 env
   uv pip install --python env/bin/python -e apps/frappe -e apps/erp -e apps/hrms -e apps/loomo
   mkdir -p sites config/pids logs
   printf 'frappe\nerpnext\nhrms\nloomo\n' > sites/apps.txt
   bench setup config
   bench setup redis
   bench setup procfile
   for a in frappe erp hrms; do (cd apps/$a && yarn install --frozen-lockfile); done
   bench build --production
   ```

7. Start the bench in one terminal and leave it running. It starts the bench's own Redis instances,
   which the next step needs:

   ```bash
   bench start
   ```

8. In a second terminal, in `loomo-bench`, create the site (replace the values in `<...>`):

   ```bash
   export PATH="$HOME/.local/bin:$PATH"
   bench new-site loomo.localhost --db-root-username root --db-root-password '<db-root-password>' \
     --admin-password '<admin-password>' --install-app erpnext --install-app hrms --install-app loomo --set-default
   ```

9. Open `http://loomo.localhost:8000` and sign in as `Administrator`.

`bench start` is a development server. Running a bench in production (a process manager, a web server
and HTTPS in front of it) is not covered by this guide; the Docker Compose setup is the supported way
to run LOOMO ERP as a service.

## S3 attachment storage (optional)

By default, attachments are stored on disk in the site folder. To store new uploads in an
S3-compatible bucket instead, set these keys in the site's config (`bench --site <site> set-config <key> <value>`,
inside the `backend` container for Docker), or as the matching upper-case environment variables:

| Key | Value |
|---|---|
| `s3_bucket` | Bucket name. Without it, S3 storage stays off |
| `s3_endpoint_url` | The S3 endpoint, e.g. `https://s3.example.com` |
| `s3_access_key_id`, `s3_secret_access_key` | Credentials with read and write access to the bucket |
| `s3_region` | The bucket's region, if the provider needs one |
| `s3_path_style` | Path-style addressing is on by default, as most self-hosted S3 servers need; `0` turns it off (AWS) |
| `s3_prefix` | Optional folder inside the bucket |

Files stored on disk before S3 was enabled stay on disk.
