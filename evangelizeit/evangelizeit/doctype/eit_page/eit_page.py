# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

import math
import re

import frappe
from frappe import _
from frappe.model.document import Document

from evangelizeit.roles import is_leader, is_page_editor

SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
# The guest links that are not pages (hooks.py, website_route_rules).
RESERVED_SLUGS = ("withdraw",)
WORDS_A_MINUTE = 200


class EitPage(Document):
	"""A page that members present and send. Its name is the slug of its guest link /g/<name>."""

	def validate(self):
		if self.is_new() and not SLUG.fullmatch(self.name or ""):
			frappe.throw(
				_(
					"{0} cannot be a page name. Use lower-case letters, digits and hyphens, such as romans-road."
				).format(frappe.bold(self.name))
			)

		if self.is_new() and self.name in RESERVED_SLUGS:
			frappe.throw(
				_("{0} cannot be a page name, because another guest link uses it.").format(
					frappe.bold(self.name)
				)
			)

		self.reading_minutes = self.get_reading_minutes()

	def get_reading_minutes(self) -> int:
		words = sum(
			len((step.get(fieldname) or "").split())
			for step in self.steps
			for fieldname in ("heading", "verse_text", "body", "question")
		)
		return math.ceil(words / WORDS_A_MINUTE)


def has_permission(doc, ptype=None, user=None) -> bool:
	"""Leaders read, page editors change (P2 stub: P2 lets every user read a published page)."""
	if ptype == "read":
		return is_leader(user)

	return is_page_editor(user)


def get_permission_query_conditions(user: str | None = None, doctype: str | None = None) -> str:
	"""Leaders list every page (P2 stub: P2 lists published pages to every user)."""
	return "" if is_leader(user) else "1=0"


def insert_starter_pages() -> None:
	"""after_install: insert the starter pages and the library as pages that the site owns (P2 stub)."""
