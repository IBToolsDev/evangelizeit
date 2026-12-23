# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""/g/<slug>: a page as a friend sees it, with no login, no app and no tracking.

A presentation shows its steps as cards, a tract shows whole, and a Book or Scripture page shows its
contents, with one chapter at /g/<slug>/<n>. /g/yes asks a friend for a yes to contact from the church.
Frappe's page cache is off: each page carries the time when it was made, which the reply form sends back.
"""

import frappe
from frappe import _
from frappe.utils import cint
from frappe.utils.jinja_globals import is_rtl

from evangelizeit import connections, member, sharing
from evangelizeit.api.boot import get_verse_translation
from evangelizeit.api.guest import get_opened_mark
from evangelizeit.evangelizeit.doctype.eit_page.eit_page import (
	get_church_title,
	get_family,
	get_language_name,
	pick_variant,
	render_text,
)

no_cache = 1

YES = "yes"
JOHN = "gospel-of-john"


def get_context(context):
	slug = frappe.form_dict.slug or ""
	key = frappe.form_dict.k or ""
	sharer = sharing.get_sharer(key)
	church = connections.get_member_church(sharer)
	user = frappe.session.user
	context.update(
		{
			"no_cache": 1,
			"is_private": bool(key),
			"sharer_name": sharing.get_sharer_name(sharer),
			"church_title": get_church_title(church),
			"contact_line": connections.get_contact_line(church),
			"adult_age": connections.get_adult_age(church),
			"is_minor": user != "Guest" and connections.get_age_status(user) == member.MINOR,
			"has_finder": connections.has_church_finder(),
			"palette_style": connections.get_palette_style(),
			"icons": sharing.WANT_ICONS,
			"john_link": None,
		}
	)

	rows = [] if slug == YES else get_family(slug)
	if rows:
		show_page(context, rows, key)
	elif slug == YES:
		show_yes(context, key)
	else:
		show_missing(context)


def set_language(context, language: str) -> None:
	"""The whole page is in one language, also when the friend asked for a language that the page lacks."""
	frappe.local.lang = language
	context.language = language
	context.is_rtl_page = is_rtl()
	context.words = sharing.get_words(language, context.adult_age, context.sharer_name, context.church_title)


def show_missing(context) -> None:
	set_language(context, frappe.local.lang or "en")
	context.update({"view": "missing", "title": _("This page is no longer shared"), "is_private": True})


def show_yes(context, key: str) -> None:
	set_language(context, frappe.local.lang or "en")
	title = (
		_("Would you like someone from {0} to get in touch?").format(context.church_title)
		if context.church_title
		else _("Would you like someone from the church to get in touch?")
	)
	context.update(
		{"view": YES, "title": title, "is_private": True, "settings": get_settings(context, "", key)}
	)


def show_page(context, rows: list, key: str) -> None:
	translation = get_verse_translation()
	row = pick_variant(rows, frappe.local.lang or "en", translation)
	page = frappe.get_doc("Eit Page", row.name)
	set_language(context, page.language or "en")
	part = cint(frappe.form_dict.part)
	if part and not (page.is_book and part <= len(page.steps)):
		show_missing(context)
		return

	context.update(
		{
			"page": page,
			"title": page.title,
			"description": page.summary,
			"part": part,
			"page_link": get_link(page.base_name, key, context.language),
			"links": [],
			"languages": get_languages(rows, page.base_name, key),
			"john_link": get_john_link(context.language, key),
			"settings": get_settings(context, page.base_name, key),
			"reading_time": get_reading_time(page.reading_minutes),
		}
	)
	if page.is_book:
		show_book(context, key)
		return

	context.steps = [get_step(step) for step in page.steps]
	context.view = "text" if page.kind == "Tract" else "cards"
	context.total = len(page.steps) + (1 if page.asks_for_reply else 0)


def show_book(context, key: str) -> None:
	"""The contents, or one chapter: a whole book is too large for a slow phone."""
	page = context.page
	context.links = [
		get_link(f"{page.base_name}/{number}", key, context.language)
		for number in range(1, len(page.steps) + 1)
	]
	if context.part:
		step = page.steps[context.part - 1]
		context.update({"view": "chapter", "step": get_step(step), "title": f"{step.heading}, {page.title}"})
	else:
		context.update({"view": "contents", "steps": page.steps})


def get_step(step) -> frappe._dict:
	return frappe._dict(
		heading=step.heading,
		reference=step.reference,
		verse_text=step.verse_text,
		body=render_text(step.body),
		question=step.question,
		link_url=step.link_url,
		color=step.color,
	)


def get_link(path: str, key: str, language: str) -> str:
	"""A link that keeps the sharer and the language."""
	query = {"k": key, "_lang": language}
	return f"/g/{path}?" + frappe.utils.urlencode({name: value for name, value in query.items() if value})


def get_languages(rows: list, base_name: str, key: str) -> list[dict]:
	languages = dict.fromkeys(row.language or "en" for row in rows)
	return [
		{
			"language": language,
			"label": get_language_name(language),
			"link": get_link(base_name, key, language),
		}
		for language in languages
	]


def get_john_link(language: str, key: str) -> str | None:
	"""John 1, when the site publishes the Gospel of John in the friend's language."""
	if any((row.language or "en") == language for row in get_family(JOHN)):
		return get_link(f"{JOHN}/1", key, language)

	return None


def get_reading_time(minutes: int) -> str:
	if minutes < 60:
		return _("{0} min read").format(max(minutes, 1))

	return _("{0} h {1} min read").format(minutes // 60, minutes % 60)


def get_settings(context, name: str, key: str) -> dict:
	"""What the script of the page needs (templates/guest/page.js)."""
	later = _("Please try again later.")
	return {
		"name": name,
		"key": key,
		"language": context.language,
		"opened": get_opened_mark(),
		"csrf_token": frappe.session.data.csrf_token or "",
		"consent": context.words["consent"],
		"new_consent": _("The text above has changed. Please read it, then send your answer again."),
		"thanks_to": context.words["thanks_to"],
		"later": f"{later} {context.contact_line}" if context.contact_line else later,
		"no_signal": _("No signal. Please try again when you have a signal."),
		"need_name": _("Please give a first name."),
		"need_contact": _("Please give a phone number or an email address, so that we can answer."),
		"copied": _("Copied"),
		"looking": _("Looking for churches near you"),
		"no_place": _("Your phone did not give a place, so we cannot look for churches near you."),
		"no_church": _("We found no church near you."),
	}
