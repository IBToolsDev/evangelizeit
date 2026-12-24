# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Who leads and who edits pages. Members need no role (AGENTS.md, "Roles")."""

import frappe
from frappe.utils.user import is_website_user

LEADER = "Evangelism Leader"
SYSTEM_MANAGER = "System Manager"


def is_leader(user: str | None = None) -> bool:
	"""An Evangelism Leader or a System Manager."""
	return bool({LEADER, SYSTEM_MANAGER} & set(frappe.get_roles(user)))


def is_page_editor(user: str | None = None) -> bool:
	"""A System Manager, or a desk user who also has Evangelism Leader: pages are edited in the desk."""
	user = user or frappe.session.user
	roles = frappe.get_roles(user)
	if SYSTEM_MANAGER in roles:
		return True

	return LEADER in roles and frappe.get_cached_value("User", user, "user_type") == "System User"


def make_leader_role() -> None:
	"""Make Evangelism Leader when it is missing, and keep it a role with no desk access.

	Not a Role fixture: Frappe imports fixtures with force on every migrate, which resets every field
	that an admin changed. Doctype sync makes a missing role with desk access, so this runs after it.
	"""
	if not frappe.db.exists("Role", LEADER):
		frappe.get_doc({"doctype": "Role", "role_name": LEADER, "desk_access": 0}).insert(
			ignore_permissions=True
		)
		return

	role = frappe.get_doc("Role", LEADER)
	if role.desk_access:
		role.desk_access = 0
		role.save(ignore_permissions=True)


def has_app_permission() -> bool:
	"""The tile that opens /evangelize: every signed-in user who does not get the tile of the desk
	(`is_page_editor`), except a website user with a home page elsewhere.

	Frappe sends a website user who has exactly one tile to that tile after sign-in, so the tile
	would take churchit members away from their own home page. They open the app from the portal menu.
	"""
	if frappe.session.user == "Guest":
		return False

	if not is_website_user():
		return not is_page_editor()

	# Imported here: evangelizeit.connections imports this module.
	from evangelizeit.connections import is_available

	return not (is_available("people") or has_home_page())


def show_app_icon(bootinfo: frappe._dict) -> None:
	"""Give desk users who cannot open Evangelizeit's desk pages an icon that opens /evangelize."""
	if not has_app_permission():
		return

	for app in bootinfo.app_data:
		if app["app_name"] == "evangelizeit":
			app.update(on_apps_screen=True, app_route="/evangelize")


def has_home_page() -> bool:
	"""Portal Settings or a role of the user names the page to open after sign-in."""
	if frappe.db.get_single_value("Portal Settings", "default_portal_home"):
		return True

	return bool(frappe.db.exists("Role", {"name": ("in", frappe.get_roles()), "home_page": ("is", "set")}))
