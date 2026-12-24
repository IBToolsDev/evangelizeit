# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The module, the workspace, the sidebar and the number cards are called Evangelizeit too. This renames them
before the sync brings the new names, so that a site keeps its own arrangement of them."""

import frappe
from frappe.model.rename_doc import rename_doc

from evangelizeit.patches.v0_1.write_the_name_evangelizeit import NEW, OLD

CARDS = ("Conversations", "Doors knocked", "Gospel shared", "Prayers", "Replies", "Tracts given")


def execute() -> None:
	# A Custom Workspace carries the name of its workspace.
	for doctype in ("Module Def", "Workspace", "Custom Workspace", "Sidebar"):
		rename(doctype, OLD, NEW)
	for card in CARDS:
		rename("Number Card", f"{OLD} {card}", f"{NEW} {card}")

	# The modules that are hidden from a user stand there as plain text.
	frappe.db.set_value("Block Module", {"module": OLD}, "module", NEW, update_modified=False)


def rename(doctype: str, old: str, new: str) -> None:
	"""MariaDB takes both names for the same, so this compares the names in Python. A database that tells them
	apart has a new module already, because Frappe registers the modules before the patches."""
	names = frappe.get_all(doctype, {"name": ("in", (old, new))}, pluck="name")
	if old in names:
		rename_doc(
			doctype, old, new, merge=new in names, validate=False, show_alert=False, rebuild_search=False
		)
