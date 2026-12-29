# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

import frappe
from frappe import N_
from frappe.model.document import Document
from frappe.utils import cint

CONSENT_TEXT = N_(
	"The church and the person who shared this page will see your answer and may contact you. "
	"They will not pass it on to anyone else. You get a link that deletes your answer at any time."
)


class EitSettings(Document):
	"""Evangelizeit settings for the whole site."""

	def validate(self):
		if self.has_value_changed("consent_text"):
			self.consent_version = cint(self.consent_version) + 1


def save_defaults() -> None:
	"""Save the settings once, so that each field has its default (a Single that was never saved has none).

	The consent text is English here, and the guest page translates it while nobody has changed it.
	"""
	settings = frappe.get_doc("Eit Settings")
	if frappe.db.get_singles_dict("Eit Settings") and settings.consent_text:
		return

	settings.consent_text = settings.consent_text or CONSENT_TEXT
	settings.save(ignore_permissions=True)
