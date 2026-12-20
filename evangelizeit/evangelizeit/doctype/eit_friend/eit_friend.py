# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

import frappe

from evangelizeit.private import PrivateDocument

exclude_from_linked_with = True


class EitFriend(PrivateDocument):
	"""A person on a member's private list."""

	def after_delete(self):
		"""Blank the friend's logs too: a log keeps its owner, kind, date and page, never the friend or a note."""
		super().after_delete()
		log = frappe.qb.DocType("Eit Log")
		frappe.qb.update(log).set(log.friend, None).set(log.note, None).where(log.friend == self.name).run()
