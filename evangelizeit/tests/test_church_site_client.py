# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The signed calls to a church website: the address, the signature and the answer check."""

import datetime
import hashlib
import json
import socket
import ssl
import tempfile
import threading
import time
from collections.abc import Callable
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import frappe
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from frappe.tests import IntegrationTestCase

from evangelizeit import connections
from evangelizeit.church_sites import client, errors, web
from evangelizeit.tests.fake_church_site import CHURCH_TEXT, HTTP_STATUSES, FakeChurchSite, get_error_body

VECTOR_KEY = "test-site-key-not-secret-0123456789abcdefgh"
VECTOR_TIME = 1766217600
VECTOR_NONCE = "Zm9vYmFyYmF6cXV4cXV1eA"
VECTOR_BODY = b'{"name":"CONN-00042"}'
REFUSED = (
	"ConnectedSitesOff",
	"NotAConnectToken",
	"SiteWaiting",
	"SiteStopped",
	"SiteRefused",
	"NotInChurch",
	"UnknownSite",
	"SignatureRefused",
	"InvalidRedirect",
	"ContactRefused",
	"ChurchNotInConnection",
	"AppNotAllowed",
	"CardOfAnotherSite",
)
NO_ANSWER = ("WrongClock", "TooManyWaiting", "DailyCapReached", "RateLimitExceededError")

CHURCH = {"church": "CHR-01", "title": "Grace Church", "contact_line": "555 0100", "is_public": True}
CONNECTION = {
	"status": "Approved",
	"accepts": True,
	"title": "Grace Church",
	"adult_age": 18,
	"churches": [CHURCH],
}


class TestSignature(IntegrationTestCase):
	def test_sign_gives_the_vector_of_both_test_suites(self):
		self.assertEqual(
			hashlib.sha256(VECTOR_BODY).hexdigest(),
			"0a7a785ef242e44c5f193acbb6bf91e77b3edb751470cfff5924b972f5aa40f2",
		)
		headers = client.sign(
			"site-id",
			VECTOR_KEY,
			"POST",
			"/api/method/ibt_people.withdraw_contact",
			"",
			VECTOR_BODY,
			now=VECTOR_TIME,
			nonce=VECTOR_NONCE,
		)
		self.assertEqual(
			headers,
			{
				"X-Ibt-Site": "site-id",
				"X-Ibt-Time": "1766217600",
				"X-Ibt-Nonce": VECTOR_NONCE,
				"X-Ibt-Signature": "v1=4f851d10bbafdd93e27fa3a6c5d99023b2df17334576f9f738205a3539282ee6",
			},
		)

		headers = client.sign(
			"site-id",
			VECTOR_KEY,
			"GET",
			"/api/method/ibt_people.get_connection",
			"",
			b"",
			now=VECTOR_TIME,
			nonce=VECTOR_NONCE,
		)
		self.assertEqual(
			headers["X-Ibt-Signature"], "v1=0360d6d1a95ffdecb3bcdbca7845ce21dbc8b7b850f10d80fe7c1ba64b1abee5"
		)

	def test_each_call_gets_a_new_nonce_of_22_characters(self):
		first = client.sign("site-id", VECTOR_KEY, "GET", "/api/method/ibt_people.get_connection", "", b"")
		second = client.sign("site-id", VECTOR_KEY, "GET", "/api/method/ibt_people.get_connection", "", b"")
		self.assertEqual(len(first["X-Ibt-Nonce"]), 22)
		self.assertNotEqual(first["X-Ibt-Nonce"], second["X-Ibt-Nonce"])


class TestAnswerCheck(IntegrationTestCase):
	def test_each_error_class_of_the_church_website_gives_its_code(self):
		for error_class, exc_types in (
			(errors.ChurchRefused, REFUSED),
			(errors.ChurchUnreachable, NO_ANSWER),
		):
			for exc_type in exc_types:
				with self.subTest(exc_type=exc_type):
					error = self.get_error(HTTP_STATUSES[exc_type], get_error_body(exc_type))
					self.assertIs(type(error), error_class)
					self.assertEqual(error.code, exc_type)

	def test_an_answer_that_nobody_can_read_is_no_answer_now(self):
		"""Such as another state of churchit, or a website that moved. It is never a refusal."""
		cases = (
			(500, get_error_body("ValidationError"), "unreachable"),
			(503, {}, "unreachable"),
			(429, get_error_body("SomethingNew"), "unreachable"),
			(302, {}, "redirect"),
			(404, get_error_body("SiteStopped"), "interface"),
			(417, get_error_body("SomethingNew"), "interface"),
			(403, get_error_body("PermissionError"), "interface"),
			(200, {"data": []}, "answer"),
		)
		for status, answer, code in cases:
			with self.subTest(status=status, code=code):
				error = self.get_error(status, answer)
				self.assertIs(type(error), errors.ChurchUnreachable)
				self.assertEqual(error.code, code)

	def test_each_message_is_this_sites_own_text(self):
		for exc_type in (*REFUSED, *NO_ANSWER, "ValidationError"):
			error = self.get_error(HTTP_STATUSES[exc_type], get_error_body(exc_type))
			self.assertNotIn(CHURCH_TEXT, str(error))
			self.assertEqual(str(error), str(errors.get_error(error.code, "Grace Church")))

	def test_a_2xx_answer_gives_its_message(self):
		self.assertEqual(
			client.get_message(200, {"message": {"status": "Approved"}}, "Grace Church"),
			{"status": "Approved"},
		)

	def get_error(self, status: int, answer: dict) -> errors.ChurchError:
		with self.assertRaises(errors.ChurchError) as context:
			client.get_message(status, answer, "Grace Church")

		return context.exception


class TestCallsThroughTheFake(IntegrationTestCase):
	def test_a_key_that_is_missing_or_wrong_spoils_no_other(self):
		"""None: the church website does not say it, so this site keeps what it knows."""
		cases = (
			("title", (None, 5, "<b>Grace Church</b>", "G" * 81), None),
			("adult_age", (None, "18", True, 18.5, 0, -1, 151), None),
			("accepts", (None, "no"), True),
			("churches", (None, CHURCH, "CHR-01"), None),
		)
		with FakeChurchSite() as church:
			site = frappe.get_doc(connections.SITE, church.host)
			for key, values, read in cases:
				for value in values:
					church.get_connection = lambda data, answer={**CONNECTION, key: value}: answer
					with self.subTest(key=key, value=value):
						self.assertEqual(client.get_connection(site), {**CONNECTION, key: read})

			for answer in (None, [], {}, {**CONNECTION, "status": "Paused"}):
				church.get_connection = lambda data, answer=answer: answer
				with self.subTest(answer=answer), self.assertRaises(errors.ChurchUnreachable) as context:
					client.get_connection(site)

				self.assertEqual(context.exception.code, "answer")

	def test_a_church_that_nobody_can_read_is_left_out(self):
		"""It needs an id and a title. Without is_public it is not public."""
		cases = (
			("church", ("CHR/01", "", "C" * 40, "<b>", 1, None), None),
			("title", ("<b>Grace Church</b>", "G" * 81, 1, None), None),
			("contact_line", ("Call us > now", "5" * 141, 1, None), {"contact_line": None}),
			("is_public", (1, "yes", None), {"is_public": False}),
		)
		other = {**CHURCH, "church": "CHR-02"}
		with FakeChurchSite() as church:
			site = frappe.get_doc(connections.SITE, church.host)
			for key, values, read in cases:
				for value in values:
					rows = [{**CHURCH, key: value}, "CHR-03", other]
					church.get_connection = lambda data, rows=rows: {**CONNECTION, "churches": rows}
					expected = [other] if read is None else [{**CHURCH, **read}, other]
					with self.subTest(key=key, value=value):
						self.assertEqual(client.get_connection(site)["churches"], expected)

	def test_the_facts_of_a_member(self):
		"""None: the member left. An answer that is no facts is left out."""
		nothing = {"church": None, "age_status": None, "leader_churches": []}
		facts = {"church": "CHR-01", "age_status": "minor", "leader_churches": ["CHR-01"]}
		cases = (
			(None, None),
			(facts, facts),
			({}, nothing),
			({"church": "other/CHR-01", "age_status": "17", "leader_churches": "CHR-01"}, nothing),
			({**facts, "leader_churches": ["CHR-01", "other/CHR-01", None]}, facts),
		)
		with FakeChurchSite() as church:
			site = frappe.get_doc(connections.SITE, church.host)
			church.connect = lambda data, headers: {**CONNECTION, "member": church.members["anna"]}
			for given, read in cases:
				church.members["anna"] = given
				with self.subTest(given=given):
					self.assertEqual(client.get_members(site, ["anna"]), {"anna": read})
					self.assertEqual(client.connect(site, "token", "anna")["member"], read)

			for given in ("left", [], False):
				church.members["anna"] = given
				with self.subTest(given=given):
					self.assertEqual(client.get_members(site, ["anna"]), {})
					self.assertIsNone(client.connect(site, "token", "anna")["member"])

	def test_a_church_website_is_one_by_its_mark(self):
		with FakeChurchSite() as church:
			church.get_site_info = lambda data: {"interface": 1}
			self.assertEqual(client.get_site_info(church.host), {"title": None, "accepts": True})
			church.get_site_info = lambda data: {"title": "A blog", "accepts": True}
			with self.assertRaises(errors.ChurchUnreachable):
				client.get_site_info(church.host)

	def test_an_id_or_a_token_that_no_header_can_hold(self):
		"""Else each call with it would stop the job."""
		with FakeChurchSite() as church:
			site = frappe.get_doc(connections.SITE, church.host)
			for value in ("a\nb", "a\x00b", "Gráce", "", None):
				church.register_site = lambda data, value=value: {"site": value, "key": "key"}
				token = {"access_token": value, "scope": "ibt.member"}
				with (
					self.subTest(value=value),
					patch.object(church, "answer_oauth", return_value=(200, token)),
				):
					for action, args in (
						(client.register_site, (church.host, "")),
						(client.exchange_code, (site, "", "", "")),
					):
						with self.assertRaises(errors.ChurchUnreachable) as context:
							action(*args)

						self.assertEqual(context.exception.code, "answer")

	def test_a_good_answer_gives_the_registration(self):
		lines = {"CHR-01": "Grace Church · 555 0100", "CHR-02": "Grace North · 555 0102"}
		churches = [("CHR-01", "Grace Church"), ("CHR-02", "Grace North")]
		with FakeChurchSite(churches=churches, contact_lines=lines, not_public=["CHR-02"]) as church:
			connection = client.get_connection(frappe.get_doc(connections.SITE, church.host))

		self.assertEqual(
			connection,
			{
				"status": "Approved",
				"accepts": True,
				"title": "Grace Church",
				"adult_age": 18,
				"churches": [
					{
						"church": "CHR-01",
						"title": "Grace Church",
						"contact_line": "Grace Church · 555 0100",
						"is_public": True,
					},
					{"church": "CHR-02", "title": "Grace North", "contact_line": None, "is_public": False},
				],
			},
		)

	def test_a_host_that_did_not_answer_raises_at_once_later_in_the_job(self):
		with FakeChurchSite() as church:
			site = frappe.get_doc(connections.SITE, church.host)
			church.down = True
			for _attempt in range(2):
				with self.assertRaises(errors.ChurchUnreachable) as context:
					client.disconnect(site)

				self.assertEqual(context.exception.code, "unreachable")

			self.assertEqual(church.calls, ["ibt_people.disconnect"])

			frappe.flags.pop("eit_unreachable_hosts")
			with self.assertRaises(errors.ChurchUnreachable):
				client.disconnect(site)

			self.assertEqual(len(church.calls), 2)

	def test_a_refused_call_is_not_remembered(self):
		with FakeChurchSite() as church:
			site = frappe.get_doc(connections.SITE, church.host)
			church.refuse = "SiteStopped"
			for _attempt in range(2):
				with self.assertRaises(errors.ChurchRefused):
					client.disconnect(site)

			self.assertEqual(len(church.calls), 2)

	def test_failed_calls_log_the_code_and_the_place_once_an_hour(self):
		frappe.cache.delete_keys("ibt_fault:")
		with patch("frappe.deferred_insert.deferred_insert") as log, FakeChurchSite() as church:
			church.refuse = "SiteWaiting"
			for _attempt in range(2):
				with self.assertRaises(errors.ChurchRefused):
					client.disconnect(frappe.get_doc(connections.SITE, church.host))

		log.assert_called_once()
		fault = log.call_args.kwargs["records"]
		self.assertEqual(fault["method"], f"{church.host} ibt_people.disconnect SiteWaiting: ChurchRefused")
		self.assertIn("in get_message", fault["error"])


class TestAddress(IntegrationTestCase):
	def test_a_host_or_its_https_address_gives_the_host(self):
		cases = {
			"church.example.org": "church.example.org",
			" https://Church.Example.org/ ": "church.example.org",
			"https://church.example.org": "church.example.org",
			"bücher.example.org": "xn--bcher-kva.example.org",
		}
		for address, host in cases.items():
			with self.subTest(address=address):
				self.assertEqual(web.check_address(address), host)

	def test_other_addresses_are_refused(self):
		addresses = [
			"",
			"http://church.example.org",
			"https://church.example.org:8443",
			"https://anna@church.example.org",
			"https://church.example.org/connect",
			"https://church.example.org/?next=1",
			"https://church.example.org/#top",
			"ftp://church.example.org",
			"127.0.0.1",
			"https://[::1]/",
			"localhost",
			"church.localhost",
			"church.local",
			"church.internal",
			"router.lan",
			"printer.home.arpa",
			"hidden.onion",
			"church.test",
			"church.invalid",
			"church_site.example.org",
			"example",
			f"{'a' * 60}.{'b' * 60}.org",
		]
		for address in addresses:
			with self.subTest(address=address), self.assertRaises(frappe.ValidationError):
				web.check_address(address)

	def test_local_sites_only_with_the_site_config_key(self):
		with patch.dict(frappe.local.conf, {"developer_mode": 1, "allow_tests": 1}):
			with self.assertRaises(frappe.ValidationError):
				web.check_address("http://churchit.localhost:8018")

		with patch.dict(frappe.local.conf, {"eit_allow_local_church_sites": 1}):
			self.assertEqual(web.check_address("http://churchit.localhost:8018"), "churchit.localhost:8018")
			self.assertEqual(web.check_address("localhost:8000"), "localhost:8000")
			with self.assertRaises(frappe.ValidationError):
				web.check_address("church.local")


NOT_PUBLIC = (
	"10.0.0.5",
	"172.16.0.1",
	"192.168.1.1",
	"127.0.0.1",
	"0.0.0.0",
	"169.254.169.254",
	"100.64.0.1",
	"240.0.0.1",
	"255.255.255.255",
	"224.0.0.1",
	"198.51.100.7",
	"::",
	"::1",
	"fe80::1",
	"fc00::1",
	"ff0e::1",
	"2001:db8::1",
	"::ffff:127.0.0.1",
	"::ffff:10.0.0.5",
	"::127.0.0.1",
	"::a9fe:a9fe",
	"64:ff9b::a9fe:a9fe",
	"64:ff9b::7f00:1",
	"::ffff:0:127.0.0.1",
	"fec0::1",
)
PUBLIC = ("93.184.215.14", "2606:4700::1111", "::ffff:8.8.8.8", "64:ff9b::808:808")
LOCAL = {"eit_allow_local_church_sites": 1}


def answer_with(*addresses: str, names: list | None = None):
	"""Patch getaddrinfo to give these addresses for every name, and to note each name in names."""

	def getaddrinfo(name, port, *args, **kwargs):
		if names is not None:
			names.append(name)

		return [
			(
				socket.AF_INET6 if ":" in address else socket.AF_INET,
				socket.SOCK_STREAM,
				6,
				"",
				(address, port),
			)
			for address in addresses
		]

	return patch("socket.getaddrinfo", getaddrinfo)


def json_reply(message) -> tuple[int, dict, bytes]:
	return 200, {"Content-Type": "application/json"}, json.dumps({"message": message}).encode()


class LocalServer:
	"""A web server on 127.0.0.1 in a thread. reply(path) gives the status, the headers and the body."""

	def __init__(self, reply: Callable[[str], tuple[int, dict, bytes]], tls: ssl.SSLContext | None = None):
		self.reply = reply
		self.requests: list[dict] = []
		self.names: list[str] = []
		server = self

		class Handler(BaseHTTPRequestHandler):
			def do_GET(self):
				server.answer(self)

			do_POST = do_GET

			def log_message(self, *args):
				pass

		self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
		self.httpd.daemon_threads = True
		self.httpd.block_on_close = False
		# A call that the client gave up on (a timeout or a refused certificate) is no test failure.
		self.httpd.handle_error = lambda request, client_address: None
		if tls:
			tls.sni_callback = lambda tls_socket, name, context: self.names.append(name)
			self.httpd.socket = tls.wrap_socket(self.httpd.socket, server_side=True)

		self.port = self.httpd.server_address[1]

	def answer(self, handler: BaseHTTPRequestHandler) -> None:
		length = int(handler.headers.get("Content-Length") or 0)
		self.requests.append(
			{
				"method": handler.command,
				"path": handler.path,
				"host": handler.headers["Host"],
				"body": handler.rfile.read(length),
			}
		)
		status, headers, body = self.reply(handler.path)
		handler.send_response(status)
		for name, value in {**headers, "Content-Length": str(len(body))}.items():
			handler.send_header(name, value)

		handler.end_headers()
		handler.wfile.write(body)

	def __enter__(self):
		threading.Thread(target=self.httpd.serve_forever, args=(0.05,), daemon=True).start()
		return self

	def __exit__(self, *exc_info):
		self.httpd.shutdown()
		self.httpd.server_close()


def answer_slowly(server: socket.socket, start: bytes | None) -> None:
	"""Send start and then a byte every 0.05 seconds, for as long as the other side listens. None: send nothing."""
	connection, _address = server.accept()
	with connection, suppress(OSError):
		if start is None:
			connection.recv(1)
			time.sleep(3)
			return

		connection.sendall(start)
		while True:
			connection.sendall(b" ")
			time.sleep(0.05)


def make_certificates(directory: Path, name: str) -> tuple[Path, ssl.SSLContext]:
	"""A test CA file, and a TLS server context with a certificate of that CA for the name."""
	now = datetime.datetime.now(datetime.UTC)
	ca_key = ec.generate_private_key(ec.SECP256R1())
	ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Evangelizeit test CA")])
	ca = (
		x509.CertificateBuilder()
		.subject_name(ca_name)
		.issuer_name(ca_name)
		.public_key(ca_key.public_key())
		.serial_number(x509.random_serial_number())
		.not_valid_before(now - datetime.timedelta(minutes=5))
		.not_valid_after(now + datetime.timedelta(hours=1))
		.add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
		.add_extension(
			x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True
		)
		.add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
		.sign(ca_key, hashes.SHA256())
	)
	key = ec.generate_private_key(ec.SECP256R1())
	certificate = (
		x509.CertificateBuilder()
		.subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)]))
		.issuer_name(ca_name)
		.public_key(key.public_key())
		.serial_number(x509.random_serial_number())
		.not_valid_before(now - datetime.timedelta(minutes=5))
		.not_valid_after(now + datetime.timedelta(hours=1))
		.add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False)
		.add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
		.add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
		.add_extension(
			x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False
		)
		.sign(ca_key, hashes.SHA256())
	)
	ca_file = directory / f"{name}-ca.pem"
	ca_file.write_bytes(ca.public_bytes(serialization.Encoding.PEM))
	chain = directory / f"{name}.pem"
	chain.write_bytes(
		certificate.public_bytes(serialization.Encoding.PEM)
		+ key.private_bytes(
			serialization.Encoding.PEM,
			serialization.PrivateFormat.PKCS8,
			serialization.NoEncryption(),
		)
	)
	context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
	context.load_cert_chain(chain)
	return ca_file, context


class TestGuardedAddress(IntegrationTestCase):
	def test_a_name_with_an_address_that_is_not_public_is_refused(self):
		for address in NOT_PUBLIC:
			with self.subTest(address=address), answer_with(address):
				self.assert_unreachable(lambda: web.resolve("church.example.org"))

	def test_every_address_of_the_name_must_be_public(self):
		for address in NOT_PUBLIC[:3]:
			with self.subTest(address=address), answer_with("93.184.215.14", address):
				self.assert_unreachable(lambda: web.resolve("church.example.org"))

		with answer_with(*PUBLIC):
			self.assertEqual(web.resolve("church.example.org"), "93.184.215.14")

		for address in PUBLIC:
			with self.subTest(address=address), answer_with(address):
				self.assertEqual(web.resolve("church.example.org"), address)

	def test_a_name_without_an_address_is_unreachable(self):
		with patch("socket.getaddrinfo", side_effect=socket.gaierror(socket.EAI_NONAME, "unknown")):
			self.assert_unreachable(lambda: web.resolve("church.example.org"))

		with answer_with():
			self.assert_unreachable(lambda: web.resolve("church.example.org"))

	def test_loopback_only_with_the_site_config_key(self):
		with answer_with("127.0.0.1"):
			with patch.dict(frappe.local.conf, {"developer_mode": 1, "allow_tests": 1}):
				self.assert_unreachable(lambda: web.resolve("church.example.org"))

			with patch.dict(frappe.local.conf, LOCAL):
				self.assertEqual(web.resolve("church.localhost:8018"), "127.0.0.1")

		with answer_with("10.0.0.5"), patch.dict(frappe.local.conf, LOCAL):
			self.assert_unreachable(lambda: web.resolve("church.localhost:8018"))

	def test_the_address_of_a_site(self):
		self.assertEqual(web.get_url("church.example.org"), "https://church.example.org")
		self.assertEqual(web.get_url("church.localhost:8018"), "http://church.localhost:8018")

	def assert_unreachable(self, action: Callable) -> None:
		with self.assertRaises(errors.ChurchUnreachable) as context:
			action()

		self.assertEqual(context.exception.code, "unreachable")


class TestGuardedSend(IntegrationTestCase):
	def test_a_call_goes_to_the_checked_address_with_the_host(self):
		names = []
		with LocalServer(lambda path: json_reply({"status": "Approved"})) as server:
			host = f"church.localhost:{server.port}"
			with answer_with("127.0.0.1", names=names), patch.dict(frappe.local.conf, LOCAL):
				status, answer = web.send(host, "POST", "/api/method/ibt_people.disconnect", b'{"a":1}')

		self.assertEqual((status, answer), (200, {"message": {"status": "Approved"}}))
		# The guard looks up the name once; the connection goes to the address that it checked.
		self.assertEqual(names, ["church.localhost", "127.0.0.1"])
		self.assertEqual(
			server.requests,
			[
				{
					"method": "POST",
					"path": "/api/method/ibt_people.disconnect",
					"host": host,
					"body": b'{"a":1}',
				}
			],
		)

	def test_a_redirect_is_not_followed(self):
		def reply(path):
			return 302, {"Location": "/api/method/other"}, b""

		with LocalServer(reply) as server:
			host = f"church.localhost:{server.port}"
			with (
				answer_with("127.0.0.1"),
				patch.dict(frappe.local.conf, LOCAL),
				patch("frappe.deferred_insert.deferred_insert"),
			):
				self.assertEqual(web.send(host, "GET", "/api/method/ibt_people.get_site_info"), (302, {}))
				with self.assertRaises(errors.ChurchUnreachable) as context:
					client.request(host, "Grace Church", "GET", "/api/method/ibt_people.get_site_info")

		self.assertEqual(context.exception.code, "redirect")
		self.assertEqual(len(server.requests), 2)

	def test_nobody_reads_an_answer_over_256_kb(self):
		def reply(path):
			size = int(path.rpartition("/")[2])
			text = "a" * (size - len(json.dumps({"message": ""})))
			return 200, {"Content-Type": "application/json"}, json.dumps({"message": text}).encode()

		with LocalServer(reply) as server:
			host = f"church.localhost:{server.port}"
			with answer_with("127.0.0.1"), patch.dict(frappe.local.conf, LOCAL):
				self.assertEqual(web.send(host, "GET", f"/{web.MAX_ANSWER}")[0], 200)
				for size in (web.MAX_ANSWER + 1, 300 * 1024):
					with self.subTest(size=size), self.assertRaises(errors.ChurchUnreachable) as context:
						web.send(host, "GET", f"/{size}")

					self.assertEqual(context.exception.code, "answer")

	def test_an_answer_that_is_not_a_json_object_has_no_message(self):
		bodies = [b"<html>Grace Church</html>", b"[1, 2]", b'"text"', b"[" * 5000 + b"]" * 5000, b"\xff\xfe"]
		for body in bodies:
			with self.subTest(body=body[:20]), LocalServer(lambda path, body=body: (200, {}, body)) as server:
				host = f"church.localhost:{server.port}"
				with (
					answer_with("127.0.0.1"),
					patch.dict(frappe.local.conf, LOCAL),
					patch("frappe.deferred_insert.deferred_insert"),
				):
					self.assertEqual(web.send(host, "GET", "/"), (200, {}))
					with self.assertRaises(errors.ChurchUnreachable) as context:
						client.request(host, "Grace Church", "GET", "/")

				self.assertEqual(context.exception.code, "answer")

	def test_a_slow_answer_times_out(self):
		"""Also one that sends a byte now and then: in a TLS handshake, the status, a header or the body."""
		answers = {
			"nothing": ("church.localhost", None),
			"handshake": ("church.example.org", b"\x16\x03\x03\x40\x00"),
			"status": ("church.localhost", b"HTTP/1.1"),
			"header": ("church.localhost", b"HTTP/1.1 200 OK\r\nX-Slow:"),
			"body": ("church.localhost", b"HTTP/1.1 200 OK\r\nContent-Length: 9000\r\n\r\n"),
			"body with no length": ("church.localhost", b"HTTP/1.1 200 OK\r\n\r\n"),
		}
		for part, (name, start) in answers.items():
			with (
				self.subTest(part=part),
				socket.create_server(("127.0.0.1", 0)) as server,
				answer_with("127.0.0.1"),
				patch.dict(frappe.local.conf, LOCAL),
				patch.object(web, "CALL_LIMIT", 0.3),
			):
				threading.Thread(target=answer_slowly, args=(server, start), daemon=True).start()
				began = time.monotonic()
				with self.assertRaises(errors.ChurchUnreachable) as context:
					web.send(f"{name}:{server.getsockname()[1]}", "GET", "/")

				self.assertEqual(context.exception.code, "unreachable")
				self.assertGreaterEqual(time.monotonic() - began, 0.3)
				self.assertLess(time.monotonic() - began, 2)

	def test_a_closed_port_is_unreachable(self):
		with LocalServer(lambda path: json_reply({})) as server:
			host = f"church.localhost:{server.port}"

		with answer_with("127.0.0.1"), patch.dict(frappe.local.conf, LOCAL):
			with self.assertRaises(errors.ChurchUnreachable):
				web.send(host, "GET", "/")

	def test_a_local_site_only_with_the_site_config_key(self):
		with LocalServer(lambda path: json_reply({})) as server:
			for host in (f"church.localhost:{server.port}", f"localhost:{server.port}", "127.0.0.1"):
				for conf in ({}, {"developer_mode": 1, "allow_tests": 1}):
					with self.subTest(host=host, conf=conf), patch.dict(frappe.local.conf, conf):
						with answer_with("127.0.0.1"), self.assertRaises(errors.ChurchUnreachable):
							web.send(host, "GET", "/")

			with answer_with("127.0.0.1"), self.assertRaises(errors.ChurchUnreachable):
				web.send("church.example.org", "GET", "/")

			self.assertEqual(server.requests, [])
			with answer_with("127.0.0.1"), patch.dict(frappe.local.conf, LOCAL):
				self.assertEqual(web.send(f"localhost:{server.port}", "GET", "/"), (200, {"message": {}}))

	def test_tls_checks_the_name_of_the_host_at_the_checked_address(self):
		with tempfile.TemporaryDirectory() as directory:
			ca_file, tls = make_certificates(Path(directory), "church.example.org")
			other_ca_file, other_tls = make_certificates(Path(directory), "other.example.org")
			cases = [(ca_file, tls, True), (other_ca_file, other_tls, False), (other_ca_file, tls, False)]
			for trusted, context, is_accepted in cases:
				with (
					self.subTest(is_accepted=is_accepted),
					LocalServer(lambda path: json_reply({}), context) as server,
				):
					host = f"church.example.org:{server.port}"
					with (
						answer_with("127.0.0.1"),
						patch.dict(frappe.local.conf, LOCAL),
						patch("certifi.where", return_value=str(trusted)),
					):
						if is_accepted:
							self.assertEqual(web.send(host, "GET", "/"), (200, {"message": {}}))
						else:
							self.assertRaises(errors.ChurchUnreachable, web.send, host, "GET", "/")

				self.assertEqual(server.names, ["church.example.org"])
				self.assertEqual(
					[request["host"] for request in server.requests], [host] if is_accepted else []
				)
