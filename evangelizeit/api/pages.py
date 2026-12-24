# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The Share tab: the pages that members present and send, and the answers to their links."""

import frappe
from frappe import _
from frappe.query_builder.functions import Count
from frappe.utils import add_days, now_datetime

from evangelizeit import connections, sharing
from evangelizeit.api.boot import get_verse_translation
from evangelizeit.contact import ON_THE_PAGE
from evangelizeit.evangelizeit.doctype.eit_page.eit_page import (
	COVER_ARTS,
	DEFAULT_ART,
	get_church_title,
	get_family,
	get_language_name,
	pick_variant,
	render_text,
)
from evangelizeit.evangelizeit.doctype.eit_response.eit_response import get_status_word

LIST_FIELDS = (
	"name",
	"variant_of",
	"title",
	"kind",
	"audience",
	"language",
	"translation",
	"summary",
	"cover",
	"author",
	"first_published",
	"reading_minutes",
	"order_url",
)
# An answer leaves Today this many days after it was closed.
CLOSED_ANSWER_DAYS = 7


@frappe.whitelist(methods=["GET"])
def get_share_tab() -> dict:
	"""Everything that the Share tab lists. The app keeps a copy for use with no signal."""
	user = frappe.session.user
	church = connections.get_member_church(user)
	return {
		"church": {
			"name": get_church_title(church),
			"contact_line": connections.get_contact_line(church) or "",
		},
		"pages": get_pages(user),
		"answers": get_answers(user),
	}


def get_pages(user: str) -> list[dict]:
	"""One entry for each family of published pages, in the member's language and the site's Bible text."""
	families = {}
	for row in frappe.get_all(
		"Eit Page", filters={"is_published": 1}, fields=LIST_FIELDS, order_by="creation asc"
	):
		families.setdefault(row.variant_of or row.name, []).append(row)

	replies = get_reply_counts(user)
	sent = set(
		frappe.get_all("Eit Log", {"owner": user, "kind": "Sent a page", "page": ("is", "set")}, pluck="page")
	)
	pages = []
	for base_name, rows in families.items():
		page = pick_variant(rows, frappe.local.lang or "en", get_verse_translation())
		# The link names the family, and a print takes the text that the tab shows.
		page.variant = page.name
		page.name = base_name
		page.image = page.cover or ""
		page.cover = COVER_ARTS.get(page.kind, DEFAULT_ART)
		page.reply_count = replies.get(base_name, 0)
		page.is_shared = base_name in sent or page.reply_count > 0
		del page["variant_of"]
		pages.append(page)

	return pages


def get_reply_counts(user: str) -> dict[str, int]:
	reply = frappe.qb.DocType("Eit Response")
	return dict(
		frappe.qb.from_(reply)
		.select(reply.page, Count(reply.name))
		.where((reply.shared_by == user) & reply.page.isnotnull())
		.groupby(reply.page)
		.run()
	)


def get_answers(user: str) -> list[dict]:
	"""The replies to the member's links: a page and a status word, never the friend.

	The rows are read past the permissions on purpose, because the member may not read the reply itself.
	"""
	rows = frappe.get_all(
		"Eit Response",
		filters={"shared_by": user, "consent_method": ON_THE_PAGE},
		or_filters=[
			["closed_at", "is", "not set"],
			["closed_at", ">", add_days(now_datetime(), -CLOSED_ANSWER_DAYS)],
		],
		fields=["name", "page.title as page_title", "status", "hand_over", "outcome", "creation"],
		order_by="creation desc",
		limit=50,
	)
	return [
		{
			"name": row.name,
			"page_title": row.page_title or _("your link to the church"),
			"status": get_status_word(row),
			"creation": str(row.creation),
		}
		for row in rows
		if row.outcome != "Withdrawn"
	]


@frappe.whitelist(methods=["GET"])
def get_page(name: str) -> dict:
	"""One page with its steps in each language, to present with no signal."""
	rows = get_family(name)
	if not rows:
		frappe.throw(_("This page is no longer shared."), frappe.DoesNotExistError)

	user = frappe.session.user
	sharer_name = sharing.get_sharer_name(user)
	church = connections.get_member_church(user)
	church_title, adult_age = get_church_title(church), connections.get_adult_age(church)
	by_language = {}
	for row in rows:
		by_language.setdefault(row.language or "en", []).append(row)

	languages = []
	for language, variants in by_language.items():
		doc = frappe.get_doc("Eit Page", pick_variant(variants, language, get_verse_translation()).name)
		languages.append(
			{
				"language": language,
				"label": get_language_name(language),
				"title": doc.title,
				"asks_for_reply": bool(doc.asks_for_reply),
				"steps": [get_step(step) for step in doc.steps],
				"words": sharing.get_words(language, adult_age, sharer_name, church_title),
			}
		)

	first = pick_variant(rows, frappe.local.lang or "en", get_verse_translation())
	return {
		"name": first.variant_of or first.name,
		"language": first.language or "en",
		"languages": languages,
	}


def get_step(step) -> dict:
	"""One step, with its Markdown as safe HTML."""
	return {
		"heading": step.heading or "",
		"reference": step.reference or "",
		"verse_text": step.verse_text or "",
		"body": render_text(step.body),
		"question": step.question or "",
		"link_url": step.link_url or "",
		"color": step.color or "",
	}
