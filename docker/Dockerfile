# LOOMO ERP image: Frappe, ERPNext, HRMS and the loomo app from this repository, with the production
# assets built in. Build context is the repository root (docker/compose.yaml sets it).
FROM python:3.14-slim-trixie AS requirements
# Folders of this repository (erp holds the erpnext package), not app names.
ARG APPS="erp hrms loomo"
RUN --mount=type=bind,source=.,target=/apps \
    python /apps/docker/list-requirements.py /apps frappe ${APPS} > /requirements.txt

FROM python:3.14-slim-trixie

ARG BENCH=/home/frappe/frappe-bench
ARG UID=1000
ARG GID=1000

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential pkg-config git \
        libmariadb-dev mariadb-client \
        libffi-dev libssl-dev \
        redis-tools \
        curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Extra root CAs of the build machine, e.g. a TLS-intercepting proxy. See docker/ca_certs/README.md.
COPY docker/ca_certs/ /usr/local/share/ca-certificates/extra/
RUN update-ca-certificates
ENV REQUESTS_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt \
    CURL_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt \
    GIT_SSL_CAINFO=/etc/ssl/certs/ca-certificates.crt \
    NODE_EXTRA_CA_CERTS=/etc/ssl/certs/ca-certificates.crt \
    PIP_CERT=/etc/ssl/certs/ca-certificates.crt

# wkhtmltopdf renders PDFs (print formats). The package is built for amd64.
ARG WKHTMLTOX_URL=https://github.com/wkhtmltopdf/packaging/releases/download/0.12.6.1-3/wkhtmltox_0.12.6.1-3.bookworm_amd64.deb
RUN apt-get update && apt-get install -y --no-install-recommends \
        fontconfig fonts-dejavu-core libxrender1 libxext6 libjpeg62-turbo xfonts-75dpi xfonts-base \
 && curl -fsSL -o /tmp/wkhtmltox.deb "$WKHTMLTOX_URL" \
 && apt-get install -y --no-install-recommends /tmp/wkhtmltox.deb \
 && rm -rf /tmp/wkhtmltox.deb /var/lib/apt/lists/*

COPY --from=node:24-slim /usr/local/bin/node /usr/local/bin/node
COPY --from=node:24-slim /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -sf ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
 && npm install -g yarn --silent

RUN groupadd -g ${GID} frappe && useradd -u ${UID} -g ${GID} -m -s /bin/bash frappe

USER frappe
WORKDIR ${BENCH}

COPY --from=requirements /requirements.txt /tmp/requirements.txt
RUN python -m venv env \
 && env/bin/pip install --no-cache-dir --upgrade pip wheel "flit_core>=3.4,<4" \
 && env/bin/pip install --no-cache-dir "frappe-bench==5.31.1" \
 && env/bin/pip install --no-cache-dir -r /tmp/requirements.txt

COPY --chown=frappe:frappe . ${BENCH}/apps

ARG APPS="erp hrms loomo"
RUN env/bin/pip install --no-cache-dir --no-deps --no-build-isolation -e apps/frappe \
 && for a in ${APPS}; do env/bin/pip install --no-cache-dir --no-deps --no-build-isolation -e "apps/$a"; done

ENV PATH="${BENCH}/env/bin:${PATH}"

# JavaScript dependencies and the production asset build. sites/ is a volume at run time, so the
# built assets and apps.txt are kept beside it and copied in by docker/configure.sh on every start.
RUN mkdir -p sites config/pids logs \
 && printf 'frappe\nerpnext\nhrms\nloomo\n' > sites/apps.txt \
 && echo '{}' > sites/common_site_config.json \
 && for a in frappe erp hrms; do (cd "apps/$a" && yarn install --frozen-lockfile --non-interactive); done \
 && bench build --production \
 && mkdir -p ${BENCH}/image-sites \
 && cp sites/apps.txt ${BENCH}/image-sites/apps.txt \
 && mv sites/assets ${BENCH}/image-sites/assets \
 && rm -rf sites/* \
 && yarn cache clean

COPY --chown=frappe:frappe docker/wsgi_statics.py ${BENCH}/wsgi_statics.py

# Debian's MariaDB client (11.x) requires TLS by default; the mariadb:10.6 container serves none. The
# database is reached only over the compose network and never published, so the client skips TLS.
RUN printf '[client]\nskip-ssl\n' > /home/frappe/.my.cnf

EXPOSE 8000 9000
