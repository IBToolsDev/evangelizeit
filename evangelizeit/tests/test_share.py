# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The guest page, the reply form, the withdraw page and the Share tab."""

import json
import re
import time
from unittest.mock import Mock, patch
from uuid import uuid4

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, now_datetime, set_request
from frappe.utils.error import get_error_metadata
from frappe.utils.verified_command import get_signed_params
from frappe.website.serve import get_response

from evangelizeit import connections, member, sharing
from evangelizeit.api import guest, pages
from evangelizeit.api.boot import get_member
from evangelizeit.evangelizeit.doctype.eit_page.eit_page import insert_starter_pages
from evangelizeit.evangelizeit.doctype.eit_response.eit_response import EitResponse
from evangelizeit.evangelizeit.doctype.eit_settings.eit_settings import CONSENT_TEXT
from evangelizeit.tests.fake_church_site import FakeChurchSite
from evangelizeit.tests.fake_people import APP, HOOKS, use_fake_people
from evangelizeit.tests.transactions import use_savepoints
from evangelizeit.tests.users import LEADER_USER, MEMBER_A, MEMBER_B, make_test_users

LIMIT = 100 * 1024
KEY = "membersakey"


def get_mark(seconds_ago: int = 10) -> str:
	return get_signed_params({"opened": int(time.time()) - seconds_ago})


def make_form(**values) -> dict:
	return {
		"reference": str(uuid4()),
		"token": frappe.generate_hash(length=32),
		"opened": get_mark(),
		"first_name": "Maria",
		"wants": ["pray"],
		"consent": sharing.get_consent(values.get("language", "en")),
		"page": "romans-road",
		"key": KEY,
		**values,
	}


def send(**values) -> dict:
	return guest.send_reply(**make_form(**values))


def send_with_link(**values) -> str:
	"""Send a reply. The answer does not hold the delete link, because the page of the friend made it."""
	token = frappe.generate_hash(length=32)
	send(token=token, **values)
	return f"/g/withdraw/{token}"


def get_page_settings(html: str) -> dict:
	"""What the script of a guest page works with."""
	return json.loads(re.search(r'id="page">(.*?)</script>', html)[1])


class ShareTestCase(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_test_users()
		insert_starter_pages()

	def setUp(self):
		frappe.db.delete("Eit Response")
		frappe.db.set_value("User", MEMBER_A, "enabled", 1)
		frappe.db.set_value("Eit Page", {"name": ("like", "romans-road%")}, "is_published", 1)
		frappe.db.set_single_value(
			"System Settings", {"disable_document_sharing": 0, "country": "United States"}
		)
		frappe.db.set_single_value(
			"Eit Settings",
			{
				"safe_mode_for_everyone": 0,
				"ministry_name": "Test Ministry",
				"contact_line": "Call 555-0100",
				"consent_text": CONSENT_TEXT,
			},
		)
		member.set_value(MEMBER_A, member.SHARE_KEY, KEY)
		member.set_settings(MEMBER_A, safe_mode=False, name_on_links=True)
		# A reply is saved before the church app hears of it.
		self.enterContext(use_savepoints())

	def open(self, path: str, user: str = "Guest", **params) -> str:
		"""The HTML that a guest gets, or somebody who is signed in."""
		language = frappe.local.lang
		self.addCleanup(setattr, frappe.local, "lang", language)
		with self.set_user(user):
			set_request(path=path, query_string=params)
			frappe.local.form_dict = frappe._dict(params)
			frappe.local.lang = params.get("_lang", "en")
			response = get_response(path)
		frappe.local.lang = language
		frappe.local.request = None
		self.assertEqual(response.status_code, 200)
		self.assertNotIn("max-age", response.headers.get("Cache-Control", ""))
		return response.get_data(as_text=True)


class TestGuestPage(ShareTestCase):
	def test_a_guest_reads_every_step_and_finds_the_form(self):
		html = self.open("/g/romans-road", k=KEY)
		for reference in ("Romans 3:23", "Romans 6:23", "Romans 5:8", "Romans 10:9", "Romans 10:13"):
			self.assertIn(reference, html)
		self.assertIn("For all have sinned, and come short of the glory of God;", html)
		self.assertIn("Shared by Anna", html)
		self.assertIn('id="reply"', html)
		self.assertIn("Test Ministry will contact you.", html)
		self.assertNotIn(MEMBER_A, html)

	def test_every_published_page_and_chapter_stays_under_100_kb(self):
		for row in frappe.get_all("Eit Page", {"is_published": 1}, ["name", "kind", "variant_of"]):
			if row.variant_of:
				continue
			steps = frappe.db.count("Eit Page Step", {"parent": row.name})
			paths = [f"/g/{row.name}"]
			if row.kind in ("Book", "Scripture"):
				paths += [f"/g/{row.name}/{part}" for part in range(1, steps + 1)]
			for path in paths:
				with self.subTest(path=path):
					html = self.open(path)
					self.assertLess(len(html.encode()), LIMIT)
					self.assertNotIn("This page is no longer shared", html)

	def test_a_page_asks_nothing_from_another_site(self):
		html = self.open("/g/romans-road")
		loads = re.findall(r"""(?:src|href|url)\s*[=(]\s*["']?(https?://[^"')\s]+)""", html)
		self.assertEqual(loads, [])

	def test_the_name_of_the_sharer_shows_only_when_the_member_allows_it(self):
		self.assertNotIn("Shared by", self.open("/g/romans-road"))
		self.assertNotIn("Shared by", self.open("/g/romans-road", k="unknown"))

		member.set_settings(MEMBER_A, name_on_links=False)
		self.assertNotIn("Shared by", self.open("/g/romans-road", k=KEY))

		member.set_settings(MEMBER_A, name_on_links=True, safe_mode=True)
		self.assertNotIn("Shared by", self.open("/g/romans-road", k=KEY))

		member.set_settings(MEMBER_A, safe_mode=False)
		frappe.db.set_single_value("Eit Settings", "safe_mode_for_everyone", 1)
		self.assertNotIn("Shared by", self.open("/g/romans-road", k=KEY))

	def test_an_address_is_no_name_of_the_sharer(self):
		"""Some sign-in services give the address as the first name."""
		frappe.db.set_value("User", MEMBER_A, "first_name", MEMBER_A)
		self.addCleanup(frappe.db.set_value, "User", MEMBER_A, "first_name", "Anna")
		for path in ("/g/romans-road", "/g/yes"):
			with self.subTest(path):
				html = self.open(path, k=KEY)
				self.assertNotIn(MEMBER_A, html)
				self.assertNotIn("Shared by", html)
				self.assertNotIn("Your friend", html)

	def test_until_a_member_chooses_the_name_shows_unless_they_are_under_the_adult_age(self):
		member.set_value(MEMBER_A, member.NAME_ON_LINKS, None)
		for age, is_shown in (("adult", True), ("minor", False), (None, True)):
			with self.subTest(age=age), use_fake_people(ages={MEMBER_A: age}):
				self.assertEqual(get_member(MEMBER_A)["name_on_links"], is_shown)
				self.assertEqual("Shared by Anna" in self.open("/g/romans-road", k=KEY), is_shown)

	def test_a_member_under_18_can_turn_the_name_on(self):
		with use_fake_people(ages={MEMBER_A: "minor"}):
			member.set_settings(MEMBER_A, name_on_links=True)
			self.assertTrue(get_member(MEMBER_A)["name_on_links"])
			self.assertIn("Shared by Anna", self.open("/g/romans-road", k=KEY))

	def test_the_box_is_ticked_for_somebody_whom_the_church_counts_as_a_minor(self):
		"""Only for the person who opens the page. Nothing asks the church app about a guest."""
		minors = {MEMBER_A: "minor", "Guest": "minor"}
		for user, is_ticked in ((MEMBER_A, True), (MEMBER_B, False), ("Guest", False)):
			for path in ("/g/romans-road", "/g/yes"):
				with self.subTest(user=user, path=path), use_fake_people(ages=minors):
					box = re.search(r'<input[^>]*name="is_minor"[^>]*>', self.open(path, user=user, k=KEY))[0]
					self.assertEqual("checked" in box, is_ticked)

	def test_after_new_link_the_old_link_has_no_sharer(self):
		self.assertEqual(sharing.get_sharer(KEY), MEMBER_A)
		member.new_share_key(MEMBER_A)
		self.assertIsNone(sharing.get_sharer(KEY))
		html = self.open("/g/romans-road", k=KEY)
		self.assertIn("Romans 3:23", html)
		self.assertNotIn("Shared by", html)

		send()
		self.assertIsNone(frappe.get_last_doc("Eit Response").shared_by)

	def test_a_disabled_member_shares_nothing(self):
		frappe.db.set_value("User", MEMBER_A, "enabled", 0)
		self.assertIsNone(sharing.get_sharer(KEY))

	def test_the_page_speaks_the_language_of_the_friend_and_the_text_of_the_country(self):
		html = self.open("/g/romans-road", _lang="es")
		self.assertIn('<html lang="es"', html)
		self.assertIn("Por cuanto todos pecaron", html)

		frappe.db.set_single_value("System Settings", "country", "United Kingdom")
		self.assertIn("for all have sinned, and fall short", self.open("/g/romans-road"))

	def test_a_library_page_says_that_it_is_public_domain(self):
		for path in ("/g/reality", "/g/all-of-grace", "/g/all-of-grace/2"):
			with self.subTest(path=path):
				year = frappe.db.get_value("Eit Page", path.split("/")[2], "first_published")
				self.assertIn(f"Public domain. First published {year}.", self.open(path))

		frappe.db.set_single_value("System Settings", "country", "United Kingdom")
		self.assertIn("Public domain.", self.open("/g/gospel-of-john/3"))
		self.assertNotIn("Public domain", self.open("/g/romans-road"))

	def test_a_draft_and_an_unknown_part_are_not_shared(self):
		for path in ("/g/test-no-such-page", "/g/all-of-grace/99", "/g/romans-road/2"):
			with self.subTest(path=path):
				html = self.open(path)
				self.assertIn("This page is no longer shared", html)
				self.assertIn("Call 555-0100", html)

		frappe.db.set_value("Eit Page", {"name": ("like", "romans-road%")}, "is_published", 0)
		self.assertIn("This page is no longer shared", self.open("/g/romans-road"))

	def test_a_page_names_no_church_that_is_not_public(self):
		"""Not above the page, beside the consent text, after the answer, or at the end."""
		paths = ("/g/romans-road", "/g/reality", "/g/all-of-grace", "/g/all-of-grace/1", "/g/yes")
		for church, name in (("TEST-01", "Test Church"), ("TEST-02", "Test Ministry")):
			with self.subTest(church=church), use_fake_people(member_churches={MEMBER_A: church}):
				for path in paths:
					html = self.open(path, k=KEY)
					self.assertIn(name, html)
					self.assertNotIn("Test North", html)
				self.assertNotIn("Test North", self.open("/g/no-such-page", k=KEY))

				with self.set_user(MEMBER_A):
					self.assertEqual(pages.get_share_tab()["church"]["name"], name)

	def test_text_from_a_church_on_another_site_is_escaped(self):
		self.enterContext(self.patch_hooks({"ibt_people_provider": []}))

		with FakeChurchSite(
			churches=[("CHR-01", "<b>Grace</b>")], contact_lines={"CHR-01": "<img src=x>"}
		) as church:
			church.link(MEMBER_A)
			html = self.open("/g/romans-road", k=KEY)
		self.assertIn("&lt;b&gt;Grace&lt;/b&gt;", html)
		self.assertNotIn("<b>Grace</b>", html)
		self.assertNotIn("<img src=x>", html)

	def test_the_yes_page_asks_for_contact_from_the_church(self):
		html = self.open("/g/yes", k=KEY)
		self.assertIn("Would you like someone from Test Ministry to get in touch?", html)
		self.assertIn("Your friend Anna asked us.", html)


class TestReplyForm(ShareTestCase):
	def test_a_double_submit_makes_one_reply_and_two_guests_make_two(self):
		form = make_form()
		with self.set_user("Guest"):
			for _tap in range(2):
				self.assertEqual(guest.send_reply(**form), {})
		self.assertEqual(frappe.db.count("Eit Response"), 1)
		reply = frappe.get_doc("Eit Response", form["reference"])
		self.assertEqual((reply.shared_by, reply.status), (MEMBER_A, "Assigned"))
		self.assertEqual((reply.source, reply.page, reply.wants), ("Personal link", "romans-road", "pray"))
		self.assertIn("The church and the person who shared this page", reply.consent_wording)

		with self.set_user("Guest"):
			send(key="")
			send(key="")
		self.assertEqual(frappe.db.count("Eit Response", {"source": "Church link", "status": "Waiting"}), 2)

	def test_two_taps_at_the_same_moment(self):
		"""Newer versions of MariaDB call the second insert a deadlock. Somebody who only knows the reference,
		as the church does, gets the same answer, and the delete link stays with the friend."""
		form = make_form()
		guest.send_reply(**form)
		insert = EitResponse.db_insert
		for fault in (insert, frappe.QueryDeadlockError):
			with (
				self.subTest(fault=fault),
				patch.object(EitResponse, "db_insert", autospec=True, side_effect=fault),
				patch.object(frappe.db, "rollback", side_effect=frappe.db.rollback) as roll_back,
			):
				self.assertEqual(
					guest.send_reply(**make_form(reference=form["reference"], first_name="Eve")), {}
				)
				# All of it: a rollback to a savepoint would keep the lock on the first reply.
				roll_back.assert_called_once_with()
				self.assertEqual(frappe.get_message_log(), [])

		reply = frappe.get_doc("Eit Response", form["reference"])
		self.assertEqual((reply.first_name, reply.withdraw_token), ("Maria", form["token"]))

	def test_a_deadlock_of_the_first_tap_is_no_thank_you(self):
		with patch.object(EitResponse, "db_insert", side_effect=frappe.QueryDeadlockError):
			self.assertRaises(frappe.QueryDeadlockError, send)
		self.assertEqual(frappe.db.count("Eit Response"), 0)

	def test_a_reply_is_saved_before_anything_is_asked(self):
		"""The leaders have it, whatever happens after that. The friend sees nothing of a fault."""

		def break_down(user):
			frappe.msgprint("The church app broke.")
			raise frappe.QueryDeadlockError

		form = make_form()
		with (
			patch.object(connections, "get_member_church", side_effect=break_down) as get_church,
			patch.object(connections, "log_fault") as log_fault,
			self.set_user("Guest"),
		):
			for _tap in range(2):
				self.assertEqual(guest.send_reply(**form), {})
				self.assertEqual(frappe.local.message_log, [])

		reply = frappe.get_doc("Eit Response", form["reference"])
		self.assertEqual((reply.status, reply.church, reply.hand_over), ("Waiting", None, "Not needed"))
		log_fault.assert_called_once()
		# The second submit asks nothing.
		get_church.assert_called_once()

	def test_a_reply_that_the_friend_deletes_meanwhile_stays_deleted(self):
		"""After a second submit the friend has the link, while the first one still asks for the church."""

		def delete_now(user):
			guest.withdraw_reply(frappe.get_last_doc("Eit Response").withdraw_token)
			frappe.db.commit()

		with (
			patch.object(connections, "get_member_church", side_effect=delete_now),
			patch.object(connections, "log_fault"),
			self.set_user("Guest"),
		):
			send()

		reply = frappe.get_last_doc("Eit Response")
		self.assertEqual((reply.status, reply.outcome, reply.helper), ("Closed", "Withdrawn", None))
		self.assertEqual(frappe.db.count("ToDo", {"reference_name": reply.name}), 0)

	def test_a_program_gets_no_reply_in(self):
		for reason, values in (
			("honeypot", {"homepage": "x"}),
			("too fast", {"opened": get_mark(1)}),
			("a mark that this site did not sign", {"opened": "opened=2020-01-01&_signature=0"}),
			("no mark", {"opened": ""}),
			("a reference that is no UUID", {"reference": "1"}),
		):
			with self.subTest(reason), self.set_user("Guest"), self.assertRaises(guest.ReplyRefused):
				send(**values)
		self.assertEqual(frappe.db.count("Eit Response"), 0)

	def test_a_form_that_lacks_a_value_is_refused_in_words(self):
		"""An older page can be open. A missing argument would put the whole form into the Error Log."""
		for name, refusal in (
			("reference", "Please try again later."),
			("opened", "Please try again later."),
			("first_name", "Please give a first name."),
			("wants", "Please give a phone number"),
			("consent", "Please load it again"),
			("token", "Please load it again"),
		):
			form = make_form()
			del form[name]
			with self.subTest(name), self.assertRaisesRegex(frappe.ValidationError, refusal):
				guest.send_reply(**form)

	def test_the_page_makes_the_secret_of_the_delete_link(self):
		"""32 characters, 0 to 9 and a to f, as the server makes it for a reply from the app."""
		for token in ("", "1", "a" * 31, "a" * 33, "A" * 32, "g" * 32, "a" * 32 + "\n", str(uuid4())):
			with self.subTest(token=token), self.assertRaisesRegex(frappe.ValidationError, "load it again"):
				send(token=token)
		self.assertEqual(frappe.db.count("Eit Response"), 0)

	def test_a_friend_agrees_to_the_text_that_the_site_has_now(self):
		"""It can change while the page is open. Nothing is kept until the friend sends the new one."""
		new = "Only Test Ministry reads your answer."
		page = get_page_settings(self.open("/g/romans-road", _lang="es"))
		self.assertIn("La iglesia", page["consent"])
		frappe.db.set_single_value("Eit Settings", "consent_text", new)
		with self.set_user("Guest"):
			answer = send(language="es", consent=page["consent"])
			self.assertEqual(answer, {"consent": new})
			self.assertEqual(frappe.db.count("Eit Response"), 0)
			send(language="es", consent=new)

		self.assertTrue(frappe.get_last_doc("Eit Response").consent_wording.startswith(f"{new} [es, "))

	def test_the_text_is_the_one_in_the_language_of_the_page(self):
		english, spanish = sharing.get_consent("en"), sharing.get_consent("es")
		self.assertNotEqual(english, spanish)
		self.assertEqual(send(language="es", consent=english), {"consent": spanish})
		self.assertEqual(send(language="es", consent=spanish), {})

	def test_a_reply_that_waited_on_a_phone_keeps_the_text_that_the_friend_saw(self):
		"""The friend is gone when the phone has a signal again."""
		with self.set_user(MEMBER_A):
			wording = pages.get_page("romans-road")["languages"][0]["words"]["consent_wording"]
			frappe.db.set_single_value("Eit Settings", "consent_text", "Another text.")
			reply = {"first_name": "Ivy", "wants": "pray", "consent_method": "On the page"}
			frappe.get_doc(doctype="Eit Response", consent_wording=wording, **reply).insert()

		self.assertEqual(frappe.get_last_doc("Eit Response").consent_wording, wording)

	def test_a_fault_leaves_no_form_in_the_error_log(self):
		"""Frappe writes the form of the request there."""
		set_request(method="POST", path="/api/method/evangelizeit.api.guest.send_reply")
		self.addCleanup(setattr, frappe.local, "request", None)
		self.addCleanup(setattr, frappe.local, "request_ip", frappe.local.request_ip)
		frappe.local.request_ip = f"test-{uuid4()}"
		frappe.local.form_dict = frappe._dict(make_form(contact="maria@example.com"))
		with patch.object(guest, "get_family", side_effect=KeyError):
			self.assertRaises(KeyError, guest.send_reply, **frappe.local.form_dict)

		self.assertIn("send_reply", get_error_metadata())
		self.assertNotIn("maria", get_error_metadata().lower())

	def test_a_message_with_a_web_address_is_refused(self):
		for message in ("See https://example.com", "www.example.com", "example.com/offer"):
			with self.subTest(message=message), self.assertRaises(frappe.ValidationError):
				send(message=message)
		send(message="Home after 6.30. Call and/or write.")
		self.assertEqual(frappe.db.count("Eit Response"), 1)

	def test_a_friend_counts_as_an_adult_until_they_say_they_are_younger(self):
		with use_fake_people(get_adult_age=lambda: 21):
			html = self.open("/g/romans-road", k=KEY)
		self.assertIn("Under 21?", html)
		self.assertNotIn("Under 18", html)

		send()
		send(is_adult=False)
		self.assertEqual(sorted(frappe.get_all("Eit Response", pluck="is_adult")), [0, 1])

	def test_a_reply_keeps_only_what_the_form_can_send(self):
		link = "https://example.com/offer"
		self.assertRaises(frappe.ValidationError, send, address=link, contact="555-0100")
		send(message="a" * 5000, address="b" * 5000, language="no-such-language")
		reply = frappe.get_last_doc("Eit Response")
		self.assertEqual((len(reply.message), len(reply.address)), (1000, 300))
		self.assertFalse(reply.language)
		self.assertNotIn("no-such-language", reply.consent_wording)

	def test_the_eleventh_reply_in_an_hour_from_one_address_is_refused(self):
		set_request(method="POST", path="/api/method/evangelizeit.api.guest.send_reply")
		self.addCleanup(setattr, frappe.local, "request", None)
		self.addCleanup(setattr, frappe.local, "request_ip", frappe.local.request_ip)
		frappe.local.request_ip = f"test-{uuid4()}"
		for _number in range(10):
			send()
		self.assertRaises(frappe.RateLimitExceededError, send)
		self.assertEqual(frappe.db.count("Eit Response"), 10)

		frappe.local.request_ip = f"test-{uuid4()}"
		send()

	def test_the_reply_names_the_family_and_not_the_variant(self):
		send(page="romans-road-es", language="es")
		reply = frappe.get_last_doc("Eit Response")
		self.assertEqual((reply.page, reply.language), ("romans-road", "es"))
		self.assertRaises(frappe.ValidationError, send, page="test-no-such-page")

	def test_the_link_deletes_the_reply_at_once(self):
		with self.set_user("Guest"):
			link = send_with_link(wants=["question"], contact="maria@example.com")
		self.assertIn("Delete your answer?", self.open(link, token=link.split("/")[-1]))
		self.assertEqual(frappe.get_last_doc("Eit Response").first_name, "Maria")

		with self.set_user("Guest"):
			guest.withdraw_reply(link.split("/")[-1])
			guest.withdraw_reply("no-such-token")
		self.assertFalse(frappe.get_last_doc("Eit Response").contact)
		self.assertIn("Your answer is deleted", self.open(link))
		self.assertIn("Your answer is deleted", self.open("/g/withdraw/no-such-token"))

	def test_what_people_add_while_the_friend_waits_goes_too(self):
		"""The job can hold the reply for long. Only a new transaction shows what others saved meanwhile."""
		token = send_with_link().split("/")[-1]
		reply = frappe.get_last_doc("Eit Response")
		others = Mock(side_effect=lambda: reply.add_comment("Comment", "Maria is kind"))
		with patch.object(frappe.db, "commit", others), self.set_user("Guest"):
			guest.withdraw_reply(token)
		others.assert_called_once()
		self.assertFalse(frappe.db.exists("Comment", {"reference_name": reply.name}))

	def test_the_withdraw_page_says_who_is_asked_to_delete_the_answer_too(self):
		"""Only a church that has the answer or may have it, by name only when it is public."""
		with use_fake_people(member_churches={MEMBER_A: "TEST-01"}):
			link = send_with_link(contact="maria@example.com")
			reply = frappe.get_last_doc("Eit Response")
			html = self.open(link)
			self.assertIn("Your name and everything you wrote will be deleted.", html)

			reply.db_set({"hand_over": "Failed", "record_app": APP})
			html = self.open(link)
			self.assertIn("will be deleted here, and Test Church will be asked to delete it too.", html)

			guest.withdraw_reply(link.split("/")[-1])
			html = self.open(link)
			self.assertIn("It is deleted here, and Test Church is asked to delete it too.", html)
			self.assertIn("You can also tell them: Test Church, 555 0100", html)

			reply.db_set("church", "TEST-02")
			html = self.open(link)
			self.assertIn("It is deleted here, and the church is asked to delete it too.", html)
			self.assertNotIn("Test North", html)

			reply.db_set("hand_over", "Withdrawn")
			html = self.open(link)
			self.assertIn("We keep nothing that you wrote.", html)
			self.assertNotIn("asked", html)

	def test_churches_near_a_friend_come_only_from_a_connected_finder(self):
		button = "Find a church near you"
		self.assertRaises(frappe.ValidationError, guest.get_nearby_churches, 1.0, 2.0)
		with use_fake_people({**HOOKS, "ibt_church_finder": [f"{APP}.get_nearby_churches"]}):
			self.assertRaises(frappe.ValidationError, guest.get_nearby_churches, 1.0, 2.0)
			self.assertNotIn(button, self.open("/g/romans-road"))
			with (
				patch.dict(frappe.local.flags),
				self.change_settings("Eit Settings", {"connect_church_finder": 1}),
			):
				self.assertTrue(guest.get_nearby_churches(1.0, 2.0))
				self.assertIn(button, self.open("/g/romans-road"))


class TestShareTab(ShareTestCase):
	def test_the_tab_lists_one_entry_for_each_page_in_the_text_of_the_site(self):
		with self.set_user(MEMBER_A):
			tab = pages.get_share_tab()
			names = [page.name for page in tab["pages"]]
			self.assertEqual(len(names), len(set(names)))
			self.assertIn("romans-road", names)
			self.assertNotIn("romans-road-web", names)
			self.assertEqual(tab["church"], {"name": "Test Ministry", "contact_line": "Call 555-0100"})

			frappe.db.set_single_value("System Settings", "country", "United Kingdom")
			john = next(page for page in pages.get_share_tab()["pages"] if page.name == "gospel-of-john")
			self.assertEqual(john.translation, "WEB")
			# A print of the page takes the same text as the tab shows.
			self.assertEqual(john.variant, "gospel-of-john-web")

	def test_a_page_to_present_has_every_language_and_its_words(self):
		with self.set_user(MEMBER_A):
			page = pages.get_page("romans-road")
			self.assertEqual([row["language"] for row in page["languages"]], ["en", "es"])
			self.assertEqual(page["languages"][1]["steps"][1]["reference"], "Romanos 3:23")
			self.assertEqual(page["languages"][0]["words"]["by"], "Shared by Anna")
			# A reply from Present keeps the same wording as one from the guest page.
			version = frappe.db.get_single_value("Eit Settings", "consent_version")
			self.assertTrue(page["languages"][1]["words"]["consent_wording"].endswith(f"[es, {version}]"))
			self.assertRaises(frappe.DoesNotExistError, pages.get_page, "test-no-such-page")

	def test_the_sharer_gets_a_word_and_never_the_friend(self):
		send(wants=["question"], contact="maria@example.com", message="Can we talk?")
		send(page="", contact="tom@example.com", first_name="Tom")
		with self.set_user(MEMBER_A):
			# The member wrote this one, so it is no answer to a link.
			frappe.get_doc(
				doctype="Eit Response", first_name="Ivy", contact="555-0123", consent_method="Told a member"
			).insert()
			answers = pages.get_share_tab()["answers"]
			self.assertEqual(
				{row["page_title"] for row in answers}, {"The Romans Road", "your link to the church"}
			)
			for row in answers:
				self.assertEqual(set(row), {"name", "page_title", "status", "creation"})
				self.assertEqual(row["status"], "Waiting")
			self.assertNotIn("maria", frappe.as_json(answers).lower())
			page = next(page for page in pages.get_pages(MEMBER_A) if page.name == "romans-road")
			self.assertEqual((page.reply_count, page.is_shared), (1, True))

		with self.set_user(MEMBER_B):
			self.assertEqual(pages.get_share_tab()["answers"], [])
		with self.set_user(LEADER_USER):
			self.assertEqual(pages.get_share_tab()["answers"], [])

	def test_a_closed_answer_leaves_after_a_week_and_a_withdrawn_one_at_once(self):
		send()
		reply = frappe.get_last_doc("Eit Response")
		reply.db_set({"status": "Closed", "closed_at": now_datetime()})
		self.assertEqual([row["status"] for row in pages.get_answers(MEMBER_A)], ["Closed"])
		reply.db_set("closed_at", add_to_date(now_datetime(), days=-8))
		self.assertEqual(pages.get_answers(MEMBER_A), [])

		link = send_with_link()
		guest.withdraw_reply(link.split("/")[-1])
		self.assertEqual(pages.get_answers(MEMBER_A), [])
