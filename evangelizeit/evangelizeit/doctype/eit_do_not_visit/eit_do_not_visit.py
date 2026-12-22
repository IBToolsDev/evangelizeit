# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

import hashlib

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime

from evangelizeit.evangelizeit.doctype.eit_area.eit_area import get_member_door_keys
from evangelizeit.roles import is_leader

ACTIVE = "Active"
LIFTED = "Lifted"
LIFT_REASONS = ("Resident asked", "Mistake", "Moved away")


class EitDoNotVisit(Document):
	"""A door that no one visits. One row for each door, named by a hash of its key. It is never purged."""

	def autoname(self):
		self.name = get_door_record_name(self.door_key or "")

	def validate(self):
		if not self.is_new() and self.has_value_changed("door_key"):
			frappe.throw(_("The door of a Do not visit cannot change."))

		if self.status == LIFTED:
			if self.lift_reason not in LIFT_REASONS:
				frappe.throw(_("Choose why you lift this Do not visit."))
			return

		self.lift_reason = None
		if self.is_new() or self.has_value_changed("status") or not self.active_since:
			self.active_since = now_datetime().replace(microsecond=0)


def get_door_record_name(door_key: str) -> str:
	"""The name of the Do not visit row of a door. Two phones that refuse one door make one row."""
	return hashlib.sha256(door_key.encode()).hexdigest()


def get_active_refusal(door_key: str) -> frappe._dict | None:
	filters = {"name": get_door_record_name(door_key), "status": ACTIVE}
	return frappe.db.get_value("Eit Do Not Visit", filters, ["name", "active_since"], as_dict=True)


def refuse_door(door_key: str) -> None:
	"""Make the refusal of a door, or make a lifted one active again. Never a duplicate error."""
	name = get_door_record_name(door_key)
	if not frappe.db.exists("Eit Do Not Visit", name):
		frappe.db.savepoint("eit_refuse_door")
		try:
			frappe.get_doc({"doctype": "Eit Do Not Visit", "door_key": door_key}).insert(
				ignore_permissions=True
			)
			return
		except frappe.DuplicateEntryError:
			# Another phone made the row between the two statements.
			frappe.db.rollback(save_point="eit_refuse_door")
			frappe.clear_last_message()

	refusal = frappe.get_doc("Eit Do Not Visit", name, for_update=True)
	if refusal.status != ACTIVE:
		refusal.status = ACTIVE
		refusal.save(ignore_permissions=True)


def has_permission(doc, ptype=None, user=None) -> bool:
	"""Leaders; a member reads the refusals of the doors of the member's areas."""
	user = user or frappe.session.user
	if is_leader(user):
		return True

	return ptype in (None, "read", "select") and doc.door_key in get_member_door_keys(user)


def get_permission_query_conditions(user: str | None = None, doctype: str | None = None) -> str:
	"""Leaders list every refusal, a member the refusals of the doors of the member's areas."""
	user = user or frappe.session.user
	if is_leader(user):
		return ""

	keys = get_member_door_keys(user)
	if not keys:
		return "1=0"

	return f"`tabEit Do Not Visit`.`door_key` in ({', '.join(frappe.db.escape(key) for key in keys)})"
