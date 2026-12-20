# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

from frappe.model.document import Document

from evangelizeit.roles import is_leader


class EitArea(Document):
	"""A part of town that a team walks. P4: deleting an area deletes its door visits, never its refusals."""


def has_permission(doc, ptype=None, user=None) -> bool:
	"""Leaders only (P4 stub: P4 lets the members of the area's team read)."""
	return is_leader(user)


def get_permission_query_conditions(user: str | None = None, doctype: str | None = None) -> str:
	"""Leaders list every area (P4 stub: P4 adds the areas of the member's teams)."""
	return "" if is_leader(user) else "1=0"
