# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The patches, on data as an older state of the app left it."""

import uuid
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from evangelizeit import connections
from evangelizeit.patches.v0_1 import move_connection_data
from evangelizeit.patches.v0_1 import rename_records_to_evangelizeit as rename_patch
from evangelizeit.patches.v0_1 import write_the_name_evangelizeit as name_patch
from evangelizeit.tests.fake_church_site import FakeChurchSite
from evangelizeit.tests.fake_people import APP, HOOKS, use_fake_people
from evangelizeit.tests.users import LEADER_USER, MEMBER_A, MEMBER_B, SYSTEM_MANAGER_USER, make_test_users

GRACE = "grace.example.org"
# Fields that are gone. Frappe leaves their columns on a site that had them.
OLD_COLUMNS = ("record",)


class TestWriteTheNameEvangelizeit(IntegrationTestCase):
	def test_the_reply_board_gets_the_new_name_and_keeps_its_columns(self):
		columns = frappe.db.count("Kanban Board Column", {"parent": name_patch.BOARD})
		old = "EvangelizeIT Replies"
		frappe.db.set_value("Kanban Board", name_patch.BOARD, {"name": old, "kanban_board_name": old})
		frappe.db.set_value("Kanban Board Column", {"parent": name_patch.BOARD}, "parent", old)

		name_patch.execute()

		board = frappe.get_doc("Kanban Board", name_patch.BOARD)
		self.assertEqual((board.name, board.kanban_board_name), (name_patch.BOARD, name_patch.BOARD))
		self.assertTrue(columns)
		self.assertEqual({row.parent for row in board.columns}, {name_patch.BOARD})
		self.assertEqual(len(board.columns), columns)

	def test_pages_say_the_new_name_and_a_church_keeps_its_own_words(self):
		own = "Our pastor wrote this with EvangelizeIT"
		frappe.db.set_value("Eit Page", "romans-road", "rights", "Written for EvangelizeIT")
		frappe.db.set_value("Eit Page", "romans-road", "source_note", "Written for EvangelizeIT. KJV.")
		frappe.db.set_value("Eit Page", "john-3-16", "source_note", own)

		name_patch.execute()

		self.assertEqual(
			frappe.db.get_value("Eit Page", "romans-road", ["rights", "source_note"]),
			("Written for Evangelizeit", "Written for Evangelizeit. KJV."),
		)
		self.assertEqual(frappe.db.get_value("Eit Page", "john-3-16", "source_note"), own)


class TestRenameRecordsToEvangelizeit(IntegrationTestCase):
	def test_a_site_keeps_its_own_arrangement_under_the_new_name(self):
		make_test_users()
		old, new = rename_patch.OLD, rename_patch.NEW
		cards = sorted(f"{new} {card}" for card in rename_patch.CARDS)
		user = frappe.get_doc("User", SYSTEM_MANAGER_USER)
		user.append("block_modules", {"module": new})
		user.save()
		frappe.get_doc({"doctype": "Custom Workspace", "workspace": new}).insert()
		with patch.object(rename_patch, "OLD", new), patch.object(rename_patch, "NEW", old):
			rename_patch.execute()

		self.assertEqual(get_names("Module Def"), [old])

		for _run in range(2):
			rename_patch.execute()

		for doctype in ("Module Def", "Workspace", "Custom Workspace", "Sidebar"):
			self.assertEqual(get_names(doctype), [new], doctype)
		self.assertEqual(get_names("Number Card"), cards)

		workspace = frappe.get_doc("Workspace", new)
		self.assertEqual((workspace.label, workspace.module), (new, new))
		self.assertEqual(sorted(row.number_card_name for row in workspace.number_cards), cards)
		self.assertEqual(frappe.get_doc("Dock", "evangelizeit").items[0].link_to, new)
		self.assertEqual(frappe.get_doc("DocType", "Eit Page").module, new)
		self.assertEqual([row.module for row in user.reload().block_modules], [new])


def get_names(doctype: str) -> list[str]:
	return sorted(frappe.get_all(doctype, {"name": ("like", f"{rename_patch.NEW}%")}, pluck="name"))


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

	def test_the_address_of_a_reply_gets_a_field_of_its_own(self):
		cases = (("maria@example.com", "maria@example.com"), ("+1 555 0100", None), (None, None))
		names = [add_reply(contact=contact) for contact, _email in cases]
		for _run in range(2):
			move_connection_data.execute()

		for name, (contact, email) in zip(names, cases, strict=True):
			with self.subTest(contact=contact):
				self.assertEqual(frappe.db.get_value("Eit Response", name, "email"), email)

	def test_the_ages_move_to_where_no_login_can_write_them(self):
		"""The word of a link that lasts is newer, and one that is kept already is the newest."""
		make_test_users()
		cases = (
			# The member's own default, the word of the link, the kept word, and the one that counts.
			(MEMBER_A, "minor", None, None, "minor"),
			(MEMBER_B, "adult", "minor", None, "minor"),
			(LEADER_USER, None, "minor", "adult", "adult"),
			(SYSTEM_MANAGER_USER, "17", None, None, None),
		)
		with FakeChurchSite() as church:
			for user, default, linked, _kept, _counts in cases:
				church.link(user, age=linked)
				frappe.defaults.set_user_default("eit_age", default, user)

			connections.forget_church()
			for user, _default, _linked, kept, _counts in cases:
				connections.keep_last(user, kept)

			for _run in range(2):
				move_connection_data.execute()

		for user, *_words, counts in cases:
			with self.subTest(user=user):
				self.assertEqual(connections.keep_last(user, None), counts)

		self.assertFalse(frappe.db.exists("DefaultValue", {"defkey": "eit_age"}))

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
