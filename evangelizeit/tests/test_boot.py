# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The boot GET: the contract with frontend/src/data/boot.ts."""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from evangelizeit.api.boot import get_boot
from evangelizeit.member import get_person_key
from evangelizeit.tests.users import (
	DESK_LEADER_USER,
	LEADER_USER,
	MEMBER_A,
	SYSTEM_MANAGER_USER,
	make_test_users,
	make_user,
)

BOOT_KEYS = {
	"user",
	"csrf_token",
	"is_leader",
	"is_page_editor",
	"is_system_manager",
	"settings",
	"member",
	"connections",
	"palette_style",
	"lang",
	"rtl",
	"translations",
	"verse_translation",
	"date_format",
	"time_format",
	"first_day_of_the_week",
	"time_zone",
	"site_name",
}
SETTINGS_KEYS = {
	"ministry_name",
	"first_contact_hours",
	"keep_friend_days",
	"safe_mode_for_everyone",
	"default_page",
	"document_sharing",
}
MEMBER_KEYS = {
	"people_per_day",
	"reminder_hour",
	"reminders_on",
	"safe_mode",
	"has_started",
	"name_on_links",
	"share_key",
	"age",
	"adult_age",
	"connect_hidden_until",
}


def set_system_setting(test: IntegrationTestCase, fieldname: str, value) -> None:
	"""Set one System Settings value until the test ends.

	change_settings saves the whole document, which a site without the setup wizard refuses.
	"""
	test.addCleanup(
		frappe.db.set_single_value,
		"System Settings",
		fieldname,
		frappe.db.get_single_value("System Settings", fieldname),
	)
	frappe.db.set_single_value("System Settings", fieldname, value)


class TestBoot(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_test_users()

	def test_a_guest_gets_no_user(self):
		with self.set_user("Guest"):
			self.assertEqual(get_boot(), {"user": None})

	def test_a_member_gets_the_contract(self):
		with self.set_user(MEMBER_A):
			boot = get_boot()

		self.assertEqual(set(boot), BOOT_KEYS)
		self.assertEqual(set(boot["settings"]), SETTINGS_KEYS)
		self.assertEqual(set(boot["member"]), MEMBER_KEYS)
		self.assertEqual(set(boot["connections"]), {"people", "outreach", "church_finder"})
		self.assertEqual(
			boot["user"],
			{
				"name": MEMBER_A,
				"key": get_person_key(MEMBER_A),
				"first_name": "Anna",
				"full_name": "Anna",
				"image": None,
			},
		)
		self.assertTrue(boot["csrf_token"])
		self.assertEqual(frappe.parse_json(frappe.as_json(boot)), boot, "plain JSON")

	def test_an_address_is_no_first_name(self):
		"""Some sign-in services give it as the name. The You sheet shows the name that a friend reads."""
		with self.set_user(make_user("eit-address@example.com", "eit-address@example.com")):
			self.assertEqual(get_boot()["user"]["first_name"], "")

	def test_the_roles_say_who_leads_and_who_edits_pages(self):
		for user, expected in (
			(MEMBER_A, (False, False, False)),
			(LEADER_USER, (True, False, False)),
			(DESK_LEADER_USER, (True, True, False)),
			(SYSTEM_MANAGER_USER, (True, True, True)),
		):
			with self.subTest(user=user), self.set_user(user):
				boot = get_boot()
				self.assertEqual(
					(boot["is_leader"], boot["is_page_editor"], boot["is_system_manager"]), expected
				)

	def test_the_first_boot_makes_a_share_key_that_stays(self):
		with self.set_user(LEADER_USER):
			first = get_boot()["member"]["share_key"]
			self.assertTrue(first)
			self.assertEqual(get_boot()["member"]["share_key"], first)

	def test_a_start_that_read_no_share_key_uses_the_key_of_a_start_just_before(self):
		with self.set_user(MEMBER_A):
			first = get_boot()["member"]["share_key"]
			with patch("evangelizeit.member.get_share_key", return_value=None):
				self.assertEqual(get_boot()["member"]["share_key"], first)

	def test_a_site_in_the_united_kingdom_reads_the_web(self):
		with self.set_user(MEMBER_A):
			self.assertEqual(get_boot()["verse_translation"], "KJV")

		set_system_setting(self, "country", "United Kingdom")
		with self.set_user(MEMBER_A):
			self.assertEqual(get_boot()["verse_translation"], "WEB")

	def test_document_sharing_follows_system_settings(self):
		with self.set_user(MEMBER_A):
			self.assertTrue(get_boot()["settings"]["document_sharing"])

		set_system_setting(self, "disable_document_sharing", 1)
		with self.set_user(MEMBER_A):
			self.assertFalse(get_boot()["settings"]["document_sharing"])

	def test_a_right_to_left_language_gets_the_app_messages_only(self):
		frappe.get_doc(
			{
				"doctype": "Translation",
				"language": "ar",
				"source_text": "Eit boot check",
				"translated_text": "فحص الإقلاع",
			}
		).insert()
		self.addCleanup(frappe.cache.hdel, "lang_user_translations", "ar")

		lang = frappe.local.lang
		try:
			with self.set_user(MEMBER_A):
				frappe.local.lang = "ar"
				boot = get_boot()
		finally:
			frappe.local.lang = lang

		self.assertEqual((boot["lang"], boot["rtl"]), ("ar", True))
		self.assertEqual(boot["translations"]["Eit boot check"], "فحص الإقلاع")
		self.assertNotIn("Save", boot["translations"], "a message of Frappe itself")
