# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

import re
from datetime import date

import frappe
from frappe import _
from frappe.utils import add_days, cint, getdate, today

from evangelizeit import connections
from evangelizeit.member import MINOR
from evangelizeit.private import PrivateDocument, PrivateRecordError

exclude_from_linked_with = True

NOT_A_FIRST_NAME = re.compile(r"[@\d]")


class EitFriend(PrivateDocument):
	"""A person on a member's private list: a first name, how the member knows them and a next step.

	The friend stays on the list for the keep days of Eit Settings after the last touch: a prayer, a log
	or a change by the member. The daily purge removes it after that.
	"""

	def before_insert(self):
		refuse_minor_member(self.owner)

	def validate(self):
		self.first_name = (self.first_name or "").strip()
		if NOT_A_FIRST_NAME.search(self.first_name):
			frappe.throw(_("Write only a first name, with no email address or number."), PrivateRecordError)

		self.how_known = (self.how_known or "").strip()
		self.next_step = (self.next_step or "").strip()
		self.next_on = (self.next_on or today()) if self.next_step else None
		if self.is_new():
			self.touch()

	def touch(self, on: str | date | None = None) -> None:
		"""Note a prayer, a log or a change: the keep date moves on."""
		self.last_touched_on = getdate(on or today())
		self.keep_until = get_keep_until(self.last_touched_on)

	def after_delete(self):
		"""Blank the friend's logs too: a log keeps its owner, kind, date and page, never the friend or a note."""
		super().after_delete()
		log = frappe.qb.DocType("Eit Log")
		frappe.qb.update(log).set(log.friend, None).set(log.note, None).where(log.friend == self.name).run()


def touch_friend(name: str, on: date, is_prayer: bool) -> None:
	"""Note a log of the friend. A date never moves back, so a log that a phone sends late changes nothing."""
	friend = frappe.db.get_value("Eit Friend", name, ("last_touched_on", "last_prayed_on"), as_dict=True)
	if not friend:
		return

	values = {}
	if not friend.last_touched_on or friend.last_touched_on < on:
		values.update(last_touched_on=on, keep_until=get_keep_until(on))
	if is_prayer and (not friend.last_prayed_on or friend.last_prayed_on < on):
		values["last_prayed_on"] = on
	if values:
		frappe.db.set_value("Eit Friend", name, values)


def get_keep_until(touched_on: date) -> date:
	keep_days = cint(frappe.db.get_single_value("Eit Settings", "keep_friend_days", cache=True)) or 90
	return getdate(add_days(touched_on, keep_days))


def refuse_minor_member(user: str) -> None:
	"""A member under the adult age keeps the whole list on the phone, so the server takes none of it."""
	if connections.get_age_status(user) == MINOR:
		adult_age = connections.get_adult_age(connections.get_member_church(user))
		frappe.throw(
			_("You are under {0}, so your list stays on your phone only.").format(adult_age),
			PrivateRecordError,
		)
