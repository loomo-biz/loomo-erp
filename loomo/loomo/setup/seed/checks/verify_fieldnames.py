"""Verify every fieldname used in a seed module against the real DocType JSON.

Walks each module's AST for dict literals that carry a constant "doctype" key, then
checks the remaining string keys against that doctype's own field list (plus the
standard/base fields Frappe accepts on any doc). Child-table rows are resolved through
the parent field's `options`, so a list-of-dicts under `items` is checked against
whatever child doctype `items` actually points at -- which is exactly the class of bug
that silently dropped the Master Production Schedule rows (`mps_items` is not a field,
so nothing complained and nothing was inserted).
"""

import ast
import json
import os
import sys

# The bench apps/ folder this file sits in: apps/loomo/loomo/setup/seed/checks/.
APPS = os.environ.get("BENCH_APPS") or os.path.abspath(os.path.join(os.path.dirname(__file__), *[".."] * 5))

# Accepted on any document regardless of doctype.
BASE = {
    "doctype", "name", "owner", "creation", "modified", "modified_by", "docstatus",
    "parent", "parentfield", "parenttype", "idx", "__islocal", "__unsaved",
    "_user_tags", "_comments", "_assign", "_liked_by", "amended_from", "naming_series",
    "title", "workflow_state",
}

_json_cache = {}
_meta_cache = {}


def find_doctype_json(doctype):
    if doctype in _json_cache:
        return _json_cache[doctype]
    slug = doctype.lower().replace(" ", "_").replace("-", "_")
    hit = None
    for app in sorted(os.listdir(APPS)):
        p = os.path.join(APPS, app)
        if not os.path.isdir(p):
            continue
        for root, dirs, files in os.walk(p):
            if os.path.basename(root) != slug:
                continue
            cand = os.path.join(root, slug + ".json")
            if os.path.exists(cand) and os.path.basename(os.path.dirname(root)) == "doctype":
                hit = cand
                break
        if hit:
            break
    _json_cache[doctype] = hit
    return hit


def meta(doctype):
    """-> (set_of_fieldnames, {fieldname: child_doctype}) or None if the doctype is unknown."""
    if doctype in _meta_cache:
        return _meta_cache[doctype]
    path = find_doctype_json(doctype)
    if not path:
        _meta_cache[doctype] = None
        return None
    with open(path) as fh:
        d = json.load(fh)
    names, tables = set(), {}
    for f in d.get("fields", []):
        fn = f.get("fieldname")
        if not fn:
            continue
        names.add(fn)
        if f.get("fieldtype") in ("Table", "Table MultiSelect"):
            tables[fn] = f.get("options")
    if d.get("istable"):
        names |= {"parent", "parentfield", "parenttype", "idx"}
    _meta_cache[doctype] = (names, tables)
    return _meta_cache[doctype]


def literal_keys(node):
    """String keys of a dict literal, plus (key -> list-of-dict-nodes) for child rows."""
    keys, tables = [], {}
    for k, v in zip(node.keys, node.values):
        if not (isinstance(k, ast.Constant) and isinstance(k.value, str)):
            continue  # **spread or computed key -- can't check statically
        keys.append(k.value)
        rows = []
        if isinstance(v, ast.List):
            rows = [e for e in v.elts if isinstance(e, ast.Dict)]
        elif isinstance(v, ast.ListComp) and isinstance(v.elt, ast.Dict):
            rows = [v.elt]
        elif isinstance(v, ast.IfExp):
            for br in (v.body, v.orelse):
                if isinstance(br, ast.List):
                    rows += [e for e in br.elts if isinstance(e, ast.Dict)]
                elif isinstance(br, ast.ListComp) and isinstance(br.elt, ast.Dict):
                    rows.append(br.elt)
        if rows:
            tables[k.value] = rows
    return keys, tables


def check_dict(node, doctype, path, problems):
    m = meta(doctype)
    if m is None:
        problems.append((node.lineno, doctype, path, "DOCTYPE NOT FOUND"))
        return
    names, child_tables = m
    keys, row_groups = literal_keys(node)
    for k in keys:
        if k in BASE or k in names:
            continue
        problems.append((node.lineno, doctype, path, "unknown field: " + k))
    for field, rows in row_groups.items():
        child = child_tables.get(field)
        if not child:
            if field not in names:
                continue  # already reported as unknown
            continue  # a list value on a non-table field; not our business
        for r in rows:
            check_dict(r, child, path + "." + field, problems)


def scan(pyfile):
    tree = ast.parse(open(pyfile).read())
    problems = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        dt = None
        for k, v in zip(node.keys, node.values):
            if (isinstance(k, ast.Constant) and k.value == "doctype"
                    and isinstance(v, ast.Constant) and isinstance(v.value, str)):
                dt = v.value
        if dt:
            check_dict(node, dt, dt, problems)
    return problems


if __name__ == "__main__":
    total = 0
    for f in sys.argv[1:]:
        probs = scan(f)
        total += len(probs)
        print("=" * 70)
        print(os.path.basename(f), "->", len(probs), "problem(s)")
        for lineno, dt, path, msg in sorted(probs):
            print("  L%-6s %-38s %s" % (lineno, path, msg))
    print("=" * 70)
    print("TOTAL PROBLEMS:", total)
