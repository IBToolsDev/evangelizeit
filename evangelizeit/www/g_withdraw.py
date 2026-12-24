# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""/g/withdraw/<token>: the friend deletes the reply with one tap.

Opening the link changes nothing, because messaging apps open links to show a preview.
"""

import frappe
from frappe.utils.jinja_globals import is_rtl

from evangelizeit import connections
from evangelizeit.api.guest import get_reply_name
from evangelizeit.evangelizeit.doctype.eit_response import eit_response
from evangelizeit.jobs.hand_over import get_church

no_cache = 1


def get_context(context):
	token = frappe.form_dict.token or ""
	name = get_reply_name(token)
	reply = (
		frappe.db.get_value(
			"Eit Response", name, ("church", "language", "outcome", "hand_over", "record_app"), as_dict=True
		)
		if name
		else frappe._dict()
	)
	church = get_church(reply)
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
			"is_waiting": bool(name) and reply.outcome != eit_response.WITHDRAWN,
			# The church has the reply or may have it, so the job asks it (jobs/hand_over.py).
			"asks_church": bool(reply.record_app) and reply.hand_over != eit_response.WITHDRAWN,
			"church_title": connections.get_public_church_title(church),
			"contact_line": connections.get_contact_line(church),
		}
	)
