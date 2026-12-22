# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

import json
import math
import re
from pathlib import Path

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cstr, get_url, md_to_html
from frappe.utils.html_utils import sanitize_html
from frappe.utils.print_format_generator import get_qr_code

from evangelizeit import connections, member
from evangelizeit.roles import is_leader, is_page_editor

SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
# The guest links that are not pages: /g/withdraw/<token> (hooks.py) and /g/yes, where a friend says yes
# to contact from the church (www/g.py).
RESERVED_SLUGS = ("withdraw", "yes")
WORDS_A_MINUTE = 200
# A Book or Scripture page has one step for each chapter. The guest page shows one chapter at a time.
BOOK_KINDS = ("Book", "Scripture")
# The art of a page with no cover image: frontend/src/parts/Cover.vue and templates/guest/cover.html.
COVER_ARTS = {"Gospel": "road", "Card": "door", "Tract": "door", "Invite": "church", "Prayer guide": "star"}
DEFAULT_ART = "story"
DEFAULT_PAGE = "romans-road"
READ_RIGHTS = (None, "read", "select", "print")
# The library and the starter pages, one JSON file for each page.
PAGE_FOLDERS = ("library", "setup/pages")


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

		self.check_variant_of()
		self.reading_minutes = self.get_reading_minutes()

	def check_variant_of(self) -> None:
		"""A family has one base page: a variant points to a page that is not a variant."""
		if not self.variant_of:
			return

		if self.variant_of == self.name or frappe.db.get_value("Eit Page", self.variant_of, "variant_of"):
			frappe.throw(_("A page can be a variant only of a page that is not a variant."))

		if frappe.db.exists("Eit Page", {"variant_of": self.name}):
			frappe.throw(_("Other pages are variants of this page, so it cannot be a variant."))

	def get_reading_minutes(self) -> int:
		words = sum(
			len((step.get(fieldname) or "").split())
			for step in self.steps
			for fieldname in ("heading", "verse_text", "body", "question")
		)
		return math.ceil(words / WORDS_A_MINUTE)

	@property
	def base_name(self) -> str:
		"""The base page of the family. Its link opens the variant in the friend's language."""
		return self.variant_of or self.name

	@property
	def is_book(self) -> bool:
		return self.kind in BOOK_KINDS

	@property
	def cover_art(self) -> str:
		return COVER_ARTS.get(self.kind, DEFAULT_ART)

	def get_link(self, key: str | None = None) -> str:
		"""The guest link of the family, with ?k=<key> for a member's personal link."""
		link = get_url(f"/g/{self.base_name}")
		return f"{link}?k={key}" if key else link

	def get_step_html(self, step: Document) -> str:
		"""The text of a step for a print format."""
		return render_text(step.body)

	def get_print_card(self, church_link: bool = False) -> dict:
		"""The link of a printed card or tract and its QR code: the user's personal link, else the church link."""
		user = frappe.session.user
		key = None
		if not church_link and user != "Guest":
			key = member.get_share_key(user)
			if not key:
				key = member.new_share_key(user)
				# A print is a GET, and Frappe rolls a GET back unless it asks for a commit.
				frappe.local.flags.commit = True

		church = connections.get_member_church(None if church_link or user == "Guest" else user)
		link = self.get_link(key)
		return {
			"link": link,
			"short_link": link.split("://", 1)[-1],
			"qr_code": get_qr_code(link),
			"church_title": get_church_title(church),
			"contact_line": connections.get_contact_line(church) or "",
		}


def render_text(text: str | None) -> str:
	"""The HTML of a Markdown field. Page editors write it, so no script passes."""
	return sanitize_html(cstr(md_to_html(text)), always_sanitize=True) if text else ""


def get_church_title(church: str | None) -> str:
	"""The name that a friend reads for the church: its own title, else the ministry name of the site."""
	return (
		connections.get_church_title(church)
		or frappe.db.get_single_value("Eit Settings", "ministry_name")
		or ""
	)


def is_safe_mode(user: str) -> bool:
	"""The member's own safe mode, or safe mode for everyone on the site."""
	return member.get_settings(user)["safe_mode"] or bool(
		frappe.db.get_single_value("Eit Settings", "safe_mode_for_everyone")
	)


def has_permission(doc, ptype=None, user=None) -> bool:
	"""Every signed-in user reads a published page. Leaders read every page. Page editors change pages."""
	user = user or frappe.session.user
	if user == "Guest":
		return False

	if ptype in READ_RIGHTS and (doc.is_published or is_leader(user)):
		return True

	return is_page_editor(user)


def get_permission_query_conditions(user: str | None = None, doctype: str | None = None) -> str:
	"""Leaders list every page. Other signed-in users list the published pages."""
	user = user or frappe.session.user
	if user == "Guest":
		return "1=0"

	return "" if is_leader(user) else "`tabEit Page`.`is_published` = 1"


def get_family(name: str) -> list[frappe._dict]:
	"""The published pages of one family: the base page of `name` and its variants, oldest first."""
	base = frappe.db.get_value("Eit Page", name, "variant_of") or name
	return frappe.get_all(
		"Eit Page",
		filters={"is_published": 1},
		or_filters={"name": base, "variant_of": base},
		fields=["name", "title", "language", "translation", "variant_of"],
		order_by="creation asc",
	)


def pick_variant(rows: list, language: str, translation: str):
	"""The row in the language, else in its parent language, with the site's Bible text, else the base page."""
	parent_language = language.split("-")[0]

	def get_score(row) -> tuple:
		row_language = row.language or "en"
		return (
			row_language == language,
			row_language.split("-")[0] == parent_language,
			row.translation in (None, "", translation),
			not row.variant_of,
		)

	return max(rows, key=get_score, default=None)


def get_language_name(language: str) -> str:
	"""The name of a language in that language, such as Español."""
	return frappe.get_cached_value("Language", language, "language_name") or language


def insert_starter_pages() -> None:
	"""after_install: insert the library and the starter pages as pages that the site owns.

	A page that exists stays as it is. Base pages go first, because variant_of is a Link.
	"""
	pages = [
		json.loads(path.read_text(encoding="utf-8"))
		for folder in PAGE_FOLDERS
		for path in sorted(Path(frappe.get_app_path("evangelizeit", folder)).glob("*.json"))
	]
	pages.sort(key=lambda values: bool(values.get("variant_of")))

	for values in pages:
		if frappe.db.exists("Eit Page", values["name"]):
			continue

		frappe.get_doc(
			{
				"doctype": "Eit Page",
				"is_published": 1,
				"asks_for_reply": int(values.get("audience") != "For members"),
				**values,
			}
		).insert(ignore_permissions=True)

	if not frappe.db.get_single_value("Eit Settings", "default_page"):
		frappe.db.set_single_value("Eit Settings", "default_page", DEFAULT_PAGE)
