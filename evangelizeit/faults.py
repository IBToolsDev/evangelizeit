# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Faults that go into the Error Log without the words of a friend."""

import traceback

import frappe


def log_fault(title: str, error: Exception) -> None:
	"""One Error Log an hour with the class and the place. frappe.log_error would add the form that a guest sent."""
	method = f"{title}: {type(error).__name__}"
	if frappe.cache.get_value(f"eit_fault:{method}"):
		return

	frappe.cache.set_value(f"eit_fault:{method}", 1, expires_in_sec=3600)
	place = "".join(traceback.format_tb(error.__traceback__))
	frappe.get_doc({"doctype": "Error Log", "method": method, "error": place}).deferred_insert()
