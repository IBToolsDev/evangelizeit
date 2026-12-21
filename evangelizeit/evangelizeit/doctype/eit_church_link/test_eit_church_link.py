# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from evangelizeit import connections
from evangelizeit.evangelizeit.doctype.eit_church_link.eit_church_link import forget_user
from evangelizeit.tests.fake_church_site import FakeChurchSite
from evangelizeit.tests.users import MEMBER_A, make_test_users, make_user

MEMBER_D = "eit-member-d@example.com"


class IntegrationTestEitChurchLink(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_test_users()

	def test_a_member_has_one_waiting_or_linked_link(self):
		with FakeChurchSite() as grace, FakeChurchSite("hope.example.org") as hope:
			link = grace.link(MEMBER_A)
			with self.assertRaises(frappe.ValidationError):
				hope.link(MEMBER_A)

			frappe.db.set_value(connections.LINK, link.name, "status", "Waiting")
			with self.assertRaises(frappe.ValidationError):
				hope.link(MEMBER_A)

			link.reload()
			link.unlink()
			hope.link(MEMBER_A)
			link.save()

	def test_a_deleted_user_leaves_links_for_the_job_and_no_link_to_the_user(self):
		user = make_user(MEMBER_D, "Dorothea")
		with FakeChurchSite() as grace, FakeChurchSite("hope.example.org") as hope:
			removed = hope.link(user)
			removed.unlink()
			frappe.db.set_value(connections.SITE, hope.host, "status", "Removed by the church")
			linked = grace.link(user)
			frappe.db.set_value(connections.SITE, grace.host, "requested_by", user)

			forget_user(frappe.get_doc("User", user))

			self.assertEqual(
				frappe.db.get_value(connections.LINK, linked.name, ["user", "status"]), (None, "Unlinking")
			)
			self.assertFalse(frappe.db.exists(connections.LINK, removed.name))
			self.assertFalse(
				frappe.db.exists(
					"Deleted Document", {"deleted_doctype": connections.LINK, "deleted_name": removed.name}
				)
			)
			self.assertIsNone(frappe.db.get_value(connections.SITE, grace.host, "requested_by"))

			with patch.object(frappe.local, "login_manager", None, create=True):
				frappe.delete_doc("User", user)

			self.assertFalse(frappe.db.exists("User", user))
