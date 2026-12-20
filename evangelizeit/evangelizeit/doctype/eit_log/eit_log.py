# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

import frappe
from frappe import _

from evangelizeit.private import PrivateDocument, PrivateRecordError

exclude_from_linked_with = True


class EitLog(PrivateDocument):
	"""Something that a member did. No permission row gives write, so a log is never changed."""

	def validate(self):
		if self.friend and frappe.db.get_value("Eit Friend", self.friend, "owner") != self.owner:
			frappe.throw(_("A log can only name a friend on your own list."), PrivateRecordError)
