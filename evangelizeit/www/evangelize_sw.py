# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""/evangelize-sw.js: the app's service worker, at the site root so that its scope can be /evangelize.

The frontend build writes www/evangelize-sw.js with the files of that build. Frappe's page cache would
keep the worker of an older build, so this page is never cached.
"""

import frappe

no_cache = 1


def get_context(context):
	# WebKit asks for a newer worker without the member's cookies. Frappe puts no cookies on a public answer, so a
	# guest's cookies cannot take the place of the member's.
	frappe.local.response_headers.set("Cache-Control", "public,max-age=0,must-revalidate")
