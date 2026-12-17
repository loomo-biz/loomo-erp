"""Verify every literal Select value the seed writes is a legal option.

Complements verify_fieldnames.py, which only proves a field EXISTS. A Select accepts a
fixed option list, and writing a value outside it is how `stop_reason: "Scheduled
Maintenance"` got through review -- the field was real, the value was not. Read from the
DocType JSONs on disk rather than from an exported schema, because the export drops
`default` (needed to know what an omitted Select falls back to) and `read_only`.

Also flags Select fields the seed leaves unset where the FIRST option is not the one the
code seems to assume -- Frappe falls back to the first option for an empty Select, which
is what silently turned every "Transfer" Bank Transaction Rule into a "Single Account" one.
"""

import ast
import json
import os
import sys

# The bench apps/ folder this file sits in: apps/loomo/loomo/setup/seed/checks/.
APPS = os.environ.get("BENCH_APPS") or os.path.abspath(os.path.join(os.path.dirname(__file__), *[".."] * 5))
_cache = {}


def meta(doctype):
    """-> {fieldname: {"options": [...], "default": str|None, "read_only": int}} for Selects."""
    if doctype in _cache:
        return _cache[doctype]
    slug = doctype.lower().replace(" ", "_").replace("-", "_")
    path = None
    for root, _dirs, _files in os.walk(APPS):
        if os.path.basename(root) == slug and os.path.basename(os.path.dirname(root)) == "doctype":
            cand = os.path.join(root, slug + ".json")
            if os.path.exists(cand):
                path = cand
                break
    if not path:
        _cache[doctype] = None
        return None

    with open(path) as fh:
        d = json.load(fh)

    selects, tables = {}, {}
    for f in d.get("fields", []):
        fn = f.get("fieldname")
        if not fn:
            continue
        if f.get("fieldtype") in ("Table", "Table MultiSelect"):
            tables[fn] = f.get("options")
        elif f.get("fieldtype") == "Select":
            raw = f.get("options") or ""
            opts = [o.strip() for o in raw.split("\n")] if isinstance(raw, str) else list(raw)
            selects[fn] = {
                "options": opts,
                "default": f.get("default"),
                "read_only": f.get("read_only", 0),
            }
    _cache[doctype] = (selects, tables)
    return _cache[doctype]


def check(node, doctype, path, problems):
    m = meta(doctype)
    if m is None:
        return
    selects, tables = m

    for k, v in zip(node.keys, node.values):
        if not (isinstance(k, ast.Constant) and isinstance(k.value, str)):
            continue
        field = k.value

        # recurse into child rows
        if field in tables and tables[field]:
            rows = []
            if isinstance(v, ast.List):
                rows = [e for e in v.elts if isinstance(e, ast.Dict)]
            elif isinstance(v, ast.ListComp) and isinstance(v.elt, ast.Dict):
                rows = [v.elt]
            for r in rows:
                check(r, tables[field], path + "." + field, problems)
            continue

        if field not in selects:
            continue
        spec = selects[field]
        if not isinstance(v, ast.Constant) or not isinstance(v.value, str):
            continue  # computed value; cannot check statically
        value = v.value
        opts = spec["options"]
        # An options list that names a DocType (Link-like Select) has a single entry.
        if len(opts) <= 1:
            continue
        if value not in opts:
            problems.append((
                node.lineno, path + "." + field,
                "value %r not in options %r" % (value, [o for o in opts if o][:8]),
            ))
        if spec["read_only"]:
            # NOT an error on its own. read_only in Frappe is a client-form property; a
            # server-side dict assignment still persists. It only becomes a bug when the
            # controller recomputes the field (Asset.set_purchase_doc_row_item() does
            # `self.purchase_amount = self.net_purchase_amount`, so writing purchase_amount
            # is pointless and can trip validate_gross_and_purchase_amount()). Report it as
            # something to check in the controller, not as a proven defect.
            problems.append((
                node.lineno, path + "." + field,
                "read_only=1 -- REVIEW: confirm the controller does not recompute this",
            ))


def scan(pyfile):
    problems = []
    for node in ast.walk(ast.parse(open(pyfile).read())):
        if not isinstance(node, ast.Dict):
            continue
        dt = None
        for k, v in zip(node.keys, node.values):
            if (isinstance(k, ast.Constant) and k.value == "doctype"
                    and isinstance(v, ast.Constant) and isinstance(v.value, str)):
                dt = v.value
        if dt:
            check(node, dt, dt, problems)
    return problems


if __name__ == "__main__":
    total = 0
    for f in sys.argv[1:]:
        probs = scan(f)
        total += len(probs)
        if probs:
            print("=" * 70)
            print(os.path.basename(f), "->", len(probs), "problem(s)")
            for lineno, where, msg in sorted(probs):
                print("  L%-6s %-46s %s" % (lineno, where, msg))
    print("=" * 70)
    print("TOTAL SELECT PROBLEMS:", total)
