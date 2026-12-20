# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The signed-in member's own settings (the You sheet and the Start screen)."""

import frappe

from evangelizeit import member
from evangelizeit.api.boot import get_member


@frappe.whitelist(methods=["POST"])
def set_settings(
	people_per_day: int | None = None,
	reminder_hour: int | None = None,
	reminders_on: bool | None = None,
	safe_mode: bool | None = None,
	name_on_links: bool | None = None,
	connect_hidden_until: str | None = None,
) -> dict:
	"""Change the member's own settings. Leave out a setting to keep it; returns the boot's member."""
	user = frappe.session.user
	member.set_settings(
		user,
		people_per_day=people_per_day,
		reminder_hour=reminder_hour,
		reminders_on=reminders_on,
		safe_mode=safe_mode,
		name_on_links=name_on_links,
		connect_hidden_until=connect_hidden_until,
	)
	return get_member(user)


@frappe.whitelist(methods=["POST"])
def set_age(is_adult: bool) -> dict:
	"""The member's answer to "Are you 18 or older?"; returns the boot's member."""
	user = frappe.session.user
	member.set_age_answer(user, is_adult)
	return get_member(user)


@frappe.whitelist(methods=["POST"])
def new_share_key() -> str:
	"""A new key for the member's personal links. A link with the old key opens with no sharer."""
	return member.new_share_key(frappe.session.user)


@frappe.whitelist(methods=["POST"])
def sign_out_other_devices() -> None:
	"""Sign the member out everywhere except here, for example on a lost phone."""
	frappe.sessions.clear_sessions(user=frappe.session.user, keep_current=True, force=True)
