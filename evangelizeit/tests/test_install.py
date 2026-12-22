# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Install and migrate: the leader role, the settings, the Apps screen, routes, jobs and translations."""

import io
from unittest.mock import patch

import frappe
from frappe.apps import get_apps
from frappe.core.doctype.log_settings.log_settings import _supports_log_clearing
from frappe.tests import IntegrationTestCase
from frappe.tests.test_api import make_request
from frappe.utils import get_test_client
from werkzeug.routing import Map, Rule

from evangelizeit.evangelizeit.doctype.eit_settings.eit_settings import save_defaults
from evangelizeit.gettext_extractors import extract_vue
from evangelizeit.roles import LEADER, has_app_permission, make_leader_role
from evangelizeit.tests.users import LEADER_USER, MEMBER_A, make_test_users, make_user


class TestLeaderRole(IntegrationTestCase):
	def test_migrate_takes_desk_access_back_from_the_leader_role(self):
		frappe.db.set_value("Role", LEADER, "desk_access", 1)
		make_leader_role()
		self.assertEqual(frappe.db.get_value("Role", LEADER, "desk_access"), 0)

	def test_install_makes_a_missing_leader_role_with_no_desk_access(self):
		with patch("evangelizeit.roles.LEADER", "_Test Eit Leader"):
			make_leader_role()

		self.assertEqual(frappe.db.get_value("Role", "_Test Eit Leader", "desk_access"), 0)

	def test_install_and_migrate_both_set_the_role(self):
		for hook in ("after_install", "after_migrate"):
			self.assertIn("evangelizeit.roles.make_leader_role", frappe.get_hooks(hook))

	def test_a_user_with_only_the_leader_role_is_a_website_user(self):
		make_test_users()
		self.assertEqual(frappe.db.get_value("User", LEADER_USER, "user_type"), "Website User")


class TestInstall(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_test_users()

	def test_settings_get_their_defaults_once(self):
		frappe.db.delete("Singles", {"doctype": "Eit Settings"})
		save_defaults()
		self.assertEqual(frappe.db.get_single_value("Eit Settings", "first_contact_hours"), 48)
		self.assertEqual(frappe.db.get_single_value("Eit Settings", "keep_friend_days"), 90)

		frappe.db.set_single_value("Eit Settings", "keep_friend_days", 30)
		save_defaults()
		self.assertEqual(frappe.db.get_single_value("Eit Settings", "keep_friend_days"), 30)

	def test_every_signed_in_user_gets_the_apps_screen_tile(self):
		with self.patch_hooks({"ibt_people_provider": []}):
			for user in (MEMBER_A, LEADER_USER, "Administrator"):
				with self.subTest(user=user), self.set_user(user):
					self.assertTrue(has_app_permission())
					frappe.local.request_cache.clear()
					tiles = [app for app in get_apps() if app["name"] == "evangelizeit"]
					self.assertEqual([app["route"] for app in tiles], ["/evangelize"])

			with self.set_user("Guest"):
				self.assertFalse(has_app_permission())

	def test_with_a_people_provider_website_users_keep_their_home_page(self):
		with self.patch_hooks({"ibt_people_provider": ["evangelizeit.tests.fake_people_provider"]}):
			for user, has_tile in ((MEMBER_A, False), (LEADER_USER, False), ("Administrator", True)):
				with self.subTest(user=user), self.set_user(user):
					self.assertEqual(has_app_permission(), has_tile)

	def test_a_website_user_keeps_the_home_page_of_a_role(self):
		"""An older churchit has no people provider, but its member role opens /me."""
		role = {"doctype": "Role", "role_name": "_Test Eit Member Role", "desk_access": 0, "home_page": "/me"}
		frappe.get_doc(role).insert(ignore_permissions=True)
		make_user("eit-role-home@example.com", "Miriam", (role["role_name"],))
		with self.patch_hooks({"ibt_people_provider": []}):
			for user, has_tile in (("eit-role-home@example.com", False), (MEMBER_A, True)):
				with self.subTest(user=user), self.set_user(user):
					self.assertEqual(has_app_permission(), has_tile)

	def test_a_website_user_keeps_the_home_page_of_the_portal_settings(self):
		self.addCleanup(frappe.db.set_single_value, "Portal Settings", "default_portal_home", "")
		frappe.db.set_single_value("Portal Settings", "default_portal_home", "/me")
		with self.patch_hooks({"ibt_people_provider": []}):
			for user, has_tile in ((MEMBER_A, False), ("Administrator", True)):
				with self.subTest(user=user), self.set_user(user):
					self.assertEqual(has_app_permission(), has_tile)

	def test_the_portal_menu_links_to_the_app(self):
		menu = frappe.get_single("Portal Settings").menu
		self.assertIn(("/evangelize", 1), [(row.route, row.enabled) for row in menu])

	def test_routes_reach_the_app_and_the_guest_pages(self):
		rules = Map(
			[
				Rule(rule["from_route"], endpoint=rule["to_route"])
				for rule in frappe.get_hooks("website_route_rules")
			]
		)
		urls = rules.bind("evangelizeit.localhost")
		for path, endpoint in (
			("/evangelize/people/x", "evangelize"),
			("/evangelize/share/romans-road", "evangelize"),
			("/g/romans-road", "g"),
			("/g/all-of-grace/3", "g"),
			("/g/withdraw/abc123", "g_withdraw"),
		):
			self.assertEqual(urls.match(path)[0], endpoint, path)

	def test_the_service_worker_comes_with_no_cookies(self):
		"""WebKit asks for a newer worker without cookies. A guest's cookies in the answer would sign the member out."""
		client = get_test_client(use_cookies=False)
		response = make_request(client.get, ("/evangelize-sw.js",), {})
		self.assertEqual(response.status_code, 200)
		self.assertNotIn("Set-Cookie", response.headers)

	def test_every_scheduled_job_can_run(self):
		events = frappe.get_hooks("scheduler_events")
		paths = [*events["hourly"], *events["daily"], *events["cron"]["*/5 * * * *"]]
		paths = [path for path in paths if path.startswith("evangelizeit.")]
		self.assertTrue(paths)
		for path in paths:
			frappe.get_attr(path)()

	def test_log_settings_can_clear_replies_and_door_visits(self):
		for doctype, days in frappe.get_hooks("default_log_clearing_doctypes").items():
			if doctype.startswith("Eit "):
				self.assertTrue(_supports_log_clearing(doctype), doctype)
				self.assertEqual(days, [730])

	def test_the_vue_extractor_reads_calls_over_several_lines(self):
		code = b'<template>{{ __("Today") }}</template>\n<script>\nconst a = __(\n\t"Pray for {0}",\n\t[name],\n);\nconst b = __(`Hi ${name}`);\n</script>\n'
		messages = [
			(line, text)
			for line, _function, text, _comments in extract_vue(io.BytesIO(code), None, None, None)
		]
		self.assertEqual(messages, [(1, "Today"), (3, "Pray for {0}")])
