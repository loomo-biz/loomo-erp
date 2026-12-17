// --- ACTIVE ENTRY POINT: the Desktop icon grid — frappe's ACTUAL default landing route.
// `bootinfo.home_page` defaults to "desktop" (apps/frappe/frappe/boot.py), which is a
// completely different page/DOM from the "Home" Workspace in workspace_home.js
// (apps/frappe/frappe/desk/page/desktop/desktop.js's DesktopPage, plain icon grid, no
// editorjs). That legacy entry point never fires on a fresh site, which is why the icon
// grid stayed unstyled until this module existed.
//
// Hooked on the `desktop_screen` event DesktopPage.setup() fires at the END of every
// make() call — not `page-change`: page-change fires BEFORE make() runs `$(this.page.body)
// .empty()` (see apps/frappe/frappe/public/js/frappe/views/container.js: `page-change` is
// triggered, THEN `.trigger("show")` which calls on_page_show -> update() -> make()).
// Appending here at page-change time would get wiped a moment later by that empty() call.
// desktop_screen fires after the fresh DOM is already in place, so there is no race —
// verified against desktop.js's own call order.
//
// IMPORTANT: only the icon GRID (`.icons-container`) is hidden here, never the whole
// `.desktop-wrapper` — that element also contains `.desktop-navbar` (search bar,
// notifications, avatar menu) and IS `this.wrapper` for `setup_context_menu()`'s
// right-click "Edit Layout" / "Reset Layout" menu (desktop.js `create_menu({parent:
// this.wrapper, right_click: true})`, where `this.wrapper` = `.desktop-container`).
// Hiding the whole wrapper silently took the search bar and the right-click menu with
// it — the custom markup is appended INSIDE `.desktop-container` instead, so it stays a
// descendant of the still-visible, still-listening right-click target.
//
// The card grid is DATA-DRIVEN from `desktop.apps_icons` (the real, already-filtered list
// DesktopPage.prepare() builds from frappe.desktop_icons), not a hand-typed module list.
// A first version hard-coded ~16 module cards with guessed hrefs (e.g. "/app/accounting")
// — several didn't correspond to any real workspace (Accounting is a Folder-type Desktop
// Icon grouping sub-workspaces, not a single route; see loomo/desktop_icons.py's own
// comment on why it's excluded from icon branding) and it silently left out the other ~17
// real icons (Banking, Budget, Taxes, Build, Users, ...). Building from the real list and
// cloning each real `.desktop-icon`'s already-branded icon graphic, then delegating the
// card's click to that same hidden anchor (`.trigger('click')`), reuses frappe's own
// routing/folder-modal logic exactly instead of re-guessing it — so every tile that works
// in the original grid works here too, and nothing real is missing.
const LOOMO_DESKTOP_SECTIONS = [
	{
		title: __("Finance"),
		barGradient: "linear-gradient(90deg, rgb(176, 58, 11), rgb(245, 158, 11))",
		labels: ["Accounting", "Accounts Setup", "Banking", "Budget", "Financial Reports",
			"Invoicing", "Payments", "Taxes", "Assets", "Organization", "Share Management",
			"Subscription"],
	},
	{
		title: __("Operations"),
		barGradient: "linear-gradient(90deg, rgb(15, 122, 70), rgb(23, 164, 92))",
		labels: ["Stock", "Manufacturing", "Buying", "Subcontracting", "Quality", "Projects"],
	},
	{
		title: __("Sales & Customers"),
		barGradient: "linear-gradient(90deg, rgb(109, 40, 217), rgb(24, 183, 232))",
		labels: ["CRM", "Selling", "Support"],
	},
	{
		title: __("HRM"),
		barGradient: "linear-gradient(90deg, rgb(8, 145, 178), rgb(79, 70, 229))",
		labels: ["HR Setup", "Leaves", "Shift & Attendance", "Payroll", "Expenses", "Recruitment",
			"Performance", "Tax & Benefits", "Tenure"],
	},
	{
		title: __("Platform"),
		barGradient: "linear-gradient(90deg, rgb(79, 70, 229), rgb(37, 99, 235))",
		labels: ["Home", "Framework", "Frappe Framework", "My Workspaces", "Settings",
			"ERPNext", "Automation", "Build", "Data", "Email", "Integrations", "Printing",
			"System", "Users", "Website"],
	},
];

// Short subtitle per module — cosmetic only, a missing entry just renders no subtitle
// (never a fabricated or guessed one).
const LOOMO_DESKTOP_DESCRIPTIONS = {
	"Accounting": __("Ledgers, invoices, payments"),
	"Accounts Setup": __("Chart of accounts and fiscal setup"),
	"Assets": __("Fixed assets and depreciation"),
	"Banking": __("Bank accounts and reconciliation"),
	"Budget": __("Budgets and cost control"),
	"Buying": __("Suppliers and purchase orders"),
	"Settings": __("System and module setup"),
	"Financial Reports": __("Balance sheet, P&L, cash flow"),
	"Invoicing": __("Sales and purchase invoices"),
	"Manufacturing": __("Work orders and BOMs"),
	"Organization": __("Companies, cost centers, teams"),
	"Payments": __("Payment entries and reconciliation"),
	"Projects": __("Tasks, timesheets, delivery"),
	"Quality": __("Inspections and non-conformance"),
	"Share Management": __("Shareholders and share transfers"),
	"Stock": __("Warehouses and inventory"),
	"Subcontracting": __("Outsourced production flows"),
	"Subscription": __("Recurring billing plans"),
	"Taxes": __("Tax rules and templates"),
	"CRM": __("Leads, opportunities, contacts"),
	"Support": __("Issues and service levels"),
	"Selling": __("Quotations and sales orders"),
	"HR Setup": __("Departments, designations, employee setup"),
	"Leaves": __("Leave applications and allocations"),
	"Shift & Attendance": __("Shifts, check-ins and attendance"),
	"Payroll": __("Salary slips and payroll runs"),
	"Expenses": __("Expense claims and advances"),
	"Recruitment": __("Job openings and applicants"),
	"Performance": __("Appraisals and goals"),
	"Tax & Benefits": __("Tax exemptions and employee benefits"),
	"Tenure": __("Promotions, transfers and separations"),
	"Home": __("Your default workspace"),
	"Framework": __("Doctypes, roles, workflows"),
	"Frappe Framework": __("Developer tooling"),
	"My Workspaces": __("Your saved workspaces"),
	"ERPNext": __("ERPNext application overview"),
	"Automation": __("Assignment rules and automation"),
	"Build": __("Low-code app builder"),
	"Data": __("Import, export and backups"),
	"Email": __("Email accounts and templates"),
	"Integrations": __("Third-party connections"),
	"Printing": __("Print formats and letterheads"),
	"System": __("System settings and logs"),
	"Users": __("Users, roles and permissions"),
	"Website": __("Website builder and settings"),
};

function build_loomo_module_card(iconData, $realIcon) {
	let $card = $(
		'<a href="javascript:void(0)" class="loomo-module-card">' +
		'<span class="loomo-module-icon"></span>' +
		'<div class="loomo-module-body">' +
		'<div class="loomo-module-title"></div>' +
		'<div class="loomo-module-desc"></div>' +
		"</div>" +
		"</a>"
	);

	// Real, unmodified `.icon-container` for both cases that already look right:
	//   - a branded `<img>` (loomo's own SVG)
	//   - a plain letter-avatar (`.desktop-alphabet`, e.g. "Home") — gets the SAME
	//     primary-gradient background + colour glow as branded icons automatically, from the
	//     shared `.icon-container:has(.desktop-alphabet)` rule in loomo-desk/_sidebar.scss.
	// Folder-type tiles (e.g. "Accounting") are the one case with no clean single-icon
	// visual to keep: their real content is a live mini-collage of child icons inside a
	// hardcoded light-grey `.folder-icon` background box that frappe itself draws
	// (apps/frappe/frappe/desk/page/desktop/desktop.css's `--folder-icon-background-color`)
	// — not reachable/removable the way the letter-avatar's inline background was. A
	// dedicated book glyph, styled to match the SAME primary-gradient + glow treatment
	// (`.loomo-folder-glyph` in loomo-desk/_desktop-launcher.scss), makes all three tiles
	// read as one consistent family.
	let $visual;
	if (iconData.icon_type === "Folder") {
		$visual = $(
			'<div class="icon-container">' +
			'<div class="loomo-folder-glyph">' +
			'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' +
			'<path d="M12 5v16"></path>' +
			'<path d="M20.001 19A2 2 0 0022 17V5a2 2 0 00-1.999-2L16 3.002A5 5 0 0012 5a5 5 0 00-4-2H4a2 2 0 00-2 2v12a2 2 0 001.999 2H8a5 5 0 014 2 5 5 0 014-2z"></path>' +
			"</svg>" +
			'</div>' +
			"</div>"
		);
	} else {
		$visual = $realIcon.find(".icon-container").first().clone();
		let $alphabet = $visual.find(".desktop-alphabet");
		if ($alphabet.length) {
			// frappe's own letter-avatar draws the glyph as `<use href="#<LETTER>">` against
			// apps/frappe/frappe/public/icons/desktop_icons/alphabets.svg — a sprite that only
			// defines plain ASCII A-Z symbols. `desktop_icon()`'s `label.charAt(0).toUpperCase()`
			// on a Vietnamese-accented first letter (e.g. "á" -> "Á") produces an id with no
			// matching symbol, so `<use>` silently resolves to nothing — verified against this
			// exact "ádá" test workspace, which rendered as a blank coloured square, not a
			// missing-icon glyph or an error. Replacing the SVG with plain TEXT sidesteps the
			// ASCII limitation entirely: any character prints correctly, accented or not.
			let letter = (iconData.label || "").trim().charAt(0).toUpperCase() || "?";
			let $letterSpan = $('<span class="desktop-alphabet"></span>').text(letter);
			$alphabet.replaceWith($letterSpan);
			$alphabet = $letterSpan;
		}
		$alphabet.wrap('<div class="loomo-folder-glyph"></div>');
	}
	$card.find(".loomo-module-icon").append($visual);
	$card.find(".loomo-module-title").text(__(iconData.label));
	let description = LOOMO_DESKTOP_DESCRIPTIONS[iconData.label] || "";
	if (description) {
		$card.find(".loomo-module-desc").text(description);
	} else {
		$card.find(".loomo-module-desc").remove();
	}

	// Delegate to the real (hidden) desktop icon anchor instead of re-deriving its route:
	// this is the exact same element DesktopIcon.setup_click() already wired up, so normal
	// links, folder modals (e.g. "Accounting"), and external links all keep working as-is.
	// A native `.click()` is used rather than jQuery's `.trigger("click")`: for a plain
	// navigable tile there is no bound jQuery click handler at all (setup_click() only sets
	// `href`), and jQuery's trigger() does not reliably fall through to the browser's default
	// navigation the way dispatching a REAL click event does — this was the direct cause of
	// tiles like "Frappe Framework" appearing to do nothing.
	$card.on("click", function (e) {
		e.preventDefault();
		let el = $realIcon.get(0);
		if (el) el.click();
	});
	return $card;
}

function build_loomo_module_section(title, barGradient, cards) {
	let $section = $(
		'<section class="loomo-module-section">' +
		'<div class="loomo-module-section-head">' +
		'<span class="loomo-module-section-bar"></span>' +
		"<h2></h2>" +
		"</div>" +
		'<div class="loomo-module-grid"></div>' +
		"</section>"
	);
	$section.find(".loomo-module-section-bar").css("background", barGradient);
	$section.find("h2").text(title);
	let $grid = $section.find(".loomo-module-grid");
	cards.forEach(($card) => $grid.append($card));
	return $section;
}

// Frappe can still hand back the old names: the icon label is the record's name, and a fixture
// import does not change it, so "ERPNext Settings" is shown as "Settings" (likewise the frappe and
// hrms app icons) and the hidden
// "ERPNext" app tile is never drawn, whatever the site's records or a user's saved layout say.
const LOOMO_DESKTOP_LABEL_ALIASES = {
	"ERPNext Settings": "Settings",
	"Frappe Framework": "Framework",
	"Frappe HR": "HR",
};
const LOOMO_DESKTOP_HIDDEN_LABELS = new Set(["ERPNext"]);

function loomo_shown_icon(iconData) {
	if (LOOMO_DESKTOP_HIDDEN_LABELS.has(iconData.label)) return null;
	let label = LOOMO_DESKTOP_LABEL_ALIASES[iconData.label] || iconData.label;
	return label === iconData.label ? iconData : Object.assign({}, iconData, { label });
}

function render_loomo_desktop_modules(desktop, $container) {
	let icons = desktop.apps_icons || [];
	let $main = $('<main class="loomo-module-main"></main>');
	let placed = new Set();

	LOOMO_DESKTOP_SECTIONS.forEach((section) => {
		let cards = [];
		icons.forEach((iconData) => {
			let shown = loomo_shown_icon(iconData);
			if (!shown || !section.labels.includes(shown.label)) return;
			let $real = $container.find('.desktop-icon[data-id="' + iconData.label.replace(/"/g, '\\"') + '"]');
			if (!$real.length) return;
			placed.add(iconData.label);
			cards.push(build_loomo_module_card(shown, $real));
		});
		if (cards.length) {
			$main.append(build_loomo_module_section(section.title, section.barGradient, cards));
		}
	});

	// Anything real but not in a named section above still shows here — never silently
	// dropped, unlike the old fixed ~16-tile list.
	let leftoverCards = [];
	icons.forEach((iconData) => {
		let shown = loomo_shown_icon(iconData);
		if (!shown || placed.has(iconData.label)) return;
		let $real = $container.find('.desktop-icon[data-id="' + iconData.label.replace(/"/g, '\\"') + '"]');
		if (!$real.length) return;
		leftoverCards.push(build_loomo_module_card(shown, $real));
	});
	if (leftoverCards.length) {
		$main.append(build_loomo_module_section(__("More"), "linear-gradient(90deg, rgb(100, 116, 139), rgb(148, 163, 184))", leftoverCards));
	}

	return $main;
}

function loomo_desktop_hero_markup(username) {
	return `
<style>
@keyframes loomoWorkspaceDrift {
  0% { transform: translate(0, 0) scale(1); }
  50% { transform: translate(24px, -18px) scale(1.06); }
  100% { transform: translate(0, 0) scale(1); }
}
</style>
<div style="position: relative; overflow: hidden; padding: 44px 48px 40px; background: linear-gradient(160deg, rgb(246, 242, 255) 0%, rgb(238, 241, 254) 48%, rgb(233, 246, 253) 100%); border-bottom: 1px solid var(--border-color);">
    <div style="position: absolute; width: 560px; height: 560px; left: -180px; top: -280px; border-radius: 50%; background: radial-gradient(circle at 45% 45%, rgba(229, 48, 138, 0.18) 0%, rgba(139, 92, 246, 0.14) 42%, rgba(139, 92, 246, 0) 70%); filter: blur(20px); animation: 20s ease-in-out 0s infinite normal none running loomoWorkspaceDrift;"></div>
    <div style="position: absolute; width: 520px; height: 520px; right: -160px; bottom: -300px; border-radius: 50%; background: radial-gradient(circle, rgba(24, 183, 232, 0.2) 0%, rgba(47, 123, 246, 0.14) 45%, rgba(47, 123, 246, 0) 72%); filter: blur(20px); animation: 24s ease-in-out 0s infinite reverse none running loomoWorkspaceDrift;"></div>

    <div style="position: relative; max-width: 1240px; margin: 0px auto; display: flex; align-items: flex-end; justify-content: space-between; gap: 40px; flex-wrap: wrap;">
      <div style="display: flex; flex-direction: column; gap: 14px;">
        <span style="align-self: flex-start; padding: 7px 16px; border-radius: 999px; background: rgba(255, 255, 255, 0.8); border: 1px solid rgba(79, 70, 229, 0.18); color: var(--indigo-600); font-size: 11px; font-weight: 700; letter-spacing: 0.14em; text-transform: uppercase;">${__("Workspace")}</span>
        <h1 style="margin: 0px; font-family: var(--font-display); font-size: 38px; line-height: 1.1; letter-spacing: -0.02em; font-weight: 700; color: var(--text-strong);">${__("Good morning, {0}", [username])}</h1>
        <p style="margin: 0px; max-width: 520px; font-size: 15px; line-height: 1.6; color: var(--text-muted);">${__("All your LOOMO applications in one place. Pick a module to continue.")}</p>
      </div>
    </div>
</div>`;
}

// Edit Layout / Reset Layout operate on the REAL (hidden) `.icons-container` — while the
// user is mid-edit they need to see and drag those real tiles, not our card overlay.
// desktop.js sets `data-mode="Edit"` on `.desktop-wrapper` synchronously in
// start_editing_layout() with no re-render, so there is no `desktop_screen` event to hook
// for "entering" edit mode via the right-click menu — a MutationObserver on that one
// attribute is the only signal for THAT specific path.
function watch_loomo_desktop_edit_mode($wrapper, $container) {
	if (!$wrapper.length) return;
	let observer = new MutationObserver(() => {
		let editing = $wrapper.attr("data-mode") === "Edit";
		$container.find(".icons-container").toggle(editing);
		$container.find(".loomo-custom-workspace").toggle(!editing);
	});
	observer.observe($wrapper.get(0), { attributes: true, attributeFilter: ["data-mode"] });
}

// Shows either the real editable grid or the card overlay in `$container`, and (re)arms the
// observer above on the current `.desktop-wrapper` node (a fresh one every time make() runs).
function apply_loomo_desktop_view(desktop, $container) {
	if (desktop.edit_mode) {
		$container.find(".icons-container").show();
		$container.find(".loomo-custom-workspace").remove();
	} else {
		$container.find(".icons-container").hide();
		$container.find(".loomo-custom-workspace").remove();

		let username = frappe.session.user_fullname || "User";
		let $custom = $(
			'<div class="loomo-custom-workspace w-full" style="min-height: 100vh; font-family: var(--font-ui); color: var(--text-body); background: linear-gradient(rgb(251, 250, 254) 0%, rgb(244, 248, 255) 100%);"></div>'
		);
		$custom.append(loomo_desktop_hero_markup(username));
		$custom.append(render_loomo_desktop_modules(desktop, $container));
		$container.append($custom);
	}
	watch_loomo_desktop_edit_mode(desktop.page.body.find(".desktop-wrapper"), $container);
}

$(document).on("desktop_screen", (event, data) => {
	let desktop = data && data.desktop;
	if (!desktop || !desktop.page || !desktop.page.body) return;
	let $container = desktop.page.body.find(".desktop-container");
	if ($container.length === 0) return;

	apply_loomo_desktop_view(desktop, $container);
});
