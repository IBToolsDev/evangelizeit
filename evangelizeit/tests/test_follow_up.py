# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Follow-up: who may work a reply, what each person can do with it, and what the jobs do on their own."""

import frappe
from frappe.desk.form import assign_to
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, add_to_date, now_datetime

from evangelizeit.api import follow_up
from evangelizeit.evangelizeit.doctype.eit_page.eit_page import insert_starter_pages
from evangelizeit.evangelizeit.doctype.eit_response.eit_response import forget_sharer
from evangelizeit.evangelizeit.doctype.eit_response.test_eit_response import (
	BY_EMAIL,
	get_open_todos,
	make_reply,
)
from evangelizeit.jobs.follow_up import blank_closed_replies, get_leaders, send_follow_up_reminders
from evangelizeit.roles import LEADER
from evangelizeit.tests.fake_people_provider import use_fake_provider
from evangelizeit.tests.users import (
	DESK_ROLE,
	LEADER_USER,
	MEMBER_A,
	MEMBER_B,
	NORTH_LEADER,
	SYSTEM_MANAGER_USER,
	make_test_users,
	make_user,
)

DESK_USER = "eit-desk-user@example.com"
FRIEND_WORDS = ("Maria", "maria@example.com", "Oak Street", "hope")


class FollowUpTestCase(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_test_users()
		make_user(NORTH_LEADER, "Nora", (LEADER,))
		make_user(DESK_USER, "Dan", (DESK_ROLE,))
		insert_starter_pages()

	def setUp(self):
		self.started_at = now_datetime()
		frappe.db.delete("Eit Response")
		frappe.db.set_single_value("System Settings", "disable_document_sharing", 0)
		frappe.db.set_single_value(
			"Eit Settings", {"first_contact_hours": 48, "hand_over_at_once": 0, "connect_people": 0}
		)

	def list_names(self, user: str) -> list[str]:
		with self.set_user(user):
			return [reply["name"] for reply in follow_up.get_follow_up()["replies"]]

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
	def test_a_leader_sees_the_replies_of_their_churches_only(self):
		state = {
			"member_churches": {MEMBER_A: "TEST-01", MEMBER_B: "TEST-02"},
			"leader_churches": {LEADER_USER: ["TEST-01"], NORTH_LEADER: ["TEST-02"]},
		}
		with use_fake_provider(**state):
			south = make_reply()
			north = make_reply(shared_by=MEMBER_B)
			nowhere = make_reply(shared_by=None)
			self.assertEqual(self.list_names(LEADER_USER), [south.name])
			self.assertEqual(self.list_names(NORTH_LEADER), [north.name])
			self.assertCountEqual(
				self.list_names(SYSTEM_MANAGER_USER), [south.name, north.name, nowhere.name]
			)
			self.assertEqual(self.list_names(DESK_USER), [])

			with self.set_user(NORTH_LEADER):
				self.assertRaises(frappe.PermissionError, follow_up.withdraw_reply, south.name)
				self.assertRaises(frappe.PermissionError, follow_up.assign, south.name, NORTH_LEADER)
				self.assertRaises(
					frappe.PermissionError, frappe.get_doc("Eit Response", south.name).check_permission
				)
				# The church that a request wants to save does not open the reply.
				reply = frappe.get_doc("Eit Response", south.name)
				reply.church = "TEST-02"
				self.assertRaises(frappe.PermissionError, reply.save)

			with use_fake_provider(leader_churches={LEADER_USER: []}):
				self.assertEqual(self.list_names(LEADER_USER), [])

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

			self.assertRaises(frappe.PermissionError, follow_up.assign, mine.name, MEMBER_B)
			self.assertRaises(frappe.PermissionError, follow_up.retry, mine.name)
			self.assertRaises(frappe.PermissionError, follow_up.get_team)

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

	def test_the_list_says_who_is_under_the_adult_age_of_the_church(self):
		with use_fake_provider(adult_age=21):
			make_reply(is_adult=0)
			with self.set_user(LEADER_USER):
				reply = follow_up.get_follow_up()["replies"][0]
		self.assertEqual((reply["is_adult"], reply["adult_age"]), (False, 21))

	def test_nobody_changes_what_the_app_sets(self):
		reply = make_reply(shared_by=None, is_adult=0)
		with self.set_user(LEADER_USER):
			for fieldname, value in (
				("is_adult", 1),
				("hand_over", "Queued"),
				("record_app", "testchurch"),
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
			follow_up.assign(reply.name, MEMBER_B)
			follow_up.assign(reply.name, MEMBER_B)
		self.assertEqual(get_open_todos(reply), [MEMBER_B])
		self.assertEqual(self.list_names(MEMBER_B), [reply.name])
		reply.reload()
		self.assertEqual((reply.status, reply.helper), ("Assigned", MEMBER_B))
		self.assertEqual(frappe.db.count("Notification Log"), notices)

		with self.set_user(LEADER_USER):
			follow_up.assign(reply.name, MEMBER_A)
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
				follow_up.assign(reply.name, MEMBER_A)

			team = [user["value"] for user in follow_up.get_team()]
			self.assertIn(NORTH_LEADER, team)
			self.assertNotIn(MEMBER_A, team)
			follow_up.assign(reply.name, NORTH_LEADER)
		self.assertEqual(get_open_todos(reply), [NORTH_LEADER])

	def test_a_reply_goes_only_to_an_adult_of_its_church_who_can_sign_in(self):
		state = {
			"ages": {MEMBER_A: "minor"},
			"member_churches": {MEMBER_B: "TEST-02"},
			"leader_churches": {LEADER_USER: ["TEST-01"]},
		}
		with use_fake_provider(**state):
			reply = make_reply(shared_by=None)
			reply.db_set("church", "TEST-01")
			with self.set_user(LEADER_USER):
				for user in (MEMBER_A, MEMBER_B, "Guest", "nobody@example.com"):
					with self.subTest(user), self.assertRaises(frappe.ValidationError):
						follow_up.assign(reply.name, user)
				team = [user["value"] for user in follow_up.get_team()]
			self.assertIn(LEADER_USER, team)
			self.assertNotIn(MEMBER_B, team)

	def test_the_assignee_closes_a_reply_once(self):
		reply = make_reply(**BY_EMAIL)
		with self.set_user(MEMBER_A):
			self.assertRaises(frappe.ValidationError, follow_up.close, reply.name, "Withdrawn")
			follow_up.close(reply.name, "Reached", "Coming to the Tuesday study", "Lopez", True)
			# The phone sends it again when the first answer got lost.
			follow_up.close(reply.name, "Reached", "Coming to the Tuesday study", "Lopez", True)
		reply.reload()
		self.assertEqual((reply.status, reply.outcome, reply.last_name), ("Contacted", "Reached", "Lopez"))
		self.assertEqual(reply.hand_over, "Not needed")
		self.assertTrue(reply.contacted_at and reply.closed_at)
		self.assertEqual(get_open_todos(reply), [])
		self.assertEqual(self.list_names(MEMBER_A), [])

		with self.set_user(LEADER_USER):
			row = follow_up.get_follow_up()["replies"][0]
			self.assertEqual((row["status"], row["assigned_to"]), ("Contacted", MEMBER_A))
			self.assertRaises(frappe.ValidationError, follow_up.close, reply.name, "No reply")

	def test_a_leader_who_sends_a_close_twice_hears_no_error(self):
		reply = make_reply(shared_by=None, **BY_EMAIL)
		with self.set_user(LEADER_USER):
			follow_up.close(reply.name, "Reached", "Coming on Tuesday")
			follow_up.close(reply.name, "Reached", "Coming on Tuesday")
			self.assertRaises(frappe.ValidationError, follow_up.close, reply.name, "Reached", "Another talk")

	def test_closing_without_a_contact_ends_the_reply(self):
		for outcome in ("No reply", "Wrong contact", "Not interested"):
			with self.subTest(outcome):
				reply = make_reply(**BY_EMAIL)
				with self.set_user(MEMBER_A):
					follow_up.close(reply.name, outcome)
				self.assertEqual(reply.reload().status, "Closed")

	def test_the_desk_form_closes_a_reply_the_same_way(self):
		with use_fake_provider():
			frappe.db.set_single_value("Eit Settings", "connect_people", 1)
			reply = make_reply(**BY_EMAIL)
			self.assertEqual(reply.hand_over, "Waiting")
			with self.set_user(LEADER_USER):
				doc = frappe.get_doc("Eit Response", reply.name)
				doc.update({"status": "Contacted", "outcome": "Reached"})
				doc.save()
			reply.reload()
			self.assertEqual((reply.hand_over, reply.helper), ("Queued", None))
			self.assertTrue(reply.contacted_at)
			self.assertEqual(get_open_todos(reply), [])

	def test_the_assignee_and_leaders_withdraw_a_reply(self):
		for user in (MEMBER_A, LEADER_USER):
			with self.subTest(user):
				reply = make_reply(message="hope", **BY_EMAIL)
				with self.set_user(LEADER_USER):
					doc = frappe.get_doc("Eit Response", reply.name)
					doc.add_comment("Comment", "Maria is kind")
					doc.add_tag("Call Maria")
				with self.set_user(user):
					self.assertFalse(follow_up.withdraw_reply(reply.name))
				self.assert_blank(reply.name)
				self.assertEqual(frappe.db.get_value("Eit Response", reply.name, "outcome"), "Withdrawn")

	def test_a_leader_who_deletes_a_reply_leaves_no_copy(self):
		reply = make_reply(message="hope", address="Oak Street", **BY_EMAIL)
		with self.set_user(LEADER_USER):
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
		if not frappe.db.exists("Email Account", {"default_outgoing": 1, "enable_outgoing": 1}):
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
		with use_fake_provider(leader_churches={NORTH_LEADER: ["TEST-02"], LEADER_USER: ["TEST-01"]}) as app:
			frappe.db.set_single_value("Eit Settings", "connect_people", 1)
			reply = make_reply(message="hope", **BY_EMAIL)
			reply.db_set("church", "TEST-01")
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
			app.PUSHES.clear()
			send_follow_up_reminders()
			recipients = self.get_recipients()
			self.assertIn(MEMBER_A, recipients)
			self.assertIn(LEADER_USER, recipients)
			self.assertNotIn(NORTH_LEADER, recipients)
			self.assertEqual([push[0] for push in app.PUSHES], [MEMBER_A])
			for word in FRIEND_WORDS:
				self.assertNotIn(word, str(app.PUSHES))

			send_follow_up_reminders()
			self.assertEqual(self.get_recipients(), [])
			self.assertEqual(len(app.PUSHES), 1)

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
			follow_up.assign(reply.name, LEADER_USER)
		send_follow_up_reminders()
		self.assertEqual(self.get_recipients(), [])
		with self.set_user(LEADER_USER):
			follow_up.assign(reply.name, MEMBER_B)
		send_follow_up_reminders()
		self.assertEqual(self.get_recipients(), [MEMBER_B])

	def test_a_church_with_no_leader_has_the_system_managers(self):
		with use_fake_provider(leader_churches={LEADER_USER: ["TEST-01"], NORTH_LEADER: ["TEST-01"]}):
			frappe.db.delete("Has Role", {"role": LEADER, "parent": ("not in", (LEADER_USER, NORTH_LEADER))})
			self.assertCountEqual(get_leaders("TEST-01"), [LEADER_USER, NORTH_LEADER])
			self.assertIn(SYSTEM_MANAGER_USER, get_leaders("TEST-02"))

	def test_a_closed_reply_has_no_details_after_30_days(self):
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
