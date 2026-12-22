# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""/g/withdraw/<token>: the friend deletes the reply with one tap.

Opening the link changes nothing, because messaging apps open links to show a preview.
"""

import frappe
from frappe.utils.jinja_globals import is_rtl

from evangelizeit import connections
from evangelizeit.api.guest import get_reply_name
from evangelizeit.evangelizeit.doctype.eit_page.eit_page import get_church_title
from evangelizeit.evangelizeit.doctype.eit_response.eit_response import WITHDRAWN

no_cache = 1


def get_context(context):
	token = frappe.form_dict.token or ""
	name = get_reply_name(token)
	reply = (
		frappe.db.get_value(
			"Eit Response", name, ("church", "language", "outcome", "hand_over"), as_dict=True
		)
		if name
		else frappe._dict()
	)
	frappe.local.lang = reply.language or frappe.local.lang or "en"
	context.update(
		{
			"no_cache": 1,
			"is_private": True,
			"language": frappe.local.lang,
			"is_rtl_page": is_rtl(),
			"palette_style": connections.get_palette_style(),
			"token": token,
			"csrf_token": frappe.session.data.csrf_token or "",
			"is_waiting": bool(name) and reply.outcome != WITHDRAWN,
			# The hand-over job tells the church (jobs/hand_over.py).
			"tells_church": reply.hand_over == "Withdrawing",
			"church_title": get_church_title(reply.church),
			"contact_line": connections.get_contact_line(reply.church),
		}
	)
