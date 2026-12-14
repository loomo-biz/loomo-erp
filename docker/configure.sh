#!/usr/bin/env bash
# Runs once on every `docker compose up`, before the other bench services start.
#  1. Copies the image's built assets and apps.txt into the sites volume, so the volume always
#     matches the code of the image (an older copy would make the desk load without styles).
#  2. Points the bench at the database and Redis containers.
#  3. Creates the site on the first start and installs the apps; on later starts runs migrate.
set -euo pipefail

: "${SITE_NAME:?set SITE_NAME in docker/.env}"
: "${DB_ROOT_PASSWORD:?set DB_ROOT_PASSWORD in docker/.env}"
: "${SOCKETIO_PORT:?set SOCKETIO_PORT in docker/.env}"

cd "$(dirname "$0")/../.."   # the bench folder: apps/docker/configure.sh

cp image-sites/apps.txt sites/apps.txt
rm -rf sites/assets
cp -a image-sites/assets sites/assets
[ -f sites/common_site_config.json ] || echo '{}' > sites/common_site_config.json

bench set-config -g db_host mariadb
bench set-config -gp db_port 3306
bench set-config -g redis_cache redis://redis-cache:6379
bench set-config -g redis_queue redis://redis-queue:6379
bench set-config -g redis_socketio redis://redis-queue:6379
# The browser opens the realtime connection on this port of the host it loaded the desk from.
bench set-config -gp socketio_port "$SOCKETIO_PORT"
bench set-config -g default_site "$SITE_NAME"

# Written only once the site is fully created: a site folder without it is a first start that failed
# half way, and is created again from scratch. Never decided from a database check, which would wipe a
# real site whenever the database is briefly unreachable.
installed="sites/$SITE_NAME/.loomo-installed"

if [ ! -f "$installed" ]; then
	: "${ADMIN_PASSWORD:?set ADMIN_PASSWORD in docker/.env for the first start}"
	force=()
	if [ -d "sites/$SITE_NAME" ]; then
		echo "Site $SITE_NAME was not fully created by an earlier start: creating it again"
		force=(--force)
	else
		echo "Creating site $SITE_NAME"
	fi
	bench new-site "$SITE_NAME" "${force[@]}" \
		--db-root-username root \
		--db-root-password "$DB_ROOT_PASSWORD" \
		--mariadb-user-host-login-scope='%' \
		--admin-password "$ADMIN_PASSWORD" \
		--install-app erpnext --install-app hrms --install-app loomo \
		--set-default
	# A new site starts with the scheduler off; the scheduler service runs nothing until it is on.
	bench --site "$SITE_NAME" enable-scheduler
	touch "$installed"
else
	echo "Migrating site $SITE_NAME"
	bench --site "$SITE_NAME" migrate
fi
