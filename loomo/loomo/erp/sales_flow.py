"""Sales flow additions on top of ERPNext's Lead -> Opportunity -> Quotation chain.

ERPNext stops at Quotation -> Sales Order. Loomo's CRM demo continues to Contract -> Project, and
presales needs a solution catalogue filterable by industry plus a weighted pipeline value. Each
piece is small, but they only make sense together, so they live in one module.
"""

import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.model.mapper import get_mapped_doc
from frappe.utils import flt, get_link_to_form, nowdate

CUSTOM_FIELDS = {
	"Item": [
		{
			"fieldname": "industry_mapping",
			"label": "Industry Mapping",
			"fieldtype": "Link",
			"options": "Industry Type",
			"insert_after": "item_group",
			"in_standard_filter": 1,
			"description": "Industry this solution is packaged for (Solution Catalog filter).",
		},
		{
			"fieldname": "industry_vertical",
			"label": "Industry Vertical",
			"fieldtype": "Data",
			"insert_after": "industry_mapping",
			"in_standard_filter": 1,
		},
		{
			"fieldname": "solution_type",
			"label": "Solution Type",
			"fieldtype": "Data",
			"insert_after": "industry_vertical",
			"in_standard_filter": 1,
		},
		{
			"fieldname": "origin_lead",
			"label": "Origin Lead",
			"fieldtype": "Link",
			"options": "Lead",
			"insert_after": "origin_contract",
			"read_only": 1,
		},
	],
	"Customer": [
		{
			"fieldname": "national_id",
			"label": "National ID / CCCD",
			"fieldtype": "Data",
			"insert_after": "customer_name",
			"in_standard_filter": 1,
		},
		{
			"fieldname": "data_privacy_framework",
			"label": "Data Privacy Framework",
			"fieldtype": "Data",
			"insert_after": "national_id",
		},
		{
			"fieldname": "health_data_consent_status",
			"label": "Health Data Consent Status",
			"fieldtype": "Select",
			"options": "\nConsented\nPending\nRevoked",
			"insert_after": "data_privacy_framework",
			"in_standard_filter": 1,
		},
		{
			"fieldname": "cloud_storage_region",
			"label": "Cloud Storage Region",
			"fieldtype": "Data",
			"insert_after": "health_data_consent_status",
		},
	],
	"Quotation": [
		{
			"fieldname": "voucher_code",
			"label": "Voucher / Coupon Code",
			"fieldtype": "Data",
			"insert_after": "coupon_code",
			"in_standard_filter": 1,
		},
		{
			"fieldname": "payment_reference_code",
			"label": "Payment Reference Code",
			"fieldtype": "Data",
			"insert_after": "voucher_code",
		},
	],
	"Opportunity": [
		{
			"fieldname": "weighted_amount",
			"label": "Weighted Amount",
			"fieldtype": "Currency",
			"options": "currency",
			"insert_after": "probability",
			"read_only": 1,
			"description": "Opportunity Amount × Probability",
		}
	],
	"Contract": [
		{
			"fieldname": "contract_value",
			"label": "Contract Value",
			"fieldtype": "Currency",
			"insert_after": "party_full_name",
			"description": "Including VAT: the Grand Total of the quotation the contract was made from.",
		},
		# ERPNext's Contract has no company, so a reader limited to one company by User Permission
		# still saw every company's contracts.
		{
			"fieldname": "company",
			"label": "Company",
			"fieldtype": "Link",
			"options": "Company",
			"insert_after": "contract_value",
			"in_standard_filter": 1,
		},
	],
	"Sales Order": [
		{
			"fieldname": "quotation_reference",
			"label": "Quotation Reference",
			"fieldtype": "Link",
			"options": "Quotation",
			"insert_after": "customer_name",
			"read_only": 1,
			"description": "The quotation every item of this order comes from.",
		}
	],
	"Project": [
		{
			"fieldname": "contract",
			"label": "Contract",
			"fieldtype": "Link",
			"options": "Contract",
			"insert_after": "sales_order",
			"read_only": 1,
		}
	],
}


def ensure_custom_fields():
	create_custom_fields(CUSTOM_FIELDS, update=True)

	# Lets presales type "Manufacturing" in any Item link and get the whole vertical.
	search_fields = [f.strip() for f in (frappe.get_meta("Item").search_fields or "").split(",") if f.strip()]
	if "industry_mapping" not in search_fields:
		frappe.make_property_setter(
			{
				"doctype": "Item",
				"doctype_or_field": "DocType",
				"property": "search_fields",
				"value": ",".join([*search_fields, "industry_mapping"]),
				"property_type": "Data",
			},
			validate_fields_for_doctype=False,
		)


def set_quotation_reference(doc, method=None):
	"""Name the source quotation in the header, so a reader need not walk the items to find it."""
	if not doc.meta.has_field("quotation_reference"):
		return
	quotations = {row.prevdoc_docname for row in doc.items if row.get("prevdoc_docname")}
	doc.quotation_reference = quotations.pop() if len(quotations) == 1 else None


def set_weighted_amount(doc, method=None):
	if doc.meta.has_field("weighted_amount"):
		doc.weighted_amount = flt(doc.opportunity_amount) * flt(doc.probability) / 100


def _customer_for_lead(lead):
	return frappe.db.get_value("Customer", {"lead_name": lead, "disabled": 0}, "name")


@frappe.whitelist()
def make_quotation_from_opportunity(source_name, target_doc=None):
	"""ERPNext's mapper, but quote the Customer once the Lead has been converted.

	ERPNext copies opportunity_from into quotation_to, so an Opportunity raised from a Lead keeps
	producing Lead quotations even after "Create > Customer" — the quotation then shows the lead,
	not the customer whose credit limit and payment terms were just set up.
	"""
	from erpnext.crm.doctype.opportunity.opportunity import make_quotation

	quotation = make_quotation(source_name, target_doc)
	if quotation.quotation_to == "Lead" and quotation.party_name:
		customer = _customer_for_lead(quotation.party_name)
		if customer:
			quotation.quotation_to = "Customer"
			quotation.party_name = customer
			quotation.customer_name = frappe.db.get_value("Customer", customer, "customer_name")
			quotation.run_method("set_missing_values")
			quotation.run_method("calculate_taxes_and_totals")
	return quotation


@frappe.whitelist()
def make_contract(source_name, target_doc=None):
	def set_missing_values(source, target):
		customer = source.party_name if source.quotation_to == "Customer" else _customer_for_lead(source.party_name)
		if not customer:
			frappe.throw(_("Create a Customer for {0} before making a Contract.").format(source.party_name))

		target.party_type = "Customer"
		target.party_name = customer
		target.document_type = "Quotation"
		target.document_name = source.name
		if target.meta.has_field("company"):
			target.company = source.company
		target.start_date = target.start_date or nowdate()
		if target.meta.has_field("contract_value"):
			target.contract_value = source.grand_total
		target.run_method("set_missing_values")

	return get_mapped_doc(
		"Quotation",
		source_name,
		{
			"Quotation": {
				"doctype": "Contract",
				"validation": {"docstatus": ["=", 1]},
				"field_map": {"terms": "contract_terms"},
				"field_no_map": ["status", "amended_from", "party_name", "naming_series"],
			}
		},
		target_doc,
		set_missing_values,
	)


def create_project_for_contract(doc, method=None):
	"""A contract signed (or already in force) from a Quotation starts its delivery Project.

	Signing is what commits the delivery: a contract signed on 1 October for a term from 1 November
	stays Inactive until then, but its project has to be planned before it starts. Only contracts made
	from a Quotation qualify, and only once: the Project keeps a link back (Project.contract), which is
	also how the chain Lead -> ... -> Contract -> Project is read.
	"""
	if not (doc.is_signed or doc.status == "Active") or doc.document_type != "Quotation" or not doc.document_name:
		return
	if not frappe.get_meta("Project").has_field("contract"):
		return
	if frappe.db.exists("Project", {"contract": doc.name}):
		return

	quotation = frappe.get_doc("Quotation", doc.document_name)
	sales_order = frappe.db.get_value(
		"Sales Order Item", {"prevdoc_docname": quotation.name, "docstatus": 1}, "parent"
	)
	if sales_order:
		from erpnext.selling.doctype.sales_order.sales_order import make_project

		project = make_project(sales_order)
	else:
		project = frappe.new_doc("Project")
		project.company = quotation.company
		project.customer = doc.party_name if doc.party_type == "Customer" else None

	project.project_name = f"{doc.party_full_name or doc.party_name} - {quotation.name}"
	project.contract = doc.name
	project.expected_start_date = doc.start_date
	project.expected_end_date = doc.end_date
	project.flags.ignore_permissions = True
	project.insert()

	frappe.msgprint(
		_("Project {0} created from Contract {1}").format(get_link_to_form("Project", project.name), doc.name),
		alert=True,
		indicator="green",
	)
