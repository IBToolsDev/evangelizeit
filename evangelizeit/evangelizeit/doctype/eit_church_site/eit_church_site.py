# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime

from evangelizeit import connections
from evangelizeit.church_sites import client, errors

# The fields that hold a church id, which can start with "<host>/".
ID_FIELDS = (("Eit Response", "church"), ("Eit Area", "church"))
# The status here for each status of the registration on the church website. An Approved one that takes no
# replies now counts as stopped by the church.
APPROVED = "Approved"
STATUSES = {
	"Registered": connections.REGISTERED,
	"Waiting": connections.WAITING,
	APPROVED: connections.CONNECTED,
	"Stopped": connections.STOPPED_BY_THE_CHURCH,
	"Stopped by the app": connections.STOPPED_HERE,
	"Refused": connections.NOT_APPROVED,
}


class EitChurchSite(Document):
	"""A church website with churchit that this site sends replies to."""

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
		except errors.ChurchError:
			pass

	def apply_connection(self, answer: dict) -> None:
		"""Take over the answer of get_connection or connect. What it does not say (None) stays as it is. Only
		an approved site gets its churches, so any other answer keeps the rows, their titles and the count of
		the churches.
		"""
		self.checked_at = now_datetime()
		self.last_error = None
		status = STATUSES[answer["status"]]
		if status == connections.CONNECTED and not answer["accepts"]:
			status = connections.STOPPED_BY_THE_CHURCH

		before = self.get_connection()
		self.status = status
		self.title = answer["title"] or self.title
		self.adult_age = answer["adult_age"] or self.adult_age
		if answer["status"] == APPROVED and answer["churches"] is not None:
			self.set_churches(answer["churches"])

		if self.get_connection() != before:
			self.save(ignore_permissions=True)
			return

		# An hourly check that changes nothing leaves no Version.
		self.db_set({"checked_at": self.checked_at, "last_error": None}, update_modified=False)

	def get_connection(self) -> tuple:
		"""The values that an answer of the church website can change."""
		churches = [
			(row.church_id, row.title, row.contact_line, row.is_public, row.is_listed)
			for row in self.churches
		]
		return self.status, self.title, self.adult_age, churches

	def set_churches(self, churches: list[dict]) -> None:
		"""Update or add each church. One that the church website no longer lists stays, not listed."""
		rows = {row.church_id: row for row in self.churches}
		for row in rows.values():
			row.is_listed = 0

		for church in churches:
			row = rows.get(church["church"]) or self.append("churches", {"church_id": church["church"]})
			row.title = church["title"] or church["church"]
			row.contact_line = church["contact_line"]
			row.is_public = int(church["is_public"])
			row.is_listed = 1

	def note_error(self, code: str) -> None:
		"""Keep the code of a failed call. A church website that does not know this site has removed it."""
		if code == "UnknownSite" and self.status != connections.REMOVED_BY_THE_CHURCH:
			self.status = connections.REMOVED_BY_THE_CHURCH
			self.last_error = code
			self.save(ignore_permissions=True)
			return

		self.db_set("last_error", code, update_modified=False)

	def stop(self) -> None:
		"""Send no more replies. When the church website does not answer now, the hourly job tells it again."""
		self.status = connections.STOPPED_HERE
		self.save(ignore_permissions=True)
		try:
			client.disconnect(self)
		except errors.ChurchError as error:
			self.note_error(error.code)

	def check_unused(self) -> None:
		"""Refuse the delete while a reply, an area or the church of this site uses the host."""
		prefix = f"{self.name}/"
		is_used = any(
			frappe.db.exists(doctype, {fieldname: ("like", f"{prefix}%")}) for doctype, fieldname in ID_FIELDS
		) or frappe.db.exists("Eit Response", {"record_app": self.name})
		if is_used or (connections.get_site_church() or "").startswith(prefix):
			frappe.throw(
				_("You cannot delete {0}. Replies, areas or the church of this site still use it.").format(
					self.title or self.name
				)
			)
