# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Other IBTools apps, and the one way from EvangelizeIT to a church (AGENTS.md, "Connections").

An app on the same site is found only through its ibt_* hook. A church website on another site is an
Eit Church Site, and only evangelizeit.church_sites calls it. Other modules call only this module.

EvangelizeIT works with no other app. Data moves to a church only while a leader has a switch on in Eit
Settings. A lookup that only protects or decorates (the age, the church of a member, the palette)
answers whenever its source exists, connected or not.

A church id or a record name is opaque text: empty (no church), "CHR-01" (the people provider of this
site) or "<host>/CHR-01" (a church website). Only this module reads its parts.
"""

from collections import defaultdict
from typing import NamedTuple

import frappe
from frappe import _
from frappe.utils import cint

from evangelizeit import member
from evangelizeit.church_sites import client
from evangelizeit.church_sites.errors import ChurchError, get_error
from evangelizeit.contact import check_contact
from evangelizeit.roles import SYSTEM_MANAGER

PEOPLE_INTERFACE = 1

SITE = "Eit Church Site"
SITE_CHURCH = "Eit Church Site Church"
LINK = "Eit Church Link"
# Eit Church Site.status. WAITING is also a status of Eit Church Link.
REGISTERED = "Registered"
WAITING = "Waiting"
CONNECTED = "Connected"
STOPPED_BY_THE_CHURCH = "Stopped by the church"
STOPPED_HERE = "Stopped here"
NOT_APPROVED = "Not approved"
REMOVED_BY_THE_CHURCH = "Removed by the church"
# Eit Church Link.status
LINKED = "Linked"
UNLINKING = "Unlinking"

CONTACT_STATUSES = ("waiting", "done", "gone")
GONE = "gone"
STATUS_BATCH = 100


class Connection(NamedTuple):
	switch: str
	hook: str
	title: str
	learn_more: str


CONNECTIONS = {
	"people": Connection("connect_people", "ibt_people_provider", "Churchit", "https://churchit.app"),
	"outreach": Connection(
		"connect_outreach", "ibt_outreach_page", "MissionsIT", "https://github.com/IBToolsDev/missionsit"
	),
	"church_finder": Connection(
		"connect_church_finder", "ibt_church_finder", "MissionsIT", "https://github.com/IBToolsDev/missionsit"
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


def get_listed_rows() -> list:
	"""This site's copies of the churches that the church websites list, in their order."""
	return frappe.get_all(
		SITE_CHURCH,
		filters={"parenttype": SITE, "is_listed": 1},
		fields=["parent", "church_id", "title"],
		order_by="parent asc, idx asc",
	)


def set_connection(name: str, connected: bool) -> None:
	"""Turn a connection on or off. Refused when its app is not on the site. People also turns on for a church website."""
	if name not in CONNECTIONS:
		frappe.throw(_("There is no connection named {0}.").format(name))

	if not (is_available(name) or (name == "people" and has_church_sites())):
		frappe.throw(_("{0} is not on this site.").format(CONNECTIONS[name].title))

	settings = frappe.get_doc("Eit Settings")
	settings.set(CONNECTIONS[name].switch, int(connected))
	settings.save()


def has_church_sites() -> bool:
	return bool(frappe.db.count(SITE))


def get_age_status(user: str) -> str | None:
	"""The age of a member: "adult" (from the adult age of the church), "minor" or None for unknown. The app
	never asks, so unknown counts as an adult.

	The people provider answers when it is on the site, connected or not, because the age is a safety
	rule. Else the church website of the member's Linked link answers. When neither knows, what a church
	website said before its link ended counts.
	"""
	provider = get_people_provider()
	status = provider.get_age_status(user) if provider else get_linked_value(user, "age_status")
	return status or member.get_value(user, member.AGE)


def get_adult_age(church: str | None) -> int:
	"""The age from which this church counts someone as an adult: the Adult Age in its People Settings."""
	parts = split_id(church)
	if parts:
		age = frappe.db.get_value(SITE, parts[0], "adult_age")
	else:
		provider = get_people_provider()
		age = provider.get_adult_age() if provider else None

	return cint(age) or member.DEFAULT_ADULT_AGE


def get_member_church(user: str | None) -> str | None:
	"""The church id of a member: the provider's answer, else the church of the Linked link, else the site church.

	user None (a reply with no sharer) gives None with a provider, else the site church. The switch does
	not change the answer.
	"""
	provider = get_people_provider()
	if provider:
		return provider.get_member_church(user) if user else None

	return get_linked_value(user, "church") or get_site_church()


def get_leader_churches(user: str) -> list[str] | None:
	"""The church ids whose replies the leader may see; None means every church. It does not check the role.

	A site that knows one church or none counts every row of every church website, listed or not (V3).
	"""
	if SYSTEM_MANAGER in frappe.get_roles(user):
		return None

	provider = get_people_provider()
	if provider:
		return provider.get_leader_churches(user)

	if frappe.db.count(SITE_CHURCH, {"parenttype": SITE}) <= 1:
		return None

	return frappe.parse_json(get_linked_value(user, "leader_churches") or "[]")


def get_linked_value(user: str | None, fieldname: str):
	"""A fact of the member's Linked church website link, or None."""
	if not user:
		return None

	return frappe.db.get_value(LINK, {"user": user, "status": LINKED}, fieldname)


def get_site_church() -> str | None:
	return frappe.db.get_single_value("Eit Settings", "site_church") or None


def get_churches(user: str | None = None) -> list[dict]:
	"""[{"church", "title", "site"}]: the provider's churches (site None), else the listed churches of every
	Connected church website (site is its host). With a user, only the churches of get_leader_churches(user).
	"""
	provider = get_people_provider()
	if provider:
		churches = [
			{"church": row["name"], "title": row["title"], "site": None} for row in provider.get_churches()
		]
	else:
		connected = set(frappe.get_all(SITE, filters={"status": CONNECTED}, pluck="name"))
		churches = [
			{"church": f"{row.parent}/{row.church_id}", "title": row.title, "site": row.parent}
			for row in get_listed_rows()
			if row.parent in connected
		]

	allowed = get_leader_churches(user) if user else None
	if allowed is None:
		return churches

	return [church for church in churches if church["church"] in allowed]


def get_church_title(church: str | None) -> str | None:
	"""The title of a church id: this site's copy for a church website (in any status, listed or not), else
	the provider's. None for no church or an unknown id.
	"""
	if split_id(church):
		return get_church_copy(church, "title")

	provider = get_people_provider()
	if not (church and provider):
		return None

	return next((row["title"] for row in provider.get_churches() if row["name"] == church), None)


def get_contact_line(church: str | None) -> str | None:
	"""The public contact line of a church, else Eit Settings.contact_line, else None.

	It never calls another site, so a guest page can call it. Escape the value in a template.
	"""
	if split_id(church):
		line = get_church_copy(church, "contact_line")
	else:
		provider = get_people_provider()
		line = provider.get_contact_line(church or None) if provider else None

	return line or frappe.db.get_single_value("Eit Settings", "contact_line") or None


def get_church_copy(church: str, fieldname: str) -> str | None:
	"""A field of this site's copy of a church of a church website."""
	host, church_id = split_id(church)
	filters = {"parenttype": SITE, "parent": host, "church_id": church_id}
	return frappe.db.get_value(SITE_CHURCH, filters, fieldname) or None


def can_hand_over(church: str | None) -> bool:
	"""A reply of this church can go to a church now: the switch is on, and a Connected church website lists
	the church, or the id has no host and a provider is on the site. Ask again when the reply closes.
	"""
	if not frappe.db.get_single_value("Eit Settings", "connect_people"):
		return False

	if split_id(church):
		return is_listed_church(church)

	return get_people_provider() is not None


def is_listed_church(church: str | None) -> bool:
	"""The id names a church that a Connected church website lists."""
	parts = split_id(church)
	if not parts:
		return False

	host, church_id = parts
	filters = {"parenttype": SITE, "parent": host, "church_id": church_id, "is_listed": 1}
	return frappe.db.get_value(SITE, host, "status") == CONNECTED and bool(
		frappe.db.exists(SITE_CHURCH, filters)
	)


def send_push(user: str, title: str, body: str, url: str) -> bool:
	"""The provider's push while it is on the site and connected, else False: no push goes to another site."""
	if not is_connected("people"):
		return False

	return bool(get_people_provider().send_push(user, title, body, url))


def split_id(value: str | None) -> tuple[str, str] | None:
	"""(host, id there) of a church id or a record name of another site; None for one of this site."""
	host, separator, remote = (value or "").partition("/")
	return (host, remote) if host and separator and remote else None


def receive_contact(contact: dict) -> dict:
	"""Hand one reply to its church: {"doctype", "name"}, a record of another site named "<host>/<record>".

	The contact check runs first on both paths, and the same reference gives the same record. A church
	website can keep the card even when this raises ChurchUnreachable. Job only: a call can take 20 seconds.
	"""
	check_contact(contact)
	church = contact.get("church") or None
	parts = split_id(church)
	site = get_site(parts[0]) if parts else None
	if not can_hand_over(church):
		raise get_error("not_connected", (site.title or site.name) if site else get_people_title())

	if not site:
		return get_people_provider().receive_contact(contact)

	record = client.receive_contact(site, {**contact, "church": parts[1]})
	return {"doctype": record["doctype"], "name": f"{site.name}/{record['name']}"}


def get_contact_statuses(records: list[tuple[str, str]]) -> dict[str, str]:
	"""{record: "waiting" | "done" | "gone"} for (record_type, record) pairs. Job only.

	The records of another site go in one call for each host and 100 records. A record with no answer this
	time is missing: ask again on the next run. A site problem is noted on the site, never raised.
	"""
	statuses = {}
	remote = defaultdict(list)
	provider = get_people_provider()
	for record_type, record in records:
		parts = split_id(record)
		if parts:
			remote[parts[0]].append(parts[1])
		else:
			statuses[record] = provider.get_contact_status(record_type, record) if provider else GONE

	for host, names in remote.items():
		statuses.update(get_site_statuses(host, names))

	return statuses


def get_site_statuses(host: str, names: list[str]) -> dict[str, str]:
	"""The statuses of the records of one church website. The first problem stops the calls to it this time."""
	if not frappe.db.exists(SITE, host):
		return {f"{host}/{name}": GONE for name in names}

	site = frappe.get_doc(SITE, host)
	statuses = {}
	for start in range(0, len(names), STATUS_BATCH):
		try:
			answer = client.get_contact_statuses(site, names[start : start + STATUS_BATCH])
		except ChurchError as error:
			frappe.db.set_value(SITE, host, "last_error", error.code, update_modified=False)
			break

		statuses.update({f"{host}/{name}": status for name, status in answer.items()})

	return statuses


def withdraw_contact(record_type: str, record: str) -> None:
	"""Tell the church that the friend withdrew, by the record name, whatever the switch says. Job only.

	Same site: the provider; with no provider the record left with the app. Another site: a signed call
	that the church website takes in every status. Safe to repeat.
	"""
	parts = split_id(record)
	if parts:
		client.withdraw_contact(get_site(parts[0]), name=parts[1])
		return

	provider = get_people_provider()
	if provider:
		provider.withdraw_contact(record_type, record)


def withdraw_contact_by_reference(church: str | None, reference: str) -> None:
	"""Withdraw the card of a reply whose hand-over got no answer, by the reply's reference. Job only.

	Same site or no church: nothing to do, because the provider wrote in the job's own transaction.
	"""
	parts = split_id(church)
	if parts:
		client.withdraw_contact(get_site(parts[0]), reference=reference)


def get_site(host: str):
	"""The Eit Church Site of a host, else ChurchRefused with the code no_church."""
	if not frappe.db.exists(SITE, host):
		raise get_error("no_church", host)

	return frappe.get_doc(SITE, host)


def get_people_title() -> str:
	provider = get_people_provider()
	return provider.TITLE if provider else CONNECTIONS["people"].title


def get_palette_style() -> str:
	"""The <style> with the website palette from the last ibt_palette_style hook, or "" for Frappe UI colors."""
	paths = frappe.get_hooks("ibt_palette_style")
	return frappe.get_attr(paths[-1])() if paths else ""


def get_church_finder():
	"""get_nearby_churches of the last ibt_church_finder hook while connected, else None."""
	if not is_connected("church_finder"):
		return None

	return frappe.get_attr(frappe.get_hooks("ibt_church_finder")[-1])


def get_my_totals(user: str, from_date: str, to_date: str) -> list[dict]:
	"""ibt_outreach_totals: the user's own totals as [{"label", "value"}], [] while connect_outreach is off.

	from_date and to_date are ISO dates, both inclusive. The labels are translated and each value is an int.
	"""
	if not is_connected("outreach"):
		return []

	# Imported here: evangelizeit.numbers imports this module.
	from evangelizeit.numbers import get_member_totals

	return get_member_totals(user, from_date, to_date)


def extend_bootinfo(bootinfo) -> None:
	"""The desk's Eit Settings form shows a switch only when its app is on the site, people also for a church website."""
	available = {name: is_available(name) for name in CONNECTIONS}
	available["people"] = available["people"] or has_church_sites()
	bootinfo.evangelizeit_connections = available
