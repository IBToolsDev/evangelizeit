# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

from uuid import uuid4

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, get_datetime, now_datetime

from evangelizeit.evangelizeit.doctype.eit_page.eit_page import insert_starter_pages
from evangelizeit.evangelizeit.doctype.eit_response.eit_response import get_status_word, withdraw
from evangelizeit.private import PrivateRecordError
from evangelizeit.tests.fake_people_provider import use_fake_provider
from evangelizeit.tests.users import LEADER_USER, MEMBER_A, MEMBER_B, make_test_users

BY_EMAIL = {"contact": "maria@example.com", "is_adult": 1}


def make_reply(from_guest_page: bool = True, **values):
	"""A reply to member A's link, as the guest page makes it."""
	reply = frappe.get_doc(
		{
			"doctype": "Eit Response",
			"name": str(uuid4()),
			"first_name": "Maria",
			"wants": "pray",
			"page": "romans-road",
			"shared_by": MEMBER_A,
			"consent_method": "On the page",
			**values,
		}
	)
	reply.flags.from_guest_page = from_guest_page
	return reply.insert(ignore_permissions=from_guest_page)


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
		with use_fake_provider(ages={MEMBER_A: "minor"}):
			reply = make_reply(contact="maria@example.com", is_adult=1)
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

	def test_the_church_comes_from_the_sharer(self):
		with use_fake_provider(member_churches={MEMBER_A: "TEST-02"}):
			self.assertEqual(make_reply().church, "TEST-02")
			self.assertIsNone(make_reply(shared_by=None).church)

	def test_under_18_leaves_only_a_name_and_a_prayer(self):
		reply = make_reply(
			wants="trusted\npray",
			last_name="Lopez",
			contact="maria@example.com",
			address="14 Oak Street",
			message="Hello",
			church_news=1,
		)
		self.assertEqual((reply.first_name, reply.wants, reply.church_news), ("Maria", "pray", 0))
		for fieldname in ("last_name", "contact", "address", "message"):
			self.assertFalse(reply.get(fieldname), fieldname)

	def test_a_question_and_a_visit_need_an_adult_with_a_contact(self):
		for want in ("question", "visit"):
			with self.subTest(want=want):
				self.assertRaises(frappe.ValidationError, make_reply, wants=want, is_adult=1)
				self.assertRaises(frappe.ValidationError, make_reply, wants=want, contact="maria@example.com")
				self.assertEqual(make_reply(wants=want, **BY_EMAIL).wants, want)

	def test_the_contact_is_an_email_address_or_a_phone_number(self):
		for contact in ("maria@example.com", "+1 555 0100", "555-0100"):
			self.assertEqual(make_reply(contact=contact, is_adult=1).contact, contact)
		for contact in ("maria@", "call me", "a@example.com, b@example.com"):
			with self.subTest(contact=contact), self.assertRaises(frappe.ValidationError):
				make_reply(contact=contact, is_adult=1)

	def test_a_member_adds_a_reply_only_as_the_sharer_and_the_server_sets_its_state(self):
		with self.set_user(MEMBER_A):
			reply = make_reply(
				from_guest_page=False,
				shared_by=MEMBER_B,
				status="Closed",
				hand_over="Sent",
				record="CARD-1",
				church="other.example.org/CHR-01",
				withdraw_token="mine",
			)
		self.assertEqual(
			(reply.shared_by, reply.status, reply.hand_over), (MEMBER_A, "Assigned", "Not needed")
		)
		self.assertFalse(reply.record)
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
			with self.subTest(hand_over=hand_over), use_fake_provider() as provider:
				reply = make_reply(**BY_EMAIL)
				went = {"queued_at": now_datetime(), "record_type": "Test Card", "record": "TC-0001"}
				reply.db_set({"hand_over": hand_over, **went})
				provider.CARDS["TC-0001"] = {"contact": {}, "status": "waiting", "withdrawn": False}
				self.assertTrue(withdraw(reply.name))
				self.assertTrue(withdraw(reply.name))
				reply.reload()
				self.assertEqual((reply.hand_over, reply.record), ("Withdrawing", "TC-0001"))
				self.assertTrue(reply.withdraw_asked_at)
				self.assertFalse(reply.contact)
				self.assertEqual(provider.CARDS["TC-0001"]["status"], "waiting")

				reply.db_set("hand_over", "Withdrawn")
				self.assertFalse(withdraw(reply.name))
				self.assertEqual(reply.reload().hand_over, "Withdrawn")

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
