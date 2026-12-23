# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Connections to other IBTools apps: found only through ibt_* hooks, off until a leader turns them on."""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from evangelizeit import connections, member
from evangelizeit.api.settings import set_connection
from evangelizeit.connection_states import get_connection_states
from evangelizeit.tests import fake_people_provider
from evangelizeit.tests.users import LEADER_USER, MEMBER_A, SYSTEM_MANAGER_USER, make_test_users

PROVIDER = "evangelizeit.tests.fake_people_provider"
NO_APPS = {
	"ibt_people_provider": [],
	"ibt_outreach_page": [],
	"ibt_church_finder": [],
	"ibt_palette_style": [],
}
ALL_APPS = {
	"ibt_people_provider": [PROVIDER],
	"ibt_outreach_page": ["/desk/outreach"],
	"ibt_church_finder": [f"{PROVIDER}.get_nearby_churches"],
	"ibt_palette_style": [f"{PROVIDER}.get_palette_style"],
}
SWITCHES_OFF = {"connect_people": 0, "connect_outreach": 0, "connect_church_finder": 0}


class TestConnections(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_test_users()

	def setUp(self):
		frappe.db.set_single_value("Eit Settings", SWITCHES_OFF)
		fake_people_provider.AGES.clear()

	def test_alone_on_a_site_nothing_is_available_and_nothing_connects(self):
		with self.patch_hooks(NO_APPS):
			states = get_connection_states()
			self.assertFalse(any(state["available"] or state["connected"] for state in states.values()))
			self.assertEqual(states["people"]["title"], "Churchit")
			self.assertEqual(connections.get_palette_style(), "")
			self.assertIsNone(connections.get_church_finder())

			with self.set_user(LEADER_USER), self.assertRaises(frappe.ValidationError):
				set_connection("people", True)

	def test_an_app_on_the_site_moves_data_only_after_a_leader_connects_it(self):
		with self.patch_hooks(ALL_APPS):
			states = get_connection_states()
			self.assertTrue(all(state["available"] and not state["connected"] for state in states.values()))
			self.assertEqual(states["people"]["title"], "Test People App")
			self.assertIsNone(connections.get_church_finder())

			with self.set_user(LEADER_USER):
				states = set_connection("church_finder", True)

			self.assertTrue(states["church_finder"]["connected"])
			self.assertEqual(connections.get_church_finder()(0.0, 0.0)[0]["name"], "test-church")

			with self.set_user(SYSTEM_MANAGER_USER):
				set_connection("church_finder", False)

			self.assertIsNone(connections.get_church_finder())

	def test_only_leaders_and_system_managers_connect(self):
		with self.patch_hooks(ALL_APPS):
			with self.set_user(MEMBER_A), self.assertRaises(frappe.PermissionError):
				set_connection("people", True)

			with self.set_user(SYSTEM_MANAGER_USER), self.assertRaises(frappe.ValidationError):
				set_connection("everything", True)

		self.assertFalse(frappe.db.get_single_value("Eit Settings", "connect_people"))

	def test_a_provider_of_another_interface_counts_as_none(self):
		with self.patch_hooks(ALL_APPS), patch.object(fake_people_provider, "INTERFACE", 2):
			self.assertIsNone(connections.get_people_provider())
			self.assertFalse(connections.is_available("people"))

	def test_the_provider_gives_the_age_connected_or_not_else_what_a_church_website_said_last(self):
		member.set_value(MEMBER_A, member.AGE, member.ADULT)
		with self.patch_hooks(NO_APPS):
			self.assertEqual(connections.get_age_status(MEMBER_A), "adult")

		with self.patch_hooks(ALL_APPS):
			fake_people_provider.AGES[MEMBER_A] = "minor"
			self.assertEqual(connections.get_age_status(MEMBER_A), "minor")

			fake_people_provider.AGES[MEMBER_A] = None
			self.assertEqual(connections.get_age_status(MEMBER_A), "adult")

	def test_the_adult_age_comes_from_the_provider_else_it_is_18(self):
		with self.patch_hooks(NO_APPS):
			self.assertEqual(connections.get_adult_age(None), 18)

		for adult_age, expected in ((21, 21), (0, 18)):
			with fake_people_provider.use_fake_provider(adult_age=adult_age):
				self.assertEqual(connections.get_adult_age("TEST-01"), expected)
				self.assertEqual(connections.get_adult_age(None), expected)

	def test_the_palette_applies_whenever_its_hook_exists(self):
		with self.patch_hooks(ALL_APPS):
			self.assertIn("--test-palette", connections.get_palette_style())

	def test_the_desk_learns_which_apps_are_on_the_site(self):
		bootinfo = frappe._dict()
		with self.patch_hooks(ALL_APPS):
			connections.extend_bootinfo(bootinfo)

		self.assertEqual(bootinfo.evangelizeit_connections, dict.fromkeys(connections.CONNECTIONS, True))

	def test_outreach_totals_are_empty_while_outreach_is_off(self):
		get_my_totals = frappe.get_attr(frappe.get_hooks("ibt_outreach_totals")[-1])
		self.assertEqual(get_my_totals(MEMBER_A, "2026-01-01", "2026-12-31"), [])
