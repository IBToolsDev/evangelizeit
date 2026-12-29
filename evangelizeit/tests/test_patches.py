# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The patches, on data as an older state of the app left it."""

import uuid
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, get_datetime, now_datetime

from evangelizeit import member
from evangelizeit.api import follow_up
from evangelizeit.member import get_person_key
from evangelizeit.patches.v0_1 import fill_reply_email, remove_app_connections
from evangelizeit.patches.v0_1 import rename_records_to_evangelizeit as rename_patch
from evangelizeit.patches.v0_1 import write_the_name_evangelizeit as name_patch
from evangelizeit.tests.users import LEADER_USER, MEMBER_A, SYSTEM_MANAGER_USER, make_test_users

# Only the replies of these tests have it.
WANTS = "trusted\npray\nvisit"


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


class TestFillReplyEmail(IntegrationTestCase):
	def test_the_address_of_a_reply_gets_a_field_of_its_own(self):
		cases = (("maria@example.com", "maria@example.com"), ("+1 555 0100", None), (None, None))
		names = [add_reply(contact=contact) for contact, _email in cases]
		for _run in range(2):
			fill_reply_email.execute()

		for name, (contact, email) in zip(names, cases, strict=True):
			with self.subTest(contact=contact):
				self.assertEqual(frappe.db.get_value("Eit Response", name, "email"), email)


class TestRemoveAppConnections(IntegrationTestCase):
	"""What a site with a connection has left. The column is there, as on such a site."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_test_users()

	def setUp(self):
		# MariaDB commits at each change of a table, so nothing here rolls back.
		self.addCleanup(self.clean_up, frappe.db.has_column("Eit Response", "hand_over"))
		if not frappe.db.has_column("Eit Response", "hand_over"):
			change_table("add column `hand_over` varchar(140)")

	def clean_up(self, had_column: bool) -> None:
		frappe.db.delete("Eit Response", {"wants": WANTS})
		if not had_column:
			change_table("drop column `hand_over`")

		frappe.db.commit()

	def test_every_reply_that_waits_for_a_church_goes_back_to_the_leaders(self):
		long_ago = add_days(now_datetime(), -40)
		contacted = {"contacted_at": long_ago, "closed_at": long_ago, "reminded_at": long_ago}
		back, done = ("Waiting", "Not needed"), ("Closed", "Not needed")
		cases = (
			# hand_over, status, outcome, and the status and the hand_over after it
			("Waiting", "Contacted", "Reached", back),
			("Queued", "Contacted", "Reached", back),
			("Sent", "Contacted", "No reply", back),
			("Failed", "Contacted", "Reached", back),
			("Failed", "Closed", "No reply", back),
			("Failed", "Closed", "Not interested", done),
			("Failed", "Closed", "Wrong contact", done),
			# The church processed it.
			("Sent", "Closed", "Reached", ("Closed", "Sent")),
			# It was always ours.
			("Not needed", "Contacted", "Reached", ("Contacted", "Not needed")),
			("Not needed", "Closed", "No reply", ("Closed", "Not needed")),
		)
		names = [
			add_reply(hand_over=hand_over, status=status, outcome=outcome, result_note="Kind", **contacted)
			for hand_over, status, outcome, _after in cases
		]
		is_open = {"due_at": long_ago, "reminded_at": long_ago}
		open_names = [
			add_reply(hand_over="Waiting", status="Waiting", **is_open),
			add_reply(hand_over="Queued", status="Assigned", helper=MEMBER_A, **is_open),
		]
		blanked = add_reply(hand_over="Sent", status="Contacted", first_name=None, **contacted)

		for _run in range(2):
			remove_app_connections.execute()

		fields = ["status", "hand_over", "closed_at", "outcome", "result_note", "contacted_at"]
		for name, (hand_over, status, outcome, after) in zip(names, cases, strict=True):
			with self.subTest(hand_over=hand_over, status=status, outcome=outcome):
				reply = frappe.db.get_value("Eit Response", name, fields, as_dict=True)
				self.assertEqual((reply.status, reply.hand_over), after)
				self.assertEqual((reply.outcome, reply.result_note), (outcome, "Kind"))
				self.assertEqual(reply.contacted_at, get_datetime(str(long_ago)))
				if after == back:
					self.assertIsNone(reply.closed_at)
				elif hand_over == "Failed":
					# So its details stay for 30 days more.
					self.assertGreater(reply.closed_at, add_days(now_datetime(), -1))

		helpers = [frappe.db.get_value("Eit Response", name, ["status", "helper"]) for name in open_names]
		self.assertEqual(helpers, [("Waiting", None), ("Assigned", MEMBER_A)])
		self.assertEqual(frappe.db.get_value("Eit Response", blanked, "status"), "Contacted")

		with self.set_user(LEADER_USER):
			waiting = [
				reply for reply in follow_up.get_follow_up()["replies"] if reply["status"] == "Waiting"
			]
			self.assertLessEqual({*names[:5], open_names[0]}, {reply["name"] for reply in waiting})
			# The leaders can work it again, also with the same outcome as before.
			follow_up.assign(names[0], get_person_key(LEADER_USER))
			follow_up.close(names[0], "Reached", "Coming on Sunday")
		reply = frappe.db.get_value("Eit Response", names[0], ["status", "result_note"])
		self.assertEqual(reply, ("Contacted", "Coming on Sunday"))

	def test_what_the_connections_kept_is_gone(self):
		table = "Eit Church Site"
		frappe.db.sql_ddl(f"create table if not exists `tab{table}` (name varchar(140) primary key)")
		secret = ("Eit Church Link", "test-link", "facts_token", "secret", 1)
		frappe.db.sql(
			"insert into `__Auth` (doctype, name, fieldname, `password`, encrypted) values (%s, %s, %s, %s, %s)",
			secret,
		)
		for parent, key in (
			("eit_church_ages", MEMBER_A),
			(MEMBER_A, "eit_age"),
			(MEMBER_A, "eit_connect_hidden_until"),
			(MEMBER_A, member.SAFE_MODE),
		):
			frappe.defaults.set_default(key, "1", parent)
		for field in ("connect_people", "people_app", "hand_over_at_once"):
			frappe.db.sql(
				"insert into tabSingles (doctype, field, value) values ('Eit Settings', %s, '1')", field
			)
		hours = frappe.db.get_single_value("Eit Settings", "first_contact_hours")

		for _run in range(2):
			remove_app_connections.execute()

		self.assertFalse(frappe.db.sql(f"show tables like 'tab{table}%%'"))
		self.assertFalse(frappe.db.sql("select 1 from `__Auth` where doctype = %s", secret[0]))
		self.assertFalse(frappe.db.exists("DefaultValue", {"parent": "eit_church_ages"}))
		kept = frappe.get_all(
			"DefaultValue", {"parent": MEMBER_A, "defkey": ("like", "eit_%")}, pluck="defkey"
		)
		self.assertIn(member.SAFE_MODE, kept)
		self.assertFalse({"eit_age", "eit_connect_hidden_until"} & {*kept})
		settings = frappe.db.get_singles_dict("Eit Settings")
		self.assertFalse({*settings} & {*remove_app_connections.SETTINGS_FIELDS})
		self.assertEqual(frappe.db.get_single_value("Eit Settings", "first_contact_hours"), hours)
		member.set_value(MEMBER_A, member.SAFE_MODE, None)

	def test_a_site_that_never_had_a_connection_stays_as_it_is(self):
		if frappe.db.has_column("Eit Response", "hand_over"):
			change_table("drop column `hand_over`")
		self.addCleanup(change_table, "add column if not exists `hand_over` varchar(140)")
		name = add_reply(status="Contacted", outcome="Reached", closed_at=now_datetime())
		before = frappe.get_all("Eit Response", {"name": name}, ["*"])

		remove_app_connections.execute()

		self.assertEqual(frappe.get_all("Eit Response", {"name": name}, ["*"]), before)


def change_table(change: str) -> None:
	frappe.db.sql_ddl(f"alter table `tabEit Response` {change}")
	frappe.clear_cache(doctype="Eit Response")


def add_reply(**given) -> str:
	"""A row as it was, also with a column that the doctype no longer has."""
	reply = frappe.qb.DocType("Eit Response")
	values = {"name": str(uuid.uuid4()), "first_name": "Maria", "wants": WANTS}
	values |= {"creation": now_datetime(), "modified": now_datetime()} | given
	frappe.qb.into(reply).columns(*values).insert(*values.values()).run()
	return values["name"]
