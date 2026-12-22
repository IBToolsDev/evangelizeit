# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, getdate, today

from evangelizeit import member
from evangelizeit.private import PrivateRecordError
from evangelizeit.tests.users import MEMBER_A, make_test_users


def add_friend(first_name: str, **values):
	return frappe.get_doc({"doctype": "Eit Friend", "first_name": first_name, **values}).insert()


class IntegrationTestEitFriend(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_test_users()

	def test_only_a_first_name_is_taken(self):
		with self.set_user(MEMBER_A):
			self.assertEqual(add_friend("  Marcus ").first_name, "Marcus")
			for name in ("marcus@example.com", "Marcus 555 0100"):
				with self.subTest(name=name), self.assertRaises(PrivateRecordError):
					add_friend(name)

	def test_a_next_step_has_a_date(self):
		with self.set_user(MEMBER_A):
			friend = add_friend("Denise", next_step="Pray with her")
			self.assertEqual(getdate(friend.next_on), getdate(today()))

			friend.next_step = ""
			friend.save()
			self.assertIsNone(friend.next_on)

	def test_the_friend_stays_for_the_keep_days_after_a_touch(self):
		frappe.db.set_single_value("Eit Settings", "keep_friend_days", 30)
		self.addCleanup(frappe.db.set_single_value, "Eit Settings", "keep_friend_days", 90)

		with self.set_user(MEMBER_A):
			friend = add_friend("Tony")

		self.assertEqual(getdate(friend.keep_until), getdate(add_days(today(), 30)))

	def test_a_member_under_18_keeps_the_list_on_the_phone(self):
		member.set_value(MEMBER_A, member.AGE, member.MINOR)
		self.addCleanup(member.set_value, MEMBER_A, member.AGE, None)

		with (
			self.set_user(MEMBER_A),
			self.patch_hooks({"ibt_people_provider": []}),
			self.assertRaises(PrivateRecordError),
		):
			add_friend("Josh")

		self.assertFalse(frappe.db.exists("Eit Friend", {"first_name": "Josh", "owner": MEMBER_A}))
