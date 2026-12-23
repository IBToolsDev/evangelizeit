# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""A people provider for tests: it answers interface 1 as churchit would through ibt_people_provider.

Its answers come from module state. use_fake_provider(**state) resets the state and points the hooks at
this module for one block.
"""

import sys
from contextlib import contextmanager

import frappe
from frappe.tests.classes.context_managers import patch_hooks

TITLE = "Test People App"
INTERFACE = 1
CARD = "Test Card"
DEFAULT_CHURCHES = ({"name": "TEST-01", "title": "Test Church"}, {"name": "TEST-02", "title": "Test North"})

AGES: dict[str, str | None] = {}
MEMBER_CHURCHES: dict[str, str | None] = {}
LEADER_CHURCHES: dict[str, list[str] | None] = {}
CHURCHES: list[dict] = [dict(church) for church in DEFAULT_CHURCHES]
CONTACT_LINES: dict[str, str] = {}
# By reference. A record that was taken back stays, with the status "gone" and no contact.
RECORDS: dict[str, dict] = {}
PUSHES: list[tuple[str, str, str, str]] = []
ADULT_AGE = 18
REFUSE: str | None = None


def receive_contact(contact: dict) -> dict:
	"""The same reference makes no second record."""
	if REFUSE:
		raise frappe.ValidationError(REFUSE)

	new = {"name": f"TC-{len(RECORDS) + 1:04d}", "contact": dict(contact), "status": "waiting"}
	return {"doctype": CARD, "name": RECORDS.setdefault(contact["reference"], new)["name"]}


def get_contact_status(reference: str) -> str:
	return RECORDS[reference]["status"] if reference in RECORDS else "unknown"


def withdraw_contact(reference: str) -> None:
	if reference in RECORDS:
		RECORDS[reference].update({"contact": None, "status": "gone"})


def send_push(user: str, title: str, body: str, url: str) -> bool:
	PUSHES.append((user, title, body, url))
	return True


def get_adult_age() -> int:
	return ADULT_AGE


def get_age_status(user: str) -> str | None:
	return AGES.get(user)


def get_member_church(user: str) -> str | None:
	return MEMBER_CHURCHES.get(user)


def get_leader_churches(user: str) -> list[str] | None:
	return LEADER_CHURCHES.get(user)


def get_churches() -> list[dict]:
	return [dict(church) for church in CHURCHES]


def get_contact_line(church: str | None) -> str | None:
	return CONTACT_LINES.get(church)


def get_palette_style() -> str:
	return "<style>:root { --test-palette: 1; }</style>"


def get_nearby_churches(latitude: float, longitude: float, limit: int = 5) -> list[dict]:
	return [{"name": "test-church", "title": "Test Church", "distance_km": 1.5}][:limit]


def process(reference: str) -> None:
	RECORDS[reference]["status"] = "done"


def remove(reference: str) -> None:
	RECORDS[reference]["status"] = "gone"


def reset(
	ages: dict | None = None,
	member_churches: dict | None = None,
	leader_churches: dict | None = None,
	churches: list[dict] | None = None,
	contact_lines: dict | None = None,
	adult_age: int = 18,
	refuse: str | None = None,
) -> None:
	"""Clear all state, then set the given keys."""
	global ADULT_AGE, REFUSE
	for state in (AGES, MEMBER_CHURCHES, LEADER_CHURCHES, CONTACT_LINES, RECORDS):
		state.clear()

	PUSHES.clear()
	AGES.update(ages or {})
	MEMBER_CHURCHES.update(member_churches or {})
	LEADER_CHURCHES.update(leader_churches or {})
	CHURCHES[:] = [dict(church) for church in (DEFAULT_CHURCHES if churches is None else churches)]
	CONTACT_LINES.update(contact_lines or {})
	ADULT_AGE = adult_age
	REFUSE = refuse


@contextmanager
def use_fake_provider(**state):
	"""reset(**state), then the ibt_people_provider and ibt_palette_style hooks point at this module for the block."""
	reset(**state)
	hooks = {"ibt_people_provider": [__name__], "ibt_palette_style": [f"{__name__}.get_palette_style"]}
	with patch_hooks(hooks):
		yield sys.modules[__name__]
