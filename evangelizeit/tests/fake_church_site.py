# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""A churchit site on another server, for tests.

FakeChurchSite patches evangelizeit.church_sites.web.send and web.resolve, so the layer runs its own signing
and answer check, and the 10 ibt_people.* functions answer in this process with the JSON, the error classes
and the HTTP statuses of churchit.
"""

import hmac
import json
import re
import secrets
import time
import uuid
from collections.abc import Iterable
from unittest.mock import patch
from urllib.parse import parse_qsl, urlsplit

import frappe
from frappe.utils import now_datetime
from frappe.utils.password import delete_all_passwords_for

from evangelizeit import connections
from evangelizeit.church_sites import client, errors, sign_in, web
from evangelizeit.contact import REFERENCE, get_invalid_field

CARD = "Cit Connection Card"
PATH = "/api/method/ibt_people."
# A documentation address (RFC 5737): never a real server.
ADDRESS = "203.0.113.7"
MAX_BODY = 64 * 1024
MAX_NAMES = 100
CLOCK_WINDOW = 300
NONCE = re.compile(r"[A-Za-z0-9_-]{16,64}")
SIGNATURE = re.compile(r"v1=[0-9a-f]{64}")
MEMBER_KEY = re.compile(r"[A-Za-z0-9_-]{22,64}")
SIGNATURE_HEADERS = ("X-Ibt-Site", "X-Ibt-Time", "X-Ibt-Nonce", "X-Ibt-Signature")
# The text of an error answer. The layer must never keep it or show it.
CHURCH_TEXT = "Text of the church website that Evangelizeit must not keep"
HTTP_STATUSES = {
	**dict.fromkeys(
		("ConnectedSitesOff", "NotAConnectToken", "SiteWaiting", "SiteStopped", "SiteRefused", "NotInChurch"),
		403,
	),
	**dict.fromkeys(("UnknownSite", "SignatureRefused", "WrongClock"), 401),
	**dict.fromkeys(
		("InvalidRedirect", "InvalidCall", "ContactRefused", "ChurchNotInConnection", "AppNotAllowed"), 417
	),
	"CardOfAnotherSite": 409,
	**dict.fromkeys(("TooManyWaiting", "DailyCapReached", "RateLimitExceededError"), 429),
	"PermissionError": 403,
	"ValidationError": 417,
	# Python's own error, when register_site gets a body that Frappe does not read into its parameters.
	"TypeError": 500,
}
# The registration statuses that refuse cards and facts, and the class of each refusal.
CLOSED_STATUSES = {
	"Registered": "SiteWaiting",
	"Waiting": "SiteWaiting",
	"Stopped": "SiteStopped",
	"Stopped by the app": "SiteStopped",
	"Refused": "SiteRefused",
}
# Each function, its HTTP method, and whether the call must be signed.
ENDPOINTS = {
	"get_site_info": ("GET", False),
	"register_site": ("POST", False),
	"connect": ("POST", True),
	"get_connection": ("GET", True),
	"get_members": ("POST", True),
	"receive_contact": ("POST", True),
	"get_contact_statuses": ("POST", True),
	"withdraw_contact": ("POST", True),
	"unlink_member": ("POST", True),
	"disconnect": ("POST", True),
}
# Setting one of these starts the next call as a new job: the layer forgets that the host did not answer.
STATE_FIELDS = ("status", "accepts", "down", "refuse", "lose_answers")


class Refusal(Exception):
	"""An error class of the church website."""

	def __init__(self, exc_type: str):
		super().__init__(exc_type)
		self.exc_type = exc_type


class FakeChurchSite:
	"""A churchit site on another server, for tests: a Connected Eit Church Site whose calls stay in this process."""

	def __init__(
		self,
		host: str = "church.example.org",
		churches: Iterable[tuple[str, str]] = (("CHR-01", "Grace Church"),),
		contact_lines: dict[str, str] | None = None,
		not_public: Iterable[str] = (),
		switch_on: bool = True,
		cards_per_day: int = 100,
	):
		self.host = host
		self.churches = list(churches)
		self.contact_lines = contact_lines or {}
		self.not_public = set(not_public)
		self.switch_on = switch_on
		self.cards_per_day = cards_per_day
		self.title = self.churches[0][1] if self.churches else "Test Church Website"
		self.site_id = secrets.token_hex(5)
		self.key = secrets.token_urlsafe(32)
		self.status = "Approved"
		self.accepts = True
		self.adult_age = 18
		self.down = False
		self.refuse = None
		self.lose_answers = False
		# The registration was approved at least once. Only then can it have sent a card.
		self.was_approved = True
		# By reference. A card that was taken back stays, with the status "gone" and no contact.
		self.cards: dict[str, dict] = {}
		# The church website does not speak about these references, such as those of another registration.
		self.left_out: set[str] = set()
		self.calls: list[str] = []
		self.members: dict[str, dict | None] = {}
		self.tokens: dict[str, dict] = {}
		self.codes: dict[str, dict] = {}
		self.revoked: list[str] = []
		self.nonces: set[str] = set()

	def __setattr__(self, name, value):
		super().__setattr__(name, value)
		if name in STATE_FIELDS:
			client.get_unreachable_hosts().discard(self.host)

		if name == "status" and value == "Approved":
			self.was_approved = True

	def __enter__(self):
		remove_site(self.host)
		frappe.get_doc(
			{
				"doctype": connections.SITE,
				"host": self.host,
				"url": f"https://{self.host}",
				"title": self.title,
				"status": connections.CONNECTED,
				"site_id": self.site_id,
				"site_key": self.key,
				"checked_at": now_datetime(),
				"churches": [
					{
						"church_id": row["church"],
						"title": row["title"],
						"contact_line": row["contact_line"],
						"is_public": row["is_public"],
					}
					for row in self.get_churches()
				],
			}
		).insert(ignore_permissions=True)
		self.old_switch = frappe.db.get_single_value("Eit Settings", "connect_church_sites")
		if self.switch_on:
			frappe.db.set_single_value("Eit Settings", "connect_church_sites", 1)

		self.previous_send, self.previous_resolve = web.send, web.resolve
		self.patches = [patch.object(web, "send", self.send), patch.object(web, "resolve", self.resolve)]
		for patcher in self.patches:
			patcher.start()

		return self

	def __exit__(self, *exc_info):
		for patcher in reversed(self.patches):
			patcher.stop()

		frappe.db.set_single_value("Eit Settings", "connect_church_sites", self.old_switch or 0)
		if (connections.get_site_church() or "").startswith(f"{self.host}/"):
			frappe.db.set_single_value("Eit Settings", "site_church", None)

		remove_site(self.host)
		client.get_unreachable_hosts().discard(self.host)

	def id(self, church_id: str) -> str:
		return f"{self.host}/{church_id}"

	def link(self, user: str, church: str | None = "CHR-01", age: str | None = "adult", leader_churches=()):
		"""A Linked Eit Church Link for the user with these facts. church=None and age=None are allowed."""
		member_key = secrets.token_urlsafe(24)
		self.members[member_key] = {
			"church": church,
			"age_status": age,
			"leader_churches": list(leader_churches),
		}
		return frappe.get_doc(
			{
				"doctype": connections.LINK,
				"user": user,
				"site": self.host,
				"status": connections.LINKED,
				"member_key": member_key,
				"church": self.id(church) if church else None,
				"age_status": age,
				"leader_churches": json.dumps([self.id(church) for church in leader_churches]),
				"checked_at": now_datetime(),
			}
		).insert(ignore_permissions=True)

	def new_token(
		self, scope: str = "ibt.member", facts: dict | None = None, is_approver: bool = False
	) -> str:
		"""An access token of a person on the church website, for one connect call. facts None: the first church, adult."""
		token = secrets.token_urlsafe(24)
		facts = facts or {"church": self.churches[0][0], "age_status": "adult", "leader_churches": []}
		self.tokens[token] = {"scope": scope, "facts": facts, "is_approver": is_approver}
		return token

	def allow(
		self, url: str, facts: dict | None = None, is_approver: bool = False, scope: str | None = None
	) -> dict[str, str]:
		"""A person signs in at the authorize address and taps Allow: the {"code", "state"} that comes back.

		scope: a wider scope that the person wrote into the address. facts and is_approver as in new_token.
		"""
		address, _separator, query = url.partition("?")
		assert address == f"https://{self.host}{client.OAUTH_PATH.format('authorize')}", address
		values = dict(parse_qsl(query))
		assert values["response_type"] == "code"
		assert values["code_challenge_method"] == "S256"
		assert values["client_id"] == self.site_id, "The sign-in names another registration."
		code = secrets.token_urlsafe(16)
		self.codes[code] = {
			**values,
			"token": self.new_token(scope or values["scope"], facts, is_approver),
			"scope": scope or values["scope"],
		}
		return {"code": code, "state": values["state"]}

	def process(self, reference: str) -> None:
		self.cards[reference]["status"] = "done"

	def remove(self, reference: str) -> None:
		self.cards[reference]["status"] = "gone"

	def resolve(self, host: str) -> str:
		if host != self.host:
			return self.previous_resolve(host)

		if self.down:
			raise errors.get_error("unreachable", host)

		return ADDRESS

	def send(self, host: str, method: str, path: str, body: bytes = b"", headers: dict | None = None):
		"""One call, answered as churchit would: (HTTP status, JSON object)."""
		if host != self.host:
			return self.previous_send(host, method, path, body, headers)

		path, _separator, query = path.partition("?")
		if path.startswith(client.OAUTH_PATH.format("")):
			return self.answer_oauth(path.rpartition(".")[2], method, body, headers or {})

		function = path.removeprefix(PATH)
		self.calls.append(f"ibt_people.{function}")
		if self.down:
			raise errors.get_error("unreachable", host)

		headers = headers or {}
		assert headers.get("Accept") == "application/json", "Every call asks for JSON."
		try:
			message = self.answer(function, method, path, query, body, headers)
		except Refusal as refusal:
			return HTTP_STATUSES.get(refusal.exc_type, 417), get_error_body(refusal.exc_type)

		if function == "receive_contact" and self.lose_answers:
			raise errors.get_error("unreachable", host)

		return 200, {"message": message}

	def answer_oauth(self, function: str, method: str, body: bytes, headers: dict) -> tuple[int, dict]:
		"""Frappe's own get_token and revoke_token: a form in, and an answer with no message."""
		if self.down:
			raise errors.get_error("unreachable", self.host)

		assert method == "POST" and headers["Content-Type"] == "application/x-www-form-urlencoded"
		values = dict(parse_qsl(body.decode()))
		if function == "revoke_token":
			self.revoked.append(values["token"])
			self.tokens.pop(values["token"], None)
			return 200, {}

		grant = self.codes.pop(values["code"], None)
		if (
			not grant
			or values["grant_type"] != "authorization_code"
			or values["client_id"] != grant["client_id"]
			or values["redirect_uri"] != grant["redirect_uri"]
			or sign_in.get_challenge(values["code_verifier"]) != grant["code_challenge"]
		):
			return 400, {"error": "invalid_grant", "error_description": CHURCH_TEXT}

		return 200, {
			"access_token": grant["token"],
			"refresh_token": f"refresh-{grant['token']}",
			"token_type": "Bearer",
			"expires_in": 3600,
			"scope": grant["scope"],
		}

	def answer(self, function: str, method: str, path: str, query: str, body: bytes, headers: dict):
		if self.refuse:
			raise Refusal(self.refuse)

		if function not in ENDPOINTS or not path.startswith(PATH):
			raise Refusal("InvalidCall")

		allowed_method, is_signed = ENDPOINTS[function]
		if method != allowed_method:
			raise Refusal("PermissionError")

		if is_signed:
			self.check_signature(method, path, query, body, headers)
		elif method == "POST" and headers.get("Content-Type") != "application/json":
			raise Refusal("TypeError")

		data = get_body(body, method)
		if function == "connect":
			return self.connect(data, headers)

		return getattr(self, function)(data)

	def check_signature(self, method: str, path: str, query: str, body: bytes, headers: dict) -> None:
		"""get_signed_site of churchit, with the real client.sign."""
		if method == "POST":
			assert headers.get("Content-Type") == "application/octet-stream", "A signed POST is a raw body."

		site_id, moment, nonce, signature = (headers.get(name) or "" for name in SIGNATURE_HEADERS)
		if not is_signature_shape(moment, nonce, signature):
			raise Refusal("SignatureRefused")

		if abs(int(time.time()) - int(moment)) > CLOCK_WINDOW:
			raise Refusal("WrongClock")

		# Exactly as register_site gave it, also in its letter case.
		if site_id != self.site_id:
			raise Refusal("UnknownSite")

		expected = client.sign(site_id, self.key, method, path, query, body, now=int(moment), nonce=nonce)
		if not hmac.compare_digest(expected["X-Ibt-Signature"], signature) or nonce in self.nonces:
			raise Refusal("SignatureRefused")

		self.nonces.add(nonce)

	def check_open(self) -> None:
		"""Cards and facts need the switch on and an Approved registration."""
		if not self.accepts:
			raise Refusal("ConnectedSitesOff")

		if self.status in CLOSED_STATUSES:
			raise Refusal(CLOSED_STATUSES[self.status])

	def get_churches(self) -> list[dict]:
		return [
			{
				"church": church,
				"title": title,
				"contact_line": None if church in self.not_public else self.contact_lines.get(church),
				"is_public": church not in self.not_public,
			}
			for church, title in self.churches
		]

	def get_site_info(self, data: dict) -> dict:
		return {"interface": 1, "title": self.title, "accepts": self.accepts}

	def register_site(self, data: dict) -> dict:
		"""A new registration with a new id and key, as churchit makes one for each call."""
		if not self.accepts:
			raise Refusal("ConnectedSitesOff")

		app = data.get("app")
		if not (isinstance(app, str) and 1 <= len(app) <= 40):
			raise Refusal("InvalidCall")

		redirect = urlsplit(str(data.get("redirect_uri") or ""))
		if redirect.scheme not in ("http", "https") or not redirect.hostname:
			raise Refusal("InvalidRedirect")

		self.site_id, self.key, self.status = secrets.token_hex(5), secrets.token_urlsafe(32), "Registered"
		self.was_approved = False
		return {"site": self.site_id, "key": self.key, "title": self.title, "interface": 1}

	def connect(self, data: dict, headers: dict) -> dict:
		"""With no member_key it links nobody: only the church office speaks with this app."""
		grant = self.tokens.pop((headers.get("Authorization") or "").removeprefix("Bearer "), None)
		if not grant:
			raise Refusal("NotAConnectToken")

		if not self.accepts:
			raise Refusal("ConnectedSitesOff")

		if self.status in ("Refused", "Stopped"):
			raise Refusal(CLOSED_STATUSES[self.status])

		member_key = data.get("member_key")
		if member_key is not None and not MEMBER_KEY.fullmatch(str(member_key)):
			raise Refusal("InvalidCall")

		if "ibt.church" in grant["scope"].split() and grant["is_approver"]:
			self.status = "Approved"
		elif self.status in ("Registered", "Stopped by the app"):
			self.status = "Waiting"

		if member_key:
			self.members[member_key] = grant["facts"]

		is_approved = self.status == "Approved"
		return {
			"status": self.status,
			"accepts": self.accepts,
			"title": self.title,
			"adult_age": self.adult_age,
			"churches": self.get_churches() if is_approved else [],
			"member": grant["facts"] if member_key and is_approved else None,
		}

	def get_connection(self, data: dict) -> dict:
		is_approved = self.status == "Approved"
		return {
			"status": self.status,
			"accepts": self.accepts,
			"title": self.title,
			"adult_age": self.adult_age,
			"churches": self.get_churches() if is_approved else [],
		}

	def get_members(self, data: dict) -> dict:
		self.check_open()
		keys = get_names(data, "member_keys")
		return {"members": {key: self.members.get(key) for key in keys}}

	def receive_contact(self, data: dict) -> dict:
		"""receive_contact of churchit, in its order: the check, the church, the reference, the daily cap."""
		self.check_open()
		contact = data.get("contact")
		if get_invalid_field(contact):
			raise Refusal("ContactRefused")

		# Without a church it belongs to the main church there.
		churches = [church for church, _title in self.churches]
		if (contact.get("church") or next(iter(churches), None)) not in churches:
			raise Refusal("ChurchNotInConnection")

		reference = contact["reference"]
		if reference not in self.cards:
			if len(self.cards) >= self.cards_per_day:
				raise Refusal("DailyCapReached")

			name = f"CONN-{len(self.cards) + 1:05d}"
			self.cards[reference] = {"name": name, "contact": contact, "status": "waiting"}

		return {"doctype": CARD, "name": self.cards[reference]["name"]}

	def get_contact_statuses(self, data: dict) -> dict:
		references = get_names(data, "references")
		if not self.was_approved:
			raise Refusal(CLOSED_STATUSES[self.status])

		return {
			"statuses": {
				reference: self.cards[reference]["status"] if reference in self.cards else "unknown"
				for reference in references
				if reference not in self.left_out
			}
		}

	def withdraw_contact(self, data: dict) -> dict:
		"""A reference that never came still answers withdrawn."""
		if not REFERENCE.fullmatch(str(data.get("reference") or "")):
			raise Refusal("InvalidCall")

		if not self.was_approved:
			raise Refusal(CLOSED_STATUSES[self.status])

		if card := self.cards.get(data["reference"]):
			card.update({"contact": None, "status": "gone"})

		return {"withdrawn": True}

	def unlink_member(self, data: dict) -> dict:
		self.members.pop(str(data.get("member_key")), None)
		return {"unlinked": True}

	def disconnect(self, data: dict) -> dict:
		if self.status in ("Registered", "Waiting", "Approved"):
			self.status = "Stopped by the app"

		return {"status": self.status}


def is_signature_shape(moment: str, nonce: str, signature: str) -> bool:
	"""The headers of a signature: a whole number of seconds, a nonce and a v1 signature."""
	return moment.isdigit() and bool(NONCE.fullmatch(nonce)) and bool(SIGNATURE.fullmatch(signature))


def get_body(body: bytes, method: str) -> dict:
	"""The JSON object of a POST body (64 KB or less), as churchit reads it after the signature check."""
	if method != "POST":
		return {}

	try:
		data = json.loads(body) if len(body) <= MAX_BODY else None
	except ValueError:
		data = None

	if not isinstance(data, dict):
		raise Refusal("InvalidCall")

	return data


def get_names(data: dict, key: str) -> list:
	names = data.get(key)
	if not isinstance(names, list) or not 1 <= len(names) <= MAX_NAMES:
		raise Refusal("InvalidCall")

	return names


def get_error_body(exc_type: str) -> dict:
	"""A Frappe error answer: the class name, and texts that the layer must drop."""
	return {
		"exc_type": exc_type,
		"exception": f"churchit.cit_people.connected_sites.{exc_type}: {CHURCH_TEXT}",
		"_server_messages": json.dumps([json.dumps({"message": CHURCH_TEXT})]),
	}


def remove_site(host: str) -> None:
	"""Delete the row of a church website, its churches, its links and its key, with no hook and no call."""
	frappe.db.delete(connections.LINK, {"site": host})
	frappe.db.delete(connections.SITE_CHURCH, {"parenttype": connections.SITE, "parent": host})
	frappe.db.delete(connections.SITE, {"name": host})
	delete_all_passwords_for(connections.SITE, host)


def make_contact(church: str | None = None, **values) -> dict:
	"""A valid contact with invented data, a new reference and is_adult True."""
	contact = {
		"reference": str(uuid.uuid4()),
		"source_app": "Evangelizeit",
		"first_name": "Theophilus",
		"last_name": "Testwell",
		"email": "theophilus.testwell@example.com",
		"phone": "+1 555 0142",
		"address": None,
		"message": "Please pray for my family.",
		"wants": ["pray", "visit"],
		"how_heard": "Evangelizeit: The Romans Road",
		"church": church,
		"language": "en",
		"church_news": False,
		"consent_method": "On the page",
		"consent_wording": "The church may contact me about my reply.",
		"consented_at": "2026-12-20T10:00:00",
		"is_adult": True,
	}
	return {**contact, **values}
