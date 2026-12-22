# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The daily digest and the removal of friends past their keep date (jobs/reminders.py, jobs/purge.py)."""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, now_datetime, today

from evangelizeit import member
from evangelizeit.jobs import purge, reminders
from evangelizeit.tests.users import MEMBER_A, MEMBER_B, make_test_users

NAMES = ("Marcus", "Denise", "Tony")


def add_friend(first_name: str, **values) -> str:
	return frappe.get_doc({"doctype": "Eit Friend", "first_name": first_name, **values}).insert().name


class TestDigest(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_test_users()

	def setUp(self):
		super().setUp()
		for user in (MEMBER_A, MEMBER_B):
			frappe.db.delete("Eit Friend", {"owner": user})
			member.set_value(user, member.LAST_DIGEST_ON, None)
			member.set_value(user, member.REMINDERS_ON, None)
			member.set_value(user, member.REMINDER_HOUR, None)
		frappe.db.delete("Email Queue")
		frappe.db.delete("Email Queue Recipient")
		with self.set_user(MEMBER_A):
			add_friend(NAMES[0], next_step="Call Marcus", next_on=today())
			add_friend(NAMES[1])
			add_friend(NAMES[2], on_prayer_list=0)

	def run_at(self, hour: int) -> list[str]:
		"""Run the job at *hour* and give the messages that it queued for member A."""
		with (
			patch.dict(frappe.flags, mute_emails=True),
			patch.object(reminders, "now_datetime", return_value=now_datetime().replace(hour=hour)),
		):
			reminders.send_member_digests()

		queued = frappe.get_all("Email Queue Recipient", {"recipient": MEMBER_A}, pluck="parent")
		return [frappe.db.get_value("Email Queue", name, "message") for name in queued]

	def test_one_digest_at_the_reminder_hour_with_counts_and_no_names(self):
		messages = self.run_at(7)

		self.assertEqual(len(messages), 1)
		for name in NAMES:
			self.assertNotIn(name, messages[0])
		self.assertIn("2 people wait for your prayer today.", messages[0])
		self.assertIn("1 next step is due.", messages[0])

		self.assertEqual(len(self.run_at(7)), 1, "a second run on the same day sends nothing")

	def test_no_digest_at_another_hour_or_with_reminders_off(self):
		self.assertEqual(self.run_at(8), [])

		member.set_value(MEMBER_A, member.REMINDERS_ON, "0")
		self.assertEqual(self.run_at(7), [])

	def test_a_site_with_no_outgoing_email_sends_and_marks_nothing(self):
		with (
			patch.object(reminders.frappe, "sendmail", side_effect=frappe.OutgoingEmailError),
			patch.object(reminders, "now_datetime", return_value=now_datetime().replace(hour=7)),
		):
			reminders.send_member_digests()

		self.assertIsNone(member.get_value(MEMBER_A, member.LAST_DIGEST_ON))

	def test_no_digest_when_nothing_is_due(self):
		for name in frappe.get_all("Eit Friend", {"owner": MEMBER_A}, pluck="name"):
			frappe.db.set_value("Eit Friend", name, {"last_prayed_on": today(), "next_on": None})

		self.assertEqual(self.run_at(7), [])

	def test_a_friend_who_leaves_soon_is_counted(self):
		for name in frappe.get_all("Eit Friend", {"owner": MEMBER_A}, pluck="name"):
			values = {"last_prayed_on": today(), "next_on": None, "keep_until": add_days(today(), 7)}
			frappe.db.set_value("Eit Friend", name, values)

		self.assertIn("3 people leave your list soon.", self.run_at(7)[0])


class TestPurge(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_test_users()

	def test_a_friend_past_the_keep_date_goes_with_no_copy(self):
		with self.set_user(MEMBER_A):
			old = add_friend("Kayla")
			kept = add_friend("Hector")
			log = frappe.get_doc(
				{"doctype": "Eit Log", "kind": "Talked", "friend": old, "note": "Kayla"}
			).insert()
		frappe.db.set_value("Eit Friend", old, "keep_until", add_days(today(), -1))
		frappe.db.set_value("Eit Friend", kept, "keep_until", today())

		purge.remove_expired_friends()

		self.assertFalse(frappe.db.exists("Eit Friend", old))
		self.assertTrue(frappe.db.exists("Eit Friend", kept))
		self.assertFalse(frappe.db.exists("Deleted Document", {"deleted_name": old}))
		self.assertEqual(frappe.db.get_value("Eit Log", log.name, ("friend", "note")), (None, None))
