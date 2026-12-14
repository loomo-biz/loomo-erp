

frappe.provide("loomo.setup");

loomo.setup.DEMO_COUNTRIES = [
	{ value: "VN", label: __("Vietnam") },
	{ value: "US", label: __("United States") },
	{ value: "JP", label: __("Japan") },
];


loomo.setup.find_organization_slide = function () {
	const from_erpnext = (erpnext.setup && erpnext.setup.slides_settings) || [];
	let slide = from_erpnext.find((s) => s && s.name === "organization");
	if (slide) return slide;

	const registered = (frappe.setup && frappe.setup.slides) || [];
	return registered.find((s) => s && s.name === "organization");
};

loomo.setup.add_demo_data_fields = function () {
	const slide = loomo.setup.find_organization_slide();


	if (!slide || !Array.isArray(slide.fields)) return;


	if (slide.fields.some((f) => f && f.fieldname === "loomo_demo_country")) return;


	const erpnext_demo_index = slide.fields.findIndex((f) => f && f.fieldname === "setup_demo");
	if (erpnext_demo_index !== -1) {
		slide.fields.splice(erpnext_demo_index, 1);
	}


	slide.fields.push(
		{ fieldtype: "Section Break" },
		{
			fieldname: "loomo_setup_demo",
			label: __("Generate Demo Data for Exploration"),
			fieldtype: "Check",
			description: __(
				"If checked, Loomo will create a full demo dataset — companies, customers, suppliers, items, and sample transactions — for you to explore the system. This demo data can be erased later."
			),
		},
		{
		
			fieldname: "loomo_demo_scale",
			label: __("Demo Data Size"),
			fieldtype: "Select",

			options: [
				{ value: "full", label: __("Full — every company, most complete") },
				{ value: "standard", label: __("Standard — 2 companies, faster") },
				{ value: "quick", label: __("Quick — 1 company, fastest") },
			],
			default: "full",
			depends_on: "loomo_setup_demo",
		},
		{
			fieldname: "loomo_demo_country",
			label: __("Demo Data Region"),
			fieldtype: "Select",
		
			options: loomo.setup.DEMO_COUNTRIES,
			default: "VN",
			depends_on: "loomo_setup_demo",
			description: __(
				"Which country's demo dataset to load. Company names, parties, currency, and tax setup follow this region."
			),
		}
	);
};

frappe.setup.on("before_load", function () {
	if (
		frappe.boot.setup_wizard_completed_apps?.length &&
		frappe.boot.setup_wizard_completed_apps.includes("erpnext")
	) {
		return;
	}

	loomo.setup.add_demo_data_fields();
});
