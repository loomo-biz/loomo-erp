"""
Loomo Platform Extras Seeder
Seeds demo/config data for empty-but-legitimate framework pages that are
safe to populate without side effects on real system behaviour: Automation
rules (created disabled so they never actually fire), Desk productivity
tools, Core/Email grouping, Website content, and simple Integrations config.

Deliberately NOT covered here (see runner discussion): pure system/log
doctypes that are meant to stay empty until real activity happens
(API Request Log, Scheduler Event, OAuth Bearer Token, Data Import Log,
etc.), Payment Gateway Settings (validate()/on_update() make live API
calls and register a real selectable payment method site-wide), Call Log
(after_insert triggers a live call popup notification), and Workflow
(attaching a real workflow changes the submit lifecycle of every document
of that type across the whole system).
"""
import frappe
from frappe.utils import add_days, get_url, now_datetime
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


def seed_assignment_rule():
    name = "Loomo Task Round Robin"
    if exists("Assignment Rule", name):
        base.stats.log("Assignment Rule", name, "existing")
        return
    users = _demo_users(3)
    safe_create({
        "doctype": "Assignment Rule",
        "name": name,
        "document_type": "Task",
        "description": "Round robin task assignment across the support team (demo, disabled).",
        "assign_condition": 'doc.status == "Open"',
        "rule": "Round Robin",
        "disabled": 1,
        "users": [{"user": u} for u in users],
        "assignment_days": [{"day": d} for d in ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]],
    })


def seed_auto_repeat():
    reference_document = frappe.get_value("Sales Order", {"docstatus": 1}, "name")
    if not reference_document:
        return
    if exists("Auto Repeat", {"reference_document": reference_document}):
        base.stats.log("Auto Repeat", reference_document, "existing")
        return
    safe_create({
        "doctype": "Auto Repeat",
        "reference_doctype": "Sales Order",
        "reference_document": reference_document,
        "start_date": frappe.utils.nowdate(),
        "frequency": "Monthly",
        "disabled": 1,
    })


def seed_milestone_tracker():
    name = "Task-status"
    if exists("Milestone Tracker", name):
        base.stats.log("Milestone Tracker", name, "existing")
        return
    safe_create({
        "doctype": "Milestone Tracker",
        "document_type": "Task",
        "track_field": "status",
        "disabled": 1,
    })


def seed_reminders():
    reminders = [(r["description"], int(r["days_ahead"])) for r in load_csv("reminders.csv")]
    for description, days_ahead in reminders:
        if frappe.db.exists("Reminder", {"description": description}):
            base.stats.log("Reminder", description, "existing")
            continue
        safe_create({
            "doctype": "Reminder",
            "description": description,
            "remind_at": add_days(now_datetime(), days_ahead),
        })


def seed_notes():
    notes = [(n["title"], n["content"]) for n in load_csv("notes.csv")]
    for title, content in notes:
        if exists("Note", {"title": title}):
            base.stats.log("Note", title, "existing")
            continue
        safe_create({"doctype": "Note", "title": title, "content": content})


def seed_kanban_board():
    from frappe.desk.doctype.kanban_board.kanban_board import quick_kanban_board

    board_name = "Loomo Task Board"
    if exists("Kanban Board", board_name):
        base.stats.log("Kanban Board", board_name, "existing")
        return
    try:
        quick_kanban_board("Task", board_name, "status")
        base.stats.log("Kanban Board", board_name, "created")
    except Exception as e:
        base.stats.log("Kanban Board", board_name, "failed", str(e))


def seed_events():
    events = [(e["subject"], int(e["days_ahead"])) for e in load_csv("events.csv")]
    for subject, days_ahead in events:
        if exists("Event", {"subject": subject}):
            base.stats.log("Event", subject, "existing")
            continue
        safe_create({
            "doctype": "Event",
            "subject": subject,
            "event_type": "Public",
            "starts_on": add_days(now_datetime(), days_ahead),
        })


def seed_user_group():
    name = "Loomo Support Team"
    if exists("User Group", name):
        base.stats.log("User Group", name, "existing")
        return
    users = _demo_users(3)
    safe_create({
        "doctype": "User Group",
        "name": name,
        "user_group_members": [{"user": u} for u in users],
    })


def seed_email_group():
    title = "Loomo Product Updates"
    if exists("Email Group", title):
        base.stats.log("Email Group", title, "existing")
        return
    safe_create({"doctype": "Email Group", "title": title})
    # Email Group Member.email must be a real address. _demo_users() returns User NAMES and
    # falls back to "Administrator", which is not one -- the group then existed with a member
    # whose "email" was the literal string "Administrator", and extras_crm's Email Campaign
    # correctly refused it with "no Email Group with an email address on this site".
    for user in _demo_users(5):
        address = frappe.db.get_value("User", user, "email") or (user if "@" in user else None)
        if not address:
            continue
        if frappe.db.exists("Email Group Member", {"email_group": title, "email": address}):
            continue
        safe_create({"doctype": "Email Group Member", "email_group": title, "email": address})


def seed_colors():
    colors = [(c["name"], c["hex_value"]) for c in load_csv("colors.csv")]
    for name, hex_value in colors:
        if exists("Color", name):
            base.stats.log("Color", name, "existing")
            continue
        safe_create({"doctype": "Color", "name": name, "color": hex_value})


def seed_utm_mediums():
    mediums = [row["medium"] for row in load_csv("utm_mediums.csv")]
    for medium in mediums:
        if exists("UTM Medium", medium):
            base.stats.log("UTM Medium", medium, "existing")
            continue
        safe_create({"doctype": "UTM Medium", "name": medium})


def seed_web_page_and_discussion():
    title = "About Loomo"
    if exists("Web Page", {"title": title}):
        page_name = frappe.get_value("Web Page", {"title": title}, "name")
        base.stats.log("Web Page", title, "existing")
    else:
        doc = safe_create({
            "doctype": "Web Page",
            "title": title,
            "published": 1,
            "main_section": "<p>Loomo is a demo storefront used to showcase the Loomo Design System reskin of ERPNext.</p>",
        })
        page_name = doc.name if doc else None

    if not page_name:
        return

    topic_title = "Feedback on the new checkout flow"
    topic_name = frappe.get_value(
        "Discussion Topic",
        {"reference_doctype": "Web Page", "reference_docname": page_name, "title": topic_title},
        "name",
    )
    if topic_name:
        base.stats.log("Discussion Topic", topic_title, "existing")
    else:
        topic = safe_create({
            "doctype": "Discussion Topic",
            "title": topic_title,
            "reference_doctype": "Web Page",
            "reference_docname": page_name,
        })
        topic_name = topic.name if topic else None

    if topic_name and not frappe.db.exists("Discussion Reply", {"topic": topic_name}):
        safe_create({
            "doctype": "Discussion Reply",
            "topic": topic_name,
            "reply": "<p>Thanks for the feedback, we're looking into it!</p>",
        })


def seed_connected_apps():
    apps = [row["provider_name"] for row in load_csv("connected_apps.csv")]
    for provider_name in apps:
        if exists("Connected App", {"provider_name": provider_name}):
            base.stats.log("Connected App", provider_name, "existing")
            continue
        safe_create({"doctype": "Connected App", "provider_name": provider_name})


def seed_slack_webhooks():
    hooks = [(h["webhook_name"], h["webhook_url"]) for h in load_csv("slack_webhooks.csv")]
    for webhook_name, webhook_url in hooks:
        if exists("Slack Webhook URL", webhook_name):
            base.stats.log("Slack Webhook URL", webhook_name, "existing")
            continue
        safe_create({"doctype": "Slack Webhook URL", "webhook_name": webhook_name, "webhook_url": webhook_url})


def run():
    print("\n  [EXTRA] Seeding Platform Extras (Automation, Desk, Core, Email, Website, Integrations config)...")
    steps = [
        ("Assignment Rule (disabled)", seed_assignment_rule),
        ("Auto Repeat (disabled)", seed_auto_repeat),
        ("Milestone Tracker (disabled)", seed_milestone_tracker),
        ("Reminders", seed_reminders),
        ("Notes", seed_notes),
        ("Kanban Board", seed_kanban_board),
        ("Events", seed_events),
        ("User Group", seed_user_group),
        ("Email Group + Members", seed_email_group),
        ("Colors", seed_colors),
        ("UTM Mediums", seed_utm_mediums),
        ("Web Page + Discussion Topic/Reply", seed_web_page_and_discussion),
        ("Connected Apps", seed_connected_apps),
        ("Slack Webhook URLs", seed_slack_webhooks),
    ]
    for label, fn in steps:
        try:
            print("    -> " + label)
            fn()
            frappe.db.commit()
        except Exception as e:
            frappe.db.rollback()
            print("    WARNING [%s]: %s" % (label, str(e)[:200]))
