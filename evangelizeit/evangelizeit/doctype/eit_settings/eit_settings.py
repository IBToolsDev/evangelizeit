# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint

from evangelizeit import connections
from evangelizeit.roles import SYSTEM_MANAGER, is_leader


class EitSettings(Document):
	"""EvangelizeIT settings for the whole site."""

	def validate(self):
		if self.has_value_changed("consent_text"):
			self.consent_version = cint(self.consent_version) + 1

		self.check_site_church()

	def check_site_church(self) -> None:
		"""A leader sets the church of this site while it is empty. Only a System Manager changes or clears it.

		The rule is in the controller, because a REST write applies every field, read only or not.
		"""
		before = self.get_doc_before_save()
		old_church = (before.site_church if before else None) or ""
		if (self.site_church or "") == old_church:
			return

		if old_church and SYSTEM_MANAGER not in frappe.get_roles():
			frappe.throw(
				_("Only a System Manager can change the church of this site."), frappe.PermissionError
			)

		if not is_leader():
			frappe.throw(_("Only a leader can choose the church of this site."), frappe.PermissionError)

		if self.site_church and not connections.is_listed_church(self.site_church):
			frappe.throw(_("Choose a church that a connected church website lists."))


def save_defaults() -> None:
	"""Save the settings once, so that each field has its default (a Single that was never saved has none)."""
	if not frappe.db.get_singles_dict("Eit Settings"):
		frappe.get_doc("Eit Settings").save(ignore_permissions=True)
