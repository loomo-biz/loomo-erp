
from loomo.email import DEFAULT_MAIL_FOOTER

app_name = "loomo"
app_title = "Loomo"
app_publisher = "NexGenTMA"
app_description = "Loomo — branded ERPNext (Frappe v16) reskin / customization app"
app_email = ""
app_license = "gpl-3.0"

# S3-compatible file storage, merged in from the former standalone `loomo_s3`
# app so there is one app to install instead of two. Only these two hooks are
# needed: Frappe routes every File write and delete through them, so nothing
# else in the codebase has to know where bytes live.
#
# Inert unless S3 is configured: with no s3_bucket (site_config) or S3_BUCKET
# (env) both hooks fall through to Frappe's own disk storage, so a site without
# S3, such as production today, runs this app unchanged. Files stored on disk
# stay on disk if S3 is enabled later; only new uploads go to the bucket.
write_file = "loomo.s3.storage.upload_to_s3"
delete_file_data_content = "loomo.s3.storage.delete_from_s3"
override_doctype_class = {
	"File": "loomo.s3.file.LoomoFile",
}
# Local copy of an S3-stored file for frappe code that opens File.get_full_path() (LOOMO block in
# frappe/frappe/core/doctype/file/file.py).
get_file_local_path = ["loomo.s3.file_access.local_path"]

required_apps = ["erpnext"]


app_include_css = "loomo.bundle.css"       
web_include_css = "loomo-web.bundle.css"    
web_include_js = "loomo-web.bundle.js"     
app_include_js = "loomo.bundle.js"

# `doctype_js`, not `loomo.bundle.js`: each script only matters on its own form, and loading it on
# every page ships dead code.
doctype_js = {
	# Sales flow Quotation -> Contract -> Project and Weighted Amount (loomo/erp/sales_flow.py).
	"Quotation": "public/js/quotation_contract.js",
	"Opportunity": "public/js/opportunity_weighted.js",
	# Product & R&D: Project -> Product Master and the Traceability Map (loomo/erp/product_flow.py).
	"Project": ["public/js/traceability.js", "public/js/project_rnd.js"],
	"Item": ["public/js/traceability.js", "public/js/item_product_master.js"],
}

doc_events = {
	"Opportunity": {"validate": "loomo.erp.sales_flow.set_weighted_amount"},
	"Sales Order": {"validate": "loomo.erp.sales_flow.set_quotation_reference"},
	"Contract": {
		"on_update": "loomo.erp.sales_flow.create_project_for_contract",
		"on_update_after_submit": "loomo.erp.sales_flow.create_project_for_contract",
	},
}


email_css = ["loomo-email.bundle.css"]

default_mail_footer = DEFAULT_MAIL_FOOTER

override_whitelisted_methods = {
	"frappe.core.doctype.user.user.switch_theme": "loomo.theme.switch_theme",
	"erpnext.crm.doctype.opportunity.opportunity.make_quotation": "loomo.erp.sales_flow.make_quotation_from_opportunity",
}

# Watermark on the print of every record tagged as synthetic demo data (loomo/print_formats.py).
pdf_body_html = "loomo.print_formats.pdf_body_html"

after_install = "loomo.setup.install.after_install"
after_migrate = "loomo.setup.install.after_migrate"
extend_bootinfo = "loomo.theme.extend_bootinfo"


setup_wizard_requires = "assets/loomo/js/setup_wizard.js"
setup_wizard_stages = "loomo.setup.setup_wizard.get_setup_stages"


standard_navbar_items = [
	{
		"item_label": "Load Demo Data",
		"item_type": "Action",
		"action": "loomo.demo.load_demo();",
		"is_standard": 1,
		"condition": "eval: frappe.user.has_role('System Manager') && !frappe.boot.loomo_demo_active",
		"icon": "add",
	},
	{
		"item_label": "Erase Demo Data",
		"item_type": "Action",
		"action": "loomo.demo.clear_demo();",
		"is_standard": 1,
		"condition": "eval: frappe.user.has_role('System Manager') && frappe.boot.loomo_demo_active",
		"icon": "trash",
	},
]


app_logo_url = "/assets/loomo/images/logo.png"
website_context = {
	"favicon": "/assets/loomo/images/favicon.ico",
	"splash_image": "/assets/loomo/images/splash.png",
	"brand_html": "<img src='/assets/loomo/images/logo.png' style='height:24px'>",

	"head_html": "<script>document.documentElement.setAttribute('data-theme','loomo light');</script>",
}

fixtures = [
	{"dt": "Website Settings", "filters": [["name", "=", "Website Settings"]]},
	{"dt": "Navbar Settings", "filters": [["name", "=", "Navbar Settings"]]},
	{"dt": "Letter Head", "filters": [["letter_head_name", "=", "Loomo"]]},
	{"dt": "Print Style", "filters": [["print_style_name", "=", "Loomo"]]},
	{"dt": "Print Settings", "filters": [["name", "=", "Print Settings"]]},
]

