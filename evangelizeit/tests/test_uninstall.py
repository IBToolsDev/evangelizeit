# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Uninstall leaves no leader role, dock, scheduled job, member setting or portal menu item behind."""

import frappe
from frappe.tests import IntegrationTestCase

from evangelizeit import connections, member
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
		member.set_value("Administrator", member.SAFE_MODE, "1")
		connections.keep_last("Administrator", "adult")
		frappe.defaults.set_user_default("eitherway", "stays", "Administrator")

		jobs = {"method": ("like", "evangelizeit.%")}
		self.assertTrue(frappe.db.exists("Dock", {"app": "evangelizeit"}))
		self.assertTrue(frappe.db.exists("Scheduled Job Type", jobs))

		remove_leftovers()

		self.assertFalse(frappe.db.exists("Role", LEADER))
		self.assertFalse(frappe.db.exists("Has Role", {"role": LEADER}))
		self.assertFalse(frappe.db.exists("Dock", {"app": "evangelizeit"}))
		self.assertFalse(frappe.db.exists("Scheduled Job Type", jobs))
		self.assertTrue(frappe.db.count("Scheduled Job Type"))
		self.assertFalse(frappe.db.exists("DefaultValue", {"defkey": member.SAFE_MODE}))
		self.assertFalse(frappe.db.exists("DefaultValue", {"parent": connections.CHURCH_AGES}))
		self.assertTrue(frappe.db.exists("DefaultValue", {"defkey": "eitherway"}))
		routes = [item.route for item in frappe.get_single("Portal Settings").get_all_menu_items()]
		self.assertNotIn("/evangelize", routes)
