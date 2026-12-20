# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

import frappe
from frappe.model.document import Document
from frappe.utils import cint


class EitSettings(Document):
	"""EvangelizeIT settings for the whole site."""

	def validate(self):
		if self.has_value_changed("consent_text"):
			self.consent_version = cint(self.consent_version) + 1


def save_defaults() -> None:
	"""Save the settings once, so that each field has its default (a Single that was never saved has none)."""
	if not frappe.db.get_singles_dict("Eit Settings"):
		frappe.get_doc("Eit Settings").save(ignore_permissions=True)
