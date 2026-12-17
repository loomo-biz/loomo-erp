# HRMS ships these as children of its own "Frappe HR" tile, which has no page here, so the home
# screen never lists them. They are promoted to top-level tiles (HRM section of the launcher).
# Each label needs a loomo/desktop_icon/<scrub(label)>.json fixture, see loomo/desktop_icons.py.
HR_ICONS = [
	"HR Setup", "Leaves", "Shift & Attendance", "Payroll", "Expenses", "Recruitment",
	"Performance", "Tax & Benefits", "Tenure",
]

HR_ORIGINAL_APP = "hrms"
