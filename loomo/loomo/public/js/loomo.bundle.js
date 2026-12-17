// Loomo Desk bundle — thin entry point only, matching erpnext's own convention
// (erpnext.bundle.js: a flat list of `import "./file"` side-effect imports, logic lives in
// the individual files). Split out of one 600+ line file on 2026-08-07; see loomo/loomo/
// for what each piece owns.
import "./loomo/branding_text";
import "./loomo/frappe_branding";
import "./loomo/demo_dialogs";
import "./loomo/workspace_home";
import "./loomo/desktop_launcher";
import "./loomo/list_scroll_hint";
