# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Removal of friends past their keep date, and of old downloads of personal data."""

import frappe
from frappe.utils import add_days, now_datetime, today


def remove_expired_friends() -> None:
	"""Daily: delete friends past keep_until for good. No Deleted Document keeps their names."""
	for name in frappe.get_all("Eit Friend", filters={"keep_until": ("<", today())}, pluck="name"):
		frappe.delete_doc("Eit Friend", name, delete_permanently=True, ignore_permissions=True)


def delete_old_downloads() -> None:
	"""Daily: Frappe never deletes the file of "Download my data". It holds the list of a member and their own
	replies, also one that was taken back since then."""
	old = {"creation": ("<", add_days(now_datetime(), -30))}
	for name in frappe.get_all("Personal Data Download Request", old, pluck="name"):
		frappe.delete_doc("Personal Data Download Request", name, force=True, delete_permanently=True)
