# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Each party that takes replies has a yes of its own. A reply keeps who has it (record_app) in place of the
name of the record there, and the address of the friend in a field of its own. What a church said about ages
is where no login can write it.

Safe to run twice. Frappe keeps the column of a field that is gone, so the old values are still here. A site
that began after the change never had these columns.
"""

import frappe

from evangelizeit import connections, member
from evangelizeit.evangelizeit.doctype.eit_response.eit_response import (
	FAILED,
	NOT_NEEDED,
	QUEUED,
	WITHDRAWING,
	WITHDRAWN,
)

DOCTYPE = "Eit Response"


def execute() -> None:
	split_the_yes()
	fill_record_app()
	fill_email()
	move_ages()


def split_the_yes() -> None:
	"""One switch was the yes for the app on this site that gives people and for every church website."""
	settings = frappe.db.get_singles_dict("Eit Settings", cast=True)
	if not settings.connect_people or settings.people_app:
		return

	if people := connections.get_people_state():
		frappe.db.set_single_value("Eit Settings", "people_app", people["app"])
	else:
		frappe.db.set_single_value("Eit Settings", {"connect_people": 0, "connect_church_sites": 1})


def fill_record_app() -> None:
	"""A record there was named "<host>/<name>" at a church website, else as the app on this site names it."""
	if not frappe.db.has_column(DOCTYPE, "record"):
		return

	reply = frappe.qb.DocType(DOCTYPE)
	rows = (
		frappe.qb.from_(reply)
		.select(reply.name, reply.church, reply.record, reply.hand_over, reply.queued_at)
		.where(reply.record_app.isnull() & (reply.hand_over != NOT_NEEDED))
		.run(as_dict=True)
	)
	for row in rows:
		if record_app := get_record_app(row):
			frappe.db.set_value(DOCTYPE, row.name, "record_app", record_app, update_modified=False)
		elif row.hand_over == WITHDRAWING:
			# Nobody ever got it, so there is nobody to tell.
			frappe.db.set_value(DOCTYPE, row.name, "hand_over", WITHDRAWN, update_modified=False)


def get_record_app(row) -> str | None:
	if row.record:
		parts = connections.split_id(row.record)
		return parts[0] if parts else (connections.get_people_state() or {}).get("app")

	# A church website can have kept a reply while its answer got lost. One that was never queued never went.
	went = row.queued_at and row.hand_over in (QUEUED, FAILED, WITHDRAWING)
	parts = connections.split_id(row.church) if went else None
	return parts[0] if parts else None


def fill_email() -> None:
	"""The contact of a friend is an address or a phone number."""
	reply = frappe.qb.DocType(DOCTYPE)
	frappe.qb.update(reply).set(reply.email, reply.contact).where(reply.contact.like("%@%")).run()


def move_ages() -> None:
	"""When a link ended, a default of the member kept the last word of the church website. The word of a link
	that lasts is newer, and one that is kept in the new place is the newest."""
	old = {"defkey": "eit_age"}
	links = {"status": connections.LINKED, "user": ("is", "set"), "age_status": ("is", "set")}
	ages = dict(frappe.get_all("DefaultValue", old, ["parent", "defvalue"], as_list=True))
	ages |= dict(frappe.get_all(connections.LINK, links, ["user", "age_status"], as_list=True))
	for user, age in ages.items():
		if age in (member.ADULT, member.MINOR) and not connections.keep_last(user, None):
			connections.keep_last(user, age)

	frappe.db.delete("DefaultValue", old)
