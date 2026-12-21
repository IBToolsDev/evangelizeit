# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

import uuid

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils.password import get_decrypted_password

from evangelizeit import connections
from evangelizeit.tests.fake_church_site import FakeChurchSite
from evangelizeit.tests.users import MEMBER_A, make_test_users


class IntegrationTestEitChurchSite(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_test_users()

	def test_a_delete_tells_the_church_website_once_and_takes_the_links_and_the_key(self):
		with FakeChurchSite() as church:
			link = church.link(MEMBER_A)
			frappe.delete_doc(connections.SITE, church.host)

			self.assertEqual(church.calls, ["ibt_people.disconnect"])
			self.assertEqual(church.status, "Stopped by the app")
			self.assertFalse(frappe.db.exists(connections.LINK, link.name))
			self.assertFalse(
				frappe.db.exists(
					"Deleted Document", {"deleted_doctype": connections.LINK, "deleted_name": link.name}
				)
			)
			self.assertIsNone(
				get_decrypted_password(connections.SITE, church.host, "site_key", raise_exception=False)
			)

	def test_a_church_website_that_does_not_answer_is_still_deleted(self):
		with FakeChurchSite() as church:
			church.down = True
			frappe.delete_doc(connections.SITE, church.host)

			self.assertFalse(frappe.db.exists(connections.SITE, church.host))
			self.assertEqual(church.calls, ["ibt_people.disconnect"])

	def test_a_church_website_in_use_cannot_be_deleted(self):
		with FakeChurchSite() as church:
			uses = [
				("Eit Response", "church", church.id("CHR-01")),
				("Eit Response", "record", church.record("CONN-00001")),
				("Eit Area", "church", church.id("CHR-01")),
			]
			for doctype, fieldname, value in uses:
				with self.subTest(doctype=doctype, fieldname=fieldname):
					name = insert_row(doctype, {fieldname: value})
					with self.assertRaises(frappe.ValidationError):
						frappe.delete_doc(connections.SITE, church.host)

					frappe.db.delete(doctype, name)

			frappe.db.set_single_value("Eit Settings", "site_church", church.id("CHR-01"))
			with self.assertRaises(frappe.ValidationError):
				frappe.delete_doc(connections.SITE, church.host)

			self.assertTrue(frappe.db.exists(connections.SITE, church.host))
			self.assertEqual(church.calls, [])

	def test_another_host_with_the_same_start_does_not_block_the_delete(self):
		with FakeChurchSite("church.example.org") as church:
			name = insert_row("Eit Area", {"church": "church.example.org.example.net/CHR-01"})
			frappe.delete_doc(connections.SITE, church.host)

		self.assertFalse(frappe.db.exists(connections.SITE, "church.example.org"))
		frappe.db.delete("Eit Area", name)


def insert_row(doctype: str, values: dict) -> str:
	"""A bare row with only these values, so that the test does not depend on the other rules of the doctype."""
	doc = frappe.get_doc({"doctype": doctype, **values})
	doc.name = str(uuid.uuid4())
	doc.db_insert()
	return doc.name
