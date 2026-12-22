# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Numbers for leaders: the totals of the last 8 full weeks, in the app and on the desk (evangelizeit.numbers)."""

import frappe

from evangelizeit import numbers
from evangelizeit.roles import LEADER, SYSTEM_MANAGER


@frappe.whitelist(methods=["GET"])
def get_numbers(scope: str = "") -> dict:
	"""The Numbers screen: "" (all that the leader sees), "church:<id>" or "team:<User Group>"."""
	frappe.only_for((LEADER, SYSTEM_MANAGER))
	return numbers.get_numbers(frappe.session.user, scope)


@frappe.whitelist(methods=["GET", "POST"])
def get_desk_total(filters: str | dict | None = None) -> int | str:
	"""A desk number card. Its filters_json names the total. The desk asks with a POST."""
	frappe.only_for((LEADER, SYSTEM_MANAGER))
	return numbers.get_total(frappe.session.user, frappe.parse_json(filters or {}).get("total") or "")
