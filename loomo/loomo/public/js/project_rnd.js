// "Create > Product Master" and "View > Traceability Map" on a Project (loomo/erp/product_flow.py).
frappe.ui.form.on("Project", {
	refresh(frm) {
		if (frm.is_new()) {
			return;
		}
		frm.add_custom_button(__("Traceability Map"), () => loomo.show_traceability(frm.doctype, frm.doc.name), __("View"));
		frm.add_custom_button(__("Product Master"), () => create_product_master(frm), __("Create"));
	},
});

function create_product_master(frm) {
	const dialog = new frappe.ui.Dialog({
		title: __("Create Product Master from {0}", [frm.doc.name]),
		fields: [
			{ fieldname: "item_code", fieldtype: "Data", label: __("Item Code"), reqd: 1 },
			{ fieldname: "item_name", fieldtype: "Data", label: __("Item Name"), reqd: 1, default: frm.doc.project_name },
			{ fieldname: "item_group", fieldtype: "Link", options: "Item Group", label: __("Item Group"), reqd: 1 },
			{
				fieldname: "commercial_status",
				fieldtype: "Select",
				label: __("Commercial Status"),
				options: ["Prototype", "Pilot", "Commercialized", "Retired"],
				default: "Commercialized",
			},
			{
				fieldtype: "HTML",
				options: `<p class="text-muted small">${__(
					"The Bill of Materials is built from the submitted Material Requests of this project.",
				)}</p>`,
			},
		],
		primary_action_label: __("Create"),
		primary_action(values) {
			frappe
				.call({
					method: "loomo.erp.product_flow.create_product_master",
					args: { project: frm.doc.name, ...values },
					freeze: true,
				})
				.then(({ message }) => {
					dialog.hide();
					frappe.show_alert({
						message: message.bom
							? __("Product Master {0} created with BOM {1}", [message.item, message.bom])
							: __("Product Master {0} created; the project has no materials for a BOM", [message.item]),
						indicator: "green",
					});
					frappe.set_route("Form", "Item", message.item);
				});
		},
	});
	dialog.show();
}
