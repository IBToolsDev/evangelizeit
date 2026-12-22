# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The page that holds the member app (frontend/), for /evangelize and every path under it.

frontend/ builds evangelize.html. It holds no user data, so the service worker can keep it for use with
no signal; the app gets the user and settings from evangelizeit.api.boot.get_boot.
"""

from urllib.parse import quote

import frappe

no_cache = 1


def get_context(context):
	if frappe.session.user == "Guest":
		# With the query: the way back from a church website carries its code there (church_sites/sign_in.py).
		here = frappe.request.full_path.rstrip("?")
		frappe.local.flags.redirect_location = "/login?redirect-to=" + quote(here)
		raise frappe.Redirect(302)

	context.no_cache = 1
