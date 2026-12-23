# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The patches, on data as an older state of the app left it."""

import uuid

import frappe
from frappe.tests import IntegrationTestCase

from evangelizeit.patches.v0_1 import move_connection_data
from evangelizeit.tests.fake_people import APP, HOOKS, use_fake_people

GRACE = "grace.example.org"
# Fields that are gone. Frappe leaves their columns on a site that had them.
OLD_COLUMNS = ("record",)


class TestMoveConnectionData(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		for column in OLD_COLUMNS:
			if not frappe.db.has_column("Eit Response", column):
				change_table(f"add column `{column}` varchar(140)")
				cls.addClassCleanup(change_table, f"drop column `{column}`")

	def setUp(self):
		frappe.db.delete("Eit Response")

	def test_the_yes_goes_to_the_party_that_had_it(self):
		"""One switch was the yes for the app here, or on a site without one for the church websites."""
		no_app = {"ibt_people_provider": []}
		for hooks, was_on, expected in (
			(HOOKS, 1, (1, APP, 0)),
			(no_app, 1, (0, None, 1)),
			(HOOKS, 0, (0, None, 0)),
		):
			with self.subTest(hooks=hooks, was_on=was_on), use_fake_people(hooks):
				old = {"connect_people": was_on, "people_app": None, "connect_church_sites": 0}
				frappe.db.set_single_value("Eit Settings", old)
				for _run in range(2):
					move_connection_data.execute()

				new = frappe.db.get_singles_dict("Eit Settings", cast=True)
				self.assertEqual(
					(new.connect_people, new.people_app or None, new.connect_church_sites), expected
				)

	def test_a_reply_names_who_has_it(self):
		queued = "2026-12-20 10:00:00"
		cases = (
			("Sent", f"{GRACE}/CHR-01", f"{GRACE}/CONN-00001", queued, GRACE),
			("Withdrawn", f"{GRACE}/CHR-01", f"{GRACE}/CONN-00002", queued, GRACE),
			("Sent", "CHR-01", "CONN-00001", queued, APP),
			("Queued", f"{GRACE}/CHR-01", None, queued, GRACE),
			("Failed", f"{GRACE}/CHR-01", None, queued, GRACE),
			("Withdrawing", f"{GRACE}/CHR-01", None, queued, GRACE),
			("Failed", f"{GRACE}/CHR-01", None, None, None),
			("Queued", "CHR-01", None, queued, None),
			("Waiting", f"{GRACE}/CHR-01", None, None, None),
		)
		names = [
			add_reply(hand_over=hand_over, church=church, record=record, queued_at=queued_at)
			for hand_over, church, record, queued_at, _record_app in cases
		]
		with use_fake_people():
			for _run in range(2):
				move_connection_data.execute()

		for name, (hand_over, church, record, _queued_at, record_app) in zip(names, cases, strict=True):
			with self.subTest(hand_over=hand_over, church=church, record=record):
				found = frappe.db.get_value("Eit Response", name, ["hand_over", "record_app"])
				self.assertEqual(found, (hand_over, record_app))

	def test_a_withdrawal_that_nobody_can_get_is_over(self):
		name = add_reply(hand_over="Withdrawing", church="CHR-01", record=None, queued_at="2026-12-20")
		move_connection_data.execute()
		self.assertEqual(frappe.db.get_value("Eit Response", name, "hand_over"), "Withdrawn")


def change_table(change: str) -> None:
	frappe.db.sql_ddl(f"alter table `tabEit Response` {change}")
	frappe.clear_cache(doctype="Eit Response")


def add_reply(**values) -> str:
	"""A row as it was, with a column that the doctype no longer has."""
	reply = frappe.qb.DocType("Eit Response")
	values["name"] = str(uuid.uuid4())
	frappe.qb.into(reply).columns(*values).insert(*values.values()).run()
	return values["name"]
