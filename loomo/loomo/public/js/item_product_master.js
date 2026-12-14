// Commercial status indicator and Traceability Map on a Product Master (loomo/erp/product_flow.py).
const COMMERCIAL_STATUS_COLOURS = { Prototype: "blue", Pilot: "orange", Commercialized: "green", Retired: "gray" };

frappe.ui.form.on("Item", {
	refresh(frm) {
		const status = frm.doc.commercial_status;
		if (status && !frm.is_new()) {
			frm.page.set_indicator(__(status), COMMERCIAL_STATUS_COLOURS[status] || "gray");
		}
		if (frm.doc.origin_project && !frm.is_new()) {
			frm.add_custom_button(__("Traceability Map"), () => loomo.show_traceability(frm.doctype, frm.doc.name), __("View"));
		}
	},
});
