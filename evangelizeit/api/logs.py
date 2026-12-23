# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The signed-in member's logs: what happened, with a friend or with no one."""

import frappe
from frappe.utils import get_datetime, getdate, now_datetime

from evangelizeit.evangelizeit.doctype.eit_log.eit_log import has_prayer_on

LOG_FIELDS = ("name", "kind", "friend", "page", "note", "occurred_at")


@frappe.whitelist(methods=["POST"])
def add_log(
	name: str = "",
	kind: str = "",
	occurred_at: str | None = None,
	friend: str | None = None,
	page: str | None = None,
	note: str | None = None,
) -> None:
	"""Add a log that a phone made, with its UUID. "I prayed" is a log of kind Prayed.

	It is safe to send again: a log that exists, or a second prayer for a friend on one day, changes
	nothing. A log of a friend who is gone keeps no friend and no note, as the friend's other logs do, and
	a page that is gone leaves no page.

	It forgets the form first, and each argument has a default, as in guest.send_reply.
	"""
	frappe.local.form_dict.clear()
	if frappe.db.exists("Eit Log", name):
		return

	if friend and not frappe.db.exists("Eit Friend", friend):
		friend = note = None
	if page and not frappe.db.exists("Eit Page", page):
		page = None

	occurred_at = get_datetime(occurred_at or now_datetime())
	if kind == "Prayed" and friend and has_prayer_on(frappe.session.user, friend, getdate(occurred_at)):
		return

	frappe.get_doc(
		{
			"doctype": "Eit Log",
			"name": name,
			"kind": kind,
			"occurred_at": occurred_at,
			"friend": friend,
			"page": page,
			"note": note,
		}
	).insert()


@frappe.whitelist(methods=["GET"])
def get_timeline(friend: str) -> list[dict]:
	"""What happened with one of the member's friends, newest first, with the title of each page.

	Prayers are left out: no screen shows how many times a member prayed for a person.
	"""
	logs = get_own_rows(
		"Eit Log", LOG_FIELDS, "occurred_at desc", {"friend": friend, "kind": ("!=", "Prayed")}
	)
	pages = {log.page for log in logs if log.page}
	titles = dict(
		frappe.get_all("Eit Page", filters={"name": ("in", pages)}, fields=["name", "title"], as_list=True)
	)
	for log in logs:
		log.page_title = titles.get(log.page, "")
	return logs


def get_own_rows(
	doctype: str, fields: tuple[str, ...], order_by: str, filters: dict | None = None
) -> list[dict]:
	"""The signed-in member's rows of a private doctype. The owner filter also holds for Administrator,
	whose own list must show only Administrator's rows.
	"""
	return frappe.get_list(
		doctype,
		fields=fields,
		filters={**(filters or {}), "owner": frappe.session.user},
		order_by=order_by,
	)
