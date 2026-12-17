"""Loomo's setup wizard stage.

Registered via the `setup_wizard_stages` hook. Frappe collects stages from every
installed app in install order (frappe -> erpnext -> loomo), so this runs after
erpnext has created the user's company and set its defaults — which the demo seed
depends on.

Named and shaped after `erpnext/setup/setup_wizard/setup_wizard.py` on purpose;
this is the file an erpnext developer would expect to find.
"""

import frappe
from frappe import _

from loomo.setup import demo
from loomo.setup.seed import runner


def get_setup_stages(args=None):  # nosemgrep
	"""Append a demo-data stage only when the user asked for one.

	The field is `loomo_setup_demo`, added to erpnext's own "organization" slide
	by loomo/public/js/setup_wizard.js, which also removes erpnext's `setup_demo`
	checkbox. That removal is what makes erpnext's demo stage dormant: erpnext
	only appends it `if args.get("setup_demo")`. No patching of apps/erpnext.
	"""
	args = args or {}

	if not args.get("loomo_setup_demo"):
		return []

	# ONE STAGE PER SEED MODULE, run inline.
	#
	# Why not a background job: a queued job that no worker consumes produces a wizard that
	# reports success and a site with no demo data at all — a silent, total failure. And worker
	# liveness cannot be reliably detected from the web process: rq keeps a dead worker's
	# registration until its heartbeat TTL lapses, so `get_workers()` happily reports a worker
	# whose process no longer exists as `state=idle`. Verified on this bench: no worker process
	# running, `get_workers(long_queue)` returns 1 idle worker. Any "enqueue if a worker exists"
	# check is therefore unsound, and the failure mode it produces is the worst one available.
	# So the seed stays in the request, where it either works or reports an error.
	#
	# Why many stages: frappe publishes `setup_task` progress ONCE PER STAGE, and the publish sits
	# outside the per-task loop (frappe/desk/page/setup_wizard/setup_wizard.py:102-117). A single
	# stage holding a single ~90s task is why the bar advanced once and then froze for the whole
	# seed — the complaint was "it waits a very long time", and the wait being unobservable is
	# most of what made it intolerable. One stage per module means ~18 visible transitions, each
	# naming the module it is on.
	#
	# The scope/status set up by the `prepare` stage survives into the later stages because every
	# stage runs in the same process and the same request; base.DEMO_COMPANY_SCOPE is a module
	# global. Ordering is guaranteed: process_setup_stages walks `stages` in list order.
	stages = [
		{
			"status": _("Preparing demo data"),
			"fail_msg": _("Failed to create demo data"),
			"tasks": [{"fn": setup_demo_prepare, "args": args,
			           "fail_msg": _("Failed to create demo data")}],
		}
	]

	# TEMPORARY: mock mode swaps the 16 seeder modules for a single JSON import, so VN / US / JP
	# can be tested independently of the Python seeder. See demo.DEMO_MODE for how to switch back
	# and for what mock mode does NOT produce.
	if demo.DEMO_MODE in ("mock", "hybrid"):
		# ONE STAGE PER MODULE, not one stage doing everything.
		#
		# Frappe publishes progress once per STAGE (setup_wizard.py:102-107). Collapsing hybrid
		# into a single "Importing demo data" stage put ~100s of work behind one publish, so the
		# bar advanced once and then sat frozen — exactly the "it just stops, then jumps straight
		# in" the staged design was introduced to fix. Reintroducing it here was a regression.
		for module_name in demo.HYBRID_MODULES if demo.DEMO_MODE == "hybrid" else ("foundation",):
			stages.append(
				{
					"status": _("Creating demo data: {0}").format(module_name.replace("_", " ")),
					"fail_msg": _("Failed to create demo data"),
					"tasks": [{"fn": _make_module_task(module_name), "args": args,
					           "fail_msg": _("Failed to create demo data")}],
				}
			)
		stages.append(
			{
				"status": _("Importing demo data ({0})").format(
					(args.get("loomo_demo_country") or "VN").upper()
				),
				"fail_msg": _("Failed to create demo data"),
				"tasks": [{"fn": setup_demo_mock, "args": args,
				           "fail_msg": _("Failed to create demo data")}],
			}
		)
		stages.append(
			{
				"status": _("Finishing demo data"),
				"fail_msg": _("Failed to create demo data"),
				"tasks": [{"fn": setup_demo_finish, "args": args,
				           "fail_msg": _("Failed to create demo data")}],
			}
		)
		return stages

	for module_name in runner.MODULE_NAMES:
		stages.append(
			{
				"status": _("Creating demo data: {0}").format(module_name.replace("_", " ")),
				"fail_msg": _("Failed to create demo data"),
				# Bound via a default argument, not a closure over the loop variable — a closure
				# would capture the LAST module name for every stage.
				"tasks": [{"fn": _make_module_task(module_name), "args": args,
				           "fail_msg": _("Failed to create demo data")}],
			}
		)

	stages.append(
		{
			"status": _("Finishing demo data"),
			"fail_msg": _("Failed to create demo data"),
			"tasks": [{"fn": setup_demo_finish, "args": args,
			           "fail_msg": _("Failed to create demo data")}],
		}
	)

	return stages


def _make_module_task(module_name):
	def task(args):  # nosemgrep
		demo.run_demo_module(module_name, scale=args.get("loomo_demo_scale"))

	return task


def setup_demo_prepare(args):  # nosemgrep
	# Region and size come from the client, so both are validated/normalised inside loomo.setup.demo
	# rather than trusted here.
	demo.begin_demo_data(args.get("loomo_demo_country"), scale=args.get("loomo_demo_scale"))


def setup_demo_mock(args):  # nosemgrep
	"""TEMPORARY: import mock_data_<CC>.json instead of running the Python seeder."""
	demo.run_mock_import(args.get("loomo_demo_country") or "VN")


def setup_demo_finish(args):  # nosemgrep
	demo.finish_demo_data(args.get("loomo_demo_country"), scale=args.get("loomo_demo_scale"))
