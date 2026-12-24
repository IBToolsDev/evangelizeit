# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Signed calls to a church website (churchit's ibt_people.* functions) and the check of each answer.

Frappe has no server credential with a narrow power: an API key or a token acts as its whole user. So
each call carries an HMAC-SHA256 of the site key over the time, a nonce, the method, the path, the query
and the hash of the body, and the church website takes each nonce once.

An answer gives its message, or a ChurchError with Evangelizeit's own text. No text of the church website
goes into an error, so no friend data and no markup can come back through one.
"""

import hashlib
import hmac
import json
import secrets
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlencode

import frappe

from evangelizeit import member
from evangelizeit.church_sites import errors, web

PATH = "/api/method/ibt_people.{0}"
OAUTH_PATH = "/api/method/frappe.integrations.oauth2.{0}"
# The name under which the church office sees this app.
APP = "Evangelizeit"
TITLE_LENGTH = 80
CONTACT_LINE_LENGTH = 140
OLDEST_AGE = 150
# A remote id fits a Data field with its host (100 characters) and "/".
ID_LENGTH = 39
# The statuses of a registration on the church website.
REGISTRATION_STATUSES = ("Registered", "Waiting", "Approved", "Stopped", "Stopped by the app", "Refused")
# The churchit error classes of an HTTP 401, 403, 409 and 417 that are kept as codes.
KNOWN_CODES = (
	"ConnectedSitesOff",
	"NotAConnectToken",
	"SiteWaiting",
	"SiteStopped",
	"SiteRefused",
	"NotInChurch",
	"UnknownSite",
	"SignatureRefused",
	"WrongClock",
	"InvalidRedirect",
	"ContactRefused",
	"ChurchNotInConnection",
	"AppNotAllowed",
	"CardOfAnotherSite",
)


def sign(
	site_id: str,
	key: str,
	method: str,
	path: str,
	query: str,
	body: bytes,
	now: int | None = None,
	nonce: str | None = None,
) -> dict[str, str]:
	"""The signature headers of one call. The church website accepts 300 s of clock difference and each nonce once."""
	now = int(time.time()) if now is None else now
	nonce = nonce or secrets.token_urlsafe(16)
	text = "\n".join(("v1", str(now), nonce, method.upper(), path, query, hashlib.sha256(body).hexdigest()))
	signature = hmac.new(key.encode(), text.encode(), hashlib.sha256).hexdigest()
	return {
		"X-Ibt-Site": site_id,
		"X-Ibt-Time": str(now),
		"X-Ibt-Nonce": nonce,
		"X-Ibt-Signature": f"v1={signature}",
	}


def call(
	site,
	function: str,
	payload: dict | None = None,
	method: str = "POST",
	is_valid: Callable[[Any], bool] | None = None,
	token: str | None = None,
):
	"""Call ibt_people.<function> on the church website of an Eit Church Site, signed with its key.

	A POST body is compact JSON sent as application/octet-stream, so that Frappe keeps it out of form_dict
	and out of the metadata of an Error Log. Returns the message of the answer. A message that is_valid
	refuses raises the code answer. token is the access token of a sign-in, only for connect.
	"""
	path = PATH.format(function)
	body = b""
	if method == "POST":
		body = frappe.as_json(payload or {}, indent=None, separators=(",", ":"), ensure_ascii=False).encode()

	key = site.get_password("site_key", raise_exception=False)
	if not key:
		# The site has another encryption key than the one that saved it, for example after a restore.
		raise errors.get_error("SignatureRefused", get_title(site))

	headers = sign(site.site_id, key, method, path, "", body)
	headers["Accept"] = "application/json"
	if method == "POST":
		headers["Content-Type"] = "application/octet-stream"

	if token:
		headers["Authorization"] = f"Bearer {token}"

	return request(site.name, get_title(site), method, path, body, headers, is_valid)


def request(
	host: str,
	title: str,
	method: str,
	path: str,
	body: bytes = b"",
	headers: dict | None = None,
	is_valid: Callable[[Any], bool] | None = None,
	is_oauth: bool = False,
):
	"""Send one call through the guarded client and give the message of the answer.

	An OAuth answer has no message: the whole JSON object is the answer.

	Each failed call, also an answer that is_valid refuses, is logged with its code. After a host does not
	answer, later calls to it in the same job or request raise at once, so that one slow church website does
	not hold a whole run.
	"""
	unreachable = get_unreachable_hosts()
	if host in unreachable:
		raise errors.get_error("unreachable", title)

	try:
		status, answer = web.send(host, method, path, body, {"User-Agent": APP, **(headers or {})})
		message = get_message(status, {"message": answer} if is_oauth and status == 200 else answer, title)
		if is_valid and not is_valid(message):
			raise errors.get_error("answer", title)

		return message
	except errors.ChurchError as error:
		if error.code == "unreachable":
			unreachable.add(host)

		# Imported here: connections imports this module.
		from evangelizeit import connections

		connections.log_fault(f"{host} {path.rpartition('/')[2]} {error.code}", error)
		raise errors.get_error(error.code, title) from error


def get_unreachable_hosts() -> set[str]:
	"""The hosts that did not answer in this job or request (frappe.local, so each job starts empty)."""
	return frappe.flags.setdefault("eit_unreachable_hosts", set())


def get_message(status: int, answer: dict, title: str):
	"""The message of a 2xx answer, else the ChurchError of the status and the error class of the answer."""
	if 200 <= status < 300:
		if not isinstance(answer, dict) or "message" not in answer:
			raise errors.get_error("answer", title)

		return answer["message"]

	raise errors.get_error(get_error_code(status, answer), title)


def get_error_code(status: int, answer: dict) -> str:
	"""The code of an answer that is not 2xx. Only a known class name becomes a code: no other text is kept."""
	exc_type = answer.get("exc_type") if isinstance(answer, dict) else None
	if 300 <= status < 400:
		return "redirect"

	if status == 429:
		return exc_type if exc_type in errors.BUSY_CODES else "unreachable"

	if status >= 500:
		return "unreachable"

	if status != 404 and exc_type in KNOWN_CODES:
		return exc_type

	return "interface"


def get_title(site) -> str:
	return site.title or site.name


def is_plain_text(value, max_length: int) -> bool:
	"""Text that a guest page can show: no "<" or ">", and max_length characters or fewer."""
	return isinstance(value, str) and len(value) <= max_length and "<" not in value and ">" not in value


def get_plain_text(value, max_length: int) -> str | None:
	return value if is_plain_text(value, max_length) else None


def is_remote_id(value) -> bool:
	"""A church id of the church website: plain text, ID_LENGTH characters or fewer, no "/"."""
	return is_plain_text(value, ID_LENGTH) and bool(value) and "/" not in value


def get_site_info(host: str) -> dict:
	"""{"title", "accepts"} of a website that is not registered yet, by its checked host. "interface" marks a
	church website, and its number says nothing.
	"""
	answer = request(
		host,
		host,
		"GET",
		PATH.format("get_site_info"),
		headers={"Accept": "application/json"},
		is_valid=lambda answer: isinstance(answer, dict) and isinstance(answer.get("interface"), int),
	)
	return {
		"title": get_plain_text(answer.get("title"), TITLE_LENGTH),
		"accepts": answer.get("accepts") is not False,
	}


def register_site(host: str, redirect_uri: str) -> dict:
	"""Register this site at a church website: {"site", "key", "title"}. Only this answer ever holds the key."""
	answer = request(
		host,
		host,
		"POST",
		PATH.format("register_site"),
		json.dumps({"app": APP, "redirect_uri": redirect_uri}).encode(),
		{"Accept": "application/json", "Content-Type": "application/json"},
		is_valid=lambda answer: (
			isinstance(answer, dict) and all(is_text(answer.get(key), 140) for key in ("site", "key"))
		),
	)
	title = get_plain_text(answer.get("title"), TITLE_LENGTH)
	return {"site": answer["site"], "key": answer["key"], "title": title}


def is_text(value, max_length: int) -> bool:
	"""An id, a key or a token: text that a header can hold."""
	is_short_text = isinstance(value, str) and 0 < len(value) <= max_length
	return is_short_text and value.isascii() and value.isprintable()


def exchange_code(site, code: str, verifier: str, redirect_uri: str) -> tuple[str, str]:
	"""(access token, scope) for the code of a sign-in, with the PKCE verifier. Every other key is dropped."""
	answer = send_form(
		site,
		"get_token",
		{
			"grant_type": "authorization_code",
			"code": code,
			"redirect_uri": redirect_uri,
			"client_id": site.site_id,
			"code_verifier": verifier,
		},
		is_valid=lambda answer: is_text(answer.get("access_token"), 1000)
		and isinstance(answer.get("scope"), str),
	)
	return answer["access_token"], answer["scope"]


def revoke_token(site, token: str) -> None:
	"""End an access token at the church website."""
	send_form(site, "revoke_token", {"token": token, "client_id": site.site_id})


def send_form(site, function: str, values: dict[str, str], is_valid: Callable[[Any], bool] | None = None):
	"""One call to Frappe's OAuth endpoints on the church website, which take only a form."""
	headers = {"Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded"}
	path, body = OAUTH_PATH.format(function), urlencode(values).encode()
	return request(site.name, get_title(site), "POST", path, body, headers, is_valid, is_oauth=True)


def connect(site, token: str, member_key: str) -> dict:
	"""Link the person of the token under a member key.

	Returns the answer of get_connection plus "member": the facts of get_members, None until the church
	office approves this site.
	"""
	answer = call(site, "connect", {"member_key": member_key}, is_valid=is_connection, token=token)
	return {**get_connection_values(answer), "member": get_facts(answer.get("member"))}


def get_members(site, member_keys: list[str]) -> dict[str, dict | None]:
	"""The facts of up to 100 members, by member key: {"church", "age_status", "leader_churches"} with the
	church website's own ids, or None for a member who left. A key with no answer, or with one that nobody can
	read, is left out.
	"""
	members = call(
		site,
		"get_members",
		{"member_keys": member_keys},
		is_valid=lambda answer: isinstance(answer, dict) and isinstance(answer.get("members"), dict),
	)["members"]
	return {
		key: get_facts(members[key])
		for key in member_keys
		if key in members and isinstance(members[key], dict | None)
	}


def get_facts(facts) -> dict | None:
	"""The facts of one member, None for no facts. A value that cannot be right counts as not known."""
	if not isinstance(facts, dict):
		return None

	church, age_status, leads = (facts.get(key) for key in ("church", "age_status", "leader_churches"))
	leads = leads if isinstance(leads, list) else []
	return {
		"church": church if is_remote_id(church) else None,
		"age_status": age_status if age_status in (member.ADULT, member.MINOR) else None,
		"leader_churches": [church for church in leads if is_remote_id(church)],
	}


def unlink_member(site, member_key: str) -> None:
	"""End the link of one member at the church website. Taken in every status, and safe to repeat."""
	call(
		site,
		"unlink_member",
		{"member_key": member_key},
		is_valid=lambda answer: isinstance(answer, dict) and answer.get("unlinked") is True,
	)


def receive_contact(site, contact: dict) -> None:
	"""Send one contact, whose church is the church website's own id. Its reference is the only key to it."""
	call(
		site,
		"receive_contact",
		{"contact": contact},
		is_valid=lambda answer: isinstance(answer, dict) and bool(answer.get("name")),
	)


def get_contact_statuses(site, references: list[str]) -> dict[str, str]:
	"""What the church website says about up to 100 contacts, by reference. It can leave one out."""
	statuses = call(
		site,
		"get_contact_statuses",
		{"references": references},
		is_valid=lambda answer: isinstance(answer, dict) and isinstance(answer.get("statuses"), dict),
	)["statuses"]
	return {reference: statuses[reference] for reference in references if reference in statuses}


def withdraw_contact(site, reference: str) -> None:
	"""Withdraw one contact. Taken in every status, and safe to repeat."""
	call(
		site,
		"withdraw_contact",
		{"reference": reference},
		is_valid=lambda answer: isinstance(answer, dict) and answer.get("withdrawn") is True,
	)


def disconnect(site) -> str:
	"""Tell the church website that this site stopped the connection. Returns the status there."""
	answer = call(
		site,
		"disconnect",
		is_valid=lambda answer: isinstance(answer, dict) and answer.get("status") in REGISTRATION_STATUSES,
	)
	return answer["status"]


def get_connection(site) -> dict:
	"""The registration on the church website: {"status", "accepts", "title", "adult_age", "churches"}.

	A value that is missing or cannot be right is None, and accepts is then True. Each church is {"church",
	"title", "contact_line", "is_public"}, with the church website's own id. A row without a usable id and
	title is left out.
	"""
	return get_connection_values(call(site, "get_connection", method="GET", is_valid=is_connection))


def get_connection_values(answer: dict) -> dict:
	adult_age, rows = answer.get("adult_age"), answer.get("churches")
	churches = [get_church(row) for row in rows if is_church(row)] if isinstance(rows, list) else None
	return {
		"status": answer["status"],
		"accepts": answer.get("accepts") is not False,
		"title": get_plain_text(answer.get("title"), TITLE_LENGTH),
		"adult_age": adult_age if type(adult_age) is int and 0 < adult_age <= OLDEST_AGE else None,
		"churches": churches,
	}


def is_connection(answer) -> bool:
	return isinstance(answer, dict) and answer.get("status") in REGISTRATION_STATUSES


def is_church(row) -> bool:
	return (
		isinstance(row, dict)
		and is_remote_id(row.get("church"))
		and is_plain_text(row.get("title"), TITLE_LENGTH)
	)


def get_church(row: dict) -> dict:
	return {
		"church": row["church"],
		"title": row["title"],
		"contact_line": get_plain_text(row.get("contact_line"), CONTACT_LINE_LENGTH) or None,
		"is_public": row.get("is_public") is True,
	}
