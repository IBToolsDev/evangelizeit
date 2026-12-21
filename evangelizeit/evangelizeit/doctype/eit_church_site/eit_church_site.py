# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

import frappe
from frappe import _
from frappe.model.document import Document

from evangelizeit import connections
from evangelizeit.church_sites import client

# The fields that hold a church id or a record name, which can start with "<host>/".
ID_FIELDS = (("Eit Response", "church"), ("Eit Response", "record"), ("Eit Area", "church"))


class EitChurchSite(Document):
	"""A church website with churchit that this site sends replies to (cross_site.md 3.1)."""

	def on_trash(self):
		self.check_unused()
		for link in frappe.get_all(connections.LINK, {"site": self.name}, pluck="name"):
			frappe.delete_doc(connections.LINK, link, ignore_permissions=True, delete_permanently=True)

	def after_delete(self):
		"""Tell the church website once, best effort. Frappe deletes the site key only after this."""
		if not self.site_id:
			return

		try:
			client.disconnect(self)
		except connections.ChurchError:
			pass

	def check_unused(self) -> None:
		"""Refuse the delete while a reply, an area or the church of this site uses the host."""
		prefix = f"{self.name}/"
		is_used = any(
			frappe.db.exists(doctype, {fieldname: ("like", f"{prefix}%")}) for doctype, fieldname in ID_FIELDS
		)
		if is_used or (connections.get_site_church() or "").startswith(prefix):
			frappe.throw(
				_("You cannot delete {0}. Replies, areas or the church of this site still use it.").format(
					self.title or self.name
				)
			)
