// No vendor branding on the desk. frappe builds the desktop user menu and the About
// dialog in code, with no hook, so loomo corrects them here.

// The desktop page hardcodes a "Frappe Support" item in the avatar menu (desk/page/desktop).
// The navbar copy of it is hidden by loomo.setup.install.hide_frappe_support.
const LOOMO_HIDDEN_MENU_LABELS = ["Frappe Support"];

if (frappe.ui.Dropdown) {
	const UpstreamDropdown = frappe.ui.Dropdown;
	frappe.ui.Dropdown = class extends UpstreamDropdown {
		constructor(opts = {}) {
			if (Array.isArray(opts.options)) {
				const hidden = new Set(LOOMO_HIDDEN_MENU_LABELS.map((label) => __(label)));
				opts = { ...opts, options: opts.options.filter((o) => !hidden.has(o && o.label)) };
			}
			super(opts);
		}
	};
}

// About: Loomo logo, no frappe.io / GitHub / forum links, and app rows without the technical app
// names ("erpnext: 16.x" shows as "16.x"). App titles are translated by loomo's en.csv
// (ERPNext -> Loomo ERP, Frappe HR -> HR). The copyright footer is left as it is.
const LOOMO_APP_LOGOS = { erpnext: "/assets/loomo/images/logo.png" };

function loomo_rebrand_about(dialog) {
	const $body = $(dialog.body);
	$body.find(".about-frappe-wordmark").attr({ src: "/assets/loomo/images/logo.png", alt: "Loomo" });
	$body.find(".about-social-btns, .about-tagline").remove();
	$body.find(".about-info-title").each(function () {
		if ($(this).text().trim() === __("Frappe Framework Version")) $(this).text(__("Framework Version"));
	});

	// Versions arrive later (frappe.utils.change_log.get_versions) and are re-rendered on every
	// show, so the rows are fixed whenever they change.
	const fix_versions = () => {
		const $framework = $body.find("#about-framework-version");
		const text = $framework.text().replace(/^\s*frappe:\s*/, "");
		if (text !== $framework.text()) $framework.text(text);
		$body.find(".about-app-row").each(function () {
			const $row = $(this);
			const $version = $row.find(".about-app-version");
			const [app_name, ...rest] = $version.text().split(": ");
			if (!rest.length) return;
			$version.text(rest.join(": "));
			$row.attr("title", rest.join(": "));
			if (LOOMO_APP_LOGOS[app_name]) $row.find(".about-app-logo").attr("src", LOOMO_APP_LOGOS[app_name]);
		});
	};
	fix_versions();
	new MutationObserver(fix_versions).observe($body.get(0), { childList: true, subtree: true });

	// GPL-3.0 section 5(d), as NOTICE.md states: the copyright notice, the no-warranty statement and
	// where to read the licence.
	const gpl = `<a href="https://www.gnu.org/licenses/gpl-3.0.html" target="_blank" rel="noopener noreferrer">${__(
		"GNU General Public License, version 3"
	)}</a>`;
	const source = `<a href="https://github.com/loomo-biz/loomo-erp" target="_blank" rel="noopener noreferrer">${__(
		"Source code"
	)}</a>`;
	$body.append(`<div class="loomo-legal-notice text-muted small" style="margin-top: var(--margin-md);">
		<p>LOOMO ERP Community Edition. Copyright (C) 2026 NexGenTMA and contributors.</p>
		<p>${__(
			"This program comes with ABSOLUTELY NO WARRANTY. It is free software: you can redistribute it and/or modify it under the terms of the {0}.",
			[gpl]
		)}</p>
		<p>${source}</p>
	</div>`);
}

if (frappe.ui.misc && frappe.ui.misc.about) {
	const upstream_about = frappe.ui.misc.about;
	frappe.ui.misc.about = function () {
		const is_new = !frappe.ui.misc.about_dialog;
		const result = upstream_about.apply(this, arguments);
		if (is_new && frappe.ui.misc.about_dialog) loomo_rebrand_about(frappe.ui.misc.about_dialog);
		return result;
	};
}
