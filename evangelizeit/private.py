# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Private records: Eit Friend and Eit Log are read by their owner only (AGENTS.md, "Private records").

Frappe gives a record to more people than its owner in many ways: permission rows, shares,
assignments, comments, tags, notifications, webhooks, automations, saved reports, copies, live list
updates and the Deleted Document. This module closes each of them for the private doctypes.
"""

import frappe
from frappe import _
from frappe.model import default_fields, optional_fields
from frappe.model.document import Document

PRIVATE_DOCTYPES = ("Eit Friend", "Eit Log")

# The field that names the target doctype, for each doctype that can point to, show, copy or send
# records. A saved Report runs as any user that an Auto Email Report names, so it is refused too.
# Customize Form makes Property Setters and Custom Fields: one could turn on versions or global
# search, or add a field that the privacy rules do not cover.
REFERENCE_FIELDS = {
	"Assignment Rule": "document_type",
	"Automation Flow": "document_type",
	"Comment": "reference_doctype",
	"Communication": "reference_doctype",
	"Custom Field": "dt",
	"DuckDB Sync": "doc_type",
	"File": "attached_to_doctype",
	"Flow Knowledge Source": "reference_doctype",
	"Milestone Tracker": "document_type",
	"Notification": "document_type",
	"Property Setter": "doc_type",
	"Report": "ref_doctype",
	"Tag Link": "document_type",
	"ToDo": "reference_type",
	"Webhook": "webhook_doctype",
}


class PrivateRecordError(frappe.ValidationError):
	pass


class PrivateDocument(Document):
	"""The base class of the private doctypes."""

	no_feed_on_delete = True

	def check_if_latest(self):
		"""Forget the form first. When a save fails, Frappe writes the form that came with it into the Error
		Log. Every save begins here, and Frappe's own part can fail while it waits for the row."""
		frappe.local.form_dict.clear()
		super().check_if_latest()

	def notify_update(self):
		"""Send no realtime event: Frappe sends each list update, with the record and its user, to every desk."""

	def validate_share(self, docshare):
		"""Refuse every share, also the share that an assignment makes."""
		frappe.throw(
			_("{0} records are private, so they cannot be shared.").format(_(self.doctype)),
			PrivateRecordError,
		)

	def after_delete(self):
		"""Blank every field, so that the Deleted Document that Frappe writes next holds no text."""
		for fieldname in self.meta.get_valid_columns():
			if fieldname not in default_fields:
				self.set(fieldname, None)

		for fieldname in optional_fields:
			self.set(fieldname, None)


def has_permission(doc, ptype=None, user=None) -> bool:
	"""Only the owner, whatever a permission row gives."""
	user = user or frappe.session.user
	return user == "Administrator" or doc.owner == user


def get_permission_query_conditions(user: str | None = None, doctype: str | None = None) -> str:
	"""Only the owner's rows in every list, whatever a permission row gives."""
	user = user or frappe.session.user
	if user == "Administrator":
		return ""

	return f"`tab{doctype}`.`owner` = {frappe.db.escape(user)}"


def refuse_private_reference(doc, method=None) -> None:
	"""Refuse a record that points to a private doctype, so that nothing shows, copies or sends its rows."""
	target = doc.get(REFERENCE_FIELDS[doc.doctype])
	if target in PRIVATE_DOCTYPES:
		frappe.throw(
			_("{0} records are private, so {1} records cannot use them.").format(_(target), _(doc.doctype)),
			PrivateRecordError,
		)


def delete_user_records(user, method=None) -> None:
	"""Delete the private rows of a user who is deleted. No Deleted Document keeps a copy."""
	for doctype in PRIVATE_DOCTYPES:
		frappe.db.delete(doctype, {"owner": user.name})
