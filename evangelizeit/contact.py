# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The rules that a reply passes before it goes to a church, on this site or on a church website."""

import re
from datetime import datetime, timedelta

from frappe.utils import now_datetime, validate_email_address, validate_phone_number

from evangelizeit.church_sites.errors import get_error

DATA_LENGTH = 140
# The name of an Eit Response: a UUID in its usual form, as the church website checks it.
REFERENCE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE)
WANTS = ("pray", "question", "trusted", "visit")
# An older date breaks when its time zone is taken off.
FIRST_YEAR = 1900
# Two clocks differ, so a church allows this much.
CLOCK_DIFFERENCE = timedelta(minutes=5)
# consent_method
ON_THE_PAGE = "On the page"
TOLD_A_MEMBER = "Told a member"


def check_contact(contact: dict) -> None:
	"""The contact check, with Frappe's own phone and email rules, before both paths.

	Raises ChurchRefused with the code contact. The message names the field, never its value.
	"""
	field = get_invalid_field(contact)
	if field:
		raise get_error("contact", field)


def get_invalid_field(contact: dict) -> str | None:
	"""The first key of a contact that breaks its rule. A missing key counts as null."""
	if not isinstance(contact, dict):
		return "contact"

	unknown = next((str(key) for key in contact if key not in CONTACT_RULES), None)
	if unknown:
		return unknown

	invalid = next((key for key, is_valid in CONTACT_RULES.items() if not is_valid(contact.get(key))), None)
	if invalid:
		return invalid

	last_name = contact.get("last_name")
	if last_name and len(f"{contact['first_name']} {last_name}") > DATA_LENGTH:
		return "last_name"

	if contact["consent_method"] == ON_THE_PAGE and not contact.get("consent_wording"):
		return "consent_wording"

	return None


def is_text(value, max_length: int, min_length: int = 0) -> bool:
	return isinstance(value, str) and min_length <= len(value) <= max_length


def is_optional_text(value, max_length: int) -> bool:
	return value is None or is_text(value, max_length)


def is_email(value) -> bool:
	"""Null, or one plain address: Frappe's own check gives it back unchanged."""
	if value is None or value == "":
		return True

	return is_text(value, DATA_LENGTH) and "," not in value and validate_email_address(value) == value


def is_phone(value) -> bool:
	"""Null, or Frappe's own phone rule. Never throw=True: that message holds the number."""
	if value is None or value == "":
		return True

	return isinstance(value, str) and validate_phone_number(value)


def is_datetime(value) -> bool:
	"""An ISO date and time that is not in the future. get_datetime alone reads "monday" too."""
	try:
		moment = datetime.fromisoformat(value) if isinstance(value, str) else None
	except ValueError:
		return False

	if not moment or moment.year < FIRST_YEAR:
		return False

	now = datetime.now(moment.tzinfo) if moment.tzinfo else now_datetime()
	return moment <= now + CLOCK_DIFFERENCE


CONTACT_RULES = {
	"reference": lambda value: isinstance(value, str) and bool(REFERENCE.fullmatch(value)),
	"source_app": lambda value: is_text(value, 40, 1),
	"first_name": lambda value: is_text(value, DATA_LENGTH, 1),
	"last_name": lambda value: is_optional_text(value, DATA_LENGTH),
	"email": is_email,
	"phone": is_phone,
	"address": lambda value: is_optional_text(value, 500),
	"message": lambda value: is_optional_text(value, 2000),
	"wants": lambda value: isinstance(value, list)
	and len(value) <= 4
	and all(code in WANTS for code in value),
	"how_heard": lambda value: is_optional_text(value, DATA_LENGTH),
	"church": lambda value: is_optional_text(value, DATA_LENGTH),
	"language": lambda value: is_optional_text(value, 10),
	"church_news": lambda value: isinstance(value, bool),
	"consent_method": lambda value: value in (ON_THE_PAGE, TOLD_A_MEMBER),
	"consent_wording": lambda value: is_optional_text(value, 2000),
	"consented_at": is_datetime,
	"is_adult": lambda value: type(value) in (bool, int) and value in (0, 1),
}
