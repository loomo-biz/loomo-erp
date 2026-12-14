// Dynamically replace default "ERPNext" subtitle text in sidebar header with "Loomo" — the
// subtitle is rendered by frappe's own sidebar header JS with no hook loomo can intercept
// before render, so this corrects it after the fact instead. A MutationObserver covers
// re-renders the page-change/app_ready/ajaxComplete events below don't fire for.
function updateBrandingText() {
	$('.sidebar-header .header-subtitle, .header-subtitle, .sidebar-header .title-container .header-subtitle').each(function () {
		if ($(this).text().trim() === 'ERPNext') {
			$(this).text('Loomo');
		}
	});
}

$(document).ready(() => {
	updateBrandingText();

	// Observe DOM updates to catch dynamic sidebar re-renders
	const observer = new MutationObserver(() => {
		updateBrandingText();
	});

	if (document.body) {
		observer.observe(document.body, {
			childList: true,
			subtree: true
		});
	}
});

$(document).on('page-change app_ready ajaxComplete', () => {
	updateBrandingText();
});
