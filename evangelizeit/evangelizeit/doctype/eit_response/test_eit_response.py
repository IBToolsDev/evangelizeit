# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

from unittest.mock import Mock, patch
from uuid import uuid4

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, get_datetime, now_datetime

from evangelizeit import sharing
from evangelizeit.api import guest
from evangelizeit.evangelizeit.doctype.eit_page.eit_page import insert_starter_pages
from evangelizeit.evangelizeit.doctype.eit_response import eit_response
from evangelizeit.evangelizeit.doctype.eit_response.eit_response import get_status_word, withdraw
from evangelizeit.private import PrivateRecordError
from evangelizeit.tests.fake_people import use_fake_people
from evangelizeit.tests.users import LEADER_USER, MEMBER_A, MEMBER_B, make_test_users

BY_EMAIL = {"contact": "maria@example.com"}


def make_reply(from_guest_page: bool = True, **values):
	"""An adult's reply to member A's link, as the guest page makes it."""
	reply = frappe.get_doc(
		{
			"doctype": "Eit Response",
			"name": str(uuid4()),
			"withdraw_token": frappe.generate_hash(length=32),
			"first_name": "Maria",
			"wants": "pray",
			"page": "romans-road",
			"shared_by": MEMBER_A,
			"consent_method": "On the page",
			"consent_wording": sharing.get_consent_wording(values.get("language") or "en"),
			**values,
		}
	)
	reply.flags.from_guest_page = from_guest_page
	reply.insert(ignore_permissions=from_guest_page)
	if from_guest_page:
		with patch.multiple(frappe.db, commit=Mock(), rollback=Mock()):
			guest.ask_church(reply)

	return reply


def get_open_todos(reply) -> list[str]:
	return frappe.get_all(
		"ToDo",
		{"reference_type": "Eit Response", "reference_name": reply.name, "status": "Open"},
		pluck="allocated_to",
	)


class IntegrationTestEitResponse(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_test_users()
		insert_starter_pages()

	def setUp(self):
		frappe.db.set_single_value("System Settings", "disable_document_sharing", 0)
		frappe.db.set_single_value("Eit Settings", "first_contact_hours", 48)

	def test_a_reply_goes_to_the_sharer_with_a_to_do_and_no_notice(self):
		notices = frappe.db.count("Notification Log")
		with self.set_user("Guest"):
			reply = make_reply()
		reply.reload()
		self.assertEqual(reply.status, "Assigned")
		self.assertEqual(get_open_todos(reply), [MEMBER_A])
		self.assertEqual(frappe.db.count("Notification Log"), notices)
		self.assertGreaterEqual(len(reply.withdraw_token), 32)
		self.assertAlmostEqual(
			(get_datetime(reply.due_at) - add_to_date(now_datetime(), hours=48)).total_seconds(), 0, delta=60
		)
		todo = frappe.get_all("ToDo", {"reference_name": reply.name}, ["description"])[0]
		self.assertNotIn("Maria", todo.description)

		self.assertTrue(frappe.has_permission("Eit Response", "read", reply, user=MEMBER_A))
		self.assertFalse(frappe.has_permission("Eit Response", "write", reply, user=MEMBER_A))
		self.assertFalse(frappe.has_permission("Eit Response", "read", reply, user=MEMBER_B))

	def test_a_reply_waits_for_leaders_when_nobody_can_take_it(self):
		for reason, values in (
			("no sharer", {"shared_by": None}),
			("yes to the church, with no page", {"page": None, **BY_EMAIL}),
			("told a member", {"consent_method": "Told a member", **BY_EMAIL}),
		):
			with self.subTest(reason):
				reply = make_reply(**values)
				self.assertEqual(reply.status, "Waiting")
				self.assertEqual(get_open_todos(reply), [])

		frappe.db.set_single_value("System Settings", "disable_document_sharing", 1)
		self.assertEqual(make_reply().status, "Waiting")

	def test_a_member_under_18_sends_no_friend_and_gets_no_reply_to_answer(self):
		with use_fake_people(ages={MEMBER_A: "minor"}):
			reply = make_reply(**BY_EMAIL)
			self.assertEqual((reply.shared_by, reply.status), (MEMBER_A, "Waiting"))
			self.assertEqual(get_open_todos(reply), [])

			for method in ("On the page", "Told a member"):
				with (
					self.subTest(method=method),
					self.set_user(MEMBER_A),
					self.assertRaises(PrivateRecordError),
				):
					make_reply(from_guest_page=False, consent_method=method, **BY_EMAIL)

	def test_a_request_cannot_claim_to_come_from_the_guest_page(self):
		with self.set_user(MEMBER_A):
			reply = frappe.get_doc(
				{
					"doctype": "Eit Response",
					"first_name": "Maria",
					"wants": "pray",
					"page": "romans-road",
					"consent_method": "On the page",
					"shared_by": MEMBER_B,
					"flags": {"from_guest_page": True},
				}
			).insert()
		self.assertEqual(reply.shared_by, MEMBER_A)

	def test_a_friend_who_answers_on_a_leaders_phone_hears_from_that_leader(self):
		with self.set_user(LEADER_USER):
			reply = make_reply(from_guest_page=False, shared_by=LEADER_USER)
		self.assertEqual(reply.status, "Assigned")
		self.assertEqual(get_open_todos(reply), [LEADER_USER])

	def test_the_church_comes_from_the_sharer_or_from_the_leader_who_writes_the_reply_down(self):
		with use_fake_people(member_churches={MEMBER_A: "TEST-02", LEADER_USER: "TEST-01"}):
			self.assertEqual(make_reply().church, "TEST-02")
			self.assertIsNone(make_reply(shared_by=None).church)
			for values, church in (
				({"shared_by": MEMBER_A}, "TEST-02"),
				({"shared_by": None}, "TEST-01"),
				({"shared_by": None, "church": "TEST-02"}, "TEST-02"),
			):
				with self.subTest(values=values), self.set_user(LEADER_USER):
					self.assertEqual(make_reply(from_guest_page=False, **values).church, church)

	def test_the_reply_of_someone_under_the_adult_age_is_whole_and_waits_for_the_leaders(self):
		details = {
			"wants": "question\nvisit",
			"contact": "maria@example.com",
			"address": "14 Oak Street",
			"message": "Hello",
		}
		reply = make_reply(is_adult=0, church_news=1, **details)
		self.assertEqual({fieldname: reply.get(fieldname) for fieldname in details}, details)
		self.assertEqual((reply.status, reply.church_news), ("Waiting", 0))
		self.assertEqual(get_open_todos(reply), [])

	def test_a_question_and_a_visit_need_a_contact_at_any_age(self):
		for want in ("question", "visit"):
			for is_adult in (0, 1):
				with self.subTest(want=want, is_adult=is_adult):
					self.assertRaises(frappe.ValidationError, make_reply, wants=want, is_adult=is_adult)
					self.assertEqual(make_reply(wants=want, is_adult=is_adult, **BY_EMAIL).wants, want)

	def test_a_reply_has_a_first_name(self):
		"""Without one it counts as blanked, so nobody would see it. Of <Lydia> Frappe leaves nothing."""
		reply = make_reply()
		for name in (None, " ", "<Lydia>"):
			with self.subTest(name=name), self.set_user(LEADER_USER):
				with self.assertRaisesRegex(frappe.ValidationError, "Please give a first name."):
					make_reply(from_guest_page=False, first_name=name)

				doc = frappe.get_doc("Eit Response", reply.name)
				doc.first_name = name
				with self.assertRaisesRegex(frappe.ValidationError, "Please give a first name."):
					doc.save()

	def test_nobody_writes_into_a_blanked_reply(self):
		reply = make_reply()
		withdraw(reply.name)
		with self.set_user(LEADER_USER):
			for values in (
				{},
				{"first_name": "Maria"},
				{"result_note": "Maria called back"},
				{"status": "Waiting"},
			):
				with self.subTest(values=values):
					doc = frappe.get_doc("Eit Response", reply.name)
					doc.update(values)
					with self.assertRaisesRegex(frappe.ValidationError, "This friend's details are deleted"):
						doc.save()

	def test_the_church_hears_the_time_of_the_consent_in_the_zone_of_the_site(self):
		reply = make_reply()
		reply.consented_at = "2026-07-01 09:30:00"
		for zone, time in (("Asia/Kolkata", "09:30:00+05:30"), ("America/Chicago", "09:30:00-05:00")):
			with (
				self.subTest(zone),
				patch.object(eit_response, "get_system_timezone", return_value=zone),
			):
				self.assertEqual(reply.get_contact()["consented_at"], f"2026-07-01T{time}")

	def test_the_contact_is_an_email_address_or_a_phone_number(self):
		for contact, email in (
			("maria@example.com", "maria@example.com"),
			("+1 555 0100", None),
			("555-0100", None),
		):
			reply = make_reply(contact=contact)
			self.assertEqual((reply.contact, reply.email), (contact, email))
		for contact in ("maria@", "call me", "a@example.com, b@example.com"):
			with self.subTest(contact=contact), self.assertRaises(frappe.ValidationError):
				make_reply(contact=contact)

	def test_the_address_has_a_field_that_follows_the_contact(self):
		"""Frappe finds the replies of an address by this field. No request can set another one."""
		reply = make_reply(**BY_EMAIL)
		with self.set_user(LEADER_USER):
			for contact, email in (("maria@example.net", "maria@example.net"), ("555-0100", None)):
				doc = frappe.get_doc("Eit Response", reply.name)
				doc.update({"contact": contact, "email": "somebody@example.com"})
				doc.save()
				self.assertEqual(frappe.db.get_value("Eit Response", reply.name, "email"), email)

	def test_a_member_adds_a_reply_only_as_the_sharer_and_the_server_sets_its_state(self):
		with self.set_user(MEMBER_A):
			reply = make_reply(
				from_guest_page=False,
				shared_by=MEMBER_B,
				status="Closed",
				hand_over="Sent",
				record_app="testchurch",
				church="other.example.org/CHR-01",
				withdraw_token="mine",
			)
		self.assertEqual(
			(reply.shared_by, reply.status, reply.hand_over), (MEMBER_A, "Assigned", "Not needed")
		)
		self.assertFalse(reply.record_app)
		self.assertFalse(reply.church)
		self.assertNotEqual(reply.withdraw_token, "mine")
		with self.set_user("Guest"), self.assertRaises(frappe.PermissionError):
			make_reply(from_guest_page=False)

	def test_a_withdrawal_blanks_the_reply_and_closes_the_to_do(self):
		reply = make_reply(wants="question", address="14 Oak Street", message="Hello", **BY_EMAIL)
		frappe.db.set_value("Eit Response", reply.name, "result_note", "Maria called back")
		with self.set_user("Guest"):
			self.assertFalse(withdraw(reply.name))
			self.assertFalse(withdraw(reply.name))
		reply.reload()
		self.assertEqual(
			(reply.status, reply.outcome, reply.hand_over), ("Closed", "Withdrawn", "Not needed")
		)
		self.assertTrue(reply.closed_at)
		self.assertNotIn("Maria", frappe.as_json(reply))
		self.assertNotIn("maria", frappe.as_json(reply))
		self.assertFalse(reply.address or reply.message or reply.wants)
		self.assertEqual(get_open_todos(reply), [])

	def test_a_withdrawal_after_the_hand_over_leaves_the_church_to_the_job(self):
		for hand_over in ("Queued", "Sent", "Failed"):
			with self.subTest(hand_over=hand_over):
				reply = make_reply(**BY_EMAIL)
				reply.db_set({"hand_over": hand_over, "record_app": "testchurch"})
				self.assertTrue(withdraw(reply.name))
				self.assertTrue(withdraw(reply.name))
				reply.reload()
				self.assertEqual((reply.hand_over, reply.record_app), ("Withdrawing", "testchurch"))
				self.assertTrue(reply.withdraw_asked_at)
				self.assertFalse(reply.contact)

				reply.db_set("hand_over", "Withdrawn")
				self.assertFalse(withdraw(reply.name))
				self.assertEqual(reply.reload().hand_over, "Withdrawn")

	def test_a_queued_reply_that_nobody_got_is_withdrawn_at_once(self):
		reply = make_reply(**BY_EMAIL)
		reply.db_set({"hand_over": "Queued", "queued_at": now_datetime()})
		self.assertFalse(withdraw(reply.name))
		self.assertEqual((reply.reload().hand_over, reply.outcome), ("Not needed", "Withdrawn"))

	def test_the_status_of_a_reply_is_one_word(self):
		for status, hand_over, word in (
			("Waiting", "Not needed", "Waiting"),
			("Assigned", "Waiting", "Waiting"),
			("Contacted", "Queued", "Contacted"),
			("Closed", "Sent", "With the church"),
			("Closed", "Not needed", "Closed"),
		):
			self.assertEqual(get_status_word({"status": status, "hand_over": hand_over}), word)

	def test_a_leader_enters_a_paper_card_for_a_member(self):
		with self.set_user(LEADER_USER):
			reply = make_reply(
				from_guest_page=False, source="Paper card", consent_method="Told a member", **BY_EMAIL
			)
		self.assertEqual((reply.shared_by, reply.status), (MEMBER_A, "Waiting"))

	def test_a_reply_that_says_nothing_of_the_consent_was_told_to_a_member(self):
		"""Such as one that a leader types in the desk, where the friend saw no text."""
		for method in (None, ""):
			with self.subTest(method=method), self.set_user(LEADER_USER):
				reply = make_reply(from_guest_page=False, consent_method=method, consent_wording=None)
				self.assertEqual(reply.consent_method, "Told a member")
