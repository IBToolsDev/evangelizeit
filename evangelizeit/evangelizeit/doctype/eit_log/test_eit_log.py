# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, getdate, today

from evangelizeit import member
from evangelizeit.private import PrivateRecordError
from evangelizeit.tests.users import MEMBER_A, make_test_users


def add_friend(**values):
	return frappe.get_doc({"doctype": "Eit Friend", "first_name": "Priya", **values}).insert()


def add_log(kind: str, friend: str | None = None, days: int = 0):
	return frappe.get_doc(
		{
			"doctype": "Eit Log",
			"kind": kind,
			"friend": friend,
			"occurred_at": f"{add_days(today(), days)} 09:00:00",
		}
	).insert()


def get_dates(friend: str) -> tuple:
	values = frappe.db.get_value("Eit Friend", friend, ("last_prayed_on", "last_touched_on"))
	return tuple(getdate(value) if value else None for value in values)


class IntegrationTestEitLog(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_test_users()

	def setUp(self):
		super().setUp()
		with self.set_user(MEMBER_A):
			self.friend = add_friend().name
		# The friend was added a while ago.
		frappe.db.set_value("Eit Friend", self.friend, "last_touched_on", add_days(today(), -20))

	def test_a_log_is_a_touch_and_a_prayer_sets_the_prayer_date(self):
		with self.set_user(MEMBER_A):
			add_log("Talked", self.friend, days=-2)
			self.assertEqual(get_dates(self.friend), (None, getdate(add_days(today(), -2))))

			add_log("Prayed", self.friend)
			self.assertEqual(get_dates(self.friend), (getdate(today()), getdate(today())))

	def test_a_late_log_never_moves_a_date_back(self):
		with self.set_user(MEMBER_A):
			add_log("Prayed", self.friend)
			add_log("Prayed", self.friend, days=-3)

		self.assertEqual(get_dates(self.friend), (getdate(today()), getdate(today())))

	def test_a_phone_a_day_ahead_counts_but_a_far_future_date_does_not(self):
		with self.set_user(MEMBER_A):
			add_log("Prayed", self.friend, days=5)

		self.assertEqual(get_dates(self.friend)[0], getdate(add_days(today(), 1)))

	def test_a_friend_gets_one_prayer_a_day(self):
		with self.set_user(MEMBER_A):
			add_log("Prayed", self.friend)
			with self.assertRaises(frappe.DuplicateEntryError):
				add_log("Prayed", self.friend)
			add_log("Prayed", self.friend, days=-1)
			# A prayer with no friend is no friend's prayer of the day.
			add_log("Prayed")
			add_log("Prayed")

	def test_a_log_is_not_changed(self):
		with self.set_user(MEMBER_A):
			log = add_log("Talked", self.friend)
		log.note = "Changed"

		with self.assertRaises(PrivateRecordError):
			log.save(ignore_permissions=True)

	def test_a_member_under_18_sends_no_log(self):
		member.set_value(MEMBER_A, member.AGE, member.MINOR)
		self.addCleanup(member.set_value, MEMBER_A, member.AGE, None)

		with (
			self.set_user(MEMBER_A),
			self.patch_hooks({"ibt_people_provider": []}),
			self.assertRaises(PrivateRecordError),
		):
			add_log("Talked")
