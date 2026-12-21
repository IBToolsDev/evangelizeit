# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Signed calls to a church website (churchit's ibt_people.* functions) and the check of each answer.

Frappe has no server credential with a narrow power: an API key or a token acts as its whole user. So
each call carries an HMAC-SHA256 of the site key over the time, a nonce, the method, the path, the query
and the hash of the body, and the church website takes each nonce once.

An answer gives its message, or a ChurchError with EvangelizeIT's own text. No text of the church website
goes into an error, so no friend data and no markup can come back through one.
"""

import hashlib
import hmac
import secrets
import time
from collections.abc import Callable
from typing import Any

import frappe
from frappe import _

from evangelizeit import connections
from evangelizeit.church_sites import web

PATH = "/api/method/ibt_people.{0}"
TITLE_LENGTH = 80
CONTACT_LINE_LENGTH = 140
# A remote id fits a Data field with its host (100 characters) and "/".
ID_LENGTH = 39
# The statuses of a registration on the church website.
REGISTRATION_STATUSES = ("Registered", "Waiting", "Approved", "Stopped", "Stopped by the app", "Refused")
# The churchit error classes that refuse a call (HTTP 401, 403, 409 and 417): each is a code.
REFUSED_CODES = (
	"ConnectedSitesOff",
	"NotAConnectToken",
	"SiteWaiting",
	"SiteStopped",
	"SiteRefused",
	"NotInChurch",
	"UnknownSite",
	"SignatureRefused",
	"UnknownApp",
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
):
	"""Call ibt_people.<function> on the church website of an Eit Church Site, signed with its key.

	A POST body is compact JSON sent as application/octet-stream, so that Frappe keeps it out of form_dict
	and out of the metadata of an Error Log. Returns the message of the answer. A message that is_valid
	refuses raises the code answer.
	"""
	path = PATH.format(function)
	body = b""
	if method == "POST":
		body = frappe.as_json(payload or {}, indent=None, separators=(",", ":"), ensure_ascii=False).encode()

	headers = sign(site.site_id, site.get_password("site_key"), method, path, "", body)
	headers["Accept"] = "application/json"
	if method == "POST":
		headers["Content-Type"] = "application/octet-stream"

	return request(site.name, get_title(site), method, path, body, headers, is_valid)


def request(
	host: str,
	title: str,
	method: str,
	path: str,
	body: bytes = b"",
	headers: dict | None = None,
	is_valid: Callable[[Any], bool] | None = None,
):
	"""Send one call through the guarded client and give the message of the answer.

	Each failed call, also an answer that is_valid refuses, logs one line with no friend data. After a host
	does not answer, later calls to it in the same job or request raise at once, so that one slow church
	website does not hold a whole run.
	"""
	unreachable = get_unreachable_hosts()
	if host in unreachable:
		raise connections.get_error("unreachable", title)

	try:
		status, answer = web.send(host, method, path, body, headers)
		message = get_message(status, answer, title)
		if is_valid and not is_valid(message):
			raise connections.get_error("answer", title)

		return message
	except connections.ChurchError as error:
		if error.code == "unreachable":
			unreachable.add(host)

		frappe.log_error(title=_("Church site call failed"), message=f"{host} {method} {path} {error.code}")
		raise connections.get_error(error.code, title) from error


def get_unreachable_hosts() -> set[str]:
	"""The hosts that did not answer in this job or request (frappe.local, so each job starts empty)."""
	return frappe.flags.setdefault("eit_unreachable_hosts", set())


def get_message(status: int, answer: dict, title: str):
	"""The message of a 2xx answer, else the ChurchError of the status and the error class of the answer."""
	if 200 <= status < 300:
		if not isinstance(answer, dict) or "message" not in answer:
			raise connections.get_error("answer", title)

		return answer["message"]

	raise connections.get_error(get_error_code(status, answer), title)


def get_error_code(status: int, answer: dict) -> str:
	"""The code of an answer that is not 2xx. Only a known class name becomes a code: no other text is kept."""
	exc_type = answer.get("exc_type") if isinstance(answer, dict) else None
	if 300 <= status < 400:
		return "redirect"

	if status == 429:
		return exc_type if exc_type in connections.BUSY_CODES else "unreachable"

	if status >= 500:
		return "unreachable"

	if status != 404 and exc_type in REFUSED_CODES:
		return exc_type

	return "interface"


def get_title(site) -> str:
	return site.title or site.name


def is_plain_text(value, max_length: int, optional: bool = False) -> bool:
	"""Text that a guest page can show: no "<" or ">", and max_length characters or fewer."""
	if value is None:
		return optional

	return isinstance(value, str) and len(value) <= max_length and "<" not in value and ">" not in value


def is_remote_id(value) -> bool:
	"""An id or a record name of the church website: plain text, ID_LENGTH characters or fewer, no "/"."""
	return is_plain_text(value, ID_LENGTH) and bool(value) and "/" not in value


def receive_contact(site, contact: dict) -> dict:
	"""Send one contact, whose church is the church website's own id. Returns its record {"doctype", "name"}."""
	answer = call(site, "receive_contact", {"contact": contact}, is_valid=is_record)
	return {"doctype": answer["doctype"], "name": answer["name"]}


def is_record(answer) -> bool:
	return (
		isinstance(answer, dict)
		and bool(answer.get("doctype"))
		and is_plain_text(answer.get("doctype"), 140)
		and is_remote_id(answer.get("name"))
	)


def get_contact_statuses(site, names: list[str]) -> dict[str, str]:
	"""The statuses of up to 100 records of the church website, by their names there. Other names are left out."""
	statuses = call(site, "get_contact_statuses", {"names": names}, is_valid=has_statuses)["statuses"]
	return {name: statuses[name] for name in names if name in statuses}


def has_statuses(answer) -> bool:
	statuses = answer.get("statuses") if isinstance(answer, dict) else None
	return isinstance(statuses, dict) and all(
		status in connections.CONTACT_STATUSES for status in statuses.values()
	)


def withdraw_contact(site, name: str | None = None, reference: str | None = None) -> None:
	"""Withdraw one record by its name there, or by the reference of its reply. Taken in every status."""
	payload = {"name": name} if name else {"reference": reference}
	call(
		site,
		"withdraw_contact",
		payload,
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
	"""The registration on the church website: {"status", "accepts", "title", "churches"}, each text checked.

	Each church is {"church", "title", "contact_line"}, with the church website's own id.
	"""
	answer = call(site, "get_connection", method="GET", is_valid=is_connection)
	return {
		"status": answer["status"],
		"accepts": answer["accepts"],
		"title": answer["title"],
		"churches": [
			{"church": row["church"], "title": row["title"], "contact_line": row.get("contact_line") or None}
			for row in answer["churches"]
		],
	}


def is_connection(answer) -> bool:
	return (
		isinstance(answer, dict)
		and answer.get("status") in REGISTRATION_STATUSES
		and isinstance(answer.get("accepts"), bool)
		and is_plain_text(answer.get("title"), TITLE_LENGTH)
		and isinstance(answer.get("churches"), list)
		and all(is_church(row) for row in answer["churches"])
	)


def is_church(row) -> bool:
	return (
		isinstance(row, dict)
		and is_remote_id(row.get("church"))
		and is_plain_text(row.get("title"), TITLE_LENGTH)
		and is_plain_text(row.get("contact_line"), CONTACT_LINE_LENGTH, optional=True)
	)
