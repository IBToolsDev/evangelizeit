# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

import frappe
from frappe.model.document import Document
from frappe.utils import add_days, now_datetime

from evangelizeit.roles import is_leader


class EitDoorVisit(Document):
	"""One knock at one door. No permission row gives write, so a visit is never changed."""

	@staticmethod
	def clear_old_logs(days: int = 730) -> None:
		"""Log Settings: delete visits older than the retention."""
		frappe.db.delete("Eit Door Visit", {"creation": ("<", add_days(now_datetime(), -days))})


def has_permission(doc, ptype=None, user=None) -> bool:
	"""Leaders only (P4 stub: P4 lets the members of the area's team read and add visits)."""
	return is_leader(user)


def get_permission_query_conditions(user: str | None = None, doctype: str | None = None) -> str:
	"""Leaders list every visit (P4 stub: P4 adds the visits of the member's areas)."""
	return "" if is_leader(user) else "1=0"
