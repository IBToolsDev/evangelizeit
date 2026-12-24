# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The endpoints of a member's own list and logs (api/friends.py, api/logs.py). A phone can send each
change twice, and no member reaches another member's list."""

import uuid

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, getdate, today

from evangelizeit.api import friends, logs
from evangelizeit.evangelizeit.doctype.eit_response.eit_response import withdraw
from evangelizeit.tests.users import MEMBER_A, MEMBER_B, make_test_users


def add_friend(first_name: str = "Marcus", **values) -> str:
	return frappe.get_doc({"doctype": "Eit Friend", "first_name": first_name, **values}).insert().name


def add_log(kind: str, friend: str | None = None, **values) -> str:
	name = str(uuid.uuid4())
	logs.add_log(name, kind, friend=friend, **values)
	return name


class TestFriendEndpoints(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_test_users()

	def test_a_log_sent_twice_lands_once(self):
		with self.set_user(MEMBER_A):
			friend = add_friend()
			name = add_log("Talked", friend, note="Coffee")
			logs.add_log(name, "Talked", friend=friend, note="Coffee")

		self.assertEqual(frappe.db.count("Eit Log", {"friend": friend}), 1)

	def test_a_second_prayer_on_a_day_changes_nothing(self):
		with self.set_user(MEMBER_A):
			friend = add_friend()
			add_log("Prayed", friend)
			add_log("Prayed", friend)

		self.assertEqual(frappe.db.count("Eit Log", {"friend": friend}), 1)

	def test_a_log_for_a_gone_friend_or_page_keeps_neither(self):
		with self.set_user(MEMBER_A):
			name = add_log("Talked", str(uuid.uuid4()), note="About Marcus", page="no-such-page")

		log = frappe.db.get_value("Eit Log", name, ("friend", "note", "page", "owner"), as_dict=True)
		self.assertEqual((log.friend, log.note, log.page, log.owner), (None, "", None, MEMBER_A))

	def test_a_change_is_a_touch_and_takes_only_the_allowed_fields(self):
		with self.set_user(MEMBER_A):
			friend = add_friend()
			frappe.db.set_value("Eit Friend", friend, "keep_until", today())
			friends.update_friend(friend, {"next_step": "Call Marcus", "next_on": today(), "verse": 3})

			values = frappe.db.get_value("Eit Friend", friend, ("next_step", "verse", "keep_until"))
			self.assertEqual(values[:2], ("Call Marcus", 3))
			self.assertGreater(getdate(values[2]), getdate(today()))

			with self.assertRaises(frappe.ValidationError):
				friends.update_friend(friend, {"owner": MEMBER_B})

	def test_the_friend_keeps_the_day_that_the_church_link_was_sent(self):
		with self.set_user(MEMBER_A):
			friend = add_friend()
			friends.update_friend(friend, {"link_sent_on": today()})
			[row] = [row for row in friends.get_friends() if row["name"] == friend]
		self.assertEqual(str(row["link_sent_on"]), today())

	def test_the_team_has_no_name_after_the_friend_took_the_answer_back(self):
		"""With a response_id the list says that the follow-up team has it."""
		with self.set_user(MEMBER_A):
			reply = frappe.get_doc(doctype="Eit Response", first_name="Marcus", wants="pray").insert().name
			friend = add_friend(response_id=reply)
			withdraw(reply)
			[row] = [row for row in friends.get_friends() if row["name"] == friend]

		self.assertIsNone(row["response_id"])

	def test_keep_moves_the_keep_date_on(self):
		with self.set_user(MEMBER_A):
			friend = add_friend()
			frappe.db.set_value("Eit Friend", friend, "keep_until", today())
			friends.keep_friend(friend)

		self.assertEqual(
			getdate(frappe.db.get_value("Eit Friend", friend, "keep_until")), getdate(add_days(today(), 90))
		)

	def test_changes_to_a_removed_friend_change_nothing(self):
		with self.set_user(MEMBER_A):
			friend = add_friend()
			friends.remove_friend(friend)
			friends.remove_friend(friend)
			friends.keep_friend(friend)
			friends.update_friend(friend, {"first_name": "Mark"})

		self.assertFalse(frappe.db.exists("Eit Friend", friend))

	def test_remove_leaves_no_copy_and_no_name_in_the_logs(self):
		with self.set_user(MEMBER_A):
			friend = add_friend()
			name = add_log("Talked", friend, note="Lunch")
			friends.remove_friend(friend)

		self.assertFalse(frappe.db.exists("Deleted Document", {"deleted_name": friend}))
		self.assertEqual(frappe.db.get_value("Eit Log", name, ("friend", "note")), (None, None))

	def test_another_members_friend_is_out_of_reach_also_for_administrator(self):
		with self.set_user(MEMBER_A):
			friend = add_friend()

		for user in (MEMBER_B, "Administrator"):
			with self.subTest(user=user), self.set_user(user):
				for call in (
					lambda: friends.update_friend(friend, {"first_name": "Mark"}),
					lambda: friends.keep_friend(friend),
					lambda: friends.remove_friend(friend),
				):
					with self.assertRaises(frappe.PermissionError):
						call()
				self.assertNotIn(friend, [row.name for row in friends.get_friends()])
				self.assertEqual(logs.get_timeline(friend), [])

		self.assertEqual(frappe.db.get_value("Eit Friend", friend, "first_name"), "Marcus")

	def test_the_timeline_leaves_out_prayers(self):
		with self.set_user(MEMBER_A):
			friend = add_friend()
			add_log("Prayed", friend)
			talk = add_log("Talked", friend)

			self.assertEqual([log.name for log in logs.get_timeline(friend)], [talk])

	def test_the_list_is_the_members_own_and_delete_takes_all_of_it(self):
		with self.set_user(MEMBER_B):
			other = add_friend("Ellen")
		with self.set_user(MEMBER_A):
			friend = add_friend()
			add_log("Prayed", friend)
			mine = friends.get_my_list()
			self.assertIn(friend, [row.name for row in mine["friends"]])
			self.assertNotIn(other, [row.name for row in mine["friends"]])
			self.assertEqual([row.kind for row in mine["logs"] if row.friend == friend], ["Prayed"])

			friends.delete_my_list()

		self.assertFalse(frappe.db.count("Eit Friend", {"owner": MEMBER_A}))
		self.assertFalse(frappe.db.count("Eit Log", {"owner": MEMBER_A}))
		self.assertTrue(frappe.db.exists("Eit Friend", other))
		self.assertFalse(frappe.db.exists("Deleted Document", {"deleted_name": friend}))
