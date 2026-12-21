# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""A people provider for tests: it answers interface 1 as churchit would through ibt_people_provider.

Its answers come from module state. use_fake_provider(**state) resets the state and points the hooks at
this module for one block (connections_api.md 6.1).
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
CARDS: dict[str, dict] = {}
PUSHES: list[tuple[str, str, str, str]] = []
REFUSE: str | None = None


def receive_contact(contact: dict) -> dict:
	"""A Test Card for the contact, TC-0001 upward. The same reference gives the same card."""
	if REFUSE:
		raise frappe.ValidationError(REFUSE)

	if not contact.get("is_adult"):
		raise frappe.ValidationError(
			"The test people app takes a contact only from someone who is 18 or older."
		)

	reference = contact.get("reference")
	name = next((name for name, card in CARDS.items() if card["contact"].get("reference") == reference), None)
	if not name:
		name = f"TC-{len(CARDS) + 1:04d}"
		CARDS[name] = {"contact": dict(contact), "status": "waiting", "withdrawn": False}

	return {"doctype": CARD, "name": name}


def get_contact_status(doctype: str, name: str) -> str:
	card = CARDS.get(name)
	return card["status"] if card else "gone"


def withdraw_contact(doctype: str, name: str) -> None:
	"""A waiting card goes; a done card keeps only that the friend withdrew."""
	card = CARDS.get(name)
	if card and card["status"] == "waiting":
		card["status"] = "gone"
	elif card and card["status"] == "done":
		card["withdrawn"] = True


def send_push(user: str, title: str, body: str, url: str) -> bool:
	PUSHES.append((user, title, body, url))
	return True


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


def process(name: str) -> None:
	CARDS[name]["status"] = "done"


def remove(name: str) -> None:
	CARDS[name]["status"] = "gone"


def reset(
	ages: dict | None = None,
	member_churches: dict | None = None,
	leader_churches: dict | None = None,
	churches: list[dict] | None = None,
	contact_lines: dict | None = None,
	refuse: str | None = None,
) -> None:
	"""Clear all state, then set the given keys."""
	global REFUSE
	for state in (AGES, MEMBER_CHURCHES, LEADER_CHURCHES, CONTACT_LINES, CARDS):
		state.clear()

	PUSHES.clear()
	AGES.update(ages or {})
	MEMBER_CHURCHES.update(member_churches or {})
	LEADER_CHURCHES.update(leader_churches or {})
	CHURCHES[:] = [dict(church) for church in (DEFAULT_CHURCHES if churches is None else churches)]
	CONTACT_LINES.update(contact_lines or {})
	REFUSE = refuse


@contextmanager
def use_fake_provider(**state):
	"""reset(**state), then the ibt_people_provider and ibt_palette_style hooks point at this module for the block."""
	reset(**state)
	hooks = {"ibt_people_provider": [__name__], "ibt_palette_style": [f"{__name__}.get_palette_style"]}
	with patch_hooks(hooks):
		yield sys.modules[__name__]
