# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""What a friend reads around a page: who shared it, the church, and the words of the reply form.

The guest page (www/g.py) and Present in the member app use the same words, in the language of the page.
"""

import frappe
from frappe import _

from evangelizeit import connections, member
from evangelizeit.evangelizeit.doctype.eit_page.eit_page import is_safe_mode

# The picture of each answer, in the order that the form shows them.
WANT_ICONS = {
	"trusted": "sparkles",
	"question": "help",
	"pray": "heart",
	"visit": "house",
}


def get_sharer(key: str | None) -> str | None:
	"""The member whose personal links carry this key. An old or unknown key has no sharer."""
	if not key:
		return None

	user = frappe.db.get_value("DefaultValue", {"defkey": member.SHARE_KEY, "defvalue": key}, "parent")
	if not user or not frappe.db.get_value("User", user, "enabled") or member.get_share_key(user) != key:
		return None

	return user


def has_name_on_links(user: str) -> bool:
	"""The member's own choice. Until they choose, the name shows unless they are under the adult age."""
	choice = member.get_value(user, member.NAME_ON_LINKS)
	if choice:
		return choice == "1"

	return connections.get_age_status(user) != member.MINOR


def get_sharer_name(user: str | None) -> str:
	"""The member's first name, or "" when the member keeps it off links or uses safe mode. Some sign-in
	services give the address as the name, and a friend never reads that."""
	if not user or is_safe_mode(user) or not has_name_on_links(user):
		return ""

	name = frappe.db.get_value("User", user, "first_name") or ""
	return "" if "@" in name else name


def get_consent(language: str) -> str:
	"""The consent text that the reply form shows, in the friend's language."""
	return _(frappe.db.get_single_value("Eit Settings", "consent_text") or "", lang=language)


def get_consent_wording(language: str) -> str:
	"""What a reply keeps of the consent: the text as the friend saw it, and its version."""
	version = frappe.db.get_single_value("Eit Settings", "consent_version")
	return f"{get_consent(language)} [{language}, {version}]"


def get_words(language: str, adult_age: int, sharer_name: str = "", church_title: str = "") -> dict:
	"""The words around a page and in its reply form."""
	return {
		"ask": _("Would you like to tell us?", lang=language),
		"hint": _("Choose any that fit.", lang=language),
		"options": {
			"trusted": _("I trusted Christ", lang=language),
			"question": _("I have a question", lang=language),
			"pray": _("Please pray for me", lang=language),
			"visit": _("Please visit me", lang=language),
		},
		"name": _("First name", lang=language),
		"contact": _("Phone or email", lang=language),
		"contact_hint": _("So that we can answer you", lang=language),
		"check_contact": _("Please check the phone number or the email address.", lang=language),
		"address": _("Where can we visit you?", lang=language),
		"address_hint": _("Your address, or a place to meet", lang=language),
		"message": _("Anything you want to say (optional)", lang=language),
		"minor": _("Under {0}?", lang=language).format(adult_age),
		"minor_hint": _(
			"It's a good idea to talk with a parent or guardian first. You can give their phone number instead of yours. The church will see that you are under {0}.",
			lang=language,
		).format(adult_age),
		"news": _("Also send me news from {0}", lang=language).format(church_title)
		if church_title
		else _("Also send me news from the church", lang=language),
		"consent": get_consent(language),
		"consent_wording": get_consent_wording(language),
		"will_contact": _("{0} will contact you.", lang=language).format(church_title)
		if church_title
		else "",
		"send": _("Send", lang=language),
		"thanks": _("Thank you", lang=language),
		"thanks_to": _("Thank you, {0}.", lang=language),
		"after": _("We have your answer.", lang=language),
		"read_hint": _("While you wait, the Gospel of John is a good place to start reading.", lang=language),
		"read": _("Read John 1", lang=language),
		"keep_link": _(
			"Changed your mind? This link deletes your answer at any time. Keep it.", lang=language
		),
		"keep_shown": _(
			"The person who answers you gives you a link that deletes your answer.", lang=language
		),
		"by": _("Shared by {0}", lang=language).format(sharer_name) if sharer_name else "",
		"next": _("Next", lang=language),
	}
