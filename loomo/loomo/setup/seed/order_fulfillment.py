"""Link Sales Orders to Delivery Notes / Sales Invoices, to demo the stuck-orders report.

─── THE PROBLEM BEING FIXED ────────────────────────────────────────────────────
On the demo site, DNs and SIs existed but did NOT point back to their Sales Order. Measured:

    Sales Order submitted        : 78  — 100% "Not Delivered" / "Not Billed"
    Delivery Note Item linked    : 0/44   (against_sales_order empty)
    Sales Invoice Item linked    : 0/81   (sales_order empty)

`delivery_status` / `billing_status` are fields ERPNext COMPUTES from those two link columns.
Without the links every order shows "not delivered, not billed", so the stuck-orders report
flagged all 78 orders, and that was a data bug, not a business finding.

─── WHY ERPNEXT'S MAPPERS, NOT HAND-BUILT DOCUMENTS ────────────────────────────
`make_delivery_note()` / `make_sales_invoice()` set `against_sales_order`, `so_detail` and
`sales_order` correctly, and update `%_delivered` / `%_billed` on the SO on submit. A
hand-built document almost certainly misses one of those columns: half-made links, and
`delivery_status` is still wrong.

─── THREE MEASURED CONSTRAINTS OF THE ENVIRONMENT ──────────────────────────────
1. **Stock Closing Entries close stock up to 2026-07-31** (10 records, one per company).
   A DN posted before that date dies with "Due to stock closing entry ... you cannot
   repost item valuation before this date".

2. **Stock only ARRIVES in the future.** The original seed posts Material Receipts at
   `nowdate() + 90`, so the stock ledger looks like:

       2026-11-02  +200  -> balance 200   Stock Entry (goods arrive)
       2026-11-12    -1  -> balance 199   Delivery Note

   ⚠ This is what the first run got wrong: DNs were posted TODAY
     (2026-08-31) → 42/51 orders failed with "2.0 units needed in Warehouse ...".
     `Bin.actual_qty` showed 199, so stock seemed available, but that is the current TOTAL;
     ERPNext checks the balance AT the posting_date, and on 31/08 the balance was 0 because
     the goods had not arrived. The latest arrival is 2026-11-28, so DNs are posted at
     `nowdate() + 100` (= 2026-12-09), the same convention as the DNs already on the site.

   That is why `_balance_on()` below reads the stock ledger by date and does NOT use `Bin`.

3. **`allow_negative_stock = 0`.** A DN above the available stock fails, so quantities are
   still cut to the real balance on the posting date. Measured on the site: 27/78 SOs have
   an item whose stock is always 0 (for example `AST-ITEM-001`), so they can NEVER be
   delivered and become the stuck group.

Those 27 orders become the "really stuck" group naturally, and stuck for a reason that CAN
be traced (out of stock), so the monitor can name the real cause instead of "stuck, reason
unknown".

─── THE FOUR GROUPS PRODUCED ───────────────────────────────────────────────────
    A  fully delivered + fully billed   → Fully Delivered / Fully Billed   (done)
    B  partly delivered + partly billed → Partly Delivered / Partly Billed (in progress)
    C  fully delivered, NOT billed      → Fully Delivered / Not Billed     (billing late)
    D  not delivered, not billed        → Not Delivered / Not Billed       (REALLY STUCK)

Run:
    bench --site <site> execute loomo.setup.seed.order_fulfillment.run
"""

from __future__ import annotations

import frappe
from frappe.utils import add_days, nowdate

# Group split over the deliverable SOs. Group D takes the rest (SOs without stock).
SPLIT_FULL = 0.40      # A
SPLIT_PARTIAL = 0.30   # B
# the rest of the deliverable SOs → C

PARTIAL_RATIO = 0.5    # share of the ordered quantity that group B delivers and bills

# Posting date of the DNs/SIs. Must be AFTER the goods arrive (see constraint #2 in the
# docstring): +100 matches the DNs already on the site and is past the latest arrival (2026-11-28).
POSTING_OFFSET_DAYS = 100


def _say(message: str) -> None:
	"""Print progress only when run from the command line.

	Inside a web request stdout is not a terminal and `print()` can raise
	`OSError: [Errno 32] Broken pipe`, failing a seed that did its work.
	"""
	if getattr(frappe.local, "request", None) is not None:
		return
	try:
		print(message)
	except OSError:
		pass


def _posting_date() -> str:
	return add_days(nowdate(), POSTING_OFFSET_DAYS)


def _balance_on(item_code: str, warehouse: str, on_date: str) -> float:
	"""Stock balance ON a date, read from the stock ledger.

	NOT `Bin.actual_qty`: that is the current total and does not reflect the balance at
	the posting date. This is exactly what made the first run fail 42/51 orders.
	"""
	row = frappe.db.sql(
		"""
		select qty_after_transaction
		from `tabStock Ledger Entry`
		where item_code = %s and warehouse = %s and is_cancelled = 0
		  and posting_date <= %s
		order by posting_date desc, posting_datetime desc, creation desc
		limit 1
		""",
		(item_code, warehouse, on_date),
	)
	return float(row[0][0]) if row else 0.0


def _classify(so_name: str, on_date: str) -> str:
	"""'full' if every line has enough stock on `on_date`, 'none' if a line has none, else 'partial'."""
	items = frappe.get_all(
		"Sales Order Item", filters={"parent": so_name}, fields=["item_code", "qty", "warehouse"]
	)
	if not items:
		return "none"
	ratios = []
	for it in items:
		qty = float(it["qty"] or 0)
		if not qty:
			continue
		# An item that needs a Serial/Batch No while the site has no Batch yet (for example
		# HUB-001: has_batch_no=1, 0 Serial No) makes the DN die with "Serial No / Batch No
		# are mandatory". Excluded here instead of failing 8 times on every run; these
		# orders join the stuck group for another reason (no batch), also a real case.
		flags = frappe.db.get_value("Item", it["item_code"], ["has_serial_no", "has_batch_no"], as_dict=True) or {}
		if flags.get("has_serial_no") or flags.get("has_batch_no"):
			return "none"
		ratios.append(min(1.0, _balance_on(it["item_code"], it["warehouse"], on_date) / qty))
	if not ratios:
		return "none"
	worst = min(ratios)
	return "full" if worst >= 1 else ("none" if worst <= 0 else "partial")


def _make_dn(so_name: str, ratio: float) -> tuple[str | None, str]:
	"""Create and submit a Delivery Note from the SO. Returns (DN name, error message)."""
	from erpnext.selling.doctype.sales_order.sales_order import make_delivery_note

	posting = _posting_date()
	try:
		dn = make_delivery_note(so_name)
		dn.posting_date = posting            # after the goods arrive, see constraint #2
		dn.set_posting_time = 1
		for row in dn.items:
			if ratio < 1:
				row.qty = max(1, int(float(row.qty) * ratio))
			# Never deliver more than the balance ON THE POSTING DATE: allow_negative_stock = 0.
			avail = _balance_on(row.item_code, row.warehouse, posting)
			if avail <= 0:
				return None, f"item {row.item_code} has no stock in {row.warehouse} on {posting}"
			row.qty = min(float(row.qty), avail)
		dn.insert(ignore_permissions=True)
		dn.submit()
		# ⚠ Commit NOW, not at the end of the function. `frappe.db.rollback()` in the except
		#   branch undoes the whole transaction, so a later failing document would take every
		#   earlier uncommitted success with it. This happened: the function reported 27 SIs
		#   created but the database had 0, because the last document failed and the rollback
		#   wiped them all.
		frappe.db.commit()
		return dn.name, ""
	except Exception as e:
		frappe.db.rollback()
		return None, str(e)[:180]


def _make_si(so_name: str, ratio: float) -> tuple[str | None, str]:
	"""Create and submit a Sales Invoice from the SO. Does not touch stock (update_stock = 0)."""
	from erpnext.selling.doctype.sales_order.sales_order import make_sales_invoice

	posting = _posting_date()
	try:
		si = make_sales_invoice(so_name)
		si.posting_date = posting
		si.set_posting_time = 1
		si.update_stock = 0                  # the DN already took the stock; on would take it twice

		# ⚠ The due date must be reset. The mapper derives `due_date` from the SO's payment
		#   terms (SO dated around August), but posting moves to 09/12, and ERPNext refuses
		#   with "Due Date cannot be before Posting Date". `payment_schedule` is cleared too:
		#   its child rows carry their own due dates and would overwrite `due_date`.
		si.payment_terms_template = None
		si.payment_schedule = []
		si.due_date = add_days(posting, 30)
		for row in si.items:
			if ratio < 1:
				row.qty = max(1, int(float(row.qty) * ratio))
		si.insert(ignore_permissions=True)
		si.submit()
		frappe.db.commit()               # same reason as in _make_dn
		return si.name, ""
	except Exception as e:
		frappe.db.rollback()
		return None, str(e)[:180]


def run():
	sos = frappe.get_all(
		"Sales Order",
		filters={"docstatus": 1},
		fields=["name", "customer", "delivery_date"],
		order_by="transaction_date asc, name asc",
	)

	posting = _posting_date()
	_say(f"  posting_date for the DNs/SIs: {posting}")

	# ⚠ Split ALL deliverable SOs into groups; do NOT first drop SOs that already have links.
	#   The first version filtered first and split afterwards, which was wrong: an SO whose
	#   DN was created but whose SI failed counted as "done" on the next run and was never
	#   billed, so group A silently turned into group C. Splitting in a fixed order gives
	#   the same groups on every run; only the documents that already exist are skipped.
	deliverable = [so for so in sos if _classify(so["name"], posting) == "full"]
	deliverable_names = {so["name"] for so in deliverable}
	stuck = [so for so in sos if so["name"] not in deliverable_names]

	n_full = int(len(deliverable) * SPLIT_FULL)
	n_part = int(len(deliverable) * SPLIT_PARTIAL)
	group_a = deliverable[:n_full]
	group_b = deliverable[n_full:n_full + n_part]
	group_c = deliverable[n_full + n_part:]

	_say(f"  SO submitted: {len(sos)} · deliverable: {len(deliverable)} · out of stock: {len(stuck)}")
	_say(f"  A delivered+billed: {len(group_a)} · B partly: {len(group_b)} · "
	      f"C delivered, not billed: {len(group_c)} · D stuck: {len(stuck)}")

	result = {"dn_created": 0, "si_created": 0, "skipped": 0, "failed": 0, "errors": []}

	def _has_dn(so_name):
		return bool(frappe.db.exists("Delivery Note Item", {"against_sales_order": so_name, "docstatus": 1}))

	def _has_si(so_name):
		return bool(frappe.db.exists("Sales Invoice Item", {"sales_order": so_name, "docstatus": 1}))

	def _do(so, dn_ratio, si_ratio):
		so_name = so["name"]
		if dn_ratio:
			if _has_dn(so_name):
				result["skipped"] += 1
			else:
				name, err = _make_dn(so_name, dn_ratio)
				if name:
					result["dn_created"] += 1
				else:
					result["failed"] += 1
					result["errors"].append(f"DN {so_name}: {err}")
					return  # not delivered, so no invoice
		if si_ratio:
			if _has_si(so_name):
				result["skipped"] += 1
			else:
				name, err = _make_si(so_name, si_ratio)
				if name:
					result["si_created"] += 1
				else:
					result["failed"] += 1
					result["errors"].append(f"SI {so_name}: {err}")

	for so in group_a:
		_do(so, 1.0, 1.0)
	for so in group_b:
		_do(so, PARTIAL_RATIO, PARTIAL_RATIO)
	for so in group_c:
		_do(so, 1.0, 0)
	# group D: deliberately left alone. It is the stuck set for the monitor to find.

	frappe.db.commit()

	# ⚠ Print the real errors. Lesson from the old seed: safe_create() swallowed exceptions
	#   into a "failed" count and still printed "SEEDING COMPLETED SUCCESSFULLY", which looked done.
	_say(f"  Created: {result['dn_created']} DN · {result['si_created']} SI · skipped (already there): {result['skipped']} · errors: {result['failed']}")
	for e in result["errors"][:10]:
		_say(f"    ERROR {e}")
	if len(result["errors"]) > 10:
		_say(f"    ... and {len(result['errors']) - 10} more errors")

	return result


def _count_by(doctype: str, group_field: str, filters: dict) -> dict[str, int]:
	"""Count rows per value of one field.

	Query builder, not `frappe.get_all(fields=["count(name) as n"])`: Frappe v16 rejects SQL
	functions written as strings in SELECT.
	"""
	from frappe.query_builder.functions import Count

	table = frappe.qb.DocType(doctype)
	query = frappe.qb.from_(table).select(table[group_field], Count("*").as_("n")).groupby(table[group_field])
	for field, value in filters.items():
		query = query.where(table[field] == value)
	return {(r.get(group_field) or "(empty)"): r.get("n", 0) for r in query.run(as_dict=True)}


def report():
	"""Show the current state without writing anything. Use it to check before and after seeding."""
	dn_linked = frappe.db.sql(
		'select count(*) from `tabDelivery Note Item` where ifnull(against_sales_order,"") <> ""'
	)[0][0]
	si_linked = frappe.db.sql(
		'select count(*) from `tabSales Invoice Item` where ifnull(sales_order,"") <> ""'
	)[0][0]
	out = {
		"delivery_status": _count_by("Sales Order", "delivery_status", {"docstatus": 1}),
		"billing_status": _count_by("Sales Order", "billing_status", {"docstatus": 1}),
		"dn_items_linked": dn_linked,
		"si_items_linked": si_linked,
	}
	for k, v in out.items():
		_say(f"  {k}: {v}")
	return out
