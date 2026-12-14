"""
Loomo HRM demo data (hrms).

Gives every HRM tile on the Loomo home screen something to show: HR Setup, Leaves, Shift & Attendance,
Payroll, Expenses, Recruitment, Performance, Tax & Benefits and Tenure.

Runs after company_balance, which is what creates the per-company Employees this module hangs
everything on. Skipped silently on a site without hrms, so the other seeders are unaffected.

Everything is per demo company (base.get_demo_companies), so inside the wizard it cannot reach the
user's real company. Every step guards on "does this company/employee already have one", which makes
a second run a no-op instead of doubling the data.
"""
import frappe
from frappe.utils import add_days, add_months, get_first_day, get_last_day, getdate, nowdate

from loomo.setup.seed import base
from loomo.setup.seed.base import exists, money, safe_create

# Same names hrms.setup.make_fixtures() creates on install. Re-created here, not by calling it,
# because make_fixtures() also writes an Email Account and Vehicle Service Items we do not want.
EXPENSE_CLAIM_TYPES = ["Calls", "Food", "Medical", "Others", "Travel"]
EMPLOYMENT_TYPES = ["Full-time", "Part-time", "Probation", "Contract", "Commission", "Piecework",
                    "Intern", "Apprentice"]
LEAVE_TYPES = [
    {"leave_type_name": "Casual Leave", "allow_encashment": 1, "is_carry_forward": 1,
     "max_continuous_days_allowed": "3", "include_holiday": 1},
    {"leave_type_name": "Compensatory Off", "include_holiday": 1, "is_compensatory": 1},
    {"leave_type_name": "Sick Leave", "include_holiday": 1},
    {"leave_type_name": "Privilege Leave", "include_holiday": 1},
    {"leave_type_name": "Leave Without Pay", "is_lwp": 1, "include_holiday": 1},
]
# Annual allocation per leave type for the demo Leave Policy.
LEAVE_POLICY_DAYS = {"Casual Leave": 12, "Sick Leave": 7, "Privilege Leave": 10}


def hrms_installed():
    return "hrms" in frappe.get_installed_apps()


def ensure_hr_masters(only_if_empty=False):
    """The reference masters hrms creates in after_install. Safe to call on any site that has hrms:
    it only creates what is missing, so a partial install is repaired and a healthy one is left alone.

    only_if_empty is for after_migrate: a type someone deliberately deleted must not come back on every
    migrate, so a doctype that already has rows is left exactly as it is.
    """
    groups = (
        ("Expense Claim Type", [{"doctype": "Expense Claim Type", "name": n, "expense_type": n} for n in EXPENSE_CLAIM_TYPES]),
        ("Employment Type", [{"doctype": "Employment Type", "employee_type_name": n} for n in EMPLOYMENT_TYPES]),
        ("Leave Type", [{"doctype": "Leave Type", "name": r["leave_type_name"], **r} for r in LEAVE_TYPES]),
    )
    for doctype, rows in groups:
        if only_if_empty and frappe.db.count(doctype):
            continue
        for row in rows:
            key = row.get("name") or row.get("employee_type_name")
            if not exists(doctype, key):
                safe_create(row)
    frappe.db.commit()


def _companies():
    return base.get_demo_companies(fields=["name", "abbr", "default_currency"])


def _employees(company):
    return frappe.get_all(
        "Employee", filters={"company": company, "status": "Active"},
        fields=["name", "employee_name", "date_of_joining", "department", "designation"],
        order_by="name asc",
    )


def _account(company, root_type, account_type=None, name_like=None):
    """A leaf account of the company, preferring one that matches name_like."""
    filters = {"company": company, "root_type": root_type, "is_group": 0}
    if account_type:
        filters["account_type"] = account_type
    rows = frappe.get_all("Account", filters=filters, pluck="name", order_by="name asc")
    if name_like:
        for r in rows:
            if name_like.lower() in r.lower():
                return r
    return rows[0] if rows else None


def _open_posting_date(company):
    """Today, or the day after the company's last Period Closing Voucher if that is later.

    The accounting seeders close the books through yesterday, and an Expense Claim posts GL entries,
    so one dated inside the closed period cannot be submitted ("Books have been closed till ...",
    erpnext/accounts/general_ledger.py validate_against_pcv).
    """
    today = getdate(nowdate())
    closed_to = frappe.db.get_value(
        "Period Closing Voucher", {"company": company, "docstatus": 1}, "period_end_date",
        order_by="period_end_date desc",
    )
    return max(today, add_days(getdate(closed_to), 1)) if closed_to else today


def _weekdays_back(count):
    """The last `count` weekdays before today, oldest first."""
    days, d = [], getdate(nowdate())
    while len(days) < count:
        d = add_days(d, -1)
        if d.weekday() < 5:
            days.append(d)
    return sorted(days)


# ---------------------------------------------------------------- HR Setup

def repair_employee_departments():
    """Point each Employee at a Department of its own company. Employees created before the
    company_balance fix carry another company's department, which fails Expense Claim validation."""
    for c in _companies():
        own = frappe.get_all("Department", filters={"company": c["name"], "is_group": 0}, pluck="name", order_by="name asc")
        if not own:
            continue
        for n, e in enumerate(_employees(c["name"])):
            dept_company = frappe.db.get_value("Department", e["department"], "company") if e["department"] else None
            if e["department"] and dept_company == c["name"]:
                continue
            frappe.db.set_value("Employee", e["name"], "department", own[n % len(own)], update_modified=False)
    frappe.db.commit()


def seed_company_defaults():
    """Holiday List, payroll and expense-claim payable accounts on each company.

    Payroll and Expense Claim both refuse to post without these, and nothing else sets them.
    """
    year = getdate(nowdate()).year
    for c in _companies():
        co, abbr = c["name"], c["abbr"]
        values = {}

        hl_name = "Standard Holidays %s" % year
        if not exists("Holiday List", hl_name):
            safe_create({
                "doctype": "Holiday List", "holiday_list_name": hl_name,
                "from_date": "%s-01-01" % year, "to_date": "%s-12-31" % year,
                "weekly_off": "Sunday",
                "holidays": [{"holiday_date": "%s-01-01" % year, "description": "New Year"},
                             {"holiday_date": "%s-05-01" % year, "description": "Labour Day"}],
            })
        if frappe.db.exists("Holiday List", hl_name) and not frappe.db.get_value("Company", co, "default_holiday_list"):
            values["default_holiday_list"] = hl_name
        # hrms v16 resolves holidays only through Holiday List Assignment; Company.default_holiday_list
        # alone is not enough, and Leave Application / Salary Slip refuse to save without one.
        if frappe.db.exists("Holiday List", hl_name) and not exists(
            "Holiday List Assignment", {"applicable_for": "Company", "assigned_to": co, "docstatus": 1}
        ):
            safe_create({"doctype": "Holiday List Assignment", "applicable_for": "Company", "assigned_to": co,
                         "holiday_list": hl_name, "from_date": "%s-01-01" % year}, submit=True)

        group = frappe.db.get_value("Account", {"company": co, "root_type": "Liability", "is_group": 1,
                                                "account_name": "Current Liabilities"}, "name")
        group = group or frappe.db.get_value("Account", {"company": co, "root_type": "Liability", "is_group": 1}, "name")
        for field, account_name in (("default_payroll_payable_account", "Payroll Payable"),
                                    ("default_expense_claim_payable_account", "Expense Claims Payable")):
            if frappe.db.get_value("Company", co, field):
                continue
            full = "%s - %s" % (account_name, abbr)
            if not exists("Account", full) and group:
                safe_create({"doctype": "Account", "account_name": account_name, "company": co,
                             "parent_account": group, "account_type": "Payable", "is_group": 0})
            if exists("Account", full):
                values[field] = full

        if values:
            frappe.db.set_value("Company", co, values)
            # HRMS reads these through get_cached_value; without this the run that sets them
            # still sees the empty value and every Leave Application / Salary Slip after it fails.
            frappe.clear_document_cache("Company", co)
        frappe.db.commit()

    # Grades are an HR Setup master of their own.
    for grade in ("Grade 1", "Grade 2", "Grade 3"):
        if not exists("Employee Grade", grade):
            safe_create({"doctype": "Employee Grade", "__newname": grade, "name": grade})


# ---------------------------------------------------------------- Leaves

def seed_leave_policy():
    """One Leave Policy, assigned to every employee. Submitting the assignment creates the
    Leave Allocations, which is what Leave Applications draw down."""
    policy = "Standard Leave Policy"
    # Leave Policy is named by series, so the title is what identifies ours.
    if not exists("Leave Policy", {"title": policy, "docstatus": 1}):
        details = [{"leave_type": lt, "annual_allocation": days} for lt, days in LEAVE_POLICY_DAYS.items()
                   if exists("Leave Type", lt)]
        safe_create({"doctype": "Leave Policy", "title": policy, "leave_policy_details": details}, submit=True)

    policy_name = frappe.db.get_value("Leave Policy", {"title": policy, "docstatus": 1}, "name")
    if not policy_name:
        return
    year = getdate(nowdate()).year
    for c in _companies():
        for e in _employees(c["name"]):
            if exists("Leave Policy Assignment", {"employee": e["name"], "docstatus": 1}):
                continue
            frm = max(getdate("%s-01-01" % year), getdate(e["date_of_joining"] or "%s-01-01" % year))
            safe_create({
                "doctype": "Leave Policy Assignment", "employee": e["name"], "company": c["name"],
                "leave_policy": policy_name, "effective_from": frm, "effective_to": "%s-12-31" % year,
                "assignment_based_on": "",
            }, submit=True)


def seed_leave_applications():
    """An approved leave and an open request per company, so both states show on the list."""
    days = _weekdays_back(25)
    for c in _companies():
        emps = _employees(c["name"])
        for i, (status, leave_type) in enumerate((("Approved", "Casual Leave"), ("Open", "Sick Leave"))):
            if i >= len(emps) or exists("Leave Application", {"employee": emps[i]["name"], "docstatus": ["<", 2]}):
                continue
            start = max(days[5 + i * 6], getdate(emps[i]["date_of_joining"] or days[0]))
            safe_create({
                "doctype": "Leave Application", "employee": emps[i]["name"], "company": c["name"],
                "leave_type": leave_type, "from_date": start, "to_date": start,
                "description": "Demo leave request", "status": status, "posting_date": nowdate(),
            }, submit=(status == "Approved"))


# ---------------------------------------------------------------- Shift & Attendance

def seed_shifts_and_attendance():
    if not exists("Shift Type", "Day Shift"):
        safe_create({"doctype": "Shift Type", "name": "Day Shift", "start_time": "08:30:00", "end_time": "17:30:00",
                     "enable_auto_attendance": 0})
    days = _weekdays_back(10)
    for c in _companies():
        for n, e in enumerate(_employees(c["name"])):
            joined = getdate(e["date_of_joining"] or days[0])
            if not exists("Shift Assignment", {"employee": e["name"], "docstatus": 1}):
                safe_create({"doctype": "Shift Assignment", "employee": e["name"], "company": c["name"],
                             "shift_type": "Day Shift", "start_date": add_days(nowdate(), -30), "status": "Active"},
                            submit=True)
            for k, d in enumerate(days):
                if d < joined or exists("Attendance", {"employee": e["name"], "attendance_date": d, "docstatus": ["<", 2]}):
                    continue
                status = "Absent" if (n + k) % 17 == 0 else "Half Day" if (n + k) % 11 == 0 else "Present"
                safe_create({"doctype": "Attendance", "employee": e["name"], "company": c["name"],
                             "attendance_date": d, "status": status, "shift": "Day Shift"}, submit=True)


# ---------------------------------------------------------------- Payroll

def seed_payroll():
    for name, kind, formula in (("Basic Salary", "Earning", "base * 0.7"),
                                ("Housing Allowance", "Earning", "base * 0.3"),
                                ("Social Insurance", "Deduction", "base * 0.105")):
        if not exists("Salary Component", name):
            safe_create({"doctype": "Salary Component", "salary_component": name, "salary_component_abbr": "".join(w[0] for w in name.split()),
                         "type": kind, "amount_based_on_formula": 1, "formula": formula})

    last_month = add_months(nowdate(), -1)
    start, end = get_first_day(last_month), get_last_day(last_month)
    for c in _companies():
        co, abbr = c["name"], c["abbr"]
        structure = "Standard Salary - %s" % abbr
        if not exists("Salary Structure", structure):
            safe_create({
                "doctype": "Salary Structure", "name": structure, "company": co, "is_active": "Yes",
                "payroll_frequency": "Monthly", "currency": c["default_currency"],
                "earnings": [{"salary_component": "Basic Salary", "amount_based_on_formula": 1, "formula": "base * 0.7"},
                             {"salary_component": "Housing Allowance", "amount_based_on_formula": 1, "formula": "base * 0.3"}],
                "deductions": [{"salary_component": "Social Insurance", "amount_based_on_formula": 1, "formula": "base * 0.105"}],
            }, submit=True)
        if not frappe.db.get_value("Salary Structure", {"name": structure, "docstatus": 1}):
            continue
        for n, e in enumerate(_employees(co)):
            if not exists("Salary Structure Assignment", {"employee": e["name"], "docstatus": 1}):
                frm = min(getdate(e["date_of_joining"] or start), start)
                safe_create({"doctype": "Salary Structure Assignment", "employee": e["name"], "company": co,
                             "salary_structure": structure, "from_date": frm,
                             "base": money(15000000 + n * 2500000)}, submit=True)
            if exists("Salary Slip", {"employee": e["name"], "start_date": start, "docstatus": ["<", 2]}):
                continue
            safe_create({"doctype": "Salary Slip", "employee": e["name"], "company": co, "posting_date": end,
                         "start_date": start, "end_date": end, "salary_structure": structure}, submit=True)


# ---------------------------------------------------------------- Expenses

def seed_expenses():
    for c in _companies():
        co, abbr = c["name"], c["abbr"]
        expense_account = _account(co, "Expense", name_like="Travel") or _account(co, "Expense")
        payable = frappe.db.get_value("Company", co, "default_expense_claim_payable_account")
        if not expense_account or not payable:
            base.stats.log("Expense Claim", co, "failed", "no expense/payable account on company")
            continue
        for t in EXPENSE_CLAIM_TYPES:
            doc = frappe.get_doc("Expense Claim Type", t) if exists("Expense Claim Type", t) else None
            if doc and not any(r.company == co for r in doc.accounts):
                doc.append("accounts", {"company": co, "default_account": expense_account})
                doc.save(ignore_permissions=True)
        frappe.db.commit()
        for n, e in enumerate(_employees(co)[:3]):
            if exists("Expense Claim", {"employee": e["name"], "docstatus": ["<", 2]}):
                continue
            kind = ("Travel", "Food", "Medical")[n]
            amount = money((1800000, 650000, 900000)[n])
            safe_create({
                "doctype": "Expense Claim", "employee": e["name"], "company": co, "posting_date": _open_posting_date(co),
                "approval_status": "Approved" if n < 2 else "Draft", "payable_account": payable,
                "expenses": [{"expense_date": add_days(nowdate(), -n * 3 - 5), "expense_type": kind,
                              "cost_center": frappe.db.get_value("Company", co, "cost_center"),
                              "description": "Demo %s expense" % kind.lower(), "amount": amount, "sanctioned_amount": amount}],
            }, submit=(n < 2))


# ---------------------------------------------------------------- Recruitment

def seed_recruitment():
    sources = ["Website Listing", "Employee Referral", "Walk In"]
    for s in sources:
        if not exists("Job Applicant Source", s):
            safe_create({"doctype": "Job Applicant Source", "source_name": s})
    for c in _companies():
        co = c["name"]
        designation = frappe.get_all("Designation", pluck="name", limit=3, order_by="name asc")
        if not designation:
            continue
        opening = frappe.db.get_value("Job Opening", {"company": co}, "name")
        if not opening:
            doc = safe_create({
                "doctype": "Job Opening", "job_title": "%s opening — %s" % (designation[0], co[:30]),
                "designation": designation[0], "company": co, "status": "Open", "posted_on": nowdate(),
                "description": "Demo job opening used to show the Recruitment pipeline.",
            })
            opening = doc.name if doc else None
        if not opening:
            continue
        slug = frappe.scrub(co)[:12]
        for i, name in enumerate(("Nguyen Thi Lan", "Tran Van Minh", "Le Hoang Nam")):
            email = "%s.%d@example.com" % (slug, i + 1)
            if exists("Job Applicant", {"email_id": email}):
                continue
            safe_create({"doctype": "Job Applicant", "applicant_name": name, "email_id": email, "job_title": opening,
                         "status": ("Open", "Replied", "Hold")[i], "source": sources[i % len(sources)]})


# ---------------------------------------------------------------- Performance

def seed_performance():
    for kra in ("Delivery quality", "Teamwork", "Ownership"):
        if not exists("KRA", kra):
            safe_create({"doctype": "KRA", "title": kra})
    template = "Standard Appraisal"
    if not exists("Appraisal Template", template):
        safe_create({"doctype": "Appraisal Template", "template_title": template,
                     "goals": [{"key_result_area": "Delivery quality", "per_weightage": 50},
                               {"key_result_area": "Teamwork", "per_weightage": 30},
                               {"key_result_area": "Ownership", "per_weightage": 20}]})
    year = getdate(nowdate()).year
    for c in _companies():
        co = c["name"]
        cycle = "%s Annual Review — %s" % (year, c["abbr"])
        if not exists("Appraisal Cycle", cycle):
            safe_create({"doctype": "Appraisal Cycle", "cycle_name": cycle, "company": co, "status": "In Progress",
                         "start_date": "%s-01-01" % year, "end_date": "%s-12-31" % year})
        if not exists("Appraisal Cycle", cycle):
            continue
        for e in _employees(co)[:3]:
            if exists("Appraisal", {"employee": e["name"], "appraisal_cycle": cycle, "docstatus": ["<", 2]}):
                continue
            safe_create({"doctype": "Appraisal", "employee": e["name"], "company": co, "appraisal_cycle": cycle,
                         "appraisal_template": template})


# ---------------------------------------------------------------- Tax & Benefits

def seed_tax_and_benefits():
    for name, limit in (("Home Loan Interest", 200000000), ("Health Insurance", 25000000)):
        if not exists("Employee Tax Exemption Category", name):
            safe_create({"doctype": "Employee Tax Exemption Category", "name": name,
                         "deduction_percentage": 100, "max_amount": money(limit)})
    currency = base.get_demo_currency()
    if not frappe.db.exists("Income Tax Slab", {"currency": currency, "docstatus": 1}):
        safe_create({"doctype": "Income Tax Slab", "name": "Standard Tax Slab", "effective_from": "%s-01-01" % getdate(nowdate()).year,
                     "currency": currency, "standard_tax_exemption_amount": money(132000000),
                     "slabs": [{"from_amount": 0, "to_amount": money(60000000), "percent_deduction": 5},
                               {"from_amount": money(60000000), "to_amount": money(120000000), "percent_deduction": 10},
                               {"from_amount": money(120000000), "percent_deduction": 20}]}, submit=True)
    year = getdate(nowdate()).year
    for c in _companies():
        name = "%s — %s" % (year, c["abbr"])
        if not exists("Payroll Period", name):
            safe_create({"doctype": "Payroll Period", "name": name, "payroll_period_name": name, "company": c["name"],
                         "start_date": "%s-01-01" % year, "end_date": "%s-12-31" % year})


# ---------------------------------------------------------------- Tenure

def seed_tenure():
    for c in _companies():
        emps = _employees(c["name"])
        designations = frappe.get_all("Designation", pluck="name", order_by="name asc")
        if len(emps) < 2 or len(designations) < 2:
            continue
        e = emps[0]
        if not exists("Employee Promotion", {"employee": e["name"], "docstatus": ["<", 2]}):
            old = e["designation"] or designations[0]
            new = next(d for d in designations if d != old)
            safe_create({"doctype": "Employee Promotion", "employee": e["name"], "company": c["name"],
                         "promotion_date": add_days(nowdate(), -20),
                         "promotion_details": [{"property": "Designation", "current": old, "new": new,
                                                "fieldname": "designation"}]}, submit=True)
        t = emps[1]
        if not exists("Employee Transfer", {"employee": t["name"], "docstatus": ["<", 2]}):
            old = t["department"]
            departments = frappe.get_all("Department", filters={"company": c["name"], "is_group": 0}, pluck="name")
            new = next((d for d in departments if d != old), None)
            if new:
                safe_create({"doctype": "Employee Transfer", "employee": t["name"], "company": c["name"],
                             "transfer_date": add_days(nowdate(), -10),
                             "transfer_details": [{"property": "Department", "current": old, "new": new,
                                                   "fieldname": "department"}]}, submit=True)


# ---------------------------------------------------------------- Teardown

def delete_company_data(company):
    """Remove the HR records that would block deleting a demo company. Called from
    loomo.setup.demo.delete_company_masters after the Transaction Deletion Record.

    Expense Claim Type carries one account row per company, so the company cannot be deleted while
    that row exists; the rest are company-linked masters Transaction Deletion Record leaves behind.
    Scoped to `company`, which is never the site's real company.
    """
    removed = []
    frappe.db.delete("Expense Claim Account", {"company": company})
    frappe.db.commit()

    targets = (
        ("Holiday List Assignment", {"applicable_for": "Company", "assigned_to": company}),
        ("Salary Structure Assignment", {"company": company}),
        ("Salary Structure", {"company": company}),
        ("Job Opening", {"company": company}),
        ("Appraisal Cycle", {"company": company}),
        ("Payroll Period", {"company": company}),
    )
    for doctype, filters in targets:
        try:
            names = frappe.get_all(doctype, filters=filters, pluck="name")
        except Exception:
            continue
        for name in names:
            try:
                doc = frappe.get_doc(doctype, name)
                # Frappe refuses to delete a submitted document even with force=True.
                if doc.docstatus == 1:
                    doc.flags.ignore_permissions = True
                    doc.cancel()
                frappe.delete_doc(doctype, name, force=True, ignore_permissions=True,
                                  ignore_missing=True, delete_permanently=True)
                frappe.db.commit()
                removed.append((doctype, name))
            except Exception:
                frappe.db.rollback()
    return removed


def run():
    if not hrms_installed():
        print("\n  [HRM] hrms is not installed on this site — skipping.")
        return
    print("\n  [HRM] Seeding HR data (HR Setup, Leaves, Attendance, Payroll, Expenses, Recruitment, Performance, Tax, Tenure)...")
    steps = [
        ("HR masters", ensure_hr_masters),
        ("HR Setup", seed_company_defaults),
        ("Employee departments", repair_employee_departments),
        ("Leave Policy + allocations", seed_leave_policy),
        ("Leave Applications", seed_leave_applications),
        ("Shifts + Attendance", seed_shifts_and_attendance),
        ("Payroll (components, structures, slips)", seed_payroll),
        ("Expense Claims", seed_expenses),
        ("Recruitment", seed_recruitment),
        ("Performance", seed_performance),
        ("Tax & Benefits", seed_tax_and_benefits),
        ("Tenure (promotions, transfers)", seed_tenure),
    ]
    for label, fn in steps:
        try:
            print("    -> " + label)
            fn()
            frappe.db.commit()
        except Exception as e:
            frappe.db.rollback()
            base.stats.log("HRM", label, "failed", str(e)[:200])
            print("    WARNING [%s]: %s" % (label, str(e)[:200]))
