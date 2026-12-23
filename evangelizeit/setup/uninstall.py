# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""What Frappe's uninstall leaves behind: the leader role, the dock, the scheduled jobs, members' settings,
what a church said about ages and the portal menu item."""

import frappe

from evangelizeit import connections
from evangelizeit.roles import LEADER


def remove_leftovers() -> None:
	"""after_uninstall. A dry run calls this too, and then a hook of Frappe commits, so nothing goes before
	the app is really gone."""
	if connections.APP in frappe.get_installed_apps():
		return

	frappe.db.delete("DefaultValue", {"defkey": ("like", r"eit\_%")})
	connections.forget_church()
	frappe.db.delete("Has Role", {"role": LEADER})
	if frappe.db.exists("Role", LEADER):
		frappe.delete_doc("Role", LEADER, force=True, ignore_permissions=True, delete_permanently=True)

	# The app's own dock, and the arrangements of it that the site and its users saved.
	for dock in frappe.get_all("Dock", {"app": "evangelizeit"}, pluck="name"):
		frappe.delete_doc("Dock", dock, force=True, ignore_permissions=True, delete_permanently=True)

	# Frappe drops these only at the next migrate. Until then every run of each job would fail.
	for job in frappe.get_all("Scheduled Job Type", {"method": ("like", "evangelizeit.%")}, pluck="name"):
		frappe.delete_doc(
			"Scheduled Job Type", job, force=True, ignore_permissions=True, delete_permanently=True
		)

	portal = frappe.get_single("Portal Settings")
	for item in portal.get_all_menu_items():
		if item.route == "/evangelize":
			portal.remove(item)

	portal.save(ignore_permissions=True)
	frappe.db.commit()  # The uninstall made its own commit before this.
