# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""How the app connects a church website and the account of a member there."""

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit

from evangelizeit import connections
from evangelizeit.church_sites import sign_in
from evangelizeit.connection_states import get_connection_states
from evangelizeit.jobs import church_sites
from evangelizeit.roles import LEADER, SYSTEM_MANAGER

HOUR = 60 * 60
LEADERS = (LEADER, SYSTEM_MANAGER)


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=20, seconds=HOUR, user_based=True)
def find_church_site(address: str) -> dict:
	"""Look for a church website at an address: {"host", "title", "accepts", "status"}.

	A POST, because the server then calls an address that a person types.
	"""
	return sign_in.find(frappe.session.user, address)


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=10, seconds=HOUR, user_based=True)
def start_connect(host: str, for_site: bool = False) -> dict:
	"""{"url"}: where the person signs in on the church website. for_site: a leader connects this site."""
	return {"url": sign_in.start(frappe.session.user, host, for_site)}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=10, seconds=HOUR, user_based=True)
def finish_connect(code: str, state: str) -> dict:
	"""The person came back from the church website. Returns {"people", "for_site"}."""
	# An Error Log keeps the form_dict of the request.
	frappe.form_dict.pop("code", None)
	frappe.form_dict.pop("state", None)
	for_site = sign_in.finish(frappe.session.user, code, state)
	return {**get_people(), "for_site": for_site}


@frappe.whitelist(methods=["POST"])
def unlink() -> dict:
	"""End the member's own link to a church website."""
	active = ("in", (connections.WAITING, connections.LINKED))
	name = frappe.db.get_value(connections.LINK, {"user": frappe.session.user, "status": active})
	if not name:
		frappe.throw(_("You are not connected to a church website."))

	frappe.get_doc(connections.LINK, name).unlink()
	return get_people()


@frappe.whitelist(methods=["POST"])
def set_site_church(church: str | None = None) -> dict:
	"""Choose the church of this site. Eit Settings has the rule: a leader once, a System Manager always."""
	frappe.only_for(LEADERS)
	settings = frappe.get_doc("Eit Settings")
	settings.site_church = church
	settings.save()
	return get_people()


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=10, seconds=HOUR, user_based=True)
def check_church_site(host: str) -> dict:
	"""Ask a church website for its answer now, for a leader who waits for the approval."""
	frappe.only_for(LEADERS)
	with sign_in.shown_refusals(host):
		connections.get_site(host)

	church_sites.refresh_site(host)
	if frappe.db.get_value(connections.SITE, host, "status") == connections.CONNECTED:
		church_sites.refresh_members(host, waiting_only=True)

	return get_people()


@frappe.whitelist(methods=["POST"])
def stop_church_site(host: str) -> dict:
	"""Send no more replies to a church website. A leader can stop only the website of a church they lead."""
	frappe.only_for(LEADERS)
	churches = connections.get_leader_churches(frappe.session.user)
	if churches is not None and not any(church.startswith(f"{host}/") for church in churches):
		frappe.throw(
			_("You cannot stop this church website. Ask a leader of its church."), frappe.PermissionError
		)

	with sign_in.shown_refusals(host):
		site = connections.get_site(host)

	site.stop()
	return get_people()


def get_people() -> dict:
	return {"people": get_connection_states()["people"]}
