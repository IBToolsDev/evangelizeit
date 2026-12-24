# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The hand-over of replies to a church on this site and on another one."""

from contextlib import suppress
from unittest.mock import Mock, patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, add_to_date, now_datetime
from rq.timeouts import JobTimeoutException

from evangelizeit import connections, sharing
from evangelizeit.api import follow_up
from evangelizeit.evangelizeit.doctype.eit_page.eit_page import insert_starter_pages
from evangelizeit.evangelizeit.doctype.eit_response.eit_response import (
	EitResponse,
	get_status_word,
	withdraw,
)
from evangelizeit.evangelizeit.doctype.eit_response.test_eit_response import BY_EMAIL, make_reply
from evangelizeit.jobs import follow_up as follow_up_jobs
from evangelizeit.jobs import hand_over
from evangelizeit.jobs.follow_up import blank_closed_replies, send_follow_up_reminders
from evangelizeit.tests import fake_people
from evangelizeit.tests.fake_church_site import FakeChurchSite
from evangelizeit.tests.fake_people import APP, use_fake_people
from evangelizeit.tests.transactions import use_savepoints
from evangelizeit.tests.users import LEADER_USER, MEMBER_A, make_test_users

REASON = "The church is closed today."
OUT_OF_TIME = "The church did not answer in time."
NO_ANSWER = "Test Church cannot answer now."
SWITCHES_OFF = {"connect_people": 0, "people_app": None, "connect_church_sites": 0}


def refuse(contact):
	frappe.throw(REASON)


def break_down(contact):
	raise TypeError(f"{contact['first_name']} broke it")


def hang_at(references: set[str], function):
	"""At these replies the church app does not answer before the job has to end."""

	def answer(contact):
		if (contact if isinstance(contact, str) else contact["reference"]) in references:
			raise JobTimeoutException
		return function(contact)

	return answer


def use_church_app(**functions):
	"""The app on this site has the yes. Member A and the leader belong to its main church."""
	churches = {"member_churches": {MEMBER_A: "TEST-01"}, "leader_churches": {LEADER_USER: ["TEST-01"]}}
	return use_fake_people(connect=True, **churches, **functions)


class HandOverTestCase(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_test_users()
		insert_starter_pages()

	def setUp(self):
		frappe.db.delete("Eit Response")
		frappe.db.set_single_value("System Settings", "disable_document_sharing", 0)
		frappe.db.set_single_value("Eit Settings", {"hand_over_at_once": 0, **SWITCHES_OFF})
		# The job commits after each reply.
		self.enterContext(use_savepoints())
		self.log = self.enterContext(patch("frappe.deferred_insert.deferred_insert"))
		frappe.cache.delete_keys("ibt_fault:")

	def make_queued(self, closed_by=MEMBER_A, **values):
		reply = make_reply(**{"message": "Call me", "wants": "question\nvisit", **BY_EMAIL, **values})
		with self.set_user(closed_by):
			follow_up.close(reply.name, "Reached", last_name="Lopez", to_church=True)
		frappe.db.commit()
		return reply.reload()

	def run_job(self, reply):
		# Each run is a new job, with no memory of the churches that did not answer.
		frappe.flags.eit_unreachable_hosts = set()
		hand_over.run()
		return reply.reload()


class TestSameSite(HandOverTestCase):
	def test_a_reply_goes_after_the_first_contact_and_is_with_the_church_when_processed(self):
		with use_fake_people(connect=True, member_churches={MEMBER_A: "TEST-02"}):
			reply = make_reply(wants="question", church_news=1, **BY_EMAIL)
			self.assertEqual(self.run_job(reply).hand_over, "Waiting")
			self.assertEqual(fake_people.RECORDS, {})

			reply = self.make_queued()
			self.assertEqual((reply.status, reply.hand_over), ("Contacted", "Queued"))
			self.run_job(reply)
			self.assertEqual((reply.hand_over, reply.record_app), ("Sent", APP))
			self.assertEqual(get_status_word(reply.as_dict()), "Contacted")
			contact = fake_people.RECORDS[reply.name]["contact"]
			self.assertEqual(
				(contact["reference"], contact["last_name"], contact["wants"], contact["church"]),
				(reply.name, "Lopez", ["question", "visit"], "TEST-02"),
			)
			self.assertEqual(contact["how_heard"], "Evangelizeit: The Romans Road")

			fake_people.process(reply.name)
			self.run_job(reply)
			self.assertEqual((reply.status, get_status_word(reply.as_dict())), ("Closed", "With the church"))
			self.assertEqual(len(fake_people.RECORDS), 1)

	def test_a_reply_goes_to_the_church_of_the_sharer_at_that_time(self):
		"""A church that a leader chose stays, while there is such a church."""
		by_hand = {"from_guest_page": False, "consent_method": "Told a member", "church": "TEST-02"}
		main_church = {"name": "TEST-01", "title": "Test Church"}
		for reason, values, functions, church in (
			("the sharer moved", {}, {}, "TEST-02"),
			("nobody can say", {}, {"get_member_church": None}, "TEST-01"),
			("a leader chose it", by_hand, {"get_member_church": lambda user: "TEST-01"}, "TEST-02"),
			(
				"it is gone",
				by_hand,
				{"get_churches": lambda: [main_church], "get_member_church": lambda user: "TEST-01"},
				"TEST-01",
			),
		):
			with self.subTest(reason), use_church_app() as app:
				reply = self.make_queued(closed_by="Administrator", **values)
				fake_people.MEMBER_CHURCHES[MEMBER_A] = "TEST-02"
				for name, function in functions.items():
					setattr(app, name, function)
				self.run_job(reply)
				self.assertEqual((reply.hand_over, reply.church), ("Sent", church))
				self.assertEqual(fake_people.RECORDS[reply.name]["contact"]["church"], church)

	def test_at_once_skips_the_first_contact(self):
		frappe.db.set_single_value("Eit Settings", "hand_over_at_once", 1)
		with use_church_app():
			reply = make_reply(**BY_EMAIL)
			self.assertEqual((reply.status, reply.hand_over), ("Assigned", "Queued"))
			self.run_job(reply)
			fake_people.process(reply.name)
			self.run_job(reply)
			self.assertEqual((reply.status, reply.helper), ("Closed", None))
			self.assertFalse(reply.contacted_at)

	def test_an_answer_with_an_older_consent_text_waits_for_a_person(self):
		"""It waited for a signal on the phone of a member, and a leader changed the text meanwhile."""
		frappe.db.set_single_value("Eit Settings", "hand_over_at_once", 1)
		wording = sharing.get_consent_wording("es")
		with use_church_app(), self.set_user(MEMBER_A):
			for method, saw, expected in (
				("On the page", wording, "Queued"),
				("On the page", f"Only the member sees it. {wording}", "Waiting"),
				("Told a member", "They said yes at the door.", "Queued"),
			):
				with self.subTest(saw):
					consent = {"consent_method": method, "consent_wording": saw, "language": "es"}
					reply = make_reply(from_guest_page=False, **consent, **BY_EMAIL)
					self.assertEqual(reply.hand_over, expected)

	def test_the_church_hears_that_a_friend_is_under_the_adult_age(self):
		with use_church_app():
			reply = make_reply(is_adult=0, wants="question", **BY_EMAIL)
			with self.set_user(LEADER_USER):
				follow_up.close(reply.name, "Reached", last_name="Lopez", to_church=True)
			self.assertEqual(self.run_job(reply).hand_over, "Sent")
			contact = fake_people.RECORDS[reply.name]["contact"]
			self.assertEqual(
				(contact["is_adult"], contact["last_name"], contact["email"]),
				(False, "Lopez", "maria@example.com"),
			)

	def test_what_never_goes_to_a_church(self):
		with use_church_app():
			for outcome, to_church in (("Reached", False), ("Not interested", True), ("Wrong contact", True)):
				with self.subTest(outcome):
					reply = make_reply(**BY_EMAIL)
					with self.set_user(MEMBER_A):
						follow_up.close(reply.name, outcome, to_church=to_church)
					self.assertEqual(self.run_job(reply).hand_over, "Not needed")

			self.assertEqual(fake_people.RECORDS, {})

			fake_people.set_switch(False)
			self.assertEqual(self.make_queued().hand_over, "Not needed")

	def test_a_connection_made_before_the_close_counts(self):
		with use_fake_people():
			reply = make_reply(**BY_EMAIL)
			self.assertEqual(reply.hand_over, "Not needed")
			fake_people.set_switch(True)
			with self.set_user(MEMBER_A):
				follow_up.close(reply.name, "No reply", to_church=True)
			self.assertEqual(reply.reload().hand_over, "Queued")

	def test_a_field_that_a_church_makes_mandatory_stops_nothing(self):
		"""No page, button or job of the app knows it. Only the form in the desk asks for it."""
		address = frappe.get_meta("Eit Response").get_field("address")
		with patch.object(address, "reqd", 1, create=True), use_church_app():
			reply = self.make_queued()
			self.assertEqual(self.run_job(reply).hand_over, "Sent")
			with self.set_user(MEMBER_A):
				make_reply(from_guest_page=False, **BY_EMAIL)

			withdraw(reply.name)
			self.assertEqual(self.run_job(reply).hand_over, "Withdrawn")

		self.assertFalse(reply.first_name)

	def test_a_failure_shows_its_reason_and_retry_works(self):
		with use_church_app(receive_contact=refuse) as app:
			reply = self.run_job(self.make_queued())
			self.assertEqual((reply.hand_over, reply.hand_over_error), ("Failed", REASON))
			with self.set_user(LEADER_USER):
				self.assertEqual(follow_up.get_follow_up()["replies"][0]["hand_over_error"], REASON)
				app.receive_contact = fake_people.receive_contact
				follow_up.retry(reply.name)
			self.run_job(reply)
			self.assertEqual((reply.hand_over, reply.hand_over_error), ("Sent", None))

	def test_leaders_hear_once_each_time_a_reply_fails(self):
		"""Its text waits for them. The reminder of the first contact went out before."""
		with use_church_app() as app, patch.object(follow_up_jobs, "send_notice") as send_notice:
			reply = self.make_queued()
			for receive_contact in (refuse, hang_at({reply.name}, refuse)):
				reply.db_set("reminded_at", now_datetime(), commit=True)
				app.receive_contact = receive_contact
				with suppress(JobTimeoutException):
					hand_over.run()
				for _hour in range(2):
					send_follow_up_reminders()

				notices = {call.args[0].email: call.args[2] for call in send_notice.call_args_list}
				self.assertEqual(notices[LEADER_USER], ["1 reply is not in the church's records yet."])
				self.assertNotIn(MEMBER_A, notices)
				self.assertEqual(send_notice.call_count, len(notices))
				send_notice.reset_mock()
				follow_up.retry(reply.name)

	def test_leaders_hear_of_a_reply_that_failed_before_its_first_contact(self):
		"""The assignee was reminded meanwhile, and closed it without the church."""
		frappe.db.set_single_value("Eit Settings", "hand_over_at_once", 1)
		with (
			use_church_app(receive_contact=refuse),
			patch.object(follow_up_jobs, "send_notice") as send_notice,
		):
			reply = self.run_job(make_reply(**BY_EMAIL))
			send_follow_up_reminders()
			self.assertEqual([call.args[0].email for call in send_notice.call_args_list], [MEMBER_A])
			with self.set_user(MEMBER_A):
				follow_up.close(reply.name, "Reached")

			send_notice.reset_mock()
			for _hour in range(2):
				send_follow_up_reminders()

		notices = {call.args[0].email: call.args[2] for call in send_notice.call_args_list}
		self.assertEqual(notices[LEADER_USER], ["1 reply is not in the church's records yet."])
		self.assertEqual(send_notice.call_count, len(notices))

	def test_a_church_app_that_breaks_is_tried_for_a_day(self):
		with use_church_app(receive_contact=break_down) as app:
			reply = self.run_job(self.make_queued())
			self.assertEqual((reply.hand_over, reply.hand_over_error), ("Queued", NO_ANSWER))
			reply.db_set("queued_at", add_to_date(now_datetime(), hours=-25))
			self.run_job(reply)
			self.assertEqual((reply.hand_over, reply.hand_over_error), ("Failed", NO_ANSWER))
			self.log.assert_called_once()
			self.assertNotIn("Maria", str(self.log.call_args_list))

			app.receive_contact = fake_people.receive_contact
			with self.set_user(LEADER_USER):
				follow_up.retry(reply.name)
			self.run_job(reply)
			self.assertEqual((reply.hand_over, reply.hand_over_error), ("Sent", None))

	def test_nothing_goes_after_a_leader_took_the_yes_back(self):
		"""Then our own people follow up, and have 30 days for it from now."""
		with use_church_app(receive_contact=break_down) as app:
			reply = self.run_job(self.make_queued())
			reply.db_set("closed_at", add_days(now_datetime(), -31))
			app.receive_contact = fake_people.receive_contact
			fake_people.set_switch(False)
			self.run_job(reply)
			blank_closed_replies()
			reply.reload()
			self.assertEqual((reply.hand_over, reply.hand_over_error), ("Not needed", None))
			self.assertEqual((reply.status, reply.message), ("Contacted", "Call me"))
			self.assertEqual(fake_people.RECORDS, {})

	def test_a_reply_that_waits_for_a_day_at_the_church_failed_and_can_still_end_by_itself(self):
		# The member has no church, so the reply went to the main church.
		with use_fake_people(connect=True):
			reply = self.run_job(self.make_queued())
			reply.db_set("handed_over_at", add_to_date(now_datetime(), hours=-23))
			self.assertEqual(self.run_job(reply).hand_over, "Sent")
			reply.db_set("handed_over_at", add_to_date(now_datetime(), hours=-25))
			self.run_job(reply)
			self.assertEqual(reply.hand_over, "Failed")
			reason = "Test Church has the reply, but has not added it to its records yet."
			self.assertEqual(reply.hand_over_error, reason)

			fake_people.process(reply.name)
			self.run_job(reply)
			follow_up.keep_here(reply.name)  # A leader who still sees the failed one.
			reply.reload()
			self.assertEqual((reply.hand_over, reply.status, reply.hand_over_error), ("Sent", "Closed", None))

	def test_a_reply_that_a_leader_closes_in_the_desk_still_has_to_reach_the_church(self):
		"""Closed is the word for a reply that the church processed, or that ends here."""
		with use_church_app():
			reply = frappe.get_doc("Eit Response", make_reply(**BY_EMAIL).name)
			reply.update({"status": "Closed", "outcome": "Reached"})
			with self.set_user(LEADER_USER):
				reply.save()
			self.run_job(reply)
			self.assertEqual((reply.hand_over, get_status_word(reply.as_dict())), ("Sent", "Contacted"))
			reply.db_set("handed_over_at", add_to_date(now_datetime(), hours=-25))
			self.assertEqual(self.run_job(reply).hand_over, "Failed")

	def test_a_church_that_lost_the_reply_leaves_it_to_a_person(self):
		"""It restored an older backup. The text is still here, and Retry sends it again."""
		for is_processed, status in ((False, "Contacted"), (True, "Closed")):
			with self.subTest(status=status), use_church_app():
				reply = self.run_job(self.make_queued())
				if is_processed:
					fake_people.process(reply.name)
				self.assertEqual(self.run_job(reply).status, status)

				fake_people.RECORDS.clear()
				self.run_job(reply)
				self.assertEqual((reply.hand_over, reply.status), ("Failed", "Contacted"))
				self.assertIn("has no record of this reply", reply.hand_over_error)
				self.assertEqual((reply.first_name, reply.message), ("Maria", "Call me"))

				with self.set_user(LEADER_USER):
					follow_up.retry(reply.name)
				self.assertEqual(self.run_job(reply).hand_over, "Sent")
				self.assertIn(reply.name, fake_people.RECORDS)

	def test_an_app_that_cannot_say_or_says_a_new_word_changes_nothing_for_a_day(self):
		with use_church_app() as app:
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
			self.assertEqual(reply.hand_over_error, "The church has not answered for a day.")

	def test_a_card_that_is_gone_blanks_the_reply(self):
		for is_processed in (False, True):
			with self.subTest(is_processed=is_processed), use_church_app():
				reply = self.run_job(self.make_queued())
				if is_processed:
					fake_people.process(reply.name)
					self.run_job(reply)
				fake_people.remove(reply.name)
				self.run_job(reply)
				self.assertTrue(reply.is_blank)
				self.assertFalse(reply.contact or reply.message or reply.last_name)
				self.assertEqual(reply.status, "Closed")

	def test_a_withdrawal_after_the_hand_over_reaches_the_church(self):
		with use_church_app():
			reply = self.run_job(self.make_queued())
			fake_people.process(reply.name)
			self.assertTrue(withdraw(reply.name))
			fake_people.set_switch(False)
			self.assertEqual(self.run_job(reply).hand_over, "Withdrawn")
			self.assertEqual(fake_people.RECORDS[reply.name]["status"], "gone")

	def test_a_withdrawal_while_leaders_get_their_email_goes_at_once(self):
		"""reminded_at is the time of the last reminder, and a withdrawal counts its own from then on."""
		with use_church_app() as app:
			reply = self.run_job(self.make_queued())
			with patch.object(app, "get_contact_status", return_value="unknown"):
				self.assertEqual(self.run_job(reply).hand_over, "Failed")

			with patch.object(follow_up_jobs, "send_notice", lambda *args: withdraw(reply.name)):
				send_follow_up_reminders()
			self.assertEqual(reply.reload().hand_over, "Withdrawing")
			self.assertEqual(self.run_job(reply).hand_over, "Withdrawn")

	def test_a_withdrawal_waits_while_the_church_app_is_gone(self):
		with use_church_app():
			reply = self.run_job(self.make_queued())
			withdraw(reply.name)
			with self.patch_hooks({"ibt_people_provider": []}):
				self.run_job(reply)
				self.assertEqual((reply.hand_over, get_todos(reply)), ("Withdrawing", []))
				reply.db_set("withdraw_asked_at", add_days(now_datetime(), -8))
				self.assertEqual(self.run_job(reply).hand_over, "Withdrawing")
				self.assertIn("a reply that went to the church. ", get_todos(reply)[0].description)

			reply.db_set("reminded_at", add_days(now_datetime(), -2))
			self.assertEqual(self.run_job(reply).hand_over, "Withdrawn")
			self.assertEqual(fake_people.RECORDS[reply.name]["status"], "gone")
			self.assertFalse(frappe.db.exists("ToDo", {"reference_name": reply.name, "status": "Open"}))

	def test_a_withdrawal_that_the_church_app_refuses_goes_to_the_leaders_at_once(self):
		"""The place in the Error Log says why, because nobody else reads the words of the church app."""
		lines = {"TEST-01": "Test Church, 555 0100"}
		with use_church_app(withdraw_contact=refuse, get_contact_line=lines.get):
			reply = self.run_job(self.make_queued())
			reply.db_set("church", "TEST-09")  # It is gone, so the main church has the reply.
			withdraw(reply.name)
			self.assertEqual(self.run_job(reply).hand_over, "Withdrawing")
			self.assertIn("a reply that went to Test Church. ", get_todos(reply)[0].description)
			self.assertIn("Contact: Test Church, 555 0100", get_todos(reply)[0].description)
			self.log.assert_called_once()
			fault = self.log.call_args.kwargs["records"]
			self.assertEqual(fault["method"], f"Eit Response {reply.name}: ValidationError")
			self.assertIn("in refuse", fault["error"])
			self.assertNotIn(REASON, fault["error"])

	def test_a_handed_over_reply_is_blanked_after_30_days(self):
		with use_church_app():
			reply = self.run_job(self.make_queued())
			fake_people.process(reply.name)
			self.run_job(reply)
			reply.db_set({"closed_at": add_days(now_datetime(), -31)})
			blank_closed_replies()
			self.assertFalse(reply.reload().is_blank)
			reply.db_set({"handed_over_at": add_days(now_datetime(), -31)})
			blank_closed_replies()
			reply.reload()
			self.assertTrue(reply.is_blank)
			self.assertEqual((reply.hand_over, reply.record_app), ("Sent", APP))

	def test_the_text_of_a_failed_reply_stays_until_a_leader_ends_it(self):
		"""From then on it is like every other reply that our own people answer."""
		month_ago = add_days(now_datetime(), -31)
		with use_church_app():
			reply = self.run_job(self.make_queued())
			reply.db_set({"handed_over_at": month_ago, "closed_at": month_ago})
			self.assertEqual(self.run_job(reply).hand_over, "Failed")
			blank_closed_replies()
			self.assertEqual(reply.reload().message, "Call me")

			with self.set_user(LEADER_USER):
				follow_up.keep_here(reply.name)
			reply.reload()
			self.assertEqual(
				(reply.status, reply.hand_over, reply.hand_over_error), ("Contacted", "Not needed", None)
			)
			blank_closed_replies()
			self.assertEqual(reply.reload().message, "Call me")
			reply.db_set("closed_at", month_ago)
			blank_closed_replies()
			self.assertTrue(reply.reload().is_blank)

			# The church has it all the same.
			self.assertTrue(withdraw(reply.name))
			self.run_job(reply)
			self.assertEqual(fake_people.RECORDS[reply.name]["status"], "gone")

	def test_the_clean_up_looks_at_each_reply_again(self):
		"""Another job can have changed it since the clean-up made its list."""
		get_all = frappe.get_all
		month_ago = add_days(now_datetime(), -31)
		with use_church_app():
			reply = self.run_job(self.make_queued())
			reply.db_set({"status": "Closed", "handed_over_at": month_ago, "closed_at": month_ago})

			def list_before_it_failed(doctype, *args, **kwargs):
				names = get_all(doctype, *args, **kwargs)
				if doctype == "Eit Response":
					reply.db_set("hand_over", "Failed")
				return names

			with patch.object(frappe, "get_all", list_before_it_failed):
				blank_closed_replies()
			self.assertEqual(reply.reload().message, "Call me")
			self.log.assert_not_called()


class TestRun(HandOverTestCase):
	def test_a_church_app_that_hangs_at_one_reply_stops_no_other(self):
		"""The time limit of the job ends the run there. The next run comes to that reply last."""
		with use_church_app() as app:
			sent = [self.run_job(self.make_queued()) for _ in range(2)]
			withdrawn = [self.run_job(self.make_queued()) for _ in range(2)]
			for reply in withdrawn:
				withdraw(reply.name)
			queued = [self.make_queued() for _ in range(2)]
			fake_people.process(sent[1].name)

			hangs = {replies[0].name for replies in (queued, sent, withdrawn)}
			for name in ("receive_contact", "get_contact_status", "withdraw_contact"):
				setattr(app, name, hang_at(hangs, getattr(app, name)))
			for _run in range(4):
				self.assertRaises(JobTimeoutException, hand_over.run)

			states = [
				(reply.reload().hand_over, reply.status, reply.hand_over_error)
				for reply in (*queued, *sent, *withdrawn)
			]
			self.assertEqual(
				states,
				[
					("Failed", "Contacted", OUT_OF_TIME),
					("Sent", "Contacted", None),
					("Failed", "Contacted", OUT_OF_TIME),
					("Sent", "Closed", None),
					("Withdrawing", "Closed", None),
					("Withdrawn", "Closed", None),
				],
			)

			# A late answer still counts.
			hangs.clear()
			fake_people.process(sent[0].name)
			self.run_job(sent[0])
			self.assertEqual((sent[0].hand_over, sent[0].hand_over_error), ("Sent", None))
			self.assertEqual(withdrawn[0].reload().hand_over, "Withdrawn")

	def test_a_friend_who_takes_a_reply_back_while_it_hangs(self):
		"""The lock is gone as soon as the job lets go of its connection."""
		with use_church_app(receive_contact=Mock(side_effect=JobTimeoutException)):
			reply = self.make_queued()

			def withdraw_now():
				withdraw(reply.name)
				frappe.db.commit()

			with patch.object(frappe.db, "close", withdraw_now):
				self.assertRaises(JobTimeoutException, hand_over.run)
			reply.reload()
			self.assertEqual((reply.outcome, reply.hand_over), ("Withdrawn", "Not needed"))
			self.assertFalse(reply.hand_over_error)

	def test_leaders_hear_of_a_withdrawal_at_which_the_church_app_hangs(self):
		"""The rollback takes everything that the hanging step wrote."""
		with use_church_app(withdraw_contact=Mock(side_effect=JobTimeoutException)):
			reply = self.run_job(self.make_queued())
			withdraw(reply.name)
			frappe.db.commit()
			self.assertRaises(JobTimeoutException, hand_over.run)
			self.assertEqual(get_todos(reply), [])
			reply.db_set("withdraw_asked_at", add_days(now_datetime(), -8), commit=True)
			self.assertRaises(JobTimeoutException, hand_over.run)
			self.assertIn("a reply that went to Test Church. ", get_todos(reply)[0].description)
			self.assertEqual(reply.reload().hand_over, "Withdrawing")
			hand_over.run()  # From then on it tries once a day.

	def test_two_runs_with_the_same_list_do_nothing_twice(self):
		"""Another run can have finished with a reply since this one made its list."""
		get_rows = hand_over.get_rows
		lists = {}

		def get_first_list(filters, or_filters=None):
			return lists.setdefault(str(filters), get_rows(filters, or_filters))

		with use_church_app() as app, patch.object(hand_over, "get_rows", get_first_list):
			withdrawn = self.make_queued()
			hand_over.hand_over(withdrawn)
			withdraw(withdrawn.name)
			queued = self.make_queued()
			self.run_job(queued)
			withdrawn.db_set("withdraw_asked_at", add_days(now_datetime(), -8))
			with (
				patch.object(app, "receive_contact") as send_again,
				patch.object(app, "withdraw_contact") as withdraw_again,
			):
				self.run_job(queued)
			send_again.assert_not_called()
			withdraw_again.assert_not_called()
			self.assertEqual((queued.hand_over, withdrawn.reload().hand_over), ("Sent", "Withdrawn"))
			self.assertEqual(get_todos(withdrawn), [])

	def test_each_step_has_a_transaction_of_its_own(self):
		"""The one of the list goes on showing other tables as they were before it waited for the lock."""
		with use_church_app():
			reply = self.make_queued()
			order = Mock()
			with patch.object(frappe.db, "commit", order.commit):
				hand_over.work_on(reply.name, order.step)
			self.assertEqual([call[0] for call in order.mock_calls], ["commit", "step", "commit"])

	def test_a_query_that_hangs_is_no_answer(self):
		self.addCleanup(frappe.db.set_execution_timeout, 0)
		with (
			use_church_app(receive_contact=lambda contact: frappe.db.sql("select sleep(5)")),
			patch.object(hand_over, "QUERY_SECONDS", 1),
		):
			reply = self.run_job(self.make_queued())
			self.assertEqual((reply.hand_over, reply.hand_over_error), ("Queued", NO_ANSWER))

	def test_a_fault_at_the_commit_stops_no_other_reply(self):
		"""What the church app left for the commit can fail too."""
		faults = [KeyError("Maria")]
		commit = frappe.db.commit

		def fail_once():
			if faults:
				raise faults.pop()
			commit()

		with use_church_app():
			replies = [self.make_queued() for _ in range(2)]
			with patch.object(frappe.db, "commit", fail_once):
				hand_over.run()
			self.assertEqual([reply.reload().hand_over for reply in replies], ["Queued", "Sent"])
			self.log.assert_called_once()
			self.assertNotIn("Maria", str(self.log.call_args_list))

	def test_a_locked_reply_stops_the_clean_up_of_no_other(self):
		"""A run holds the lock of the reply at which the church app hangs, longer than a query can wait."""
		faults = [frappe.QueryTimeoutError]
		blank = EitResponse.blank

		def blank_or_wait(reply, **kwargs):
			if faults:
				raise faults.pop()
			blank(reply, **kwargs)

		with use_church_app():
			replies = [self.run_job(self.make_queued()) for _ in range(2)]
			for reply in replies:
				reply.db_set(
					{"status": "Closed", "handed_over_at": add_days(now_datetime(), -31)}, commit=True
				)
			with patch.object(EitResponse, "blank", blank_or_wait):
				blank_closed_replies()
			self.assertCountEqual([reply.reload().is_blank for reply in replies], [True, False])


class TestAnotherSite(HandOverTestCase):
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
		"""After that only a person sends the reply again, so its reason promises nothing."""
		with FakeChurchSite() as church:
			church.link(MEMBER_A)
			for state, reason in (
				({"down": True}, "We cannot reach Grace Church now."),
				({"refuse": "RateLimitExceededError"}, "Grace Church is busy now."),
				({"refuse": "DailyCapReached"}, "Grace Church takes no more replies today."),
				({"refuse": "WrongClock"}, "The clocks of this site and Grace Church"),
				({"refuse": "SomethingNew"}, "Grace Church does not answer as a Churchit site"),
			):
				with self.subTest(state=state), patch.multiple(church, **state):
					reply = self.run_job(self.make_queued())
					self.assertEqual(reply.hand_over, "Queued")
					reply.db_set("queued_at", add_to_date(now_datetime(), hours=-25))
					self.assertEqual(self.run_job(reply).hand_over, "Failed")
					self.assertIn(reason, reply.hand_over_error)
					self.assertNotIn("tries again", reply.hand_over_error)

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

	def test_the_church_of_a_reply_stays_after_the_first_try(self):
		"""The answer got lost, so the website can have the reply for the church that it was sent to."""
		with FakeChurchSite(churches=[("CHR-01", "Grace Church"), ("CHR-02", "Hope Church")]) as church:
			link = church.link(MEMBER_A)
			reply = self.make_queued()
			link.db_set("church", church.id("CHR-02"))
			church.lose_answers = True
			self.assertEqual(self.run_job(reply).church, church.id("CHR-02"))

			link.db_set("church", church.id("CHR-01"))
			church.lose_answers = False
			self.run_job(reply)
			self.assertEqual((reply.hand_over, reply.church), ("Sent", church.id("CHR-02")))

	def test_a_reply_that_a_church_website_may_have_goes_to_nobody_else(self):
		"""The yes moved to an app on this site after the first try. A withdrawal reaches the website."""
		with FakeChurchSite() as church:
			church.link(MEMBER_A)
			reply = self.make_queued()
			church.lose_answers = True
			self.run_job(reply)
			church.lose_answers = False
			with use_church_app():
				self.run_job(reply)
				self.assertEqual((reply.hand_over, reply.record_app), ("Not needed", church.host))
				self.assertEqual(fake_people.RECORDS, {})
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
			self.assertEqual((reply.hand_over, church.cards), ("Withdrawn", {}))
			self.assertNotIn("ibt_people.receive_contact", church.calls)

	def test_a_reply_that_the_church_website_does_not_speak_about_stays_as_it_is(self):
		with FakeChurchSite() as church:
			church.link(MEMBER_A)
			reply = self.run_job(self.make_queued())
			church.left_out = {reply.name}
			before = reply.modified
			self.run_job(reply)
			self.assertEqual((reply.hand_over, reply.modified), ("Sent", before))

	def test_an_answer_about_an_earlier_try_does_not_count(self):
		"""A run asks the websites before it locks a reply, so another run can send the reply again
		meanwhile."""
		with FakeChurchSite() as church:
			church.link(MEMBER_A)
			reply = self.run_job(self.make_queued())
			church.cards.clear()
			self.assertEqual(self.run_job(reply).hand_over, "Failed")

			ask = connections.get_site_statuses

			def ask_and_send_again(host, references):
				statuses = ask(host, references)
				follow_up.retry(reply.name)
				hand_over.work_on(reply.name, hand_over.hand_over)
				return statuses

			with patch.object(connections, "get_site_statuses", ask_and_send_again):
				self.run_job(reply)
			self.assertEqual((reply.hand_over, reply.hand_over_error), ("Sent", None))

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
			self.assertRaises(frappe.ValidationError, frappe.delete_doc, "Eit Response", reply.name)
			self.run_job(reply)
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

	def test_the_church_that_has_the_reply_is_named_after_the_yes_moved(self):
		"""An app on this site has the yes now, and what went to the church website before stays there."""
		with FakeChurchSite(contact_lines={"CHR-01": "Grace Church, 555 0100"}) as church:
			church.link(MEMBER_A)
			lost, withdrawn = [self.run_job(self.make_queued()) for _ in range(2)]
			del church.cards[lost.name]
			with use_church_app():
				self.run_job(lost)
				self.assertEqual(lost.hand_over_error, "Grace Church has no record of this reply.")
				withdraw(withdrawn.name)
				church.refuse = "SiteStopped"
				self.run_job(withdrawn)
			todo = get_todos(withdrawn)[0].description
			self.assertIn("a reply that went to Grace Church. ", todo)
			self.assertIn("Contact: Grace Church, 555 0100", todo)

	def test_a_refused_withdrawal_goes_to_the_leaders_at_once(self):
		"""Also when somebody assigned the reply in the desk in the moment when its friend withdrew it."""
		todo = {"doctype": "ToDo", "reference_type": "Eit Response", "description": "Call Maria"}
		with FakeChurchSite() as church:
			church.link(MEMBER_A)
			reply = self.run_job(self.make_queued())
			withdraw(reply.name)
			frappe.get_doc({**todo, "reference_name": reply.name}).insert()
			church.refuse = "SignatureRefused"
			self.run_job(reply)
			self.assertEqual(reply.hand_over, "Withdrawing")
			self.assertIn("A friend withdrew a reply", str(get_todos(reply)))


class TestDailyRun(HandOverTestCase):
	def test_a_church_website_with_an_older_backup_hears_of_the_withdrawal_again(self):
		"""For 30 days. An app on this site has the same backup as the replies, so nobody asks it."""
		with FakeChurchSite() as church:
			church.link(MEMBER_A)
			reply = self.run_job(self.make_queued())
			withdraw(reply.name)
			reply.db_set("withdraw_asked_at", add_days(now_datetime(), -3))
			self.run_job(reply)
			for days, word, state in (
				(1, "gone", "Withdrawn"),
				(1, "unknown", "Withdrawn"),
				(1, "waiting", "Withdrawing"),
				(29, "done", "Withdrawing"),
				(31, "done", "Withdrawn"),
			):
				with self.subTest(days=days, word=word):
					church.cards[reply.name]["status"] = word
					reply.db_set("modified", add_days(now_datetime(), -days), update_modified=False)
					hand_over.run_daily()
					self.assertEqual(reply.reload().hand_over, state)
					if state == "Withdrawing":
						self.assertGreater(reply.withdraw_asked_at, add_days(now_datetime(), -1))
						self.assertEqual(self.run_job(reply).hand_over, "Withdrawn")
						self.assertEqual(church.cards[reply.name]["status"], "gone")

		with use_church_app(get_contact_status=Mock(return_value="done")) as app:
			reply = self.run_job(self.make_queued())
			withdraw(reply.name)
			self.run_job(reply)
			app.get_contact_status.reset_mock()
			hand_over.run_daily()
			self.assertEqual(reply.reload().hand_over, "Withdrawn")
			app.get_contact_status.assert_not_called()

	def test_what_people_add_after_the_text_went_goes_too(self):
		"""Somebody had the form of the reply open. The ToDo that asks a leader to tell the church stays."""
		with FakeChurchSite() as church:
			church.link(MEMBER_A)
			told, waiting = [self.run_job(self.make_queued()) for _number in range(2)]
			withdraw(told.name)
			church.refuse = "SignatureRefused"
			self.run_job(told)
			withdraw(waiting.name)
			church.down = True
			self.run_job(waiting)

			withdrawn, answered, old = (make_reply(**BY_EMAIL) for _number in range(3))
			withdraw(withdrawn.name)
			for reply in (withdrawn, answered, old, told, waiting):
				reply.add_comment("Comment", "Maria moved to Vrimsolt Lane.")

			old.reload().blank(keep_wants=True)
			old.save()
			old.add_comment("Comment", "Maria moved to Vrimsolt Lane.")
			hand_over.run_daily()

		left = frappe.get_all("Comment", {"content": ("like", "%Vrimsolt%")}, pluck="reference_name")
		self.assertCountEqual(left, [answered.name, told.name])
		self.assertTrue(get_todos(told))
		self.assertEqual(old.reload().wants, "pray")


class TestStandalone(HandOverTestCase):
	def test_nothing_leaves_a_site_without_a_church(self):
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
