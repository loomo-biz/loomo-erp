// Live Weighted Amount; the server recomputes it on save (loomo/erp/sales_flow.py).
function set_weighted_amount(frm) {
	if (frm.fields_dict.weighted_amount) {
		frm.set_value(
			"weighted_amount",
			(flt(frm.doc.opportunity_amount) * flt(frm.doc.probability)) / 100,
		);
	}
}

frappe.ui.form.on("Opportunity", {
	opportunity_amount: set_weighted_amount,
	probability: set_weighted_amount,
});
