# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""/g/withdraw/<token>: the friend deletes the reply with one tap.

Opening the link changes nothing, because messaging apps open links to show a preview.
"""

import frappe
from frappe.utils.jinja_globals import is_rtl

from evangelizeit.api.guest import get_reply_name
from evangelizeit.evangelizeit.doctype.eit_page.eit_page import get_contact_line
from evangelizeit.evangelizeit.doctype.eit_response.eit_response import WITHDRAWN

no_cache = 1


def get_context(context):
	token = frappe.form_dict.token or ""
	name = get_reply_name(token)
	reply = (
		frappe.db.get_value("Eit Response", name, ("language", "outcome"), as_dict=True)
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
			"token": token,
			"csrf_token": frappe.session.data.csrf_token or "",
			"is_waiting": bool(name) and reply.outcome != WITHDRAWN,
			"contact_line": get_contact_line(),
		}
	)
