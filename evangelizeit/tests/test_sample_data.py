# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Sample data: it fills Numbers with invented people, runs once and goes away again."""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import today

from evangelizeit import numbers
from evangelizeit.api import visits
from evangelizeit.contact import check_contact
from evangelizeit.setup import sample_data

SAVEPOINT = "eit_sample_data_test"
DOCTYPES = (
	"User",
	"User Group",
	"Eit Friend",
	"Eit Log",
	"Eit Area",
	"Eit Door Visit",
	"Eit Response",
	"ToDo",
)


def count_rows() -> dict:
	return {doctype: frappe.db.count(doctype) for doctype in DOCTYPES}


class TestSampleData(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.db.savepoint(SAVEPOINT)

	def tearDown(self):
		frappe.db.rollback(save_point=SAVEPOINT)
		super().tearDown()

	def prepare(self):
		# Deleting a signed-in user commits, so the test must not remove sample data that someone is using.
		if frappe.db.exists("User", sample_data.LEADER_EMAIL):
			self.skipTest("This site already has the sample data.")

		# An old session of a deleted sample person ends, with a commit, when the person is made again.
		frappe.db.delete("Sessions", {"user": ("in", [sample_data.LEADER_EMAIL, *sample_data.MEMBERS])})

	def test_it_needs_no_starter_page(self):
		self.prepare()
		with patch.multiple(sample_data, PAGE="no-such-page", TRACT="no-such-page"):
			sample_data.create_sample_data()

		self.check_the_replies()
		sample_data.delete_sample_data()

	def test_it_fills_numbers_once_and_goes_away_again(self):
		self.prepare()
		before = count_rows()

		sample_data.create_sample_data()
		created = count_rows()
		sample_data.create_sample_data()
		self.assertEqual(count_rows(), created)
		self.assertEqual(frappe.session.user, "Administrator")

		answer = numbers.get_numbers(sample_data.LEADER_EMAIL)
		self.assertTrue(answer["scopes"])
		totals = {card["title"]: card["value"] for card in answer["totals"]}
		for title in ("Prayers", "Conversations", "Gospel shared", "Replies"):
			with self.subTest(title=title):
				self.assertNotEqual(totals[title], 0)
		team = numbers.get_numbers(sample_data.LEADER_EMAIL, f"team:{sample_data.TEAM}")
		self.assertEqual([week["count"] for week in team["weeks"]], list(sample_data.WEEKLY["Talked"]))

		self.check_the_walk()
		self.check_the_replies()

		sample_data.delete_sample_data()
		self.assertEqual(count_rows(), before)
		eit_defaults = {"parent": sample_data.LEADER_EMAIL, "defkey": ("like", r"eit\_%")}
		self.assertFalse(frappe.db.exists("DefaultValue", eit_defaults))

	def check_the_walk(self):
		"""The sample street opens on Visits and has a pin on the map of areas."""
		with self.set_user(next(iter(sample_data.MEMBERS))):
			areas = visits.get_my_visits()["areas"]

		self.assertEqual([area["area_name"] for area in areas], [sample_data.AREA])
		self.assertGreaterEqual(areas[0]["assignment"]["on"], today())
		doors = areas[0]["streets"][0]["doors"]
		self.assertEqual((len(doors), sum(door["is_refused"] for door in doors)), (24, 1))
		self.assertTrue(frappe.db.get_value("Eit Area", areas[0]["name"], "location"))

	def check_the_replies(self):
		"""A reply with a first contact is closed as the app closes it, and the paper card waits for somebody.
		A church could take each of them."""
		filters = {"shared_by": ("in", list(sample_data.MEMBERS)), "status": "Contacted"}
		rows = frappe.get_all("Eit Response", filters, ["outcome", "helper", "closed_at", "contacted_at"])
		self.assertEqual(len(rows), 6)
		for row in rows:
			self.assertEqual((row.outcome, row.helper), ("Reached", None))
			self.assertTrue(row.closed_at and row.contacted_at < row.closed_at)

		card = frappe.get_all("Eit Response", {"owner": sample_data.LEADER_EMAIL}, ["status", "helper"])
		self.assertEqual(card, [{"status": "Waiting", "helper": None}])
		people = ("in", [sample_data.LEADER_EMAIL, *sample_data.MEMBERS])
		for name in frappe.get_all("Eit Response", {"owner": people}, pluck="name"):
			check_contact(frappe.get_doc("Eit Response", name).get_contact())

	def test_every_sample_person_is_made_up(self):
		for email in (sample_data.LEADER_EMAIL, *sample_data.MEMBERS):
			self.assertTrue(email.endswith("@example.com"))
