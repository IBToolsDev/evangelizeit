# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

import frappe
from frappe.model.document import Document
from frappe.utils import add_days, now_datetime

from evangelizeit.roles import is_leader


class EitResponse(Document):
	"""A reply from a friend. Leaders of its church and its assignee follow it up (P3)."""

	@staticmethod
	def clear_old_logs(days: int = 730) -> None:
		"""Log Settings: delete replies older than the retention, with no Deleted Document."""
		cutoff = add_days(now_datetime(), -days)
		for name in frappe.get_all("Eit Response", {"creation": ("<", cutoff)}, pluck="name"):
			frappe.delete_doc(
				"Eit Response", name, force=True, ignore_permissions=True, delete_permanently=True
			)


def forget_sharer(user, method=None) -> None:
	"""User on_trash: a reply keeps no link to a deleted member, so the link does not stop the delete."""
	response = frappe.qb.DocType("Eit Response")
	frappe.qb.update(response).set(response.shared_by, None).where(response.shared_by == user.name).run()


def has_permission(doc, ptype=None, user=None) -> bool:
	"""Leaders only (P3 stub: P3 narrows leaders to their churches and lets the assignee read)."""
	return is_leader(user)


def get_permission_query_conditions(user: str | None = None, doctype: str | None = None) -> str:
	"""Leaders list every reply (P3 stub: P3 narrows leaders to their churches and adds the assignee)."""
	return "" if is_leader(user) else "1=0"
