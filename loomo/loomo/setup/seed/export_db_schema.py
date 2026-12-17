"""
Export the full ERPNext/Frappe database schema as a single JSON file.

Scans every DocType known to this site, extracts:
  - table name in MariaDB
  - module it belongs to
  - whether it is a child table (istable) or single (issingle)
  - every field: fieldname, fieldtype, label, options (linked DocType), reqd,
    unique, read_only, set_only_once, default, depends_on, select_options
  - all Link / Table / Table MultiSelect references → builds a relationship map
  - record count per table (from DB)

Usage:
    bench --site <site> execute loomo.setup.seed.export_db_schema.run

Output: loomo/seed/schema/db_schema.json
"""

import os
import json
import frappe


# db_schema.json is an INPUT to the seeder (schema/registry.py reads it at runtime), so it
# belongs beside that code and must be committed. all-data/ is generated output.
EXPORT_DIR = os.path.join(os.path.dirname(__file__), "schema")


def run():
    os.makedirs(EXPORT_DIR, exist_ok=True)

    # Get ALL DocTypes on this site
    all_doctypes = frappe.get_all(
        "DocType",
        fields=["name", "module", "istable", "issingle", "is_virtual"],
        limit_page_length=0,
    )

    schema = {
        "_meta": {
            "site": frappe.local.site,
            "generated_at": str(frappe.utils.now()),
            "total_doctypes": len(all_doctypes),
            "description": (
                "Complete database schema exported from Frappe/ERPNext. "
                "Each entry represents a DocType (≈ DB table). "
                "'references' shows Link/Table relationships to other DocTypes. "
                "'fields' lists every column with its type and options."
            ),
        },
        "doctypes": {},
    }

    # Relationship summary: { source_dt: [ {field, target_dt, type} ] }
    all_relationships = []

    for idx, dt_row in enumerate(sorted(all_doctypes, key=lambda d: d["name"])):
        dt_name = dt_row["name"]

        try:
            meta = frappe.get_meta(dt_name)
        except Exception:
            continue

        # DB table name
        if dt_row.get("issingle"):
            table_name = "tabSingles"
        elif dt_row.get("is_virtual"):
            table_name = None
        else:
            table_name = f"tab{dt_name}"

        # Record count
        record_count = 0
        if table_name and table_name != "tabSingles" and not dt_row.get("is_virtual"):
            try:
                record_count = frappe.db.count(dt_name)
            except Exception:
                record_count = -1

        # Fields
        fields_list = []
        references = []

        for df in meta.fields:
            # `reqd` and `options` alone are NOT enough to generate a record safely. Each of
            # the four attributes below caused a real, silent data-loss bug in the seeder
            # before it was captured here:
            #
            #   unique      Dunning Type.dunning_type is unique SITE-WIDE even though
            #               `company` is mandatory, so the same label cannot be reused per
            #               company — the export showed only `reqd: 1` and the collision was
            #               invisible.
            #   read_only   Asset.purchase_amount looks like an ordinary Currency field but
            #               set_purchase_doc_row_item() derives it from net_purchase_amount;
            #               writing it is pointless and can trip validation.
            #   default     an empty Select falls back to its FIRST option, which silently
            #               turned every "Transfer" Bank Transaction Rule into a
            #               "Single Account" one and then failed its company check.
            #   depends_on  a field hidden by depends_on must not be populated blindly.
            #
            # `set_only_once` matters for the same reason on any re-run.
            field_info = {
                "fieldname": df.fieldname,
                "fieldtype": df.fieldtype,
                "label": df.label or "",
                "reqd": df.reqd or 0,
                "unique": df.unique or 0,
                "read_only": df.read_only or 0,
                "set_only_once": df.get("set_only_once") or 0,
            }
            if df.default not in (None, ""):
                field_info["default"] = df.default
            if df.get("depends_on"):
                field_info["depends_on"] = df.get("depends_on")
            if df.fieldtype == "Select" and df.options:
                # A Select's options are the ONLY legal values; keep them as a list so a
                # generator can pick one instead of inventing a string.
                field_info["select_options"] = [
                    o.strip() for o in str(df.options).split("\n")
                ]

            # Link / Dynamic Link / Table references
            if df.fieldtype == "Link" and df.options:
                field_info["options"] = df.options
                references.append({
                    "field": df.fieldname,
                    "type": "Link",
                    "target_doctype": df.options,
                })
                all_relationships.append({
                    "source": dt_name,
                    "field": df.fieldname,
                    "type": "Link",
                    "target": df.options,
                })

            elif df.fieldtype == "Dynamic Link" and df.options:
                field_info["options"] = df.options
                references.append({
                    "field": df.fieldname,
                    "type": "Dynamic Link",
                    "link_field": df.options,
                })

            elif df.fieldtype in ("Table", "Table MultiSelect") and df.options:
                field_info["options"] = df.options
                references.append({
                    "field": df.fieldname,
                    "type": df.fieldtype,
                    "child_doctype": df.options,
                })
                all_relationships.append({
                    "source": dt_name,
                    "field": df.fieldname,
                    "type": df.fieldtype,
                    "target": df.options,
                })

            elif df.fieldtype == "Select" and df.options:
                field_info["options"] = df.options.split("\n") if "\n" in str(df.options) else df.options

            elif df.fieldtype in ("Currency", "Float", "Int", "Percent"):
                if df.options:
                    field_info["options"] = df.options

            fields_list.append(field_info)

        schema["doctypes"][dt_name] = {
            "table_name": table_name,
            "module": dt_row.get("module", ""),
            "is_child_table": bool(dt_row.get("istable")),
            "is_single": bool(dt_row.get("issingle")),
            "is_virtual": bool(dt_row.get("is_virtual")),
            # autoname decides whether a generator may pass `name` at all, and whether a
            # name-based exists() guard is even meaningful: Bank Guarantee autonames from a
            # series while its bank_guarantee_number is unique, so guarding on the name does
            # not protect the unique field. is_submittable decides whether a record needs
            # submit() to become real (a draft POS Closing Entry consolidates nothing).
            "autoname": meta.autoname or "",
            "is_submittable": bool(meta.is_submittable),
            "title_field": meta.get("title_field") or "",
            "record_count": record_count,
            "field_count": len(fields_list),
            "references": references,
            "fields": fields_list,
        }

    # Summary stats
    schema["_meta"]["total_doctypes"] = len(schema["doctypes"])
    schema["_meta"]["total_relationships"] = len(all_relationships)

    # Add relationship map as a separate top-level key for easy reading
    schema["relationships"] = all_relationships

    # Module summary
    module_summary = {}
    for dt_name, dt_info in schema["doctypes"].items():
        mod = dt_info["module"] or "Unknown"
        if mod not in module_summary:
            module_summary[mod] = {"doctypes": 0, "total_records": 0}
        module_summary[mod]["doctypes"] += 1
        if dt_info["record_count"] > 0:
            module_summary[mod]["total_records"] += dt_info["record_count"]

    schema["module_summary"] = dict(sorted(module_summary.items()))

    # Write JSON
    output_path = os.path.join(EXPORT_DIR, "db_schema.json")
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(schema, f, indent=2, ensure_ascii=False, default=str)

    print(f"\n{'='*70}")
    print(f" ✅ DATABASE SCHEMA EXPORTED SUCCESSFULLY")
    print(f"    → {output_path}")
    print(f"    → {len(schema['doctypes'])} DocTypes")
    print(f"    → {len(all_relationships)} Relationships (Link/Table references)")
    print(f"    → {len(module_summary)} Modules")
    print(f"{'='*70}\n")
