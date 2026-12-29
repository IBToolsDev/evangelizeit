# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The address of a friend also has a field of its own, by which Frappe finds the replies of a person who asks
to delete or download their data. The contact of a friend is an address or a phone number. Safe to run twice."""

import frappe


def execute() -> None:
	reply = frappe.qb.DocType("Eit Response")
	frappe.qb.update(reply).set(reply.email, reply.contact).where(reply.contact.like("%@%")).run()
