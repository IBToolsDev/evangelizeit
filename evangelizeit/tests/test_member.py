# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""A member's own settings in user defaults, and the endpoints of the You sheet and the Start screen."""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from evangelizeit import member
from evangelizeit.api import member as api
from evangelizeit.tests.users import MEMBER_A, MEMBER_B, make_test_users, make_user


class TestMemberSettings(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_test_users()

	def test_a_new_member_gets_the_defaults(self):
		self.assertEqual(
			member.get_settings(MEMBER_B),
			{
				"people_per_day": 5,
				"reminder_hour": 7,
				"reminders_on": True,
				"safe_mode": False,
				"has_started": False,
				"connect_hidden_until": None,
			},
		)

	def test_a_member_changes_only_their_own_settings(self):
		with self.set_user(MEMBER_A):
			api.set_settings(name_on_links=True)
			settings = api.set_settings(people_per_day=3, reminder_hour=0, safe_mode=True, reminders_on=False)

		self.assertEqual(
			(
				settings["people_per_day"],
				settings["reminder_hour"],
				settings["safe_mode"],
				settings["reminders_on"],
			),
			(3, 0, True, False),
		)
		self.assertTrue(settings["name_on_links"])
		self.assertEqual(member.get_settings(MEMBER_B)["people_per_day"], 5)

	def test_values_outside_the_choices_are_refused(self):
		with self.set_user(MEMBER_A):
			for values in ({"people_per_day": 4}, {"reminder_hour": 24}, {"reminder_hour": -1}):
				with self.subTest(values=values), self.assertRaises(frappe.ValidationError):
					api.set_settings(**values)

			with self.assertRaises(frappe.ValidationError):
				api.set_settings(connect_hidden_until="not a date")

	def test_not_now_hides_the_connect_card_until_a_date(self):
		with self.set_user(MEMBER_A):
			self.assertEqual(
				api.set_settings(connect_hidden_until="2027-01-19")["connect_hidden_until"], "2027-01-19"
			)
			self.assertIsNone(api.set_settings(connect_hidden_until="")["connect_hidden_until"])

	def test_the_start_screen_opens_only_until_the_member_has_started(self):
		with self.set_user(MEMBER_A):
			self.assertTrue(api.set_settings(has_started=True)["has_started"])

		self.assertFalse(member.get_settings(MEMBER_B)["has_started"])

	def test_a_new_link_key_replaces_the_old_one(self):
		with self.set_user(MEMBER_A):
			old = api.get_member(MEMBER_A)["share_key"]
			new = api.new_share_key()

		self.assertNotEqual(old, new)
		self.assertEqual(member.get_share_key(MEMBER_A), new)
		self.assertNotEqual(member.get_share_key(MEMBER_B), new)

	def test_sign_out_other_devices_keeps_this_session(self):
		with self.set_user(MEMBER_A), patch("frappe.sessions.clear_sessions") as clear_sessions:
			api.sign_out_other_devices()

		clear_sessions.assert_called_once_with(user=MEMBER_A, keep_current=True, force=True)

	def test_a_new_user_with_a_deleted_address_starts_without_the_old_settings(self):
		address = make_user("eit-leaves@example.com", "Demas")
		member.set_settings(address, has_started=True)
		member.new_share_key(address)

		frappe.delete_doc("User", address, ignore_permissions=True)
		make_user(address, "Mark")

		self.assertFalse(member.get_settings(address)["has_started"])
		self.assertIsNone(member.get_share_key(address))

	def test_the_settings_go_with_a_login_that_gets_a_new_address(self):
		"""When two logins become one, the one that stays keeps what it has."""
		old, new, other = (f"eit-moves-{number}@example.com" for number in range(3))
		make_user(old, "Eunice")
		member.set_settings(old, people_per_day=3, safe_mode=True)
		share_key = member.new_share_key(old)

		frappe.rename_doc("User", old, new, force=True)
		settings = member.get_settings(new)
		self.assertEqual((settings["people_per_day"], settings["safe_mode"]), (3, True))
		self.assertEqual(member.get_share_key(new), share_key)

		make_user(other, "Eunice")
		member.set_settings(other, people_per_day=5)
		frappe.rename_doc("User", new, other, force=True, merge=True)
		settings = member.get_settings(other)
		self.assertEqual((settings["people_per_day"], settings["safe_mode"]), (5, True))
		self.assertEqual(member.get_share_key(other), share_key)
		left = {"parent": ("in", (old, new)), "defkey": member.EVERY_KEY}
		self.assertFalse(frappe.db.exists("DefaultValue", left))
