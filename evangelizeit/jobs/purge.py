# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Removal of friends past their keep date (P1)."""

import frappe
from frappe.utils import today


def remove_expired_friends() -> None:
	"""Daily: delete friends past keep_until for good. No Deleted Document keeps their names."""
	for name in frappe.get_all("Eit Friend", filters={"keep_until": ("<", today())}, pluck="name"):
		frappe.delete_doc("Eit Friend", name, delete_permanently=True, ignore_permissions=True)
