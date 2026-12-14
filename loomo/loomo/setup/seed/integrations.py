"""
Loomo Integrations Workspace Seeder
Seeds demo/reference data so these Integrations pages are not empty:
OAuth Client, Social Login Key, Webhook, Google Calendar, Google Contacts.
"""
import frappe
from frappe.utils import get_url
from loomo.setup.seed import base
from loomo.setup.seed.base import exists, safe_create, load_csv


def _demo_users(limit=3):
    users = frappe.get_all(
        "User",
        filters={"user_type": "System User", "enabled": 1, "name": ["!=", "Administrator"]},
        pluck="name",
        limit=limit,
    )
    return users or ["Administrator"]


def seed_google_settings():
    """Google Calendar / Google Contacts hard-require Google Settings to be
    enabled with credentials in their validate() hook, so this must run first."""
    settings = frappe.get_single("Google Settings")
    if settings.enable and settings.client_id:
        base.stats.log("Google Settings", "Google Settings", "existing")
        return
    settings.enable = 1
    settings.client_id = settings.client_id or "000000000000-demo.apps.googleusercontent.com"
    settings.client_secret = settings.client_secret or "demo-placeholder-secret"
    settings.save(ignore_permissions=True)
    base.stats.log("Google Settings", "Google Settings", "created", "Enabled with placeholder credentials")


def seed_social_login_keys():
    for row in load_csv("social_login_providers.csv"):
        p = {
            "provider_name": row["provider_name"],
            "social_login_provider": row["social_login_provider"],
            "authorize_url": row["authorize_url"],
            "access_token_url": row["access_token_url"],
            "api_endpoint": row["api_endpoint"],
            "redirect_url": get_url(f"/api/method/frappe.integrations.oauth2_logins.login_via_{row['callback_suffix']}"),
        }
        key_name = frappe.scrub(p["provider_name"])
        if exists("Social Login Key", key_name):
            base.stats.log("Social Login Key", key_name, "existing")
            continue
        safe_create({"doctype": "Social Login Key", "enable_social_login": 0, **p})


def seed_oauth_clients():
    clients = load_csv("oauth_clients.csv")
    for c in clients:
        if exists("OAuth Client", {"app_name": c["app_name"]}):
            base.stats.log("OAuth Client", c["app_name"], "existing")
            continue
        safe_create({
            "doctype": "OAuth Client",
            "grant_type": "Authorization Code",
            "response_type": "Code",
            **c,
        })


def seed_webhooks():
    hooks = load_csv("webhooks.csv")
    for h in hooks:
        webhook_name = f"{h['webhook_doctype']} - {h['webhook_docevent']}"
        if exists("Webhook", webhook_name):
            base.stats.log("Webhook", webhook_name, "existing")
            continue
        safe_create({
            "doctype": "Webhook",
            "name": webhook_name,
            "request_method": "POST",
            "enabled": 1,
            **h,
        })


def seed_google_calendar():
    seed_google_settings()
    users = _demo_users(2)
    calendars = [
        ("Loomo Sales Team Calendar", users[0]),
        ("Loomo Support Calendar", users[-1]),
    ]
    for calendar_name, user in calendars:
        if exists("Google Calendar", calendar_name):
            base.stats.log("Google Calendar", calendar_name, "existing")
            continue
        safe_create({
            "doctype": "Google Calendar",
            "calendar_name": calendar_name,
            "user": user,
            "enable": 0,
        })


def seed_google_contacts():
    seed_google_settings()
    for email in _demo_users(2):
        name = f"GC-{email}"
        if exists("Google Contacts", name):
            base.stats.log("Google Contacts", name, "existing")
            continue
        safe_create({
            "doctype": "Google Contacts",
            "email_id": email,
            "enable": 0,
        })


def run():
    print("\n  [EXTRA] Seeding Integrations workspace (OAuth Client, Social Login Key, Webhook, Google Calendar/Contacts)...")
    steps = [
        ("Google Settings (placeholder credentials)", seed_google_settings),
        ("Social Login Keys (Google/GitHub/Facebook/Office 365)", seed_social_login_keys),
        ("OAuth Clients", seed_oauth_clients),
        ("Webhooks", seed_webhooks),
        ("Google Calendar", seed_google_calendar),
        ("Google Contacts", seed_google_contacts),
    ]
    for label, fn in steps:
        try:
            print("    -> " + label)
            fn()
            frappe.db.commit()
        except Exception as e:
            frappe.db.rollback()
            print("    WARNING [%s]: %s" % (label, str(e)[:200]))
