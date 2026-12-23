# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""What the app shows about the connections: for the boot, and as the answer of each change."""

from collections import defaultdict

import frappe
from frappe.utils import get_datetime_str

from evangelizeit import connections
from evangelizeit.roles import is_leader


def get_connection_states() -> dict:
	"""For the boot: each connection, whether its app is on the site, whether it is on, and its name.

	people also holds the state of the church website. The boot never holds a site key, a member key, a
	site id or a token.
	"""
	settings = frappe.get_cached_doc("Eit Settings")
	states = {}
	for name, connection in connections.CONNECTIONS.items():
		available = connections.is_available(name)
		title = (
			connections.get_people_provider().TITLE if name == "people" and available else connection.title
		)
		states[name] = {
			"available": available,
			"connected": available and bool(settings.get(connection.switch)),
			"title": title,
			"learn_more": connection.learn_more,
		}

	states["people"].update(get_church_site_states(settings))
	return states


def get_church_site_states(settings) -> dict:
	"""The church website keys of the people connection, for the session user."""
	return {
		"switch_on": bool(settings.connect_people),
		"other_sites": connections.get_people_provider() is None,
		"site_church": get_site_church_state(settings.site_church),
		"church_link": get_church_link_state(frappe.session.user),
		"sites": get_site_states() if is_leader() else [],
	}


def get_site_church_state(church: str | None) -> dict | None:
	parts = connections.split_id(church)
	if not parts:
		return None

	return {"church": church, "title": connections.get_church_title(church), "host": parts[0]}


def get_church_link_state(user: str) -> dict | None:
	"""The member's own Waiting or Linked link, with no member key."""
	link = frappe.db.get_value(
		connections.LINK,
		{"user": user, "status": ("in", (connections.WAITING, connections.LINKED))},
		["site", "church", "status"],
		as_dict=True,
	)
	if not link:
		return None

	return {
		"host": link.site,
		"site_title": frappe.db.get_value(connections.SITE, link.site, "title") or link.site,
		"church": link.church or None,
		"church_title": connections.get_church_title(link.church),
		"status": link.status,
	}


def get_site_states() -> list[dict]:
	"""Every church website, for leaders: its status, its listed churches and its last problem (a code)."""
	churches = defaultdict(list)
	for row in connections.get_listed_rows():
		churches[row.parent].append({"church": f"{row.parent}/{row.church_id}", "title": row.title})

	sites = frappe.get_all(
		connections.SITE, fields=["name", "title", "status", "last_error", "checked_at"], order_by="name asc"
	)
	return [
		{
			"host": site.name,
			"title": site.title or site.name,
			"status": site.status,
			"churches": churches[site.name],
			"last_error": site.last_error or "",
			"checked_at": get_datetime_str(site.checked_at) if site.checked_at else None,
		}
		for site in sites
	]
