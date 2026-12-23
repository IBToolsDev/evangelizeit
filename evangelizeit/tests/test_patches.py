# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

import frappe
from frappe.tests import IntegrationTestCase

from evangelizeit.patches.v0_1 import write_the_name_evangelizeit as name_patch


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
