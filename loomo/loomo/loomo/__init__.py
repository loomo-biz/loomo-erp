# The "Loomo" module of the loomo app.
#
# ⚠ DO NOT DELETE THIS FILE, and do not leave it empty.
#
# Frappe finds a Page's assets through `get_module_path("Loomo")`, which is really
# `get_pymodule_path("loomo.loomo")` (`frappe/__init__.py:850-858`): it IMPORTS the
# Python module `loomo.loomo` and takes the folder of its `__init__.py`.
#
# Without this file `loomo.loomo` becomes a namespace package, `__file__` is None, and
# Frappe falls back to the current directory. The error actually seen:
#
#     FileNotFoundError: 'sites/page/<page_name>'
#
# It looks in `sites/` instead of `apps/loomo/loomo/loomo/`. Hard to guess, because the
# error message says nothing about the module path.
#
# An empty file is enough for Python, but one was cleaned away once (only the .pyc was
# left), so this comment gives it content and keeps it from looking like a junk file.
