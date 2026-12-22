# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The hourly refresh of the church websites and of the links of members (cross_site.md 4.7).

It never sets the church of this site. Each row is read again and locked after the answer came, and saved
before the next call, so a slow church website holds no row.
"""

from datetime import datetime, timedelta

import frappe
from frappe.utils import now_datetime

from evangelizeit import connections
from evangelizeit.church_sites import client
from evangelizeit.roles import is_leader

MEMBER_BATCH = 100
# A little less than an hour and a day, so that a run that starts some seconds early skips nobody.
LEADER_AGE = timedelta(minutes=50)
MEMBER_AGE = timedelta(hours=23)
UNUSED_AGE = timedelta(days=1)
# Statuses there that stop only when the church website hears that this site stopped.
OPEN_STATUSES = ("Registered", "Waiting", "Approved")


def refresh() -> None:
	"""Hourly, on the long queue: the status of each church website, the ended links and the facts of members."""
	closed = (connections.NOT_APPROVED, connections.REMOVED_BY_THE_CHURCH)
	for host in frappe.get_all(
		connections.SITE, {"status": ("not in", closed), "site_id": ("is", "set")}, pluck="name"
	):
		refresh_site(host)

	send_unlinks()
	for host in frappe.get_all(connections.SITE, {"status": connections.CONNECTED}, pluck="name"):
		refresh_members(host)

	remove_unused_sites()


def refresh_site(host: str) -> None:
	"""Ask one church website for the status of this site and its churches."""
	site = frappe.get_doc(connections.SITE, host)
	answer, code = None, None
	try:
		answer = client.get_connection(site)
		if site.status == connections.STOPPED_HERE and answer["status"] in OPEN_STATUSES:
			answer["status"] = client.disconnect(site)
	except connections.ChurchError as error:
		code = error.code

	current = frappe.get_doc(connections.SITE, host, for_update=True)
	if (current.status, current.site_id) != (site.status, site.site_id):
		commit()  # Somebody stopped it or connected it again during the call. The next run asks again.
		return

	if code:
		current.note_error(code)
	else:
		current.apply_connection(answer)

	if current.status == connections.REMOVED_BY_THE_CHURCH:
		end_links(host)

	commit()


def end_links(host: str) -> None:
	"""The church website removed this site, and the links of its members with it."""
	links = {"site": host, "status": ("in", (connections.WAITING, connections.LINKED))}
	for name in frappe.get_all(connections.LINK, links, pluck="name"):
		frappe.get_doc(connections.LINK, name).unlink()


def send_unlinks() -> None:
	"""Tell the church websites which links ended, then delete these links."""
	for link in frappe.get_all(
		connections.LINK, {"status": connections.UNLINKING}, ["name", "site", "member_key"]
	):
		site = frappe.get_doc(connections.SITE, link.site)
		try:
			if site.status != connections.REMOVED_BY_THE_CHURCH:
				client.unlink_member(site, link.member_key)
		except connections.ChurchError as error:
			if error.code != "UnknownSite":
				continue

		frappe.delete_doc(connections.LINK, link.name, ignore_permissions=True, delete_permanently=True)
		commit()


def refresh_members(host: str, waiting_only: bool = False) -> None:
	"""Ask a Connected church website for the facts of the members whose facts are due."""
	site = frappe.get_doc(connections.SITE, host)
	links = {link.member_key: link.name for link in get_due_links(host, waiting_only)}
	keys = list(links)
	for start in range(0, len(keys), MEMBER_BATCH):
		try:
			members = client.get_members(site, keys[start : start + MEMBER_BATCH])
		except connections.ChurchError as error:
			site.note_error(error.code)
			commit()
			return

		for key, facts in members.items():
			apply_facts(links[key], key, facts)

		commit()


def get_due_links(host: str, waiting_only: bool) -> list:
	"""Waiting links, leaders' links after an hour and other links after a day."""
	statuses = [connections.WAITING] if waiting_only else [connections.WAITING, connections.LINKED]
	links = frappe.get_all(
		connections.LINK,
		{"site": host, "status": ("in", statuses)},
		["name", "user", "member_key", "status", "checked_at"],
	)
	now = now_datetime()
	return [link for link in links if is_due(link, now)]


def is_due(link, now: datetime) -> bool:
	if link.status == connections.WAITING or not link.checked_at:
		return True

	return link.checked_at <= now - (LEADER_AGE if is_leader(link.user) else MEMBER_AGE)


def apply_facts(name: str, member_key: str, facts: dict | None) -> None:
	"""Save the facts of one member. None: the member left the church or the office ended the link."""
	if not frappe.db.exists(connections.LINK, name):
		return

	link = frappe.get_doc(connections.LINK, name, for_update=True)
	if link.member_key != member_key or link.status == connections.UNLINKING:
		return

	if facts is None:
		link.unlink()
	else:
		link.apply_facts(facts)


def remove_unused_sites() -> None:
	"""Delete the church websites that somebody registered at, but never finished to connect."""
	old = {"status": connections.REGISTERED, "creation": ("<", now_datetime() - UNUSED_AGE)}
	for host in frappe.get_all(connections.SITE, old, pluck="name"):
		is_used = frappe.db.exists(connections.LINK, {"site": host}) or frappe.db.exists(
			connections.SITE_CHURCH, {"parenttype": connections.SITE, "parent": host}
		)
		if not is_used:
			frappe.delete_doc(connections.SITE, host, ignore_permissions=True, delete_permanently=True)
			commit()


def commit() -> None:
	"""Keep what is done and let go of the rows before the next call to a church website. A request and a test
	end their own transaction.
	"""
	if not (frappe.request or frappe.in_test):
		frappe.db.commit()  # nosemgrep: frappe-manual-commit (a call can take 20 seconds)
