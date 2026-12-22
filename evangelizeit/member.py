# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""A member's own settings, kept as Frappe user defaults. Every key name is here."""

import frappe
from frappe import _
from frappe.cache_manager import clear_defaults_cache
from frappe.utils import cint, getdate

PEOPLE_PER_DAY = "eit_people_per_day"
REMINDER_HOUR = "eit_reminder_hour"
REMINDERS_ON = "eit_reminders_on"
SAFE_MODE = "eit_safe_mode"
NAME_ON_LINKS = "eit_name_on_links"
SHARE_KEY = "eit_share_key"
# The member has been on the Start screen.
STARTED = "eit_started"
# What a church website last said of the member's age, kept when their link to it ends.
AGE = "eit_age"
CONNECT_HIDDEN_UNTIL = "eit_connect_hidden_until"
LAST_DIGEST_ON = "eit_last_digest_on"

ADULT = "adult"
MINOR = "minor"
# While no church says from which age it counts someone as an adult.
DEFAULT_ADULT_AGE = 18


def get_value(user: str, key: str) -> str | None:
	return frappe.defaults.get_user_default(key, user)


def set_value(user: str, key: str, value: str | None) -> None:
	if value is None:
		frappe.defaults.clear_user_default(key, user)
	else:
		frappe.defaults.set_user_default(key, value, user)


def get_number(user: str, key: str, default: int) -> int:
	value = get_value(user, key)
	return default if value in (None, "") else cint(value)


def get_settings(user: str) -> dict:
	"""The settings of the You sheet, with their defaults. The default of the name on links depends on the
	member's age, so sharing.has_name_on_links has it."""
	return {
		"people_per_day": get_number(user, PEOPLE_PER_DAY, 5),
		"reminder_hour": get_number(user, REMINDER_HOUR, 7),
		"reminders_on": bool(get_number(user, REMINDERS_ON, 1)),
		"safe_mode": bool(get_number(user, SAFE_MODE, 0)),
		"has_started": bool(get_number(user, STARTED, 0)),
		"connect_hidden_until": get_value(user, CONNECT_HIDDEN_UNTIL) or None,
	}


def set_settings(
	user: str,
	people_per_day: int | None = None,
	reminder_hour: int | None = None,
	reminders_on: bool | None = None,
	safe_mode: bool | None = None,
	name_on_links: bool | None = None,
	has_started: bool | None = None,
	connect_hidden_until: str | None = None,
) -> None:
	"""Change the settings that are given. An empty connect_hidden_until shows the connect card again."""
	if people_per_day is not None:
		if people_per_day not in (3, 5):
			frappe.throw(_("People a day must be 3 or 5."))
		set_value(user, PEOPLE_PER_DAY, str(people_per_day))

	if reminder_hour is not None:
		if not 0 <= reminder_hour <= 23:
			frappe.throw(_("The reminder hour must be from 0 to 23."))
		set_value(user, REMINDER_HOUR, str(reminder_hour))

	switches = {
		REMINDERS_ON: reminders_on,
		SAFE_MODE: safe_mode,
		NAME_ON_LINKS: name_on_links,
		STARTED: has_started,
	}
	for key, value in switches.items():
		if value is not None:
			set_value(user, key, str(int(value)))

	if connect_hidden_until is not None:
		hidden_until = str(getdate(connect_hidden_until)) if connect_hidden_until else None
		set_value(user, CONNECT_HIDDEN_UNTIL, hidden_until)


def get_share_key(user: str) -> str | None:
	return get_value(user, SHARE_KEY) or None


def ensure_share_key(user: str) -> str:
	"""The member's share key, made when there is none. Two tabs can open the app at once: the second one
	waits here for the first and uses its key.
	"""
	key = get_share_key(user)
	if key:
		return key

	frappe.db.get_value("User", user, "name", for_update=True)
	filters = {"parent": user, "defkey": SHARE_KEY}
	key = frappe.db.get_value("DefaultValue", filters, "defvalue", for_update=True)
	if key:
		# The cached defaults are from before this key.
		clear_defaults_cache(user)
		return key

	# A GET is rolled back unless it asks for a commit.
	frappe.local.flags.commit = True
	return new_share_key(user)


def new_share_key(user: str) -> str:
	"""A new key for the member's personal links. A link with the old key opens with no sharer."""
	key = frappe.generate_hash(length=12)
	set_value(user, SHARE_KEY, key)
	return key


def forget_member(user, method=None) -> None:
	"""User on_trash. Frappe keeps a deleted user's defaults, and a new user with that address would get them."""
	frappe.db.delete("DefaultValue", {"parent": user.name, "defkey": ("like", r"eit\_%")})
	clear_defaults_cache(user.name)
