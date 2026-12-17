"""Product & R&D additions: a delivery Project turns into a Product Master, and every document from the
first Lead to that Product Master can be traced on one screen.

ERPNext links neighbours only (a Quotation knows its Opportunity, a Project its Sales Order), so
nothing shows the whole path. The Product Master and the reusable assets record the Project they
came from (origin_project), which closes the path at the product end.
"""

import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.utils import fmt_money

COMMERCIAL_STATUSES = ("Prototype", "Pilot", "Commercialized", "Retired")

CUSTOM_FIELDS = {
	"Item": [
		{
			"fieldname": "product_origin_section",
			"label": "Product Origin",
			"fieldtype": "Section Break",
			"insert_after": "description",
			"collapsible": 1,
			"depends_on": "eval:doc.origin_project",
		},
		{
			"fieldname": "origin_project",
			"label": "Origin Project",
			"fieldtype": "Link",
			"options": "Project",
			"insert_after": "product_origin_section",
			"in_standard_filter": 1,
		},
		{
			"fieldname": "origin_contract",
			"label": "Origin Contract",
			"fieldtype": "Link",
			"options": "Contract",
			"insert_after": "origin_project",
			"read_only": 1,
			"fetch_from": "origin_project.contract",
		},
		{
			"fieldname": "commercial_status",
			"label": "Commercial Status",
			"fieldtype": "Select",
			"options": "\n" + "\n".join(COMMERCIAL_STATUSES),
			"insert_after": "origin_contract",
			"in_list_view": 1,
			"in_standard_filter": 1,
		},
	],
	"Asset": [
		{
			"fieldname": "origin_project",
			"label": "Origin Project",
			"fieldtype": "Link",
			"options": "Project",
			"insert_after": "asset_category",
			"in_standard_filter": 1,
			"description": "Project whose results this reusable asset packages.",
		}
	],
}

MATERIAL_REQUEST_TYPES = ("Purchase", "Material Issue", "Material Transfer")


def ensure_custom_fields():
	create_custom_fields(CUSTOM_FIELDS, update=True)


def project_materials(project):
	"""What the project actually used: submitted Material Requests against it, summed per item."""
	rows = frappe.db.sql(
		"""
		select mri.item_code, sum(mri.stock_qty) as qty
		from `tabMaterial Request Item` mri
		join `tabMaterial Request` mr on mr.name = mri.parent
		where mri.project = %s and mr.docstatus = 1 and mr.material_request_type in %s
		group by mri.item_code
		order by min(mri.idx)
		""",
		(project, MATERIAL_REQUEST_TYPES),
		as_dict=True,
	)
	return [row for row in rows if row.qty]


@frappe.whitelist()
def create_product_master(
	project: str, item_code: str, item_name: str, item_group: str, commercial_status: str = "Commercialized"
) -> dict:
	"""Package a delivered Project as a Product Master, with a BOM of the materials it used."""
	frappe.has_permission("Project", "read", project, throw=True)
	frappe.has_permission("Item", "create", throw=True)
	if frappe.db.exists("Item", item_code):
		frappe.throw(_("Item {0} already exists").format(item_code))
	if commercial_status not in COMMERCIAL_STATUSES:
		frappe.throw(_("Unknown commercial status {0}").format(commercial_status))

	source = frappe.get_doc("Project", project)
	item = frappe.get_doc(
		{
			"doctype": "Item",
			"item_code": item_code,
			"item_name": item_name,
			"item_group": item_group,
			"stock_uom": "Nos",
			"is_stock_item": 0,
			"is_sales_item": 1,
			"description": _("Packaged from project {0}: {1}").format(source.name, source.project_name),
			"origin_project": source.name,
			"commercial_status": commercial_status,
		}
	)
	industry = _project_industry(source)
	if industry and item.meta.has_field("industry_mapping"):
		item.industry_mapping = industry
	item.insert()

	bom = None
	materials = project_materials(source.name)
	if materials:
		bom = frappe.get_doc(
			{
				"doctype": "BOM",
				"item": item.name,
				"company": source.company,
				"project": source.name,
				"quantity": 1,
				"rm_cost_as_per": "Valuation Rate",
				"items": [{"item_code": row.item_code, "qty": row.qty} for row in materials],
			}
		)
		bom.insert()
		bom.submit()

	return {"item": item.name, "bom": bom.name if bom else None, "materials": len(materials)}


def _project_industry(project):
	"""The industry of the solutions sold on the project's Sales Order, when they agree on one."""
	if not project.sales_order or not frappe.get_meta("Item").has_field("industry_mapping"):
		return None
	items = frappe.get_all("Sales Order Item", {"parent": project.sales_order}, pluck="item_code")
	industries = {frappe.db.get_value("Item", code, "industry_mapping") for code in items} - {None, ""}
	return industries.pop() if len(industries) == 1 else None


def _node(doctype, name, title=None, status=None, amount=None, currency=None):
	return {
		"doctype": doctype,
		"doctype_label": _(doctype),
		"name": name,
		"title": title or name,
		"status": _(status) if status else None,
		"amount": fmt_money(amount, currency=currency) if amount else None,
	}


def _resolve_project(doctype, name):
	"""The delivery Project a document belongs to, walking the chain forward or back."""
	if doctype == "Project":
		return name
	if doctype in ("Item", "Asset"):
		return frappe.db.get_value(doctype, name, "origin_project")
	if doctype in ("Task", "Issue"):
		return frappe.db.get_value(doctype, name, "project")
	if doctype == "BOM":
		bom = frappe.db.get_value("BOM", name, ["project", "item"], as_dict=True)
		return bom and (bom.project or frappe.db.get_value("Item", bom.item, "origin_project"))
	if doctype == "Material Request":
		return frappe.db.get_value("Material Request Item", {"parent": name, "project": ["is", "set"]}, "project")
	if doctype == "Contract":
		return frappe.db.get_value("Project", {"contract": name}, "name")
	if doctype == "Sales Order":
		return frappe.db.get_value("Project", {"sales_order": name}, "name")
	if doctype == "Customer":
		return frappe.db.get_value("Project", {"customer": name, "contract": ["is", "set"]}, "name")

	upstream = {
		"Quotation": ("Contract", {"document_type": "Quotation", "document_name": name}),
		"Opportunity": ("Quotation", {"opportunity": name, "docstatus": 1}),
		"Lead": ("Opportunity", {"opportunity_from": "Lead", "party_name": name}),
	}
	if doctype in upstream:
		next_doctype, filters = upstream[doctype]
		next_name = frappe.db.get_value(next_doctype, filters, "name")
		return _resolve_project(next_doctype, next_name) if next_name else None
	return None


@frappe.whitelist()
def get_traceability(doctype: str, name: str) -> dict:
	"""The document chain Lead -> ... -> Project -> Product Master around any document on it."""
	frappe.has_permission(doctype, "read", name, throw=True)
	project_name = _resolve_project(doctype, name)
	if not project_name:
		return {"chain": [], "deliverables": []}

	project = frappe.get_doc("Project", project_name)
	currency = frappe.get_cached_value("Company", project.company, "default_currency")
	contract = frappe.get_doc("Contract", project.contract) if project.get("contract") else None
	quotation_name = contract.document_name if contract and contract.document_type == "Quotation" else None
	quotation = frappe.get_doc("Quotation", quotation_name) if quotation_name else None
	opportunity = (
		frappe.get_doc("Opportunity", quotation.opportunity) if quotation and quotation.get("opportunity") else None
	)

	chain = []
	if opportunity and opportunity.opportunity_from == "Lead":
		lead = frappe.db.get_value("Lead", opportunity.party_name, ["name", "lead_name", "status"], as_dict=True)
		if lead:
			chain.append(_node("Lead", lead.name, lead.lead_name, lead.status))
	if opportunity:
		chain.append(
			_node(
				"Opportunity",
				opportunity.name,
				opportunity.title,
				opportunity.status,
				opportunity.opportunity_amount,
				opportunity.currency,
			)
		)
	if project.customer:
		chain.append(
			_node("Customer", project.customer, frappe.db.get_value("Customer", project.customer, "customer_name"))
		)
	if quotation:
		chain.append(
			_node("Quotation", quotation.name, quotation.customer_name, quotation.status, quotation.grand_total, quotation.currency)
		)
	if project.sales_order:
		sales_order = frappe.db.get_value(
			"Sales Order", project.sales_order, ["name", "customer_name", "status", "grand_total", "currency"], as_dict=True
		)
		chain.append(
			_node("Sales Order", sales_order.name, sales_order.customer_name, sales_order.status, sales_order.grand_total, sales_order.currency)
		)
	if contract:
		chain.append(
			_node("Contract", contract.name, contract.party_full_name or contract.party_name, contract.status, contract.get("contract_value"), currency)
		)
	chain.append(_node("Project", project.name, project.project_name, project.status, project.estimated_costing, currency))
	for item in frappe.get_all(
		"Item", {"origin_project": project.name}, ["name", "item_name", "commercial_status"], order_by="creation"
	):
		chain.append(_node("Item", item.name, item.item_name, item.commercial_status))

	deliverables = []
	for task in frappe.get_all("Task", {"project": project.name}, ["name", "subject", "status"], order_by="name"):
		deliverables.append(_node("Task", task.name, task.subject, task.status))
	for issue in frappe.get_all("Issue", {"project": project.name}, ["name", "subject", "status"], order_by="name"):
		deliverables.append(_node("Issue", issue.name, issue.subject, issue.status))
	for asset in frappe.get_all("Asset", {"origin_project": project.name}, ["name", "asset_name", "status"], order_by="name"):
		deliverables.append(_node("Asset", asset.name, asset.asset_name, asset.status))
	for bom in frappe.get_all("BOM", {"project": project.name, "docstatus": 1}, ["name", "item"], order_by="name"):
		deliverables.append(_node("BOM", bom.name, bom.item))
	for file in frappe.get_all(
		"File", {"attached_to_doctype": "Project", "attached_to_name": project.name}, ["name", "file_name", "file_url"]
	):
		node = _node("File", file.name, file.file_name)
		node["url"] = file.file_url
		deliverables.append(node)

	return {"chain": chain, "deliverables": deliverables}
