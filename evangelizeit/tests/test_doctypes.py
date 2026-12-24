# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The rules that the foundation gives the shared doctypes: names, reading time, consent version, retention."""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, now_datetime

from evangelizeit.evangelizeit.doctype.eit_do_not_visit.eit_do_not_visit import get_door_record_name
from evangelizeit.evangelizeit.doctype.eit_door_visit.eit_door_visit import EitDoorVisit
from evangelizeit.evangelizeit.doctype.eit_response.eit_response import EitResponse
from evangelizeit.tests.users import make_user


def make_page(name: str, **values):
	return frappe.get_doc({"doctype": "Eit Page", "name": name, "title": name.title(), **values}).insert()


def make_old(doctype: str, values: dict, days_old: int) -> str:
	name = frappe.get_doc({"doctype": doctype, **values}).insert().name
	frappe.db.set_value(doctype, name, "creation", add_days(now_datetime(), -days_old), update_modified=False)
	return name


class TestEitPage(IntegrationTestCase):
	def test_a_page_is_named_by_its_link_slug(self):
		self.assertEqual(make_page("test-romans-road").name, "test-romans-road")
		for name in ("Test Romans Road", "test_romans_road", "-test", "test--road"):
			with self.subTest(name=name), self.assertRaises(frappe.ValidationError):
				make_page(name)

	def test_a_page_cannot_take_the_slug_of_another_guest_link(self):
		# /g/withdraw/<token> routes to the withdraw page, so /g/withdraw/2 could never show part 2.
		with self.assertRaises(frappe.ValidationError):
			make_page("withdraw")

		self.assertFalse(frappe.db.exists("Eit Page", "withdraw"))

	def test_reading_time_is_set_on_save_at_200_words_a_minute(self):
		page = make_page("test-long-tract", steps=[{"heading": "One", "body": "word " * 400}])
		self.assertEqual(page.reading_minutes, 3)

		page.steps[0].body = "word " * 100
		page.save()
		self.assertEqual(page.reading_minutes, 1)


class TestEitDoNotVisit(IntegrationTestCase):
	def test_one_row_for_each_door_named_by_a_hash_of_its_key(self):
		door_key = "Test Maple Street 101"
		refusal = frappe.get_doc({"doctype": "Eit Do Not Visit", "door_key": door_key}).insert()
		self.assertEqual(refusal.name, get_door_record_name(door_key))
		self.assertNotIn("Maple", refusal.name)

		with self.assertRaises(frappe.DuplicateEntryError):
			frappe.get_doc({"doctype": "Eit Do Not Visit", "door_key": door_key}).insert()


class TestEitSettings(IntegrationTestCase):
	def test_the_consent_version_goes_up_when_the_consent_text_changes(self):
		settings = frappe.get_doc("Eit Settings")
		version = settings.consent_version

		settings.consent_text = "Test consent text, version A."
		settings.save()
		self.assertEqual(settings.consent_version, version + 1)

		settings.ministry_name = "Test Ministry"
		settings.save()
		self.assertEqual(settings.consent_version, version + 1)

		settings.consent_text = "Test consent text, version B."
		settings.save()
		self.assertEqual(settings.consent_version, version + 2)


class TestEitResponse(IntegrationTestCase):
	def test_deleting_a_member_who_shared_a_link_keeps_the_reply(self):
		sharer = make_user("eit-sharer@example.com", "Silas")
		reply = frappe.get_doc(
			{"doctype": "Eit Response", "first_name": "Test", "wants": "pray", "shared_by": sharer}
		).insert()

		with patch.object(frappe.local, "login_manager", None, create=True):
			frappe.delete_doc("User", sharer)

		self.assertFalse(frappe.db.exists("User", sharer))
		self.assertIsNone(frappe.db.get_value("Eit Response", reply.name, "shared_by"))


class TestRetention(IntegrationTestCase):
	def test_old_replies_go_with_no_copy_and_new_ones_stay(self):
		old = make_old("Eit Response", {"first_name": "Test Old", "wants": "pray"}, 800)
		new = make_old("Eit Response", {"first_name": "Test New", "wants": "pray"}, 10)

		EitResponse.clear_old_logs(730)

		self.assertFalse(frappe.db.exists("Eit Response", old))
		self.assertTrue(frappe.db.exists("Eit Response", new))
		self.assertFalse(frappe.db.exists("Deleted Document", {"deleted_name": old}))

	def test_an_old_reply_stays_until_the_church_knows_that_it_was_withdrawn(self):
		name = make_old("Eit Response", {"first_name": "Test Old", "wants": "pray"}, 800)
		frappe.db.set_value("Eit Response", name, "hand_over", "Withdrawing")

		EitResponse.clear_old_logs(730)

		self.assertTrue(frappe.db.exists("Eit Response", name))

	def test_old_door_visits_go_and_new_ones_stay(self):
		area = frappe.get_doc({"doctype": "Eit Area", "area_name": "Test Area"}).insert().name
		visit = {"area": area, "door_key": "Test Elm Street 4", "outcome": "No answer"}
		old = make_old("Eit Door Visit", visit, 800)
		new = make_old("Eit Door Visit", visit, 10)

		EitDoorVisit.clear_old_logs(730)

		self.assertFalse(frappe.db.exists("Eit Door Visit", old))
		self.assertTrue(frappe.db.exists("Eit Door Visit", new))
