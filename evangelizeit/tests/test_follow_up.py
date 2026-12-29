# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Follow-up: who may work a reply, what each person can do with it, and what the jobs do on their own."""

from unittest.mock import Mock, patch

import frappe
import frappe.client
from frappe.desk.form import assign_to
from frappe.desk.form.save import savedocs
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, add_to_date, now_datetime, set_request
from frappe.utils.error import get_error_metadata
from rq.timeouts import JobTimeoutException

from evangelizeit.api import follow_up
from evangelizeit.evangelizeit.doctype.eit_page.eit_page import insert_starter_pages
from evangelizeit.evangelizeit.doctype.eit_response.eit_response import (
	EitResponse,
	forget_sharer,
	withdraw,
)
from evangelizeit.evangelizeit.doctype.eit_response.test_eit_response import (
	BY_EMAIL,
	get_open_todos,
	make_reply,
)
from evangelizeit.jobs.follow_up import (
	blank_closed_replies,
	get_leaders,
	send_follow_up_reminders,
	work_on,
)
from evangelizeit.member import get_person_key
from evangelizeit.roles import LEADER
from evangelizeit.tests.transactions import use_savepoints
from evangelizeit.tests.users import (
	DESK_LEADER_USER,
	DESK_ROLE,
	LEADER_USER,
	MEMBER_A,
	MEMBER_B,
	OTHER_LEADER,
	SYSTEM_MANAGER_USER,
	get_person_keys,
	make_test_users,
	make_user,
)

DESK_USER = "eit-desk-user@example.com"
FRIEND_WORDS = ("Maria", "maria@example.com", "Oak Street", "hope")


def make_email_account() -> None:
	"""One that sends, or Frappe queues no email."""
	if frappe.db.exists("Email Account", {"default_outgoing": 1, "enable_outgoing": 1}):
		return

	account = frappe.get_doc(
		{
			"doctype": "Email Account",
			"email_account_name": "_Test Eit Outgoing",
			"email_id": "church@example.com",
			"enable_outgoing": 1,
			"default_outgoing": 1,
			"smtp_server": "smtp.example.com",
		}
	)
	account.flags.no_smtp_authentication = True
	account.flags.ignore_validate = True
	account.insert(ignore_permissions=True, ignore_mandatory=True)


class FollowUpTestCase(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_test_users()
		make_user(OTHER_LEADER, "Nora", (LEADER,))
		make_user(DESK_USER, "Dan", (DESK_ROLE,))
		insert_starter_pages()

	def setUp(self):
		self.started_at = now_datetime()
		frappe.db.delete("Eit Response")
		frappe.db.set_single_value("System Settings", "disable_document_sharing", 0)
		frappe.db.set_single_value("Eit Settings", "first_contact_hours", 48)

	def list_names(self, user: str) -> list[str]:
		with self.set_user(user):
			return [reply["name"] for reply in follow_up.get_follow_up()["replies"]]

	def make_replies_of(self, *churches: str | None) -> list[str]:
		names = []
		for church in churches:
			reply = make_reply(shared_by=None)
			reply.db_set("church", church)
			names.append(reply.name)
		return names

	def assert_blank(self, name: str) -> None:
		self.assert_no_words(frappe.get_all("Eit Response", {"name": name}, ["*"]))
		self.assert_no_words(frappe.get_all("Comment", {"reference_name": name}, ["*"]))
		self.assert_no_words(frappe.get_all("ToDo", {"reference_name": name}, ["*"]))
		self.assert_no_words(frappe.get_all("Tag Link", {"document_name": name}, ["*"]))
		deleted_now = {"creation": (">=", self.started_at)}
		self.assert_no_words(frappe.get_all("Deleted Document", deleted_now, ["data"]))

	def assert_no_words(self, rows: list) -> None:
		text = frappe.as_json(rows)
		for word in FRIEND_WORDS:
			self.assertNotIn(word, text)


class TestWhoMayWorkAReply(FollowUpTestCase):
	def test_every_leader_works_every_reply_and_nobody_else_does(self):
		replies = [make_reply(shared_by=user).name for user in (MEMBER_B, LEADER_USER, None)]
		for user in (LEADER_USER, OTHER_LEADER, SYSTEM_MANAGER_USER):
			with self.subTest(user=user):
				self.assert_works(user, replies)
		for user in (MEMBER_A, DESK_USER):
			with self.subTest(user=user):
				self.assert_works(user, [], not_these=replies)

	def assert_works(self, user: str, names: list[str], not_these: list[str] = ()) -> None:
		"""The list and the check of a single reply agree."""
		self.assertCountEqual(self.list_names(user), names)
		for name in (*names, *not_these):
			may_work = frappe.has_permission("Eit Response", "write", name, user=user)
			self.assertEqual(may_work, name in names)

	def test_an_assignee_sees_only_their_own_reply(self):
		mine = make_reply()
		other = make_reply(shared_by=MEMBER_B)
		self.assertEqual(self.list_names(MEMBER_A), [mine.name])
		with self.set_user(MEMBER_A):
			self.assertTrue(
				follow_up.get_follow_up()["replies"][0]["withdraw_link"].endswith(mine.withdraw_token)
			)
			for method, args in (
				(follow_up.close, ("Reached",)),
				(follow_up.give_back, ()),
				(follow_up.withdraw_reply, ()),
			):
				self.assertRaises(frappe.PermissionError, method, other.name, *args)

			self.assertRaises(frappe.PermissionError, follow_up.assign, mine.name, get_person_key(MEMBER_B))
			self.assertRaises(frappe.PermissionError, follow_up.get_team)

	def test_the_link_of_the_friend_is_only_in_the_app(self):
		"""No list, print or export has its secret, and a save in the desk, whose form has none, keeps it."""
		self.enterContext(patch.object(frappe.local, "response", frappe._dict(docs=[])))
		for user in (DESK_LEADER_USER, SYSTEM_MANAGER_USER):
			with self.subTest(user), self.set_user(user):
				reply = make_reply(from_guest_page=False, shared_by=None, **BY_EMAIL)
				token = frappe.db.get_value("Eit Response", reply.name, "withdraw_token")
				self.assertEqual(len(token), 32)
				links = [row["withdraw_link"] for row in follow_up.get_follow_up()["replies"]]
				self.assertIn(f"/g/withdraw/{token}", links)

				form = frappe.client.get("Eit Response", reply.name)
				for shown in (
					form,
					frappe.get_list("Eit Response", fields=["*"]),
					frappe.get_list("Eit Response", fields=["name", "withdraw_token"]),
					frappe.get_print("Eit Response", reply.name),
				):
					self.assertNotIn(token, str(shown))

				savedocs(frappe.as_json({**form, "last_name": "Lopez"}), "Save")
				kept = frappe.db.get_value("Eit Response", reply.name, ["last_name", "withdraw_token"])
				self.assertEqual(kept, ("Lopez", token))

	def test_a_to_do_that_a_member_makes_opens_no_reply(self):
		reply = make_reply(shared_by=None)
		with self.set_user(MEMBER_A):
			frappe.get_doc(
				{
					"doctype": "ToDo",
					"allocated_to": MEMBER_A,
					"description": "Mine",
					"reference_type": "Eit Response",
					"reference_name": reply.name,
				}
			).insert()
			self.assertFalse(frappe.has_permission("Eit Response", "read", reply.name))
		self.assertEqual(self.list_names(MEMBER_A), [])

	def test_an_assignment_of_frappe_passes_no_reply_on(self):
		for user in (MEMBER_A, LEADER_USER):
			with self.subTest(user):
				reply = make_reply(**BY_EMAIL)
				args = {"doctype": "Eit Response", "name": reply.name, "assign_to": [MEMBER_B]}
				with self.set_user(user):
					self.assertRaises(frappe.PermissionError, assign_to.add, args)

				frappe.db.delete("ToDo", {"reference_name": reply.name, "allocated_to": MEMBER_B})
				self.assertEqual(self.list_names(MEMBER_B), [])
				self.assertFalse(frappe.has_permission("Eit Response", "read", reply.name, user=MEMBER_B))

	def test_the_list_holds_every_reply(self):
		names = [make_reply().name for _ in range(22)]
		self.assertCountEqual(self.list_names(LEADER_USER), names)

	def test_the_list_says_who_is_under_the_adult_age(self):
		for is_adult in (True, False):
			reply = make_reply(is_adult=is_adult)
			with self.subTest(is_adult=is_adult), self.set_user(LEADER_USER):
				rows = {row["name"]: row["is_adult"] for row in follow_up.get_follow_up()["replies"]}
				self.assertIs(rows[reply.name], is_adult)

	def test_nobody_changes_what_the_app_sets(self):
		reply = make_reply(shared_by=None, is_adult=0)
		with self.set_user(LEADER_USER):
			for fieldname, value in (
				("is_adult", 1),
				("helper", MEMBER_B),
				("outcome", "Withdrawn"),
			):
				with self.subTest(fieldname):
					doc = frappe.get_doc("Eit Response", reply.name)
					doc.set(fieldname, value)
					self.assertRaises(frappe.ValidationError, doc.save)


class TestWorkingAReply(FollowUpTestCase):
	def test_a_leader_assigns_and_undoes_it(self):
		reply = make_reply(shared_by=None)
		notices = frappe.db.count("Notification Log")
		with self.set_user(LEADER_USER):
			follow_up.assign(reply.name, get_person_key(MEMBER_B))
			follow_up.assign(reply.name, get_person_key(MEMBER_B))
		self.assertEqual(get_open_todos(reply), [MEMBER_B])
		self.assertEqual(self.list_names(MEMBER_B), [reply.name])
		reply.reload()
		self.assertEqual((reply.status, reply.helper), ("Assigned", MEMBER_B))
		self.assertEqual(frappe.db.count("Notification Log"), notices)

		with self.set_user(LEADER_USER):
			follow_up.assign(reply.name, get_person_key(MEMBER_A))
		self.assertEqual(get_open_todos(reply), [MEMBER_A])
		self.assertEqual(self.list_names(MEMBER_B), [])

		with self.set_user(LEADER_USER):
			follow_up.give_back(reply.name)
			follow_up.give_back(reply.name)
		self.assertEqual(get_open_todos(reply), [])
		reply.reload()
		self.assertEqual((reply.status, reply.helper), ("Waiting", None))

	def test_i_cannot_this_week_gives_the_reply_back(self):
		reply = make_reply()
		with self.set_user(MEMBER_A):
			follow_up.give_back(reply.name)
		self.assertEqual(self.list_names(MEMBER_A), [])
		with self.set_user(LEADER_USER):
			self.assertEqual(follow_up.get_follow_up()["replies"][0]["status"], "Waiting")

	def test_only_leaders_take_a_reply_while_document_sharing_is_off(self):
		frappe.db.set_single_value("System Settings", "disable_document_sharing", 1)
		reply = make_reply()
		self.assertEqual(reply.status, "Waiting")
		with self.set_user(LEADER_USER):
			with self.assertRaisesRegex(
				frappe.ValidationError, "Only leaders can be assigned while document sharing is off."
			):
				follow_up.assign(reply.name, get_person_key(MEMBER_A))

			team = [person["value"] for person in follow_up.get_team()]
			self.assertIn(get_person_key(OTHER_LEADER), team)
			self.assertNotIn(get_person_key(MEMBER_A), team)
			follow_up.assign(reply.name, get_person_key(OTHER_LEADER))
		self.assertEqual(get_open_todos(reply), [OTHER_LEADER])

	def test_a_reply_goes_only_to_somebody_who_can_sign_in(self):
		disabled = make_user("eit-disabled@example.com", "Dora")
		frappe.db.set_value("User", disabled, "enabled", 0)
		reply = make_reply(shared_by=None)
		with self.set_user(LEADER_USER):
			for user in (disabled, "Guest", "nobody@example.com"):
				with self.subTest(user=user), self.assertRaises(frappe.ValidationError):
					follow_up.assign(reply.name, get_person_key(user))

			team = {person["value"] for person in follow_up.get_team()}

		self.assertLessEqual({*get_person_keys(LEADER_USER, SYSTEM_MANAGER_USER, MEMBER_A)}, team)
		self.assertNotIn(get_person_key(disabled), team)

	def test_the_assignee_closes_a_reply_once(self):
		reply = make_reply(**BY_EMAIL)
		with self.set_user(MEMBER_A):
			self.assertRaises(frappe.ValidationError, follow_up.close, reply.name, "Withdrawn")
			follow_up.close(reply.name, "Reached", "Coming to the Tuesday study")
			# The phone sends it again when the first answer got lost.
			follow_up.close(reply.name, "Reached", "Coming to the Tuesday study")
		reply.reload()
		self.assertEqual((reply.status, reply.outcome), ("Contacted", "Reached"))
		self.assertEqual(reply.result_note, "Coming to the Tuesday study")
		self.assertTrue(reply.contacted_at and reply.closed_at)
		self.assertEqual(get_open_todos(reply), [])
		self.assertEqual(self.list_names(MEMBER_A), [])

		with self.set_user(LEADER_USER):
			row = follow_up.get_follow_up()["replies"][0]
			self.assertEqual((row["status"], row["assigned_to"]), ("Contacted", get_person_key(MEMBER_A)))
			self.assertRaises(frappe.ValidationError, follow_up.close, reply.name, "No reply")

	def test_a_leader_who_sends_a_close_twice_hears_no_error(self):
		reply = make_reply(shared_by=None, **BY_EMAIL)
		with self.set_user(LEADER_USER):
			follow_up.close(reply.name, "Reached", "Coming on Tuesday")
			follow_up.close(reply.name, "Reached", "Coming on Tuesday")
			self.assertRaises(frappe.ValidationError, follow_up.close, reply.name, "Reached", "Another talk")

	def test_a_close_that_waits_too_long_leaves_no_note_in_the_error_log(self):
		"""The job can hold the reply for long, and Frappe writes the form of a request that fails there."""
		reply = make_reply(**BY_EMAIL)
		set_request(method="POST", path="/api/method/evangelizeit.api.follow_up.close")
		self.addCleanup(setattr, frappe.local, "request", None)
		with (
			self.set_user(LEADER_USER),
			patch.object(frappe, "get_doc", side_effect=frappe.QueryTimeoutError),
		):
			frappe.local.form_dict = frappe._dict(name=reply.name, outcome="Reached", note="Maria has hope")
			self.assertRaises(frappe.QueryTimeoutError, follow_up.close, **frappe.local.form_dict)
			metadata = get_error_metadata()

		self.assertIn("follow_up.close", metadata)
		self.assertNotIn("Maria", metadata)

	def test_closing_without_a_contact_ends_the_reply(self):
		for outcome in ("No reply", "Wrong contact", "Not interested"):
			with self.subTest(outcome):
				reply = make_reply(**BY_EMAIL)
				with self.set_user(MEMBER_A):
					follow_up.close(reply.name, outcome)
				self.assertEqual(reply.reload().status, "Closed")

	def test_the_desk_form_closes_a_reply_the_same_way(self):
		reply = make_reply(**BY_EMAIL)
		with self.set_user(SYSTEM_MANAGER_USER):
			doc = frappe.get_doc("Eit Response", reply.name)
			doc.update({"status": "Contacted", "outcome": "Reached"})
			doc.save()
		reply.reload()
		self.assertIsNone(reply.helper)
		self.assertTrue(reply.contacted_at and reply.closed_at)
		self.assertEqual(get_open_todos(reply), [])

	def test_the_assignee_and_leaders_withdraw_a_reply(self):
		for user in (MEMBER_A, LEADER_USER):
			with self.subTest(user):
				reply = make_reply(message="hope", **BY_EMAIL)
				with self.set_user(LEADER_USER):
					frappe.get_doc("Eit Response", reply.name).add_tag("Call Maria")
				# What others save while it waits for the reply shows up in the next transaction.
				others = Mock(side_effect=lambda: reply.add_comment("Comment", "Maria is kind"))
				with self.set_user(user), patch.object(frappe.db, "commit", others):
					follow_up.withdraw_reply(reply.name)
				others.assert_called_once()
				self.assert_blank(reply.name)
				self.assertEqual(frappe.db.get_value("Eit Response", reply.name, "outcome"), "Withdrawn")

	def test_a_leader_with_an_old_screen_hears_that_the_details_are_gone(self):
		reply = make_reply(**BY_EMAIL)
		withdraw(reply.name)
		with (
			self.set_user(LEADER_USER),
			self.assertRaisesRegex(frappe.ValidationError, "details are deleted"),
		):
			follow_up.close(reply.name, "Reached", "Coming on Tuesday")

	def test_no_role_deletes_a_reply(self):
		"""Withdrawing one is what empties it. Administrator can delete one, and leaves no copy."""
		reply = make_reply(message="hope", address="Oak Street", **BY_EMAIL)
		for user in (LEADER_USER, SYSTEM_MANAGER_USER, MEMBER_A):
			with self.subTest(user), self.set_user(user):
				self.assertRaises(frappe.PermissionError, frappe.delete_doc, "Eit Response", reply.name)

		frappe.get_doc("Eit Response", reply.name).add_tag("Call Maria")
		frappe.delete_doc("Eit Response", reply.name)
		self.assert_no_words(frappe.get_all("Deleted Document", {"deleted_name": reply.name}, ["data"]))
		self.assertTrue(frappe.db.exists("Deleted Document", {"deleted_name": reply.name}))

	def test_a_deleted_member_leaves_the_reply_to_the_team(self):
		reply = make_reply()
		forget_sharer(frappe._dict(name=MEMBER_A))
		reply.reload()
		self.assertEqual((reply.status, reply.helper, reply.shared_by), ("Waiting", None, None))


class TestJobs(FollowUpTestCase):
	def setUp(self):
		super().setUp()
		frappe.db.delete("Email Queue")
		make_email_account()
		self.addCleanup(setattr, frappe.local, "outgoing_email_account", {})

	def get_recipients(self) -> list[str]:
		"""The people who got an email since the last call."""
		recipients = frappe.get_all("Email Queue Recipient", pluck="recipient")
		text = frappe.as_json(frappe.get_all("Email Queue", ["message"]))
		for word in FRIEND_WORDS:
			self.assertNotIn(word, text)
		frappe.db.delete("Email Queue")
		frappe.db.delete("Email Queue Recipient")
		return recipients

	def test_an_overdue_first_contact_is_mailed_once_with_counts_only(self):
		reply = make_reply(message="hope", **BY_EMAIL)
		self.get_recipients()

		send_follow_up_reminders()
		self.assertEqual(self.get_recipients(), [MEMBER_A])
		send_follow_up_reminders()
		self.assertEqual(self.get_recipients(), [])

		reply.db_set(
			{
				"creation": add_days(now_datetime(), -2),
				"reminded_at": add_days(now_datetime(), -1),
				"due_at": add_to_date(now_datetime(), minutes=-50),
			}
		)
		send_follow_up_reminders()
		self.assertEqual(self.get_recipients(), [])

		reply.db_set("due_at", add_to_date(now_datetime(), minutes=-61))
		send_follow_up_reminders()
		self.assertLessEqual({MEMBER_A, LEADER_USER, OTHER_LEADER}, {*self.get_recipients()})

		send_follow_up_reminders()
		self.assertEqual(self.get_recipients(), [])

	def test_leaders_hear_of_a_reply_that_nobody_takes_for_a_day(self):
		reply = make_reply(shared_by=None)
		send_follow_up_reminders()
		self.assertEqual(self.get_recipients(), [])
		reply.db_set("creation", add_to_date(now_datetime(), hours=-25))
		send_follow_up_reminders()
		self.assertIn(LEADER_USER, self.get_recipients())
		send_follow_up_reminders()
		self.assertEqual(self.get_recipients(), [])

	def test_leaders_hear_of_an_overdue_reply_that_comes_back(self):
		for take_back in (follow_up.give_back, lambda _name: forget_sharer(frappe._dict(name=MEMBER_A))):
			reply = make_reply()
			reply.db_set(
				{
					"creation": add_days(now_datetime(), -3),
					"due_at": add_to_date(now_datetime(), hours=-3),
					"reminded_at": add_to_date(now_datetime(), hours=-1),
				}
			)
			send_follow_up_reminders()
			self.assertEqual(self.get_recipients(), [])
			with self.set_user(MEMBER_A):
				take_back(reply.name)
			send_follow_up_reminders()
			self.assertIn(LEADER_USER, self.get_recipients())

	def test_who_takes_a_reply_gets_no_email_and_a_new_assignee_gets_one(self):
		reply = make_reply(shared_by=None)
		with self.set_user(LEADER_USER):
			follow_up.assign(reply.name, get_person_key(LEADER_USER))
		send_follow_up_reminders()
		self.assertEqual(self.get_recipients(), [])
		with self.set_user(LEADER_USER):
			follow_up.assign(reply.name, get_person_key(MEMBER_B))
		send_follow_up_reminders()
		self.assertEqual(self.get_recipients(), [MEMBER_B])

	def test_the_system_managers_hear_of_replies_while_there_is_no_leader(self):
		self.assertLessEqual({LEADER_USER, OTHER_LEADER}, {*get_leaders()})
		self.assertNotIn(SYSTEM_MANAGER_USER, get_leaders())
		frappe.db.delete("Has Role", {"role": LEADER})
		self.assertIn(SYSTEM_MANAGER_USER, get_leaders())

	def test_a_closed_reply_has_no_details_after_30_days(self):
		self.enterContext(use_savepoints())
		old, new = (make_reply(message="hope", address="Oak Street", **BY_EMAIL) for _ in range(2))
		with self.set_user(MEMBER_A):
			for reply in (old, new):
				follow_up.close(reply.name, "Reached", "Maria was glad")
		frappe.db.set_value("Eit Response", old.name, "closed_at", add_days(now_datetime(), -31))
		frappe.db.set_value("Eit Response", new.name, "closed_at", add_days(now_datetime(), -29))
		blank_closed_replies()
		self.assert_blank(old.name)
		old.reload()
		self.assertEqual((old.status, old.wants, old.outcome), ("Closed", "pray", "Reached"))
		self.assertEqual(new.reload().first_name, "Maria")
		self.assertEqual(self.list_names(LEADER_USER), [new.name])

	def test_each_step_on_a_reply_has_a_transaction_of_its_own(self):
		"""The one of the list goes on showing other tables as they were before it waited for the lock."""
		reply = make_reply()
		order = Mock()
		with patch.object(frappe.db, "commit", order.commit):
			work_on(reply.name, order.step)
		self.assertEqual([call[0] for call in order.mock_calls], ["commit", "step", "commit"])

	def test_a_fault_at_one_reply_stops_no_other_and_leaves_no_words(self):
		self.enterContext(use_savepoints())
		self.enterContext(patch("frappe.deferred_insert.deferred_insert"))
		replies = [make_reply(**BY_EMAIL) for _number in range(2)]
		frappe.db.set_value("Eit Response", {}, "closed_at", add_days(now_datetime(), -31))
		blank = EitResponse.blank

		def break_at_the_first(reply, **values):
			blank(reply, **values)
			if reply.name == replies[0].name:
				raise KeyError(reply.first_name)

		with patch.object(EitResponse, "blank", break_at_the_first):
			blank_closed_replies()

		self.assertEqual(sorted(self.list_first_names(replies), key=str), ["Maria", None])

	def test_a_job_that_ran_out_of_time_ends(self):
		"""RQ raises it once, so a job that goes on would have no limit any more."""
		self.enterContext(use_savepoints())
		self.enterContext(patch("frappe.deferred_insert.deferred_insert"))
		reply = make_reply()
		step = Mock(side_effect=JobTimeoutException)
		self.assertRaises(JobTimeoutException, work_on, reply.name, step)

	def list_first_names(self, replies: list) -> list[str | None]:
		return [frappe.db.get_value("Eit Response", reply.name, "first_name") for reply in replies]
