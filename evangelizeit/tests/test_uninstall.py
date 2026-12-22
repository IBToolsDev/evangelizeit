# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Uninstall leaves no leader role, dock, member setting or portal menu item behind."""

import frappe
from frappe.tests import IntegrationTestCase

from evangelizeit import member
from evangelizeit.roles import LEADER
from evangelizeit.setup.uninstall import remove_leftovers

SAVEPOINT = "eit_uninstall_test"


class TestUninstall(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.db.savepoint(SAVEPOINT)

	def tearDown(self):
		frappe.db.rollback(save_point=SAVEPOINT)
		frappe.clear_cache()
		super().tearDown()

	def test_it_removes_what_frappe_keeps(self):
		frappe.get_single("Portal Settings").sync_menu()
		member.set_value("Administrator", "eit_age", "adult")
		frappe.defaults.set_user_default("eitherway", "stays", "Administrator")

		self.assertTrue(frappe.db.exists("Dock", {"app": "evangelizeit"}))

		remove_leftovers()

		self.assertFalse(frappe.db.exists("Role", LEADER))
		self.assertFalse(frappe.db.exists("Has Role", {"role": LEADER}))
		self.assertFalse(frappe.db.exists("Dock", {"app": "evangelizeit"}))
		self.assertFalse(frappe.db.exists("DefaultValue", {"defkey": "eit_age"}))
		self.assertTrue(frappe.db.exists("DefaultValue", {"defkey": "eitherway"}))
		routes = [item.route for item in frappe.get_single("Portal Settings").get_all_menu_items()]
		self.assertNotIn("/evangelize", routes)
