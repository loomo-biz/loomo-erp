
const BOUND_FLAG = "loomoScrollHintBound";
const HINT_CLASS = "loomo-list-scroll-hint";

function get_scroll_target(container) {
	return container.querySelector(":scope > .result") || container;
}

function ensure_hint_element(container) {
	const level_right = container.querySelector(".list-row-head .level-right");
	if (!level_right || level_right.querySelector(`.${HINT_CLASS}`)) return;

	const hint = document.createElement("span");
	hint.className = HINT_CLASS;
	hint.setAttribute("role", "button");
	hint.setAttribute("tabindex", "0");
	hint.setAttribute("title", __("Scroll for more"));
	hint.innerHTML = '<svg class="icon icon-sm"><use href="#icon-chevron-right"></use></svg>';
	level_right.prepend(hint);
}

function update_hint(container) {
	const target = get_scroll_target(container);
	const has_more = target.scrollWidth - target.clientWidth - target.scrollLeft > 4;
	container.classList.toggle("has-more-right", has_more);
}

function scroll_forward(container) {
	const target = get_scroll_target(container);
	target.scrollBy({ left: target.clientWidth * 0.8, behavior: "smooth" });
}

function bind_container(container) {
	ensure_hint_element(container);
	update_hint(container);

	if (container[BOUND_FLAG]) return;
	container[BOUND_FLAG] = true;

	const target = get_scroll_target(container);
	const refresh = () => update_hint(container);

	target.addEventListener("scroll", refresh, { passive: true });
	new ResizeObserver(refresh).observe(target);

	container.addEventListener("click", (e) => {
		if (!e.target.closest(`.${HINT_CLASS}`)) return;
		scroll_forward(container);
	});
	container.addEventListener("keydown", (e) => {
		if (e.key !== "Enter" && e.key !== " ") return;
		if (!e.target.closest(`.${HINT_CLASS}`)) return;
		e.preventDefault();
		scroll_forward(container);
	});
}

function scan() {

	document.querySelectorAll(".frappe-list .result-container").forEach(bind_container);
}

let scan_queued = false;
function queue_scan() {
	if (scan_queued) return;
	scan_queued = true;
	requestAnimationFrame(() => {
		scan_queued = false;
		scan();
	});
}

frappe.provide("loomo");
loomo.init_list_scroll_hint = function () {
	scan();
	new MutationObserver((mutations) => {
		for (const mutation of mutations) {
			if (mutation.addedNodes.length) {
				queue_scan();
				return;
			}
		}
	}).observe(document.body, { childList: true, subtree: true });
};

$(document).ready(loomo.init_list_scroll_hint);
