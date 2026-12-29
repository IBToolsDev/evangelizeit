# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Apps no longer exchange data with each other. This gives the replies that wait for a church back to the
leaders, and removes what the connections left on the site.

It runs before the sync, while the doctypes still have their fields. It changes nothing on a site that never
had a connection, and is safe to run twice."""

import frappe
from frappe.utils import now_datetime

REPLY = "Eit Response"
DOCTYPES = ("Eit Church Site", "Eit Church Site Church", "Eit Church Link")
# Migrate removes the fields and leaves their columns.
COLUMNS = {
	REPLY: (
		"church",
		"hand_over",
		"handed_over_at",
		"queued_at",
		"withdraw_asked_at",
		"record_app",
		"hand_over_error",
	),
	"Eit Area": ("church",),
}
SETTINGS_FIELDS = (
	"hand_over_at_once",
	"connect_people",
	"people_app",
	"connect_church_sites",
	"site_church",
	"connect_outreach",
	"connect_church_finder",
)


def execute() -> None:
	give_replies_back()
	frappe.db.delete("Singles", {"doctype": "Eit Settings", "field": ("in", SETTINGS_FIELDS)})
	# What churches said about ages, now and in an older state of the app, and when to show the connect card.
	frappe.db.delete("DefaultValue", {"parent": "eit_church_ages"})
	frappe.db.delete("DefaultValue", {"defkey": ("in", ("eit_age", "eit_connect_hidden_until"))})
	frappe.db.delete("__Auth", {"doctype": ("in", DOCTYPES)})
	# Last, because MariaDB commits at each drop. Migrate then deletes the doctypes and leaves their tables.
	drop_columns()
	for doctype in DOCTYPES:
		frappe.db.sql_ddl(f"drop table if exists `tab{doctype}`")


def drop_columns() -> None:
	for doctype, columns in COLUMNS.items():
		if frappe.db.table_exists(doctype):
			drops = ", ".join(f"drop column if exists `{column}`" for column in columns)
			frappe.db.sql_ddl(f"alter table `tab{doctype}` {drops}")
			frappe.clear_cache(doctype=doctype)


def give_replies_back() -> None:
	"""After the first contact, a reply waited for the church to process it. Now it waits for the leaders again,
	with what the first contact brought. A friend who is not interested, or whom nobody can reach, is done.

	A reply with no first contact yet is with the leaders or its helper already. One that the church processed
	stays closed, and so does one that the friend took back.
	"""
	if not (frappe.db.table_exists(REPLY) and frappe.db.has_column(REPLY, "hand_over")):
		return

	waiting = {
		"first_name": ("is", "set"),
		"status": ("in", ("Contacted", "Closed")),
		"hand_over": ("in", ("Waiting", "Queued", "Sent", "Failed")),
	}
	# The church processed a Sent one that is Closed, but never got a Failed one.
	not_processed = {"status": "Contacted", "hand_over": "Failed"}
	for reply in frappe.get_all(REPLY, waiting, ["name", "outcome"], or_filters=not_processed):
		is_done = reply.outcome in ("Wrong contact", "Not interested")
		values = {
			"status": "Closed" if is_done else "Waiting",
			# The 30 days of a reply that is done begin now, because it could not be blanked until now.
			"closed_at": now_datetime() if is_done else None,
			"reminded_at": None,
		}
		frappe.db.set_value(REPLY, reply.name, values, update_modified=False)
