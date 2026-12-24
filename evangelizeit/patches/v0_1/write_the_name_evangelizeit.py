# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The app is called Evangelizeit now, no longer EvangelizeIT. This writes the new name where a site keeps it
and people see it: the reply board, and the rights and source of the pages that come with the app."""

import frappe

OLD = "EvangelizeIT"
NEW = "Evangelizeit"
BOARD = "Evangelizeit Replies"


def execute():
	rename_board()
	for field in ("rights", "source_note"):
		rename_in_pages(field)


def rename_board():
	"""Before the sync of the boards, which looks for the new name. The names differ only in case, and MariaDB
	takes them for the same, so this compares the name itself."""
	old = frappe.db.get_value("Kanban Board", f"{OLD} Replies", "name")
	if old and old != BOARD:
		# Frappe only renames a standard board in developer mode, and then moves its file.
		frappe.db.set_value(
			"Kanban Board", old, {"name": BOARD, "kanban_board_name": BOARD}, update_modified=False
		)
		frappe.db.set_value("Kanban Board Column", {"parent": old}, "parent", BOARD, update_modified=False)


def rename_in_pages(field: str):
	"""Only the sentence that the app wrote. A church's own words stay."""
	text = f"Written for {OLD}"
	for page in frappe.get_all("Eit Page", {field: ("like", f"{text}%")}, ["name", field]):
		if page[field].startswith(text):
			value = page[field].replace(text, f"Written for {NEW}", 1)
			frappe.db.set_value("Eit Page", page.name, field, value, update_modified=False)
