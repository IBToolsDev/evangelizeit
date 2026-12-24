# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Church websites: what this site knows of them, the calls to them, and an app on this site beside them."""

import json
import time
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import now_datetime
from frappe.utils.password import set_encrypted_password

from evangelizeit import connections
from evangelizeit.api.settings import set_connection
from evangelizeit.church_sites import client, errors, web
from evangelizeit.connection_states import get_connection_states
from evangelizeit.contact import check_contact
from evangelizeit.jobs import church_sites
from evangelizeit.tests import fake_church_site, fake_people
from evangelizeit.tests.fake_church_site import CHURCH_TEXT, FakeChurchSite, make_contact
from evangelizeit.tests.fake_people import APP, use_fake_people
from evangelizeit.tests.people_contract import REFUSED
from evangelizeit.tests.users import (
	LEADER_USER,
	MEMBER_A,
	MEMBER_B,
	SYSTEM_MANAGER_USER,
	make_test_users,
)

NO_APP = {"ibt_people_provider": [], "ibt_palette_style": []}
TWO_CHURCHES = (("CHR-01", "Grace Church"), ("CHR-02", "Grace North"))
FRIEND_DATA = ("Theophilus", "Testwell", "theophilus.testwell@example.com", "555 0142")
FRIEND_TEXT = " ".join(FRIEND_DATA)
# A reply that no church ever got.
REFERENCE = "0b9f7a52-3f7e-4c1e-9d55-7d7f1f9b0c11"


class ChurchSiteTestCase(IntegrationTestCase):
	"""Each test starts alone: no app that gives people, no church website, no yes and no site church."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_test_users()

	def setUp(self):
		switches = {"connect_people": 0, "people_app": None, "connect_church_sites": 0}
		frappe.db.set_single_value("Eit Settings", {**switches, "site_church": None, "contact_line": None})
		connections.forget_church()
		self.enterContext(self.patch_hooks(NO_APP))
		self.log = self.enterContext(patch("frappe.deferred_insert.deferred_insert"))
		frappe.cache.delete_keys("ibt_fault:")


class TestAlone(ChurchSiteTestCase):
	def test_a_site_with_no_church(self):
		frappe.db.set_single_value("Eit Settings", "contact_line", "Call 555 0100")
		for church in (None, "CHR-01", "grace.example.org/CHR-01"):
			with self.subTest(church=church):
				self.assertIsNone(connections.get_church_title(church))
				self.assertEqual(connections.get_contact_line(church), "Call 555 0100")
				self.assertFalse(connections.can_hand_over(church))

		self.assertIsNone(connections.get_member_church(None))
		self.assertEqual(connections.get_churches(LEADER_USER), [])

	def test_a_reply_with_no_church_stays_with_our_own_people(self):
		"""No church website is the main one of this site."""
		with FakeChurchSite():
			self.assertRaises(connections.NotHere, connections.get_recipient, None)

	def test_a_church_of_an_unknown_church_website_is_refused(self):
		frappe.db.set_single_value("Eit Settings", "connect_church_sites", 1)
		church = "unknown.example.org/CHR-01"
		with self.assertRaises(errors.ChurchRefused) as context:
			connections.get_recipient(church)

		self.assertEqual(context.exception.code, "no_church")
		self.assertFalse(connections.can_hand_over(church))

	def test_the_boot_shows_no_church_website(self):
		with self.set_user(LEADER_USER):
			people = get_connection_states()["people"]

		self.assertEqual(
			{key: people[key] for key in ("switch_on", "other_sites", "site_church", "church_link", "sites")},
			{"switch_on": False, "other_sites": True, "site_church": None, "church_link": None, "sites": []},
		)


class TestNextToAnApp(ChurchSiteTestCase):
	"""An app on this site gives people, and a church website is known too. The one with the yes answers."""

	def setUp(self):
		super().setUp()
		self.church = self.enterContext(FakeChurchSite(churches=TWO_CHURCHES, switch_on=False))
		self.church.link(MEMBER_A, church="CHR-02")
		self.church.link(LEADER_USER, church="CHR-02", leader_churches=["CHR-02"])
		frappe.db.set_single_value("Eit Settings", "site_church", self.church.id("CHR-01"))
		churches = {MEMBER_A: "TEST-02", LEADER_USER: "TEST-02"}
		self.enterContext(
			use_fake_people(member_churches=churches, leader_churches={LEADER_USER: ["TEST-02"]})
		)

	def test_the_app_answers_with_its_yes_and_with_no_yes_at_all(self):
		for is_connected in (True, False):
			fake_people.set_switch(is_connected)
			with self.subTest(is_connected=is_connected):
				self.assertEqual(connections.get_member_church(MEMBER_A), "TEST-02")
				self.assertIsNone(connections.get_member_church(None))
				self.assertEqual(connections.get_leader_churches(LEADER_USER), ["TEST-02"])
				self.assertEqual([row["site"] for row in connections.get_churches()], [None, None])
				self.assertFalse(get_connection_states()["people"]["other_sites"])

	def test_the_church_websites_answer_while_only_they_have_the_yes(self):
		frappe.db.set_single_value("Eit Settings", "connect_church_sites", 1)
		north, host = self.church.id("CHR-02"), self.church.host
		self.assertEqual(connections.get_member_church(MEMBER_A), north)
		self.assertEqual(connections.get_member_church(None), self.church.id("CHR-01"))
		self.assertEqual(connections.get_leader_churches(LEADER_USER), [north])
		self.assertIsNone(connections.get_home_church(None))
		self.assertEqual([row["site"] for row in connections.get_churches()], [host, host])
		self.assertTrue(get_connection_states()["people"]["other_sites"])
		self.assertEqual(connections.get_recipient(north), host)
		self.assertFalse(connections.can_hand_over("TEST-01"))
		self.assertRaises(connections.NotHere, connections.get_recipient, "TEST-01")
		self.assertFalse(connections.send_push(MEMBER_A, "2 replies", "Open the app", "/evangelize"))
		self.assertEqual(fake_people.PUSHES, [])

	def test_an_older_reply_of_a_church_website_goes_to_the_main_church_of_the_app(self):
		"""The yes moved from the church websites to the app."""
		frappe.db.set_single_value("Eit Settings", "connect_church_sites", 1)
		fake_people.set_switch(True)
		contact = make_contact(self.church.id("CHR-02"))
		self.assertEqual(send_reply(contact), APP)
		self.assertEqual(fake_people.RECORDS[contact["reference"]]["contact"]["church"], "TEST-01")
		self.assertEqual(self.church.calls, [])


class TestAnotherSite(ChurchSiteTestCase):
	"""A church website: the lookups read this site's copy, and only the four job functions call it."""

	def test_the_lookups_read_this_sites_copy_and_call_nothing(self):
		frappe.db.set_single_value("Eit Settings", "contact_line", "Call 555 0100")
		lines = {"CHR-02": "Grace North · 555 0102"}
		with FakeChurchSite(churches=TWO_CHURCHES, contact_lines=lines, not_public=["CHR-01"]) as church:
			grace, north, site = church.id("CHR-01"), church.id("CHR-02"), church.host
			self.assertEqual(
				connections.get_churches(),
				[
					{"church": grace, "title": "Grace Church", "site": site, "is_public": False},
					{"church": north, "title": "Grace North", "site": site, "is_public": True},
				],
			)
			self.assertEqual(connections.get_church_title(north), "Grace North")
			self.assertIsNone(connections.get_church_title(church.id("CHR-09")))
			self.assertEqual(connections.get_contact_line(north), "Grace North · 555 0102")
			self.assertEqual(connections.get_contact_line(grace), "Call 555 0100")
			self.assertIsNone(connections.get_member_church(MEMBER_A))
			self.assertIsNone(connections.get_age_status(MEMBER_A))
			self.assertEqual(church.calls, [])

	def test_a_guest_reads_nothing_of_a_church_that_is_not_public(self):
		lines = {"CHR-01": "Grace Church · 555 0100", "CHR-02": "Grace North · 555 0102"}
		with FakeChurchSite(churches=TWO_CHURCHES, contact_lines=lines) as church:
			grace, north = church.id("CHR-01"), church.id("CHR-02")
			self.assertEqual(connections.get_public_church_title(north), "Grace North")
			# The copy of its line is still here.
			row = {"parent": church.host, "church_id": "CHR-02"}
			frappe.db.set_value(connections.SITE_CHURCH, row, "is_public", 0)
			self.assertEqual(connections.get_church_title(north), "Grace North")
			self.assertIsNone(connections.get_public_church_title(north))
			self.assertIsNone(connections.get_contact_line(north))
			self.assertEqual(connections.get_public_church_title(grace), "Grace Church")
			self.assertEqual(connections.get_contact_line(grace), lines["CHR-01"])

	def test_can_hand_over_needs_the_switch_a_connected_site_and_a_listed_church(self):
		with FakeChurchSite(churches=TWO_CHURCHES, switch_on=False) as church:
			self.assertFalse(connections.can_hand_over(church.id("CHR-01")))
			self.assertRaises(connections.NotHere, connections.get_recipient, church.id("CHR-01"))

			frappe.db.set_single_value("Eit Settings", "connect_church_sites", 1)
			self.assertTrue(connections.can_hand_over(church.id("CHR-01")))
			self.assertFalse(connections.can_hand_over(church.id("CHR-09")))
			self.assertFalse(connections.can_hand_over("CHR-01"))
			self.assertFalse(connections.can_hand_over(None))

			unlist(church, "CHR-02")
			self.assertFalse(connections.can_hand_over(church.id("CHR-02")))
			self.assertEqual([row["church"] for row in connections.get_churches()], [church.id("CHR-01")])
			self.assertEqual(connections.get_church_title(church.id("CHR-02")), "Grace North")

			frappe.db.set_value(connections.SITE, church.host, "status", "Stopped by the church")
			self.assertFalse(connections.can_hand_over(church.id("CHR-01")))
			self.assertEqual(connections.get_churches(), [])
			self.assertEqual(connections.get_church_title(church.id("CHR-01")), "Grace Church")

	def test_a_reply_goes_with_the_church_id_of_the_church_website(self):
		with FakeChurchSite(churches=TWO_CHURCHES) as church:
			contact = make_contact(church.id("CHR-02"))
			for _attempt in range(2):
				self.assertEqual(send_reply(contact), church.host)

			[card] = church.cards.values()
			self.assertEqual(card["contact"], {**contact, "church": "CHR-02"})
			self.assertEqual(church.calls, ["ibt_people.receive_contact"] * 2)
			self.assertFalse(connections.send_push(MEMBER_A, "2 replies", "Open the app", "/evangelize"))

	def test_an_answer_that_names_no_record_is_no_answer(self):
		"""So the reply goes again, and the same reference makes no second record."""
		with FakeChurchSite() as church:
			for answer in (None, {}, "Welcome", {"doctype": "Cit Connection Card", "name": None}):
				with (
					self.subTest(answer=answer),
					patch.object(church, "receive_contact", lambda data: answer),
				):
					with self.assertRaises(errors.ChurchUnreachable) as context:
						send_reply(make_contact(church.id("CHR-01")))

					self.assertEqual(context.exception.code, "answer")

	def test_a_refusal_gives_its_code_and_this_sites_own_text(self):
		cases = [
			({"refuse": "SiteStopped"}, errors.ChurchRefused, "SiteStopped"),
			({"accepts": False}, errors.ChurchRefused, "ConnectedSitesOff"),
			({"status": "Waiting"}, errors.ChurchRefused, "SiteWaiting"),
			({"status": "Refused"}, errors.ChurchRefused, "SiteRefused"),
			({"down": True}, errors.ChurchUnreachable, "unreachable"),
			({"refuse": "WrongClock"}, errors.ChurchUnreachable, "WrongClock"),
			({"refuse": "SomethingNew"}, errors.ChurchUnreachable, "interface"),
			({"refuse": "RateLimitExceededError"}, errors.ChurchUnreachable, "RateLimitExceededError"),
		]
		for state, error_class, code in cases:
			with self.subTest(code=code), FakeChurchSite() as church:
				for key, value in state.items():
					setattr(church, key, value)

				with self.assertRaises(error_class) as context:
					send_reply(make_contact(church.id("CHR-01")))

				self.assertEqual(context.exception.code, code)
				self.assertIn("Grace Church", str(context.exception))
				for text in (CHURCH_TEXT, *FRIEND_DATA):
					self.assertNotIn(text, str(context.exception))

	def test_the_daily_cap_keeps_the_reply_for_later(self):
		with FakeChurchSite(cards_per_day=1) as church:
			contact = make_contact(church.id("CHR-01"))
			send_reply(contact)
			# A repeat finds its card before the church website counts.
			send_reply(contact)
			with self.assertRaises(errors.ChurchUnreachable) as context:
				send_reply(make_contact(church.id("CHR-01")))

		self.assertEqual(context.exception.code, "DailyCapReached")

	def test_statuses_go_in_one_call_for_100_replies(self):
		with FakeChurchSite() as church:
			references = [add_card(church) for _number in range(150)]
			church.process(references[0])
			church.remove(references[149])
			church.left_out = {references[1]}

			statuses = connections.get_site_statuses(church.host, [*references, REFERENCE])
			self.assertEqual(church.calls, ["ibt_people.get_contact_statuses"] * 2)
			self.assertEqual(len(statuses), 150)
			self.assertNotIn(references[1], statuses)
			self.assertEqual(
				[
					statuses[reference]
					for reference in (references[0], references[2], references[149], REFERENCE)
				],
				["done", "waiting", "gone", "unknown"],
			)

	def test_withdrawal_after_unlink_and_with_the_switches_off(self):
		with FakeChurchSite() as church:
			link = church.link(MEMBER_A)
			waiting, done = make_contact(church.id("CHR-01")), make_contact(church.id("CHR-01"))
			send_reply(waiting)
			send_reply(done)
			church.process(done["reference"])
			link.unlink()
			church.accepts = False
			frappe.db.set_single_value("Eit Settings", "connect_church_sites", 0)

			references = [waiting["reference"], done["reference"]]
			for reference in (*references, REFERENCE):
				connections.withdraw_contact(church.host, reference)

			statuses = connections.get_site_statuses(church.host, references)
			self.assertEqual(statuses, dict.fromkeys(references, "gone"))

	def test_a_registration_that_was_never_approved_takes_no_withdrawal(self):
		with FakeChurchSite() as church:
			church.was_approved = False
			for status, code in {
				"Waiting": "SiteWaiting",
				"Refused": "SiteRefused",
				"Stopped by the app": "SiteStopped",
			}.items():
				church.status = status
				with self.subTest(status=status), self.assertRaises(errors.ChurchRefused) as context:
					connections.withdraw_contact(church.host, REFERENCE)

				self.assertEqual(context.exception.code, code)

	def test_a_key_that_this_site_can_no_longer_read_is_a_refusal(self):
		with FakeChurchSite() as church:
			frappe.db.delete("__Auth", {"doctype": connections.SITE, "name": church.host})
			with self.assertRaises(errors.ChurchRefused) as context:
				connections.withdraw_contact(church.host, REFERENCE)

			self.assertEqual(context.exception.code, "SignatureRefused")
			self.assertEqual(church.calls, [])

	def test_a_withdrawal_after_a_lost_answer_leaves_no_card(self):
		with FakeChurchSite() as church:
			contact = make_contact(church.id("CHR-01"))
			church.lose_answers = True
			with self.assertRaises(errors.ChurchUnreachable):
				send_reply(contact)

			self.assertEqual(church.cards[contact["reference"]]["status"], "waiting")
			church.lose_answers = False
			church.status = "Stopped"
			connections.withdraw_contact(church.host, contact["reference"])
			self.assertEqual(church.cards[contact["reference"]]["status"], "gone")

	def test_failed_calls_log_no_friend_data(self):
		with FakeChurchSite() as church:
			church.refuse = "ContactRefused"
			with self.assertRaises(errors.ChurchRefused):
				send_reply(make_contact(church.id("CHR-01")))

			church.down = True
			with self.assertRaises(errors.ChurchUnreachable):
				send_reply(make_contact(church.id("CHR-01")))

		self.assertEqual(self.log.call_count, 2)
		for text in (*FRIEND_DATA, CHURCH_TEXT):
			self.assertNotIn(text, str(self.log.call_args_list))

	def test_the_lookups_answer_while_the_church_website_is_down(self):
		lines = {"CHR-02": "Grace North · 555 0102"}
		with FakeChurchSite(churches=TWO_CHURCHES, contact_lines=lines) as church:
			church.link(LEADER_USER, church="CHR-02", age="adult", leader_churches=["CHR-02"])
			church.down = True

			self.assertEqual(connections.get_age_status(LEADER_USER), "adult")
			self.assertEqual(connections.get_member_church(LEADER_USER), church.id("CHR-02"))
			self.assertEqual(connections.get_leader_churches(LEADER_USER), [church.id("CHR-02")])
			self.assertEqual(len(connections.get_churches()), 2)
			self.assertEqual(connections.get_church_title(church.id("CHR-02")), "Grace North")
			self.assertEqual(connections.get_contact_line(church.id("CHR-02")), "Grace North · 555 0102")
			self.assertTrue(connections.can_hand_over(church.id("CHR-02")))
			self.assertEqual(church.calls, [])

	def test_an_unlisted_church_takes_no_reply_and_keeps_its_title_and_line(self):
		lines = {"CHR-02": "Grace North · 555 0102"}
		with FakeChurchSite(churches=TWO_CHURCHES, contact_lines=lines) as church:
			unlist(church, "CHR-02")
			with self.assertRaises(errors.ChurchRefused) as context:
				connections.get_recipient(church.id("CHR-02"))

			self.assertEqual(context.exception.code, "not_connected")
			self.assertEqual(church.calls, [])
			self.assertEqual(connections.get_church_title(church.id("CHR-02")), "Grace North")
			self.assertEqual(connections.get_contact_line(church.id("CHR-02")), "Grace North · 555 0102")

	def test_a_stopped_site_takes_no_reply_but_still_takes_withdrawals_and_status_checks(self):
		cases = [
			("Stopped here", "status", "Stopped by the app"),
			("Stopped by the church", "status", "Stopped"),
			("Stopped by the church", "accepts", False),
		]
		for site_status, field, value in cases:
			with self.subTest(site_status=site_status, field=field), FakeChurchSite() as church:
				contact = make_contact(church.id("CHR-01"))
				send_reply(contact)
				setattr(church, field, value)
				frappe.db.set_value(connections.SITE, church.host, "status", site_status)
				church.calls.clear()
				with self.assertRaises(errors.ChurchRefused) as context:
					connections.get_recipient(church.id("CHR-01"))

				self.assertEqual(context.exception.code, "not_connected")
				frappe.db.set_single_value("Eit Settings", "connect_church_sites", 0)
				reference = contact["reference"]
				self.assertEqual(
					connections.get_site_statuses(church.host, [reference]), {reference: "waiting"}
				)
				connections.withdraw_contact(church.host, reference)
				self.assertEqual(church.cards[reference]["status"], "gone")
				self.assertEqual(
					church.calls, ["ibt_people.get_contact_statuses", "ibt_people.withdraw_contact"]
				)

	def test_a_host_that_lost_an_answer_is_skipped_for_the_rest_of_the_job(self):
		with FakeChurchSite() as church:
			contact = make_contact(church.id("CHR-01"))
			church.lose_answers = True
			with self.assertRaises(errors.ChurchUnreachable):
				send_reply(contact)

			self.assertEqual(connections.get_site_statuses(church.host, [contact["reference"]]), {})
			with self.assertRaises(errors.ChurchUnreachable) as context:
				connections.withdraw_contact(church.host, contact["reference"])

			self.assertEqual(context.exception.code, "unreachable")
			self.assertEqual(church.calls, ["ibt_people.receive_contact"])
			self.assertEqual(frappe.db.get_value(connections.SITE, church.host, "last_error"), "unreachable")

	def test_an_error_answer_with_friend_data_gives_only_a_code_and_this_sites_text(self):
		cases = {
			"SiteStopped": "SiteStopped",
			FRIEND_DATA[2]: "interface",
			f"Contact {FRIEND_TEXT}": "interface",
		}
		for exc_type, code in cases.items():
			with (
				self.subTest(code=code),
				FakeChurchSite() as church,
				patch.object(fake_church_site, "get_error_body", get_error_body_with_friend_data),
			):
				church.refuse = exc_type
				frappe.cache.delete_keys("ibt_fault:")
				self.log.reset_mock()
				with self.assertRaises(errors.ChurchError) as context:
					send_reply(make_contact(church.id("CHR-01")))

				self.assertEqual(context.exception.code, code)
				self.log.assert_called_once()
				texts = (
					str(context.exception),
					str(context.exception.__cause__),
					frappe.as_json(frappe.local.message_log),
					str(self.log.call_args),
				)
				for text in texts:
					for value in FRIEND_DATA:
						self.assertNotIn(value, text)

	def test_the_messages_of_a_good_answer_are_dropped(self):
		with FakeChurchSite() as church:
			send = web.send

			def send_with_messages(*args):
				status, answer = send(*args)
				return status, {
					**answer,
					"_server_messages": json.dumps([json.dumps({"message": FRIEND_TEXT})]),
				}

			with patch.object(web, "send", send_with_messages):
				send_reply(make_contact(church.id("CHR-01")))

			self.assertEqual(len(church.cards), 1)
			for value in FRIEND_DATA:
				self.assertNotIn(value, frappe.as_json(frappe.local.message_log))

	def test_a_status_problem_is_noted_on_the_site_and_logged_once(self):
		cases = {
			"unreachable": ("down", True),
			"SiteStopped": ("refuse", "SiteStopped"),
			"answer": ("get_contact_statuses", lambda data: {"statuses": "<b>done</b>"}),
		}
		for code, (field, value) in cases.items():
			with self.subTest(code=code), FakeChurchSite() as church:
				reference = add_card(church)
				setattr(church, field, value)
				self.log.reset_mock()

				self.assertEqual(connections.get_site_statuses(church.host, [reference]), {})
				self.assertEqual(frappe.db.get_value(connections.SITE, church.host, "last_error"), code)
				self.log.assert_called_once()

	def test_only_the_four_words_about_replies_that_were_asked_count(self):
		with FakeChurchSite() as church:
			words = ("done", "<b>done</b>", None, ["done"], "on its way")
			references = [add_card(church) for _word in words]
			answers = {**dict(zip(references, words, strict=True)), REFERENCE: "gone"}
			church.get_contact_statuses = lambda data: {"statuses": answers}
			self.assertEqual(connections.get_site_statuses(church.host, references), {references[0]: "done"})

	def test_a_reply_with_letters_outside_ascii_goes_as_it_was_signed(self):
		with FakeChurchSite() as church:
			contact = make_contact(church.id("CHR-01"), first_name="Zoë", message="Молитесь → 감사합니다")
			send_reply(contact)
			sent = church.cards[contact["reference"]]["contact"]
			self.assertEqual((sent["first_name"], sent["message"]), ("Zoë", "Молитесь → 감사합니다"))


class TestContactCheck(ChurchSiteTestCase):
	def test_a_valid_contact_passes(self):
		check_contact(make_contact())
		check_contact(
			make_contact(
				"grace.example.org/CHR-01",
				last_name=None,
				email="",
				phone=None,
				address="1 Test Street",
				wants=[],
				consent_method="Told a member",
				consent_wording=None,
				is_adult=1,
			)
		)
		for is_adult in (False, 0):
			check_contact(make_contact(is_adult=is_adult))

	def test_what_a_church_refuses_never_leaves_this_site(self):
		empty = ("reference", "source_app", "consent_method", "consent_wording", "consented_at")
		for change in (*REFUSED, *({field: ""} for field in empty)):
			if "church" in change:
				continue  # Only the church knows its churches.

			with self.subTest(change=change), self.assertRaises(errors.ChurchRefused):
				check_contact(make_contact(**change))

	def test_each_refusal_names_the_field_and_never_the_value(self):
		cases = {
			"phone": {"phone": "1" * 21},
			"email": {"email": "theophilus.testwell@example.com, anna.testwell@example.com"},
			"last_name": {"first_name": "Theophilus" * 10, "last_name": "Testwell" * 5},
			"first_name": {"first_name": ""},
			"reference": {"reference": "a-reference-that-is-not-a-uuid"},
			"source_app": {"source_app": None},
			"wants": {"wants": ["money"]},
			"church_news": {"church_news": 1},
			"consent_method": {"consent_method": "By letter"},
			"consented_at": {"consented_at": "monday"},
			"is_adult": {"is_adult": "yes"},
			"nickname": {"nickname": "Theo"},
		}
		for field, values in cases.items():
			with self.subTest(field=field), self.assertRaises(errors.ChurchRefused) as context:
				check_contact(make_contact(**values))

			self.assertEqual(context.exception.code, "contact")
			self.assertTrue(str(context.exception).endswith(f"Check this field: {field}."))
			for value in values.values():
				if isinstance(value, str) and value:
					self.assertNotIn(value, str(context.exception))

	def test_the_time_of_the_consent_is_an_iso_date_and_time_that_is_past(self):
		"""Two clocks differ, so 5 minutes are allowed. The zone counts."""
		here, there = now_datetime(), datetime.now(timezone(timedelta(hours=14)))
		for value in (
			"2026-12-20 10:00:00",
			"2026-12-20T10:00:00.123456",
			"2026-12-20T10:00:00+02:00",
			(here + timedelta(minutes=4)).isoformat(),
			(there + timedelta(minutes=4)).isoformat(),
		):
			with self.subTest(value=value):
				check_contact(make_contact(consented_at=value))

		for value in (
			"",
			"1",
			"monday",
			"20-12-2026",
			"2026-12-20T10:00:00+25:00",
			"0001-01-01T00:00:00+14:00",
			"9999-12-31T23:59:59-14:00",
			(here + timedelta(minutes=6)).isoformat(),
			(there + timedelta(minutes=6)).isoformat(),
			5,
		):
			with self.subTest(value=value), self.assertRaises(errors.ChurchRefused):
				check_contact(make_contact(consented_at=value))

	def test_the_check_runs_before_any_call_on_both_paths(self):
		with use_fake_people(connect=True), self.assertRaises(errors.ChurchRefused):
			send_reply(make_contact("TEST-01", phone="1" * 21))

		self.assertEqual(fake_people.RECORDS, {})
		with FakeChurchSite() as church:
			with self.assertRaises(errors.ChurchRefused):
				send_reply(make_contact(church.id("CHR-01"), is_adult=None))

			self.assertEqual(church.calls, [])

	def test_a_reference_must_be_a_uuid_in_its_usual_form(self):
		reference = str(uuid.uuid4())
		check_contact(make_contact(reference=reference.upper()))

		digits = reference.replace("-", "")
		moved_hyphens = "-".join((digits[:4], digits[4:8], digits[8:12], digits[12:16], digits[16:]))
		for value in (f"urn:{digits}", moved_hyphens):
			with self.subTest(reference=value), self.assertRaises(errors.ChurchRefused) as context:
				check_contact(make_contact(reference=value))

			self.assertTrue(str(context.exception).endswith("Check this field: reference."))

	def test_a_contact_that_is_not_a_dict_is_refused(self):
		for contact in (None, [FRIEND_DATA[2]], FRIEND_DATA[2]):
			with self.subTest(contact=contact), self.assertRaises(errors.ChurchRefused) as context:
				check_contact(contact)

			self.assertEqual(context.exception.code, "contact")
			self.assertNotIn(FRIEND_DATA[2], str(context.exception))


class TestAge(ChurchSiteTestCase):
	"""The age is a safety rule: whoever knows it is asked, the one that answers for this site first."""

	def test_the_order_of_the_answers(self):
		with FakeChurchSite() as church, use_fake_people(ages={MEMBER_A: "minor"}):
			link = church.link(MEMBER_A, age="adult")
			self.assertEqual(connections.get_age_status(MEMBER_A), "adult")
			link.apply_facts({"age_status": None})
			self.assertEqual(connections.get_age_status(MEMBER_A), "minor")

			fake_people.set_switch(True)
			link.apply_facts({"age_status": "adult"})
			self.assertEqual(connections.get_age_status(MEMBER_A), "minor")
			fake_people.AGES.clear()
			self.assertEqual(connections.get_age_status(MEMBER_A), "adult")

			# The end of a link is no news about an age.
			fake_people.AGES[MEMBER_A] = "minor"
			self.assertEqual(connections.get_age_status(MEMBER_A), "minor")
			link.unlink()
			fake_people.AGES.clear()
			self.assertEqual(connections.get_age_status(MEMBER_A), "minor")

	def test_what_the_church_website_said_last_counts(self):
		"""Also when it cannot tell any more, and after the link ends, so nobody grows up by disconnecting."""
		with FakeChurchSite() as church:
			link = church.link(MEMBER_A, age="minor")
			for word, counts in ((None, "minor"), ("adult", "adult"), (None, "adult"), ("minor", "minor")):
				with self.subTest(word=word):
					link.apply_facts({"age_status": word})
					self.assertEqual(connections.get_age_status(MEMBER_A), counts)

			link.unlink()
			self.assertEqual(frappe.db.get_value(connections.LINK, link.name, "status"), "Unlinking")
			self.assertEqual(connections.get_age_status(MEMBER_A), "minor")
			church.link(MEMBER_A, age=None)
			self.assertEqual(connections.get_age_status(MEMBER_A), "minor")

	def test_minor_stays_when_the_church_website_or_the_link_is_deleted(self):
		with FakeChurchSite() as church:
			church.link(MEMBER_A, age="minor")
			frappe.delete_doc(connections.SITE, church.host)

		self.assertEqual(connections.get_age_status(MEMBER_A), "minor")
		with FakeChurchSite() as church:
			link = church.link(MEMBER_B, age="minor")
			frappe.delete_doc(connections.LINK, link.name)
			self.assertEqual(connections.get_age_status(MEMBER_B), "minor")


class TestLeaderChurches(ChurchSiteTestCase):
	def test_a_system_manager_sees_every_church(self):
		with FakeChurchSite(churches=TWO_CHURCHES):
			self.assertIsNone(connections.get_leader_churches(SYSTEM_MANAGER_USER))
			self.assertEqual(len(connections.get_churches(SYSTEM_MANAGER_USER)), 2)

	def test_a_site_with_one_church_shows_it_to_every_leader(self):
		with FakeChurchSite():
			self.assertIsNone(connections.get_leader_churches(LEADER_USER))
			self.assertEqual(len(connections.get_churches(LEADER_USER)), 1)

	def test_with_several_churches_a_leader_sees_the_churches_that_the_church_website_confirmed(self):
		with FakeChurchSite(churches=TWO_CHURCHES) as church:
			self.assertEqual(connections.get_leader_churches(LEADER_USER), [])
			self.assertEqual(connections.get_churches(LEADER_USER), [])

			church.link(LEADER_USER, church="CHR-02", leader_churches=["CHR-02"])
			self.assertEqual(connections.get_leader_churches(LEADER_USER), [church.id("CHR-02")])
			self.assertEqual(
				connections.get_churches(LEADER_USER),
				connections.get_churches()[1:],
			)

	def test_a_leader_still_sees_the_replies_of_their_church_after_the_connection_stopped(self):
		"""They stay in Evangelizeit, and the friends still wait for an answer."""
		with FakeChurchSite(churches=TWO_CHURCHES) as church:
			link = church.link(LEADER_USER, church="CHR-02", leader_churches=["CHR-02"])
			for status in ("Stopped by the church", "Stopped here"):
				with self.subTest(status=status):
					frappe.db.set_value(connections.SITE, church.host, "status", status)
					self.assertEqual(connections.get_leader_churches(LEADER_USER), [church.id("CHR-02")])
					self.assertEqual(connections.get_churches(LEADER_USER), [])

			link.unlink()
			self.assertEqual(connections.get_leader_churches(LEADER_USER), [])

	def test_a_stopped_site_still_counts_and_keeps_its_titles(self):
		with (
			FakeChurchSite("grace.example.org") as grace,
			FakeChurchSite("hope.example.org", churches=[("CHR-01", "Hope Church")]) as hope,
		):
			hope.link(LEADER_USER, church="CHR-01", leader_churches=["CHR-01"])
			grace.status = "Stopped"
			church_sites.refresh()

			self.assertEqual(
				frappe.db.get_value(connections.SITE, grace.host, "status"), "Stopped by the church"
			)
			self.assertEqual(connections.get_leader_churches(LEADER_USER), [hope.id("CHR-01")])
			self.assertEqual(connections.get_church_title(grace.id("CHR-01")), "Grace Church")
			self.assertEqual([row["title"] for row in connections.get_churches()], ["Hope Church"])


class TestSiteChurch(ChurchSiteTestCase):
	"""A leader sets the church of this site once; only a System Manager changes it."""

	def test_a_leader_sets_it_once_and_a_system_manager_changes_it(self):
		with FakeChurchSite(churches=TWO_CHURCHES) as church:
			with self.set_user(LEADER_USER):
				save_site_church(church.id("CHR-01"))
				for value in (church.id("CHR-02"), None):
					with self.subTest(value=value), self.assertRaises(frappe.PermissionError):
						save_site_church(value)

			self.assertEqual(connections.get_member_church(None), church.id("CHR-01"))
			with self.set_user(SYSTEM_MANAGER_USER):
				save_site_church(church.id("CHR-02"))
				self.assertEqual(connections.get_member_church(None), church.id("CHR-02"))
				save_site_church(None)

			self.assertIsNone(connections.get_member_church(None))

	def test_only_a_listed_church_of_a_connected_site(self):
		with FakeChurchSite(churches=TWO_CHURCHES) as church:
			unlist(church, "CHR-02")
			for value in ("unknown.example.org/CHR-01", church.id("CHR-09"), church.id("CHR-02"), "CHR-01"):
				with self.subTest(value=value), self.assertRaises(frappe.ValidationError):
					save_site_church(value)

			frappe.db.set_value(connections.SITE, church.host, "status", "Waiting")
			with self.assertRaises(frappe.ValidationError):
				save_site_church(church.id("CHR-01"))

	def test_a_member_cannot_set_it(self):
		with FakeChurchSite() as church, self.set_user(MEMBER_A), self.assertRaises(frappe.PermissionError):
			save_site_church(church.id("CHR-01"))

	def test_a_rest_write_by_a_leader_sets_it_once(self):
		with FakeChurchSite(churches=TWO_CHURCHES) as church:
			with self.set_user(LEADER_USER):
				frappe.client.set_value("Eit Settings", "Eit Settings", "site_church", church.id("CHR-01"))
				for value in (church.id("CHR-02"), ""):
					with self.subTest(value=value), self.assertRaises(frappe.PermissionError):
						frappe.client.set_value("Eit Settings", "Eit Settings", "site_church", value)

			self.assertEqual(connections.get_site_church(), church.id("CHR-01"))

	def test_other_settings_still_save_while_the_site_of_the_site_church_is_stopped(self):
		with FakeChurchSite() as church:
			with self.set_user(LEADER_USER):
				save_site_church(church.id("CHR-01"))

			frappe.db.set_value(connections.SITE, church.host, "status", "Stopped by the church")
			with self.set_user(LEADER_USER):
				settings = frappe.get_doc("Eit Settings")
				settings.contact_line = "Call 555 0100"
				settings.save()

			self.assertEqual(connections.get_site_church(), church.id("CHR-01"))

	def test_members_with_no_link_or_no_church_belong_to_the_site_church(self):
		with FakeChurchSite(churches=TWO_CHURCHES) as church:
			save_site_church(church.id("CHR-01"))
			church.link(MEMBER_A, church=None)
			church.link(MEMBER_B, church="CHR-02")
			self.assertEqual(connections.get_member_church(MEMBER_A), church.id("CHR-01"))
			self.assertEqual(connections.get_member_church(MEMBER_B), church.id("CHR-02"))
			self.assertEqual(connections.get_member_church(LEADER_USER), church.id("CHR-01"))


class TestBootAndSwitch(ChurchSiteTestCase):
	def test_a_member_sees_the_site_church_and_their_own_link(self):
		with FakeChurchSite(churches=TWO_CHURCHES) as church:
			save_site_church(church.id("CHR-01"))
			church.link(MEMBER_A, church="CHR-02")
			with self.set_user(MEMBER_A):
				people = get_connection_states()["people"]

		self.assertFalse(people["available"])
		self.assertFalse(people["connected"])
		self.assertTrue(people["switch_on"])
		self.assertTrue(people["other_sites"])
		self.assertEqual(
			people["site_church"],
			{"church": church.id("CHR-01"), "title": "Grace Church", "host": church.host},
		)
		self.assertEqual(
			people["church_link"],
			{
				"host": church.host,
				"site_title": "Grace Church",
				"church": church.id("CHR-02"),
				"church_title": "Grace North",
				"status": "Linked",
			},
		)
		self.assertEqual(people["sites"], [])

	def test_a_leader_sees_every_church_website_and_the_boot_holds_no_secret(self):
		with FakeChurchSite(churches=TWO_CHURCHES) as church:
			link = church.link(LEADER_USER, church="CHR-02")
			unlist(church, "CHR-02")
			frappe.db.set_value(connections.SITE, church.host, "last_error", "unreachable")
			with self.set_user(LEADER_USER):
				states = get_connection_states()

		[site] = states["people"]["sites"]
		self.assertIsInstance(site.pop("checked_at"), str)
		self.assertEqual(
			site,
			{
				"host": church.host,
				"title": "Grace Church",
				"status": "Connected",
				"churches": [{"church": church.id("CHR-01"), "title": "Grace Church"}],
				"last_error": "unreachable",
			},
		)
		text = frappe.as_json(states)
		for secret in (church.key, church.site_id, link.member_key):
			self.assertNotIn(secret, text)

	def test_the_church_websites_have_a_switch_of_their_own(self):
		with FakeChurchSite(switch_on=False) as church, self.set_user(LEADER_USER):
			people = set_connection("church_sites", True)["people"]
			self.assertEqual((people["switch_on"], people["connected"]), (True, False))
			self.assertTrue(connections.can_hand_over(church.id("CHR-01")))

			self.assertFalse(set_connection("church_sites", False)["people"]["switch_on"])
			self.assertFalse(connections.can_hand_over(church.id("CHR-01")))


class TestFakes(ChurchSiteTestCase):
	def test_the_fake_church_site_refuses_a_wrong_signature(self):
		path = "/api/method/ibt_people.get_contact_statuses"
		body = json.dumps({"references": [REFERENCE]}).encode()
		with FakeChurchSite() as church:
			cases = {
				"wrong key": (sign(church.site_id, "another-key", path, body), body, 401, "SignatureRefused"),
				"old time": (
					sign(church.site_id, church.key, path, body, -302),
					body,
					401,
					"WrongClock",
				),
				"a time in the future": (
					sign(church.site_id, church.key, path, body, 302),
					body,
					401,
					"WrongClock",
				),
				"other body": (
					sign(church.site_id, church.key, path, body),
					b'{"references":[]}',
					401,
					"SignatureRefused",
				),
				"unknown site": (sign("unknown", church.key, path, body), body, 401, "UnknownSite"),
			}
			for case, (headers, sent_body, status, exc_type) in cases.items():
				with self.subTest(case=case):
					answer = web.send(church.host, "POST", path, sent_body, headers)
					self.assertEqual((answer[0], answer[1]["exc_type"]), (status, exc_type))

			headers = sign(church.site_id, church.key, path, body)
			self.assertEqual(
				web.send(church.host, "POST", path, body, headers),
				(200, {"message": {"statuses": {REFERENCE: "unknown"}}}),
			)
			self.assertEqual(
				web.send(church.host, "POST", path, body, headers)[1]["exc_type"], "SignatureRefused"
			)

			set_encrypted_password(connections.SITE, church.host, "another-key", "site_key")
			with self.assertRaises(errors.ChurchRefused) as context:
				connections.withdraw_contact(church.host, REFERENCE)

			self.assertEqual(context.exception.code, "SignatureRefused")

	def test_the_fake_church_site_refuses_each_other_wrong_signature(self):
		path = "/api/method/ibt_people.get_contact_statuses"
		body = json.dumps({"references": [REFERENCE]}).encode()
		with FakeChurchSite() as church:
			good = sign(church.site_id, church.key, path, body)
			signed_as_get = client.sign(church.site_id, church.key, "GET", path, "", body)
			hex_signature = good["X-Ibt-Signature"].removeprefix("v1=")
			cases = {
				"another path": (
					path,
					sign(church.site_id, church.key, path.replace("statuses", "status"), body),
				),
				"another method": (path, {**good, **signed_as_get}),
				"an added query": (f"{path}?references={REFERENCE}", good),
				"no time": (path, {**good, "X-Ibt-Time": "now"}),
				"a short nonce": (path, {**good, "X-Ibt-Nonce": "short"}),
				"no signature": (
					path,
					{key: value for key, value in good.items() if key != "X-Ibt-Signature"},
				),
				"upper case": (path, {**good, "X-Ibt-Signature": f"v1={hex_signature.upper()}"}),
			}
			for case, (sent_path, headers) in cases.items():
				with self.subTest(case=case):
					status, answer = web.send(church.host, "POST", sent_path, body, headers)
					self.assertEqual((status, answer["exc_type"]), (401, "SignatureRefused"))

			self.assertEqual(web.send(church.host, "POST", path, body, good)[0], 200)

	def test_the_fakes_clean_up_after_an_exception(self):
		send, resolve = web.send, web.resolve
		hooks = frappe.get_hooks("ibt_people_provider")
		with self.assertRaises(ZeroDivisionError), FakeChurchSite() as church, use_fake_people(connect=True):
			church.link(MEMBER_A)
			1 / 0

		self.assertEqual((web.send, web.resolve), (send, resolve))
		self.assertEqual(frappe.get_hooks("ibt_people_provider"), hooks)
		self.assertFalse(frappe.db.exists(connections.SITE, church.host))
		self.assertFalse(frappe.db.exists(connections.LINK, {"site": church.host}))
		self.assertFalse(connections.is_on() or connections.is_switch_on("church_sites"))

	def test_the_fake_church_site_cleans_up_after_the_block(self):
		send, resolve = web.send, web.resolve
		with FakeChurchSite() as church:
			church.link(MEMBER_A)
			save_site_church(church.id("CHR-01"))
			self.assertTrue(connections.is_switch_on("church_sites"))
			self.assertEqual(web.resolve(church.host), "203.0.113.7")

		self.assertFalse(frappe.db.exists(connections.SITE, church.host))
		self.assertFalse(frappe.db.exists(connections.LINK, {"site": church.host}))
		self.assertFalse(connections.is_switch_on("church_sites"))
		self.assertIsNone(connections.get_member_church(None))
		self.assertEqual((web.send, web.resolve), (send, resolve))


class TestAddressCheck(IntegrationTestCase):
	def test_an_ipv4_address_in_a_short_form_is_refused(self):
		for address in ("127.1", "10.1", "0x7f.0.0.1", "0177.0.0.1", "https://127.0.1/"):
			with self.subTest(address=address), self.assertRaises(frappe.ValidationError):
				web.check_address(address)

		self.assertEqual(web.check_address("203.0.113.7.nip.example.org"), "203.0.113.7.nip.example.org")


def save_site_church(church: str | None) -> None:
	"""Save the site church as a REST write does: Frappe applies every field that it gets, read only or not."""
	settings = frappe.get_doc("Eit Settings")
	settings.update({"site_church": church})
	settings.save()


def unlist(church: FakeChurchSite, church_id: str) -> None:
	"""As the hourly job keeps a church that the church website no longer lists."""
	frappe.db.set_value(
		connections.SITE_CHURCH, {"parent": church.host, "church_id": church_id}, "is_listed", 0
	)


def add_card(church: FakeChurchSite) -> str:
	"""A card that waits there, by its reference."""
	reference = str(uuid.uuid4())
	church.cards[reference] = {
		"name": f"CONN-{len(church.cards) + 1:05d}",
		"contact": {},
		"status": "waiting",
	}
	return reference


def send_reply(contact: dict) -> str:
	"""Hand a contact over as the job does, and give who has it."""
	recipient = connections.get_recipient(contact["church"])
	connections.send_contact(contact, recipient)
	return recipient


def sign(site_id: str, key: str, path: str, body: bytes, seconds: int = 0) -> dict:
	"""The headers of a signed POST, as the client sends them."""
	headers = client.sign(site_id, key, "POST", path, "", body, now=int(time.time()) + seconds)
	return {**headers, "Accept": "application/json", "Content-Type": "application/octet-stream"}


def get_error_body_with_friend_data(exc_type: str) -> dict:
	"""An error answer of a church website whose texts hold the values of a contact."""
	return {
		"exc_type": exc_type,
		"exception": f"frappe.exceptions.ValidationError: {FRIEND_TEXT}",
		"exc": json.dumps([f"Traceback: {FRIEND_TEXT}"]),
		"_server_messages": json.dumps([json.dumps({"message": FRIEND_TEXT})]),
	}
