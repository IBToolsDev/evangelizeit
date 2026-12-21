# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

import frappe
from frappe import _
from frappe.model.document import Document

from evangelizeit import connections, member

ACTIVE = (connections.WAITING, connections.LINKED)


class EitChurchLink(Document):
	"""The link of a member to their account on a church website (cross_site.md 3.3)."""

	def validate(self):
		self.check_one_active_link()

	def on_trash(self):
		"""A Linked link that is deleted ends too, with its church website or alone."""
		if self.status == connections.LINKED:
			self.keep_minor_answer()

	def check_one_active_link(self) -> None:
		"""One Waiting or Linked link for each user."""
		if not self.user or self.status not in ACTIVE:
			return

		filters = {"user": self.user, "status": ("in", ACTIVE), "name": ("!=", self.name or "")}
		if frappe.db.exists(connections.LINK, filters):
			frappe.throw(_("This member is already connected to a church website."))

	def unlink(self) -> None:
		"""End the link. The hourly job tells the church website, then deletes the row."""
		self.keep_minor_answer()
		self.status = connections.UNLINKING
		self.save(ignore_permissions=True)

	def keep_minor_answer(self) -> None:
		"""After a "minor" answer of the church website, "minor" becomes the member's Start answer, so the age
		never turns to unknown by itself when the link ends (D13).
		"""
		if self.user and self.age_status == member.MINOR:
			member.set_age_answer(self.user, False)


def forget_user(user, method=None) -> None:
	"""User on_trash: no link or site keeps the user, so nothing stops the delete (cross_site.md 2.3).

	Each link loses the user and waits as Unlinking, so the hourly job tells the church website. A link of
	a site that the church removed has no one to tell, so it goes at once, with no age answer for the user.
	"""
	removed = frappe.get_all(connections.SITE, {"status": connections.REMOVED_BY_THE_CHURCH}, pluck="name")
	for link in frappe.get_all(connections.LINK, filters={"user": user.name}, fields=["name", "site"]):
		frappe.db.set_value(connections.LINK, link.name, {"user": None, "status": connections.UNLINKING})
		if link.site in removed:
			frappe.delete_doc(connections.LINK, link.name, ignore_permissions=True, delete_permanently=True)

	site = frappe.qb.DocType(connections.SITE)
	frappe.qb.update(site).set(site.requested_by, None).where(site.requested_by == user.name).run()
