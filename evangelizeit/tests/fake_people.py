# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""An app that gives people, for tests. use_fake_people() puts it on the site as the app "fakechurch"."""

import re
import sys
from contextlib import contextmanager
from types import SimpleNamespace

import frappe
from frappe.tests.classes.context_managers import patch_hooks
from frappe.utils import nowdate, validate_email_address, validate_phone_number

from evangelizeit import connections
from evangelizeit.tests.people_contract import FUNCTIONS, LATER_FUNCTIONS

APP = "fakechurch"
TITLE = "Fake Church App"
HOOKS = {"ibt_people_provider": [APP], "ibt_palette_style": [f"{APP}.get_palette_style"]}
LIMITS = {
	"source_app": 40,
	"email": 140,
	"how_heard": 140,
	"language": 10,
	"address": 500,
	"message": 2000,
	"consent_wording": 2000,
}
AGES: dict[str, str] = {}
MEMBER_CHURCHES: dict[str, str] = {}
LEADER_CHURCHES: dict[str, list[str]] = {}
# By reference. A record that was taken back stays, with the status "gone" and no contact.
RECORDS: dict[str, dict] = {}
PUSHES: list[tuple[str, str, str, str]] = []


def get_churches() -> list[dict]:
	return [
		{"name": "TEST-01", "title": "Test Church", "is_public": True},
		{"name": "TEST-02", "title": "Test North", "is_public": False},
	]


def get_member_church(user: str) -> str | None:
	return MEMBER_CHURCHES.get(user)


def get_leader_churches(user: str) -> list[str]:
	return LEADER_CHURCHES.get(user, [])


def get_adult_age() -> int:
	return 18


def get_age_status(user: str) -> str | None:
	return AGES.get(user)


def get_contact_line(church: str | None) -> str | None:
	return None if church == "TEST-02" else "Test Church, 555 0100"


def send_push(user: str, title: str, body: str, url: str) -> bool:
	if not frappe.db.exists("User", user):
		return False

	PUSHES.append((user, title, body, url))
	return True


def receive_contact(contact: dict) -> dict:
	"""The same reference makes no second record."""
	if field := get_wrong_field(contact):
		frappe.throw(f"The fake church does not take this {field}.")

	name = f"FC-{len(RECORDS) + 1}"
	record = RECORDS.setdefault(contact["reference"], {"name": name, "status": "waiting", "contact": contact})
	return {"doctype": "Fake Card", "name": record["name"]}


def get_wrong_field(contact: dict) -> str | None:
	too_long = next((field for field, most in LIMITS.items() if len(contact.get(field) or "") > most), None)
	names = " ".join(filter(None, [contact.get("first_name"), contact.get("last_name")]))
	email, phone, method = (contact.get(field) for field in ("email", "phone", "consent_method"))
	churches = {church["name"] for church in get_churches()}
	day, wants = (contact.get("consented_at") or "")[:10], contact.get("wants") or []
	rules = {
		"reference": re.fullmatch("[0-9a-f-]{36}", contact.get("reference") or ""),
		"source_app": contact.get("source_app"),
		"first_name": contact.get("first_name") and len(names) <= 140,
		"email": not email or ("," not in email and validate_email_address(email) == email),
		"phone": not phone or validate_phone_number(phone),
		"wants": type(wants) is list and all(re.fullmatch("[a-z][a-z_]{0,39}", code) for code in wants),
		"church": not contact.get("church") or contact["church"] in churches,
		"is_adult": contact.get("is_adult") in (None, "", 0, 1),
		"church_news": contact.get("church_news") in (None, "", 0, 1),
		"consented_at": re.fullmatch(r"\d{4}-\d\d-\d\d", day) and day <= nowdate(),
		"consent_method": method in ("On the page", "Told a member"),
		"consent_wording": contact.get("consent_wording") or method != "On the page",
	}
	return too_long or next((field for field, is_right in rules.items() if not is_right), None)


def get_contact_status(reference: str) -> str:
	return RECORDS[reference]["status"] if reference in RECORDS else "unknown"


def withdraw_contact(reference: str) -> None:
	if reference in RECORDS:
		RECORDS[reference].update({"status": "gone", "contact": None})


def get_palette_style() -> str:
	return "<style>:root { --test-palette: 1; }</style>"


def get_nearby_churches(latitude: float, longitude: float, limit: int = 5) -> list[dict]:
	return [{"name": "near-01", "title": "Near Church", "distance_km": 1.5}][:limit]


def process(reference: str) -> None:
	"""The job of the church app made its own record."""
	RECORDS[reference]["status"] = "done"


def remove(reference: str) -> None:
	"""The staff of the church removed the individual."""
	RECORDS[reference].update({"status": "gone", "contact": None})


def set_switch(is_on: bool) -> None:
	"""What Eit Settings keeps when a leader says yes to this app, or takes it back."""
	frappe.db.set_single_value(
		"Eit Settings", {"connect_people": int(is_on), "people_app": APP if is_on else None}
	)


@contextmanager
def use_fake_people(
	hooks: dict | None = None,
	connect: bool = False,
	ages: dict | None = None,
	member_churches: dict | None = None,
	leader_churches: dict | None = None,
	**functions,
):
	"""The fake is on the site for the block, with the yes of a leader when *connect* is set. functions
	replace its own, None takes one away. It gives the module that the site sees, so a test can also change it
	inside the block. What it said about ages goes with it."""
	for state, values in (
		(AGES, ages),
		(MEMBER_CHURCHES, member_churches),
		(LEADER_CHURCHES, leader_churches),
		(RECORDS, None),
	):
		state.clear()
		state.update(values or {})

	PUSHES.clear()
	names = [*FUNCTIONS, *LATER_FUNCTIONS, "get_palette_style", "get_nearby_churches"]
	fake = SimpleNamespace(**{name: globals().get(name) for name in names} | functions)
	with use_app(APP, TITLE, fake), patch_hooks(hooks or HOOKS):
		set_switch(connect)
		try:
			yield fake
		finally:
			set_switch(False)
			connections.forget_church()


@contextmanager
def use_app(name: str, title: str, module):
	"""patch.dict(sys.modules) would also throw out each module that the block imports for the first time, and
	Frappe fails later when a controller is there twice."""
	sys.modules.update({name: module, f"{name}.hooks": SimpleNamespace(app_title=title)})
	try:
		yield
	finally:
		del sys.modules[name], sys.modules[f"{name}.hooks"]
