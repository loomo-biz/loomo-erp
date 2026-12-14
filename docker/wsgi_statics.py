"""gunicorn entry point that also serves /assets and /files.

Frappe installs its static file middleware only in its development server. Under gunicorn every
/assets/... request would be a 404 and the desk would load without styles or scripts, so this module
wraps the application with Frappe's own static handler.

sites/assets holds symlinks into the apps folder of the image, which only this container has, so
the static files are served here rather than by a separate web server container. A production setup
should still put a reverse proxy with TLS in front of it.

_sites_path is "." because the backend's working directory is <bench>/sites.
"""

import json
import os

import frappe.app

frappe.app._sites_path = "."
application = frappe.app.application_with_statics()


def _unknown_host_to_default_site(app, sites_path="."):
	"""Serve the default site for a request whose Host matches no site.

	Frappe picks the site from the Host header, so a browser opened on the server's IP address
	would get "Not Found — <ip> does not exist". `serve_default_site` does not cover this under
	gunicorn. Only hosts that match no site folder are redirected: every real site keeps answering
	on its own name. On a server with several sites, an unknown host therefore sees the default
	site; give each site its own host name in that case.
	"""
	try:
		conf = json.load(open(os.path.join(sites_path, "common_site_config.json")))
		default_site = conf.get("default_site")
	except Exception:
		default_site = None

	if not default_site:
		return app

	def wrapper(environ, start_response):
		host = environ.get("HTTP_HOST", "").split(":")[0]
		if host and not os.path.isdir(os.path.join(sites_path, host)):
			environ["HTTP_X_FRAPPE_SITE_NAME"] = default_site
		return app(environ, start_response)

	return wrapper


application = _unknown_host_to_default_site(application)
