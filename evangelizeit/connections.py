# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Other IBTools apps on the same site, found only through their ibt_* hooks (AGENTS.md, "Connections").

EvangelizeIT works with no other app. A connection moves data only when its app is on the site and a
leader turned its switch on in Eit Settings. A lookup that only protects or decorates (the age of a
member, the palette) applies whenever the hook exists.
"""

from typing import NamedTuple

import frappe
from frappe import _

from evangelizeit import member

PEOPLE_INTERFACE = 1


class Connection(NamedTuple):
	switch: str
	hook: str
	title: str
	learn_more: str


CONNECTIONS = {
	"people": Connection("connect_people", "ibt_people_provider", "churchit", "https://churchit.app"),
	"outreach": Connection(
		"connect_outreach", "ibt_outreach_page", "missionsit", "https://github.com/IBToolsDev/missionsit"
	),
	"church_finder": Connection(
		"connect_church_finder", "ibt_church_finder", "missionsit", "https://github.com/IBToolsDev/missionsit"
	),
}


def get_people_provider():
	"""The module of the last ibt_people_provider hook, or None. A provider of another interface counts as none."""
	paths = frappe.get_hooks("ibt_people_provider")
	if not paths:
		return None

	provider = frappe.get_module(paths[-1])
	return provider if getattr(provider, "INTERFACE", None) == PEOPLE_INTERFACE else None


def is_available(name: str) -> bool:
	"""The app of this connection is on the site."""
	if name == "people":
		return get_people_provider() is not None

	return bool(frappe.get_hooks(CONNECTIONS[name].hook))


def is_connected(name: str) -> bool:
	"""The app is on the site and a leader turned the switch on: only then can data go to it."""
	switch = CONNECTIONS[name].switch
	return is_available(name) and bool(frappe.db.get_single_value("Eit Settings", switch))


def get_connection_states() -> dict:
	"""For the boot: each connection, whether its app is on the site, whether it is on, and its name."""
	settings = frappe.get_cached_doc("Eit Settings")
	states = {}
	for name, connection in CONNECTIONS.items():
		available = is_available(name)
		title = get_people_provider().TITLE if name == "people" and available else connection.title
		states[name] = {
			"available": available,
			"connected": available and bool(settings.get(connection.switch)),
			"title": title,
			"learn_more": connection.learn_more,
		}

	return states


def set_connection(name: str, connected: bool) -> None:
	"""Turn a connection on or off. Refused when its app is not on the site."""
	if name not in CONNECTIONS:
		frappe.throw(_("There is no connection named {0}.").format(name))

	if not is_available(name):
		frappe.throw(_("{0} is not on this site.").format(CONNECTIONS[name].title))

	settings = frappe.get_doc("Eit Settings")
	settings.set(CONNECTIONS[name].switch, int(connected))
	settings.save()


def get_age_status(user: str) -> str | None:
	"""The age of a member: "adult", "minor" or None for unknown.

	The people provider answers when it is on the site, connected or not, because the age is a safety
	rule. When it does not know, the member's own answer on the Start screen counts.
	"""
	provider = get_people_provider()
	status = provider.get_age_status(user) if provider else None
	return status or member.get_age_answer(user)


def get_palette_style() -> str:
	"""The <style> with the website palette from the last ibt_palette_style hook, or "" for Frappe UI colours."""
	paths = frappe.get_hooks("ibt_palette_style")
	return frappe.get_attr(paths[-1])() if paths else ""


def get_church_finder():
	"""get_nearby_churches of the last ibt_church_finder hook while connected, else None."""
	if not is_connected("church_finder"):
		return None

	return frappe.get_attr(frappe.get_hooks("ibt_church_finder")[-1])


def get_my_totals(user: str, from_date: str, to_date: str) -> list[dict]:
	"""ibt_outreach_totals: the user's own totals as [{"label", "value"}], [] while connect_outreach is off.

	P5 fills it.
	"""
	return []


def extend_bootinfo(bootinfo) -> None:
	"""The desk's Eit Settings form shows a switch only when its app is on the site."""
	bootinfo.evangelizeit_connections = {name: is_available(name) for name in CONNECTIONS}
