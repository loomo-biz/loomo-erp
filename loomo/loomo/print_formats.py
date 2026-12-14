import frappe


DEMO_TAG = "DEMO-SYNTHETIC"
DEMO_WATERMARK = (
	'<div class="loomo-demo-watermark" style="position: fixed; top: 42%; left: 0; right: 0; '
	"text-align: center; -webkit-transform: rotate(-30deg); transform: rotate(-30deg); font-size: 56px; "
	"font-weight: 700; letter-spacing: 4px; color: rgba(200, 30, 30, 0.18); z-index: 1000; "
	'pointer-events: none;">DEMO – SYNTHETIC DATA</div>'
)


def pdf_body_html(template, args, **kwargs):
	"""Frappe's renderer, plus a watermark on records tagged as synthetic demo data.

	A printed quotation or contract is what leaves the system and gets mistaken for a real one, so the
	mark goes on the print itself. Fixed positioning repeats it on every page of the PDF; placed after
	the content so wkhtmltopdf paints it over the white table cells instead of under them.
	"""
	from frappe.utils.pdf import pdf_body_html as render

	html = render(template=template, args=args, **kwargs)
	doc = args.get("doc")
	tags = (doc.get("_user_tags") or "") if doc else ""
	if DEMO_TAG in {tag.strip() for tag in tags.split(",")}:
		html = html + DEMO_WATERMARK
	return html
