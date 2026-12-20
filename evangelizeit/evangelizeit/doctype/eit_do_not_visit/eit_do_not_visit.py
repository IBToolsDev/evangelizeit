# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

import hashlib

from frappe.model.document import Document

from evangelizeit.roles import is_leader


class EitDoNotVisit(Document):
	"""A door that no one visits. One row for each door, named by a hash of its key."""

	def autoname(self):
		self.name = get_door_record_name(self.door_key or "")


def get_door_record_name(door_key: str) -> str:
	"""The name of the Do not visit row of a door. Two phones that refuse one door make one row."""
	return hashlib.sha256(door_key.encode()).hexdigest()


def has_permission(doc, ptype=None, user=None) -> bool:
	"""Leaders only (P4 stub: P4 lets a member read the refusals of the doors of the member's areas)."""
	return is_leader(user)


def get_permission_query_conditions(user: str | None = None, doctype: str | None = None) -> str:
	"""Leaders list every refusal (P4 stub: P4 adds the refusals of the member's areas)."""
	return "" if is_leader(user) else "1=0"
