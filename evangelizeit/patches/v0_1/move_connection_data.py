# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""A reply keeps who has it (record_app), and no more the name of the record there.

Safe to run twice. Frappe keeps the column of a field that is gone, so the old values are still here. A site
that began after the change never had these columns.
"""

import frappe

from evangelizeit import connections
from evangelizeit.evangelizeit.doctype.eit_response.eit_response import (
	FAILED,
	NOT_NEEDED,
	QUEUED,
	WITHDRAWING,
	WITHDRAWN,
)

DOCTYPE = "Eit Response"


def execute() -> None:
	fill_record_app()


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
		return parts[0] if parts else connections.get_people_app()

	# A church website can have kept a reply while its answer got lost. One that was never queued never went.
	went = row.queued_at and row.hand_over in (QUEUED, FAILED, WITHDRAWING)
	parts = connections.split_id(row.church) if went else None
	return parts[0] if parts else None
