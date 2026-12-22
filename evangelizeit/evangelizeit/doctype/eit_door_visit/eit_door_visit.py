# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

from datetime import datetime

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, convert_utc_to_system_timezone, get_datetime, now_datetime

from evangelizeit.evangelizeit.doctype.eit_area.eit_area import (
	get_permission_query_conditions as get_area_conditions,
)
from evangelizeit.evangelizeit.doctype.eit_area.eit_area import has_area_access
from evangelizeit.evangelizeit.doctype.eit_do_not_visit.eit_do_not_visit import (
	get_active_refusal,
	refuse_door,
)
from evangelizeit.roles import is_leader

COME_BACK = "Come back"
DO_NOT_VISIT = "Do not visit"
WITH_A_PAGE = ("Left a tract", "Talked")


class EitDoorVisit(Document):
	"""One knock at one door. No permission row gives write, so a visit is never changed.

	A Do not visit makes the refusal of the door. Any other visit after an active refusal is refused for a
	member and kept and flagged for a leader.
	"""

	def before_insert(self):
		self.occurred_at = get_visit_time(self.occurred_at)
		self.is_after_refusal = 0
		if self.outcome == COME_BACK and not self.come_back_on:
			frappe.throw(_("Choose a day to come back."))
		if self.outcome != COME_BACK:
			self.come_back_on = None
		if self.outcome not in WITH_A_PAGE:
			self.page = None

		self.check_door()
		if self.outcome != DO_NOT_VISIT:
			self.check_refusal()

	def after_insert(self):
		if self.outcome == DO_NOT_VISIT:
			refuse_door(self.door_key)

	def check_door(self) -> None:
		"""A member can only name a house number on a street of the area."""
		area = frappe.get_doc("Eit Area", self.area)
		if (area.streets or not is_leader()) and not area.has_door(self.door_key or ""):
			frappe.throw(_("This door is not in the area now."))

	def check_refusal(self) -> None:
		"""A phone that could not know about the refusal yet may send an earlier visit: keep and flag it."""
		refusal = get_active_refusal(self.door_key)
		if not refusal:
			return

		if self.occurred_at >= refusal.active_since and not is_leader():
			frappe.throw(_("This door asked us not to visit. Please do not knock there."))

		self.is_after_refusal = int(self.occurred_at >= get_refused_at(self.door_key, refusal.active_since))

	@staticmethod
	def clear_old_logs(days: int = 730) -> None:
		"""Log Settings: delete visits older than the retention."""
		frappe.db.delete("Eit Door Visit", {"creation": ("<", add_days(now_datetime(), -days))})


def get_visit_time(value: str | datetime | None) -> datetime:
	"""The time on the phone in the site's time zone, to the second, and never in the future."""
	time = get_datetime(value or now_datetime())
	if time is None:
		frappe.throw(_("Please check the time of the visit."))

	if time.tzinfo:
		time = convert_utc_to_system_timezone(time).replace(tzinfo=None)

	return min(time, now_datetime()).replace(microsecond=0)


def get_refused_at(door_key: str, active_since: datetime) -> datetime:
	"""When the resident asked at the door: the newest Do not visit, else when the refusal became active."""
	filters = {"door_key": door_key, "outcome": DO_NOT_VISIT, "occurred_at": ("<=", active_since)}
	rows = frappe.get_all(
		"Eit Door Visit", filters=filters, pluck="occurred_at", order_by="occurred_at desc", limit=1
	)
	return rows[0] if rows else active_since


def has_permission(doc, ptype=None, user=None) -> bool:
	"""Leaders, and members of the area's team, who read and add visits."""
	return has_area_access(doc.area, user or frappe.session.user)


def get_permission_query_conditions(user: str | None = None, doctype: str | None = None) -> str:
	"""Leaders list every visit, a member the visits of the areas of the member's teams."""
	conditions = get_area_conditions(user)
	if conditions in ("", "1=0"):
		return conditions

	return f"`tabEit Door Visit`.`area` in (select `name` from `tabEit Area` where {conditions})"
