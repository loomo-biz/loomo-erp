// Demo data — Desk affordance for sites PAST the setup wizard.
//
// The wizard is the primary way in (loomo/public/js/setup_wizard.js adds the region picker
// there), but a site that already completed setup can never show the wizard again — frappe
// redirects away from it when boot.setup_complete is true. Without these two entries the
// only way to load or erase demo data on an existing site would be `bench execute` on the
// command line.
//
// Both call whitelisted methods in loomo/setup/demo.py that are gated on
// frappe.only_for("System Manager"); the navbar `condition` (loomo/hooks.py
// standard_navbar_items, which references `loomo.demo.load_demo()`/`loomo.demo.clear_demo()`
// by name) only controls visibility, never permission — and is WHY these must stay on the
// global `loomo.demo` namespace rather than becoming module-private: frappe evaluates that
// action string in the global scope.
frappe.provide("loomo.demo");

loomo.demo.DEMO_COUNTRIES = [
	{ value: "VN", label: __("Vietnam") },
	{ value: "US", label: __("United States") },
	{ value: "JP", label: __("Japan") },
];

loomo.demo.load_demo = function () {
	const dialog = new frappe.ui.Dialog({
		title: __("Load Demo Data"),
		fields: [
			{
				fieldname: "country",
				label: __("Demo Data Region"),
				fieldtype: "Select",
				options: loomo.demo.DEMO_COUNTRIES,
				default: "VN",
				reqd: 1,
				description: __(
					"Company names, parties, currency, and tax setup follow this region."
				),
			},
			{
				fieldname: "scale",
				label: __("Demo Data Size"),
				fieldtype: "Select",
				// Default first on purpose — see setup_wizard.js: an unset <select> falls
				// back to its first option, so first must equal the intended default.
				// Kept identical to the wizard so the two entry points cannot disagree
				// about what "demo data" means.
				options: [
					{ value: "full", label: __("Full — every company, most complete") },
					{ value: "standard", label: __("Standard — 2 companies, faster") },
					{ value: "quick", label: __("Quick — 1 company, fastest") },
				],
				default: "full",
				reqd: 1,
			},
			{
				fieldtype: "HTML",
				options: `<p class="text-muted small">${__(
					"This creates demo companies with sample transactions. It can be erased later. Your own company is not modified."
				)}</p>`,
			},
		],
		primary_action_label: __("Load Demo Data"),
		primary_action: ({ country, scale }) => {
			dialog.hide();

			// Frozen on purpose: create_demo_data runs the seed INLINE. Backgrounding it was
			// tried and reverted — a job enqueued onto a queue no worker consumes returns
			// "ok" against a site that never gets any demo data, and rq reports a dead
			// worker as idle so the web process cannot tell.
			frappe.call({
				method: "loomo.setup.demo.create_demo_data",
				args: { country, scale },
				freeze: true,
				freeze_message: __("Creating demo data. This takes a couple of minutes…"),
				callback: () => {
					frappe.show_alert({ message: __("Demo data created"), indicator: "green" });
					frappe.ui.toolbar.clear_cache();
				},
			});
		},
	});

	dialog.show();
};

loomo.demo.clear_demo = function () {
	frappe.confirm(
		__("Are you sure you want to erase all Loomo demo data? This deletes the demo companies and everything in them."),
		() => {
			frappe.call({
				method: "loomo.setup.demo.clear_demo_data",
				freeze: true,
				freeze_message: __("Erasing demo data…"),
				callback: () => {
					frappe.show_alert({ message: __("Demo data erased"), indicator: "green" });
					frappe.ui.toolbar.clear_cache();
				},
			});
		}
	);
};
