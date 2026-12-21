# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The signed calls to a church website: the address, the signature and the answer check (cross_site.md 8.1)."""

import hashlib
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from evangelizeit import connections
from evangelizeit.church_sites import client, web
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
	"UnknownApp",
	"InvalidRedirect",
	"ContactRefused",
	"ChurchNotInConnection",
	"AppNotAllowed",
	"CardOfAnotherSite",
)
BUSY = ("TooManyWaiting", "DailyCapReached", "RateLimitExceededError")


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
		for exc_type in REFUSED:
			with self.subTest(exc_type=exc_type):
				error = self.get_error(HTTP_STATUSES[exc_type], get_error_body(exc_type))
				self.assertIsInstance(error, connections.ChurchRefused)
				self.assertEqual(error.code, exc_type)

		for exc_type in BUSY:
			with self.subTest(exc_type=exc_type):
				error = self.get_error(429, get_error_body(exc_type))
				self.assertIsInstance(error, connections.ChurchUnreachable)
				self.assertEqual(error.code, exc_type)

	def test_server_errors_busy_and_unknown_answers(self):
		cases = [
			(500, get_error_body("ValidationError"), connections.ChurchUnreachable, "unreachable"),
			(503, {}, connections.ChurchUnreachable, "unreachable"),
			(429, get_error_body("SomethingNew"), connections.ChurchUnreachable, "unreachable"),
			(302, {}, connections.ChurchRefused, "redirect"),
			(404, get_error_body("SiteStopped"), connections.ChurchRefused, "interface"),
			(417, get_error_body("ValidationError"), connections.ChurchRefused, "interface"),
			(403, get_error_body("PermissionError"), connections.ChurchRefused, "interface"),
			(200, {"data": []}, connections.ChurchRefused, "answer"),
		]
		for status, answer, error_class, code in cases:
			with self.subTest(status=status, code=code):
				error = self.get_error(status, answer)
				self.assertIsInstance(error, error_class)
				self.assertEqual(error.code, code)

	def test_each_message_is_this_sites_own_text(self):
		for exc_type in (*REFUSED, *BUSY, "ValidationError"):
			error = self.get_error(HTTP_STATUSES[exc_type], get_error_body(exc_type))
			self.assertNotIn(CHURCH_TEXT, str(error))
			self.assertEqual(str(error), str(connections.get_error(error.code, "Grace Church")))

	def test_a_2xx_answer_gives_its_message(self):
		self.assertEqual(
			client.get_message(200, {"message": {"status": "Approved"}}, "Grace Church"),
			{"status": "Approved"},
		)

	def get_error(self, status: int, answer: dict) -> connections.ChurchError:
		with self.assertRaises(connections.ChurchError) as context:
			client.get_message(status, answer, "Grace Church")

		return context.exception


class TestCallsThroughTheFake(IntegrationTestCase):
	def test_markup_or_long_text_in_an_answer_is_refused(self):
		cases = [
			{"title": "<b>Grace Church</b>"},
			{"title": "G" * 81},
			{"contact_lines": {"CHR-01": "Call us > now"}},
			{"contact_lines": {"CHR-01": "5" * 141}},
		]
		for case in cases:
			with self.subTest(case=case), FakeChurchSite() as church:
				church.title = case.get("title", church.title)
				church.contact_lines = case.get("contact_lines", {})
				with self.assertRaises(connections.ChurchRefused) as context:
					client.get_connection(frappe.get_doc(connections.SITE, church.host))

				self.assertEqual(context.exception.code, "answer")

	def test_a_good_answer_gives_the_registration(self):
		with FakeChurchSite(contact_lines={"CHR-01": "Grace Church · 555 0100"}) as church:
			connection = client.get_connection(frappe.get_doc(connections.SITE, church.host))

		self.assertEqual(
			connection,
			{
				"status": "Approved",
				"accepts": True,
				"title": "Grace Church",
				"churches": [
					{"church": "CHR-01", "title": "Grace Church", "contact_line": "Grace Church · 555 0100"}
				],
			},
		)

	def test_a_host_that_did_not_answer_raises_at_once_later_in_the_job(self):
		with FakeChurchSite() as church:
			site = frappe.get_doc(connections.SITE, church.host)
			church.down = True
			for _attempt in range(2):
				with self.assertRaises(connections.ChurchUnreachable) as context:
					client.disconnect(site)

				self.assertEqual(context.exception.code, "unreachable")

			self.assertEqual(church.calls, ["ibt_people.disconnect"])

			frappe.flags.pop("eit_unreachable_hosts")
			with self.assertRaises(connections.ChurchUnreachable):
				client.disconnect(site)

			self.assertEqual(len(church.calls), 2)

	def test_a_refused_call_is_not_remembered(self):
		with FakeChurchSite() as church:
			site = frappe.get_doc(connections.SITE, church.host)
			church.refuse = "SiteStopped"
			for _attempt in range(2):
				with self.assertRaises(connections.ChurchRefused):
					client.disconnect(site)

			self.assertEqual(len(church.calls), 2)

	def test_a_failed_call_logs_one_line_with_the_code(self):
		with FakeChurchSite() as church:
			church.refuse = "SiteWaiting"
			before = frappe.db.count("Error Log")
			with self.assertRaises(connections.ChurchRefused):
				client.disconnect(frappe.get_doc(connections.SITE, church.host))

		self.assertEqual(frappe.db.count("Error Log"), before + 1)
		log = frappe.get_last_doc("Error Log")
		self.assertEqual(log.error, f"{church.host} POST /api/method/ibt_people.disconnect SiteWaiting")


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
