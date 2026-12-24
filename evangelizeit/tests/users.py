# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Test users with invented names. A user with no desk role is a Website User, as a member is."""

import frappe

from evangelizeit.member import get_person_key
from evangelizeit.roles import LEADER

MEMBER_A = "eit-member-a@example.com"
MEMBER_B = "eit-member-b@example.com"
LEADER_USER = "eit-leader@example.com"
SYSTEM_MANAGER_USER = "eit-system-manager@example.com"
DESK_LEADER_USER = "eit-desk-leader@example.com"
# Leads the second church of a test. The test makes this user.
NORTH_LEADER = "eit-leader-north@example.com"
DESK_ROLE = "_Test Eit Desk Role"


def make_user(email: str, first_name: str, roles: tuple[str, ...] = ()) -> str:
	"""Make the user, or reset an existing one to exactly these roles."""
	user = frappe.get_doc("User", email) if frappe.db.exists("User", email) else frappe.new_doc("User")
	user.update({"email": email, "first_name": first_name, "enabled": 1, "send_welcome_email": 0})
	user.set("roles", [{"role": role} for role in roles])
	user.save(ignore_permissions=True)
	frappe.clear_cache(user=email)
	return email


def make_test_users() -> None:
	"""Member A and member B, a leader with no desk, a System Manager with no other role, and a desk leader."""
	if not frappe.db.exists("Role", DESK_ROLE):
		frappe.get_doc({"doctype": "Role", "role_name": DESK_ROLE, "desk_access": 1}).insert(
			ignore_permissions=True
		)

	make_user(MEMBER_A, "Anna")
	make_user(MEMBER_B, "Ben")
	make_user(LEADER_USER, "Lydia", (LEADER,))
	make_user(SYSTEM_MANAGER_USER, "Simon", ("System Manager",))
	make_user(DESK_LEADER_USER, "Dorcas", (LEADER, DESK_ROLE))


def get_person_keys(*users: str) -> list[str]:
	"""How the app names these people."""
	return [get_person_key(user) for user in users]
