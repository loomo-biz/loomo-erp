// "Create > Contract" on a submitted Quotation (loomo/erp/sales_flow.py: make_contract).
frappe.ui.form.on("Quotation", {
	refresh(frm) {
		if (frm.doc.docstatus !== 1 || ["Lost", "Cancelled", "Expired"].includes(frm.doc.status)) {
			return;
		}
		frm.add_custom_button(
			__("Contract"),
			() => frappe.model.open_mapped_doc({ method: "loomo.erp.sales_flow.make_contract", frm }),
			__("Create"),
		);
	},
});
