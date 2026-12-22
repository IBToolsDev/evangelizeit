# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

from datetime import date

import frappe
from frappe import _
from frappe.utils import add_days, get_datetime, getdate, today

from evangelizeit.evangelizeit.doctype.eit_friend.eit_friend import refuse_minor_member, touch_friend
from evangelizeit.private import PrivateDocument, PrivateRecordError

exclude_from_linked_with = True


class EitLog(PrivateDocument):
	"""Something that a member did, with a friend or with no one. A log is only added or deleted, never changed.

	A log of a friend is a touch of the friend, and a prayer also sets the friend's last prayed date. A
	friend gets one prayer log a day.
	"""

	def before_insert(self):
		refuse_minor_member(self.owner)

	def validate(self):
		if not self.is_new():
			frappe.throw(_("A log cannot be changed."), PrivateRecordError)

		if self.friend and frappe.db.get_value("Eit Friend", self.friend, "owner") != self.owner:
			frappe.throw(_("A log can only name a friend on your own list."), PrivateRecordError)

		self.note = (self.note or "").strip()
		if self.is_prayer and has_prayer_on(self.owner, self.friend, self.day):
			frappe.throw(_("You prayed for this friend on this day already."), frappe.DuplicateEntryError)

	def after_insert(self):
		if self.friend:
			# A phone ahead of the site's time zone is already on the next day, but never later.
			touch_friend(self.friend, min(self.day, getdate(add_days(today(), 1))), self.is_prayer)

	@property
	def is_prayer(self) -> bool:
		return self.kind == "Prayed" and bool(self.friend)

	@property
	def day(self) -> date:
		return getdate(get_datetime(self.occurred_at))


def has_prayer_on(owner: str, friend: str, day: date) -> bool:
	return bool(
		frappe.db.exists(
			"Eit Log",
			{
				"owner": owner,
				"friend": friend,
				"kind": "Prayed",
				"occurred_at": ("between", [f"{day} 00:00:00", f"{day} 23:59:59.999999"]),
			},
		)
	)
