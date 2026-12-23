# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The hand-over of replies to a church on this site and on another one."""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, add_to_date, now_datetime

from evangelizeit import connections
from evangelizeit.api import follow_up
from evangelizeit.evangelizeit.doctype.eit_page.eit_page import insert_starter_pages
from evangelizeit.evangelizeit.doctype.eit_response.eit_response import get_status_word, withdraw
from evangelizeit.evangelizeit.doctype.eit_response.test_eit_response import BY_EMAIL, make_reply
from evangelizeit.jobs import hand_over
from evangelizeit.jobs.follow_up import blank_closed_replies
from evangelizeit.tests.fake_church_site import FakeChurchSite
from evangelizeit.tests.fake_people_provider import use_fake_provider
from evangelizeit.tests.users import LEADER_USER, MEMBER_A, make_test_users

REASON = "The test people app is closed today."
# The fake provider is a module of this app.
PEOPLE_APP = "evangelizeit"


class HandOverTestCase(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_test_users()
		insert_starter_pages()

	def setUp(self):
		frappe.db.delete("Eit Response")
		frappe.db.set_single_value("System Settings", "disable_document_sharing", 0)
		frappe.db.set_single_value("Eit Settings", {"hand_over_at_once": 0, "connect_people": 1})
		# The job commits after each reply. Here everything rolls back with the test.
		self.enterContext(patch.object(frappe.db, "commit"))

	def make_queued(self, **values):
		reply = make_reply(**{"message": "Call me", "wants": "question\nvisit", **BY_EMAIL, **values})
		with self.set_user(MEMBER_A):
			follow_up.close(reply.name, "Reached", last_name="Lopez", to_church=True)
		return reply.reload()

	def run_job(self, reply):
		# Each run is a new job, with no memory of the churches that did not answer.
		frappe.flags.eit_unreachable_hosts = set()
		hand_over.run()
		return reply.reload()


class TestSameSite(HandOverTestCase):
	def test_a_reply_goes_after_the_first_contact_and_is_with_the_church_when_processed(self):
		with use_fake_provider(member_churches={MEMBER_A: "TEST-02"}) as app:
			reply = make_reply(wants="question", church_news=1, **BY_EMAIL)
			self.assertEqual(self.run_job(reply).hand_over, "Waiting")
			self.assertEqual(app.RECORDS, {})

			reply = self.make_queued()
			self.assertEqual((reply.status, reply.hand_over), ("Contacted", "Queued"))
			self.run_job(reply)
			self.assertEqual((reply.hand_over, reply.record_app), ("Sent", PEOPLE_APP))
			self.assertEqual(get_status_word(reply.as_dict()), "Contacted")
			contact = app.RECORDS[reply.name]["contact"]
			self.assertEqual(
				(contact["reference"], contact["last_name"], contact["wants"], contact["church"]),
				(reply.name, "Lopez", ["question", "visit"], "TEST-02"),
			)
			self.assertEqual(contact["how_heard"], "EvangelizeIT: The Romans Road")

			app.process(reply.name)
			self.run_job(reply)
			self.assertEqual((reply.status, get_status_word(reply.as_dict())), ("Closed", "With the church"))
			self.assertEqual(len(app.RECORDS), 1)

	def test_at_once_skips_the_first_contact(self):
		frappe.db.set_single_value("Eit Settings", "hand_over_at_once", 1)
		with use_fake_provider() as app:
			reply = make_reply(**BY_EMAIL)
			self.assertEqual((reply.status, reply.hand_over), ("Assigned", "Queued"))
			self.run_job(reply)
			app.process(reply.name)
			self.run_job(reply)
			self.assertEqual((reply.status, reply.helper), ("Closed", None))
			self.assertFalse(reply.contacted_at)

	def test_the_church_hears_that_a_friend_is_under_the_adult_age(self):
		with use_fake_provider() as app:
			reply = make_reply(is_adult=0, wants="question", **BY_EMAIL)
			with self.set_user(LEADER_USER):
				follow_up.close(reply.name, "Reached", last_name="Lopez", to_church=True)
			self.assertEqual(self.run_job(reply).hand_over, "Sent")
			contact = app.RECORDS[reply.name]["contact"]
			self.assertEqual(
				(contact["is_adult"], contact["last_name"], contact["email"]),
				(False, "Lopez", "maria@example.com"),
			)

	def test_what_never_goes_to_a_church(self):
		with use_fake_provider() as app:
			for outcome, to_church in (("Reached", False), ("Not interested", True), ("Wrong contact", True)):
				with self.subTest(outcome):
					reply = make_reply(**BY_EMAIL)
					with self.set_user(MEMBER_A):
						follow_up.close(reply.name, outcome, to_church=to_church)
					self.assertEqual(self.run_job(reply).hand_over, "Not needed")

			self.assertEqual(app.RECORDS, {})

			frappe.db.set_single_value("Eit Settings", "connect_people", 0)
			self.assertEqual(self.make_queued().hand_over, "Not needed")

	def test_a_connection_made_before_the_close_counts(self):
		with use_fake_provider():
			frappe.db.set_single_value("Eit Settings", "connect_people", 0)
			reply = make_reply(**BY_EMAIL)
			self.assertEqual(reply.hand_over, "Not needed")
			frappe.db.set_single_value("Eit Settings", "connect_people", 1)
			with self.set_user(MEMBER_A):
				follow_up.close(reply.name, "No reply", to_church=True)
			self.assertEqual(reply.reload().hand_over, "Queued")

	def test_a_failure_shows_its_reason_and_retry_works(self):
		with use_fake_provider(refuse=REASON) as app:
			reply = self.run_job(self.make_queued())
			self.assertEqual((reply.hand_over, reply.hand_over_error), ("Failed", REASON))
			with self.set_user(LEADER_USER):
				self.assertEqual(follow_up.get_follow_up()["replies"][0]["hand_over_error"], REASON)
				app.REFUSE = None
				follow_up.retry(reply.name)
			self.run_job(reply)
			self.assertEqual((reply.hand_over, reply.hand_over_error), ("Sent", None))

	def test_a_fault_of_the_church_app_leaves_no_words_of_the_friend(self):
		logs = get_logs()
		with (
			use_fake_provider() as app,
			patch.object(app, "receive_contact", side_effect=TypeError("Maria broke it")),
		):
			reply = self.run_job(self.make_queued())
		self.assertEqual(reply.hand_over, "Failed")
		self.assertNotIn("Maria", reply.hand_over_error)
		new_logs = get_logs()[len(logs) :]
		self.assertEqual(new_logs, [f"{reply.name} TypeError"])

	def test_a_reply_that_waits_for_a_day_at_the_church_failed_and_can_still_end_by_itself(self):
		with use_fake_provider() as app:
			reply = self.run_job(self.make_queued())
			reply.db_set("handed_over_at", add_to_date(now_datetime(), hours=-23))
			self.assertEqual(self.run_job(reply).hand_over, "Sent")
			reply.db_set("handed_over_at", add_to_date(now_datetime(), hours=-25))
			self.run_job(reply)
			self.assertEqual(reply.hand_over, "Failed")
			self.assertIn("has not added it to its records yet", reply.hand_over_error)

			app.process(reply.name)
			self.run_job(reply)
			self.assertEqual((reply.hand_over, reply.status, reply.hand_over_error), ("Sent", "Closed", None))

	def test_a_church_that_lost_the_reply_leaves_it_to_a_person(self):
		"""It restored an older backup. The text is still here, and Retry sends it again."""
		for is_processed, status in ((False, "Contacted"), (True, "Closed")):
			with self.subTest(status=status), use_fake_provider() as app:
				reply = self.run_job(self.make_queued())
				if is_processed:
					app.process(reply.name)
				self.assertEqual(self.run_job(reply).status, status)

				app.RECORDS.clear()
				self.run_job(reply)
				self.assertEqual((reply.hand_over, reply.status), ("Failed", "Contacted"))
				self.assertIn("has no record of this reply", reply.hand_over_error)
				self.assertEqual((reply.first_name, reply.message), ("Maria", "Call me"))

				with self.set_user(LEADER_USER):
					follow_up.retry(reply.name)
				self.assertEqual(self.run_job(reply).hand_over, "Sent")
				self.assertIn(reply.name, app.RECORDS)

	def test_an_app_that_cannot_say_or_says_a_new_word_changes_nothing_for_a_day(self):
		with use_fake_provider() as app:
			reply = self.run_job(self.make_queued())
			before = reply.modified
			no_app = {"ibt_people_provider": []}
			with patch.object(app, "get_contact_status", return_value="on its way"):
				self.run_job(reply)
			with self.patch_hooks(no_app):
				self.run_job(reply)
			self.assertEqual((reply.hand_over, reply.modified), ("Sent", before))

			reply.db_set("handed_over_at", add_to_date(now_datetime(), hours=-25))
			with self.patch_hooks(no_app):
				self.run_job(reply)
			self.assertEqual((reply.hand_over, reply.is_blank), ("Failed", False))
			self.assertIn("has not answered for a day", reply.hand_over_error)

	def test_a_card_that_is_gone_blanks_the_reply(self):
		for is_processed in (False, True):
			with self.subTest(is_processed=is_processed), use_fake_provider() as app:
				reply = self.run_job(self.make_queued())
				if is_processed:
					app.process(reply.name)
					self.run_job(reply)
				app.remove(reply.name)
				self.run_job(reply)
				self.assertTrue(reply.is_blank)
				self.assertFalse(reply.contact or reply.message or reply.last_name)
				self.assertEqual(reply.status, "Closed")

	def test_a_withdrawal_after_the_hand_over_reaches_the_church(self):
		with use_fake_provider() as app:
			reply = self.run_job(self.make_queued())
			app.process(reply.name)
			self.assertTrue(withdraw(reply.name))
			frappe.db.set_single_value("Eit Settings", "connect_people", 0)
			self.assertEqual(self.run_job(reply).hand_over, "Withdrawn")
			self.assertEqual(app.RECORDS[reply.name]["status"], "gone")

	def test_a_handed_over_reply_is_blanked_after_30_days(self):
		with use_fake_provider() as app:
			reply = self.run_job(self.make_queued())
			app.process(reply.name)
			self.run_job(reply)
			reply.db_set({"closed_at": add_days(now_datetime(), -31)})
			blank_closed_replies()
			self.assertFalse(reply.reload().is_blank)
			reply.db_set({"handed_over_at": add_days(now_datetime(), -31)})
			blank_closed_replies()
			reply.reload()
			self.assertTrue(reply.is_blank)
			self.assertEqual((reply.hand_over, reply.record_app), ("Sent", PEOPLE_APP))


class TestAnotherSite(HandOverTestCase):
	def setUp(self):
		super().setUp()
		# A people app on this site would answer before the church on the other site.
		self.enterContext(self.patch_hooks({"ibt_people_provider": []}))

	def test_a_reply_goes_to_a_church_on_another_site(self):
		with FakeChurchSite() as church:
			church.link(MEMBER_A)
			reply = self.run_job(self.make_queued())
			self.assertEqual((reply.hand_over, reply.record_app), ("Sent", church.host))
			church.process(reply.name)
			self.assertEqual(get_status_word(self.run_job(reply).as_dict()), "With the church")
			church.remove(reply.name)
			self.assertTrue(self.run_job(reply).is_blank)

	def test_a_silent_church_is_tried_for_a_day(self):
		with FakeChurchSite() as church:
			church.link(MEMBER_A)
			reply = self.make_queued()
			church.down = True
			self.run_job(reply)
			self.assertEqual(reply.hand_over, "Queued")
			self.assertTrue(reply.hand_over_error)
			reply.db_set("queued_at", add_to_date(now_datetime(), hours=-25))
			self.assertEqual(self.run_job(reply).hand_over, "Failed")

	def test_a_refusal_fails_at_once_with_our_own_words(self):
		with FakeChurchSite() as church:
			church.link(MEMBER_A)
			reply = self.make_queued()
			church.refuse = "SiteStopped"
			self.run_job(reply)
			self.assertEqual(reply.hand_over, "Failed")
			self.assertIn("stopped the connection", reply.hand_over_error)
			# The church has nothing, so a withdrawal has nobody to tell.
			self.assertFalse(withdraw(reply.name))

	def test_a_church_that_refuses_a_second_try_can_have_the_reply_from_the_first(self):
		with FakeChurchSite() as church:
			church.link(MEMBER_A)
			reply = self.make_queued()
			church.lose_answers = True
			self.run_job(reply)
			church.refuse = "SiteStopped"
			self.assertEqual(self.run_job(reply).hand_over, "Failed")

			church.refuse = None
			church.process(reply.name)
			self.run_job(reply)
			self.assertEqual((reply.hand_over, reply.status), ("Sent", "Closed"))
			self.assertTrue(reply.handed_over_at)

			self.assertTrue(withdraw(reply.name))
			self.assertEqual(self.run_job(reply).hand_over, "Withdrawn")
			self.assertEqual(church.cards[reply.name]["status"], "gone")

	def test_a_lost_answer_and_a_withdrawal_leave_no_card(self):
		with FakeChurchSite() as church:
			church.link(MEMBER_A)
			reply = self.make_queued()
			church.lose_answers = True
			self.run_job(reply)
			self.assertEqual((reply.hand_over, reply.record_app), ("Queued", church.host))
			self.assertEqual(church.cards[reply.name]["status"], "waiting")

			church.lose_answers = False
			self.assertTrue(withdraw(reply.name))
			self.assertEqual(self.run_job(reply).hand_over, "Withdrawn")
			self.assertEqual(church.cards[reply.name]["status"], "gone")

	def test_a_withdrawal_just_before_the_call_stops_it(self):
		"""The job lets go of the row for a moment, after it wrote down where the reply goes."""
		with FakeChurchSite() as church:
			church.link(MEMBER_A)
			reply = self.make_queued()

			def withdraw_now():
				if frappe.db.get_value("Eit Response", reply.name, ["hand_over", "record_app"]) == (
					"Queued",
					church.host,
				):
					withdraw(reply.name)

			with patch.object(frappe.db, "commit", withdraw_now):
				self.run_job(reply)
			self.assertEqual((reply.hand_over, church.cards), ("Withdrawing", {}))
			self.assertEqual(self.run_job(reply).hand_over, "Withdrawn")

	def test_a_reply_that_the_church_website_does_not_speak_about_stays_as_it_is(self):
		with FakeChurchSite() as church:
			church.link(MEMBER_A)
			reply = self.run_job(self.make_queued())
			church.left_out = {reply.name}
			before = reply.modified
			self.run_job(reply)
			self.assertEqual((reply.hand_over, reply.modified), ("Sent", before))

	def test_the_withdrawal_of_a_reply_that_never_went_calls_nobody(self):
		with FakeChurchSite() as church:
			church.link(MEMBER_A)
			reply = make_reply(**BY_EMAIL, message="x" * 2001)
			self.assertEqual(reply.hand_over, "Failed")
			self.assertFalse(withdraw(reply.name))
			church.refuse = "SignatureRefused"
			self.assertEqual(self.run_job(reply).hand_over, "Not needed")
			self.assertEqual((church.calls, get_todos(reply)), ([], []))

	def test_a_reply_stays_until_the_church_knows_of_its_withdrawal(self):
		with FakeChurchSite() as church:
			church.link(MEMBER_A)
			reply = self.run_job(self.make_queued())
			withdraw(reply.name)
			with self.set_user(LEADER_USER):
				self.assertRaises(frappe.ValidationError, frappe.delete_doc, "Eit Response", reply.name)
			self.run_job(reply)
			with self.set_user(LEADER_USER):
				frappe.delete_doc("Eit Response", reply.name)

	def test_a_check_with_no_news_leaves_the_reply_as_it_is(self):
		"""A new time on the row would stop a leader who edits the reply in the desk."""
		with FakeChurchSite() as church:
			church.link(MEMBER_A)
			replies = [self.make_queued() for _ in range(3)]
			for reply in replies:
				self.run_job(reply)
				church.process(reply.name)
			self.run_job(replies[0])
			before = [reply.reload().modified for reply in replies]
			self.run_job(replies[0])
			self.assertEqual([reply.reload().modified for reply in replies], before)

			with patch.object(hand_over, "LIMIT", 2):
				self.run_job(replies[0])
			self.assertNotEqual([reply.reload().modified for reply in replies], before)

	def test_leaders_tell_the_church_when_the_app_cannot(self):
		with FakeChurchSite(contact_lines={"CHR-01": "Pat & Kim 555-0100"}) as church:
			church.link(MEMBER_A)
			reply = self.run_job(self.make_queued())
			withdraw(reply.name)
			church.down = True
			self.run_job(reply)
			self.assertEqual((reply.hand_over, get_todos(reply)), ("Withdrawing", []))

			reply.db_set("withdraw_asked_at", add_days(now_datetime(), -8))
			self.run_job(reply)
			todo = get_todos(reply)[0]
			for text in (reply.name, "Pat &amp; Kim 555-0100", "Grace Church"):
				self.assertIn(text, todo.description)
			count = len(get_todos(reply))
			with self.set_user(LEADER_USER):
				lines = follow_up.get_follow_up()["withdrawals"][0]["text"].split("\n")
				self.assertIn(reply.name, lines[0])
				self.assertEqual(lines[-1], "Contact: Pat & Kim 555-0100")
				follow_up.finish_withdrawal(reply.name)
				self.assertEqual(follow_up.get_follow_up()["withdrawals"], [])

			# It tries again once a day, and makes no second ToDo.
			reply.db_set("reminded_at", add_days(now_datetime(), -2))
			self.run_job(reply)
			self.assertEqual(len(get_todos(reply)), count)
			church.down = False
			reply.db_set("reminded_at", add_days(now_datetime(), -2))
			self.assertEqual(self.run_job(reply).hand_over, "Withdrawn")

	def test_a_refused_withdrawal_goes_to_the_leaders_at_once(self):
		with FakeChurchSite() as church:
			church.link(MEMBER_A)
			reply = self.run_job(self.make_queued())
			withdraw(reply.name)
			church.refuse = "SignatureRefused"
			self.run_job(reply)
			self.assertEqual(reply.hand_over, "Withdrawing")
			self.assertTrue(get_todos(reply))


class TestStandalone(HandOverTestCase):
	def test_nothing_leaves_a_site_without_a_church(self):
		if connections.get_people_provider():
			self.skipTest("This site has a people provider.")

		with (
			patch.object(connections, "send_contact") as send_contact,
			patch.object(connections, "withdraw_contact") as withdraw_contact,
		):
			reply = self.run_job(self.make_queued())
			self.assertEqual((reply.status, reply.hand_over), ("Contacted", "Not needed"))
			self.assertFalse(withdraw(reply.name))
			self.run_job(reply)
			self.assertEqual(reply.hand_over, "Not needed")
			send_contact.assert_not_called()
			withdraw_contact.assert_not_called()


def get_todos(reply) -> list:
	return frappe.get_all("ToDo", {"reference_name": reply.name}, ["description", "allocated_to"])


def get_logs() -> list[str]:
	return frappe.get_all(
		"Error Log", {"method": "Hand-over of a reply"}, pluck="error", order_by="creation asc"
	)
