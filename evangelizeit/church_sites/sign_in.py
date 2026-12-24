# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""How a leader or a member connects a church website: find it, sign in there, come back.

The person signs in on the church website and taps Allow there. This site then trades the code for an
access token with PKCE, uses the token once in the same request, and keeps no token. The church website
revokes it in that call. No Connected App of Frappe: it would store an access and a refresh token.
"""

import base64
import hashlib
import secrets
from collections.abc import Generator
from contextlib import contextmanager
from urllib.parse import urlencode

import frappe
from frappe import N_, _
from frappe.utils import add_to_date, get_url, now_datetime

from evangelizeit import connections
from evangelizeit.church_sites import client, errors, web
from evangelizeit.evangelizeit.doctype.eit_church_link.eit_church_link import link_member
from evangelizeit.roles import is_leader

CALLBACK = "/evangelize/church-connected"
MEMBER_SCOPE = "ibt.member"
CHURCH_SCOPE = "ibt.member ibt.church"
STATE_KEY = "eit_church_sign_in:{0}"
STATE_SECONDS = 600
NEW_SITES_A_DAY = 20

# What a person reads while they connect: these texts ask them to do something, and no job tries again.
SIGN_IN_TEXTS = {
	"unreachable": N_("We cannot reach {0} now. Please try again later."),
	"RateLimitExceededError": N_("{0} is busy now. Please try again later."),
	"ConnectedSitesOff": N_("{0} does not take connections now."),
	"interface": errors.CANNOT_CONNECT,
	"redirect": errors.CANNOT_CONNECT,
	"answer": errors.CANNOT_CONNECT,
}


@contextmanager
def shown_refusals(name: str) -> Generator[None, None, None]:
	"""Show a problem with a church website to the person who waits for it, in words for them."""
	try:
		yield
	except errors.ChurchError as error:
		text = SIGN_IN_TEXTS.get(error.code)
		frappe.throw(_(text).format(name) if text else str(error), error)


def find(user: str, address: str) -> dict:
	"""The church website at an address that a person typed: {"host", "title", "accepts", "status"}.

	status is the status of this site there as far as this site knows, None when it is new.
	"""
	check_not_connected_here()
	host = web.check_address(address)
	if not is_leader(user):
		check_member_can_connect(host)

	with shown_refusals(host):
		info = client.get_site_info(host)

	return {
		"host": host,
		"title": info["title"] or host,
		"accepts": info["accepts"],
		"status": frappe.db.get_value(connections.SITE, host, "status"),
	}


def start(user: str, host: str, for_site: bool = False) -> str:
	"""The address of the church website where the person signs in and allows the connection.

	for_site: a leader connects the church of this site and asks the church website to approve it. Without
	it, a member only links their own account.
	"""
	check_not_connected_here()
	host = web.check_address(host)
	if not for_site:
		check_member_can_connect(host)
	elif not is_leader(user):
		frappe.throw(_("Only a leader can connect a church website."), frappe.PermissionError)

	redirect_uri = get_url(CALLBACK)
	site = get_registered_site(user, host, redirect_uri, for_site)
	verifier = secrets.token_urlsafe(48)
	state = secrets.token_urlsafe(32)
	scope = CHURCH_SCOPE if for_site else MEMBER_SCOPE
	frappe.cache.set_value(
		STATE_KEY.format(state),
		{
			"user": user,
			"host": host,
			"verifier": verifier,
			"scope": scope,
			"member_key": secrets.token_urlsafe(24),
			"redirect_uri": redirect_uri,
			"for_site": for_site,
		},
		expires_in_sec=STATE_SECONDS,
	)
	query = {
		"client_id": site.site_id,
		"response_type": "code",
		"redirect_uri": redirect_uri,
		"scope": scope,
		"state": state,
		"code_challenge": get_challenge(verifier),
		"code_challenge_method": "S256",
	}
	return f"{site.url}{client.OAUTH_PATH.format('authorize')}?{urlencode(query)}"


def finish(user: str, code: str, state: str) -> bool:
	"""Link the person who came back with a code. Returns whether it was for this site (a leader's sign-in).

	The state works once, for the user who started, for 10 minutes. The token lives only in this call.
	"""
	key = STATE_KEY.format(state)
	sign_in = frappe.cache.get_value(key, expires=True)
	frappe.cache.delete_value(key)
	if not sign_in or sign_in["user"] != user or not frappe.db.exists(connections.SITE, sign_in["host"]):
		frappe.throw(_("This sign-in has expired. Please try again."))

	host = sign_in["host"]
	site = frappe.get_doc(connections.SITE, host)
	check_site_can_connect(site, sign_in["for_site"])
	with shown_refusals(client.get_title(site)):
		token, scope = client.exchange_code(site, code, sign_in["verifier"], sign_in["redirect_uri"])
		if set(scope.split()) != set(sign_in["scope"].split()):
			drop_token(site, token)
			raise errors.get_error("answer", client.get_title(site))

		answer = client.connect(site, token, sign_in["member_key"])

	# Read again: the calls took a while, and the hourly job or a leader's Stop can have changed the row.
	site = frappe.get_doc(connections.SITE, host, for_update=True)
	check_site_can_connect(site, sign_in["for_site"])
	site.apply_connection(answer)
	link_member(user, host, sign_in["member_key"], answer["member"])
	if sign_in["for_site"] and is_leader(user):
		use_for_this_site(site)

	return sign_in["for_site"]


def drop_token(site, token: str) -> None:
	"""End a token that this site did not ask for, best effort."""
	try:
		client.revoke_token(site, token)
	except errors.ChurchError:
		pass


def get_challenge(verifier: str) -> str:
	"""The S256 challenge of PKCE (RFC 7636)."""
	digest = hashlib.sha256(verifier.encode()).digest()
	return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def check_not_connected_here() -> None:
	"""While an app on this site has the yes, it answers and no church website does."""
	if connections.is_on():
		frappe.throw(
			_("This site is connected to {0} already, so it needs no church website.").format(
				connections.get_people_state()["title"]
			)
		)


def check_member_can_connect(host: str) -> None:
	"""A member connects only to a church website that a leader connected, because the replies of the member's
	link go there. When this site has a church, it is the only one.
	"""
	if not connections.is_switch_on("church_sites"):
		frappe.throw(
			_("This site does not connect to a church website now. Ask a leader."), frappe.PermissionError
		)

	parts = connections.split_id(connections.get_site_church())
	if parts and parts[0] != host:
		frappe.throw(
			_("The church of this site is on another website: {0}.").format(parts[0]), frappe.PermissionError
		)

	# Registered: a leader began, and never came back from the church website.
	not_connected = (None, connections.REGISTERED, connections.REMOVED_BY_THE_CHURCH)
	if frappe.db.get_value(connections.SITE, host, "status") in not_connected:
		frappe.throw(
			_("A leader has to connect {0} to this site first.").format(host), frappe.PermissionError
		)


def get_registered_site(user: str, host: str, redirect_uri: str, for_site: bool):
	"""The Eit Church Site of a host. A new one registers at the church website first.

	It registers again when the church website removed this site or refuses its key. Then the old key is lost.
	Only a leader's sign-in registers.
	"""
	site = frappe.get_doc(connections.SITE, host) if frappe.db.exists(connections.SITE, host) else None
	if site:
		check_site_can_connect(site, for_site)
		is_lost = site.status == connections.REMOVED_BY_THE_CHURCH or site.last_error == "SignatureRefused"
		if not (for_site and is_lost):
			return site
	else:
		check_new_sites_today()
		site = frappe.new_doc(connections.SITE, host=host, url=web.get_url(host), requested_by=user)

	with shown_refusals(client.get_title(site) or host):
		registration = client.register_site(host, redirect_uri)

	site.update(
		{
			"title": registration["title"] or site.title or host,
			"status": connections.REGISTERED,
			"site_id": registration["site"],
			"site_key": registration["key"],
			"last_error": None,
		}
	)
	return site.save(ignore_permissions=True)


def check_site_can_connect(site, for_site: bool) -> None:
	if site.status == connections.NOT_APPROVED:
		frappe.throw(_(errors.ERROR_TEXTS["SiteRefused"]).format(client.get_title(site)))

	if site.status == connections.STOPPED_HERE and not for_site:
		frappe.throw(
			_("This site stopped the connection to {0}. Ask a leader.").format(client.get_title(site))
		)


def check_new_sites_today() -> None:
	"""A person types the address, so a site cannot register at many websites in a day."""
	since = add_to_date(now_datetime(), hours=-24)
	if frappe.db.count(connections.SITE, {"creation": (">", since)}) >= NEW_SITES_A_DAY:
		frappe.throw(_("This site connected many new churches today. Please try again tomorrow."))


def use_for_this_site(site) -> None:
	"""A leader's sign-in turns the hand-over on, and gives this site its church when there is only one."""
	settings = frappe.get_doc("Eit Settings")
	settings.connect_church_sites = 1
	churches = [row.church_id for row in site.churches if row.is_listed]
	if site.status == connections.CONNECTED and len(churches) == 1 and not settings.site_church:
		settings.site_church = f"{site.name}/{churches[0]}"

	settings.save()
