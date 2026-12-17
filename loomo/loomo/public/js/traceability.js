// Document Traceability Map: Lead -> ... -> Project -> Product Master (loomo/erp/product_flow.py).
frappe.provide("loomo");

loomo.show_traceability = function (doctype, name) {
	frappe.call("loomo.erp.product_flow.get_traceability", { doctype, name }).then(({ message }) => {
		const { chain, deliverables } = message;
		const dialog = new frappe.ui.Dialog({ title: __("Document Traceability Map"), size: "large" });
		const $body = $(dialog.body).addClass("loomo-trace");
		$body.html(`
			<style>
				.loomo-trace .trace-chain { list-style: none; margin: 0; padding: 0; }
				.loomo-trace .trace-node { position: relative; display: flex; gap: 12px; padding: 0 0 14px 0; }
				.loomo-trace .trace-node:not(:last-child)::before {
					content: ""; position: absolute; left: 13px; top: 28px; bottom: 0;
					border-left: 2px solid var(--border-color);
				}
				.loomo-trace .trace-step {
					flex: 0 0 28px; height: 28px; border-radius: 50%; display: flex;
					align-items: center; justify-content: center; font-weight: 600; font-size: 12px;
					background: var(--control-bg); border: 2px solid var(--primary); color: var(--primary);
				}
				.loomo-trace .trace-card { flex: 1; min-width: 0; }
				.loomo-trace .trace-type { color: var(--text-muted); font-size: 12px; }
				.loomo-trace .trace-title { color: var(--text-muted); }
				.loomo-trace .trace-meta { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 2px; }
				.loomo-trace .trace-current .trace-step { background: var(--primary); color: #fff; }
				.loomo-trace h5 { margin: 12px 0 8px; }
				.loomo-trace .trace-deliverables { list-style: none; margin: 0; padding: 0; }
				.loomo-trace .trace-deliverables li { padding: 4px 0; border-bottom: 1px solid var(--border-color); }
			</style>
		`);

		if (!chain.length) {
			$body.append(`<p class="text-muted">${__("This document is not linked to a delivery project yet.")}</p>`);
			dialog.show();
			return;
		}

		const $chain = $(`<ol class="trace-chain"></ol>`).appendTo($body);
		chain.forEach((node, index) => {
			const current = node.doctype === doctype && node.name === name;
			$chain.append(`
				<li class="trace-node ${current ? "trace-current" : ""}">
					<span class="trace-step">${index + 1}</span>
					<div class="trace-card">
						<div class="trace-type">${frappe.utils.escape_html(node.doctype_label)}</div>
						<div>${link_to(node)} <span class="trace-title">${frappe.utils.escape_html(node.title)}</span></div>
						<div class="trace-meta">${meta(node)}</div>
					</div>
				</li>
			`);
		});

		if (deliverables.length) {
			$body.append(`<h5>${__("Project deliverables")}</h5>`);
			const $list = $(`<ul class="trace-deliverables"></ul>`).appendTo($body);
			deliverables.forEach((node) =>
				$list.append(`
					<li>
						<span class="text-muted">${frappe.utils.escape_html(node.doctype_label)}</span>
						· ${link_to(node)} <span class="text-muted">${frappe.utils.escape_html(node.title)}</span>
						${node.status ? `<span class="indicator-pill gray">${frappe.utils.escape_html(node.status)}</span>` : ""}
					</li>
				`),
			);
		}
		dialog.show();
	});

	function link_to(node) {
		const href = node.url || frappe.utils.get_form_link(node.doctype, node.name);
		return `<a href="${frappe.utils.escape_html(href)}"><b>${frappe.utils.escape_html(node.name)}</b></a>`;
	}

	function meta(node) {
		return [
			node.status ? `<span class="indicator-pill blue">${frappe.utils.escape_html(node.status)}</span>` : "",
			node.amount ? `<span>${frappe.utils.escape_html(node.amount)}</span>` : "",
		].join("");
	}
};
