# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""What a friend can do on a guest page with no login: reply, withdraw the reply and find a church."""

import hmac
import re
import time
from uuid import UUID

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import cint
from frappe.utils.verified_command import get_signed_params

from evangelizeit import connections, sharing
from evangelizeit.evangelizeit.doctype.eit_page.eit_page import get_family
from evangelizeit.evangelizeit.doctype.eit_response.eit_response import withdraw

HOUR = 60 * 60
REPLIES_AN_HOUR = 10
SEARCHES_AN_HOUR = 20
SECONDS_ON_PAGE = 3
# The form stops at these lengths too (templates/guest/macros.html).
FIRST_NAME_LENGTH = 40
ADDRESS_LENGTH = 300
MESSAGE_LENGTH = 1000
# A web address: a scheme, www., or a host with a path.
LINK = re.compile(r"://|\bwww\.|\b[\w-]+\.[a-z]{2,}/", re.IGNORECASE)


class ReplyRefused(frappe.ValidationError):
	"""The page shows "Please try again later" and the contact line of the church, with no reason."""


def get_opened_mark() -> str:
	"""When the guest page was made, signed, so that a program cannot invent an earlier time."""
	return get_signed_params({"opened": int(time.time())})


def get_seconds_on_page(mark: str) -> int:
	"""Seconds since the page was made, or 0 for a mark that this site did not make."""
	opened = mark.split("&_signature=")[0]
	if not hmac.compare_digest(get_signed_params(opened).encode(), mark.encode()):
		return 0

	return int(time.time()) - cint(opened.removeprefix("opened="))


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=REPLIES_AN_HOUR, seconds=HOUR)
def send_reply(
	reference: str = "",
	token: str = "",
	opened: str = "",
	first_name: str = "",
	wants: list[str] | None = None,
	consent: str = "",
	page: str = "",
	key: str = "",
	language: str = "en",
	contact: str = "",
	address: str = "",
	message: str = "",
	is_adult: bool = True,
	church_news: bool = False,
	homepage: str = "",
) -> dict:
	"""Keep one reply of a friend. The page makes the reference (a UUID), so a double submit makes one reply.
	It also makes the token of the delete link (32 characters, 0 to 9 and a to f). No answer holds the token,
	because the church knows the reference too.

	`homepage` is a honeypot: no person sees the field. A reply with no page comes from /g/yes.

	`consent` is the consent text that the friend saw. A leader can change it while the page is open. Then
	nothing is kept, and {"consent"} is the new text, which the page shows before the friend sends again.

	When a request fails, Frappe writes its form into the Error Log, so this forgets the form first. Each
	argument has a default, because a call that lacks one, as from an older page, would fail before that.
	"""
	frappe.local.form_dict.clear()
	if homepage or get_seconds_on_page(opened) < SECONDS_ON_PAGE:
		frappe.throw(_("Please try again later."), ReplyRefused)

	if LINK.search(f"{first_name} {address} {message}"):
		frappe.throw(_("Please write your message without a web address."))

	check_reference(reference)
	if not consent or not re.fullmatch("[0-9a-f]{32}", token):
		frappe.throw(_("This page has changed. Please load it again, then send your answer."))

	if not frappe.db.exists("Language", language):
		language = ""

	consent_text = sharing.get_consent(language or "en")
	if consent != consent_text:
		return {"consent": consent_text}

	family = get_family(page) if page else []
	if page and not family:
		frappe.throw(_("This page is no longer shared."))

	sharer = sharing.get_sharer(key)
	reply = frappe.get_doc(
		{
			"doctype": "Eit Response",
			"name": reference,
			"withdraw_token": token,
			"first_name": first_name[:FIRST_NAME_LENGTH],
			"contact": contact,
			"address": address[:ADDRESS_LENGTH],
			"message": message[:MESSAGE_LENGTH],
			"wants": "\n".join(wants or []),
			"language": language or None,
			"is_adult": cint(is_adult),
			"church_news": cint(church_news),
			"consent_method": "On the page",
			"consent_wording": sharing.get_consent_wording(language or "en"),
			"source": "Personal link" if sharer else "Church link",
			"page": family[0].variant_of or family[0].name if family else None,
			"shared_by": sharer,
		}
	)
	reply.flags.from_guest_page = True
	keep_once(reply)
	return {}


def check_reference(reference: str) -> None:
	try:
		is_uuid = str(UUID(reference)) == reference
	except ValueError:
		is_uuid = False

	if not is_uuid:
		frappe.throw(_("Please try again later."), ReplyRefused)


def keep_once(reply) -> None:
	try:
		reply.insert(ignore_permissions=True)
	except (frappe.DuplicateEntryError, frappe.QueryDeadlockError):
		# A second submit, which MariaDB 11.6.2 and later call a deadlock. All of it goes back, because the
		# failed insert left a lock on the reply that the first submit still changes.
		frappe.db.rollback()
		if not frappe.db.exists("Eit Response", reply.name):
			raise

		frappe.clear_messages()
		return

	# Before anything is asked. Whatever happens now, the leaders have the reply.
	frappe.db.commit()
	ask_church(reply)


def ask_church(reply) -> None:
	"""The second step of a new reply. The friend sees nothing of a fault here."""
	try:
		reply.ask_church()
		# Refused when somebody changed the reply since, such as the friend who took it back.
		reply.save(ignore_permissions=True)
		if reply.status == "Assigned":
			reply.assign_to_sharer()

		frappe.db.commit()
	except Exception as error:
		frappe.db.rollback()
		frappe.clear_messages()
		connections.log_fault("A new reply", error)


@frappe.whitelist(allow_guest=True, methods=["POST"])
def withdraw_reply(token: str) -> None:
	"""The friend deletes the reply. An unknown token does nothing, because the reply is gone already."""
	if name := get_reply_name(token):
		frappe.db.get_value("Eit Response", name, for_update=True)
		frappe.db.commit()  # withdraw has to come first in a transaction, after the wait for the job.
		withdraw(name)


def get_reply_name(token: str) -> str | None:
	return frappe.db.get_value("Eit Response", {"withdraw_token": token}) if token else None


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=SEARCHES_AN_HOUR, seconds=HOUR)
def get_nearby_churches(latitude: float | None = None, longitude: float | None = None) -> list[dict]:
	"""The nearest churches of the missions app, while it is connected.

	A POST keeps the place out of the web server's log. This forgets the form first, as send_reply does.
	"""
	frappe.local.form_dict.clear()
	if latitude is None or longitude is None:
		frappe.throw(_("Please try again later."))

	try:
		return connections.get_nearby_churches(latitude, longitude)
	except connections.NoAnswer:
		frappe.throw(_("We cannot look for churches now. Please try again later."))
