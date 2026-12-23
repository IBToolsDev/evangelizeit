# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The boot of the member app at /evangelize: one GET with everything the app needs to start.

It holds nothing private, so the phone may keep a copy for a start with no signal. Every value is plain
JSON. The keys are a contract with frontend/src/data/boot.ts.
"""

import frappe
from frappe.locale import get_date_format, get_first_day_of_the_week, get_time_format
from frappe.translate import get_translations_from_apps, get_user_translations
from frappe.utils import get_fullname, get_system_timezone
from frappe.utils.jinja_globals import is_rtl

from evangelizeit import member, sharing
from evangelizeit.connection_states import get_connection_states
from evangelizeit.connections import get_adult_age, get_age_status, get_member_church, get_palette_style
from evangelizeit.roles import SYSTEM_MANAGER, is_leader, is_page_editor


@frappe.whitelist(allow_guest=True, methods=["GET"])
def get_boot() -> dict:
	"""The boot for the signed-in user. A guest gets {"user": None} and goes to the login page."""
	user = frappe.session.user
	if user == "Guest":
		return {"user": None}

	lang = frappe.local.lang or "en"
	return {
		"user": get_user(user),
		"csrf_token": frappe.sessions.get_csrf_token(),
		"is_leader": is_leader(user),
		"is_page_editor": is_page_editor(user),
		"is_system_manager": SYSTEM_MANAGER in frappe.get_roles(user),
		"settings": get_settings(),
		"member": get_member(user),
		"connections": get_connection_states(),
		"palette_style": get_palette_style(),
		"lang": lang,
		"rtl": is_rtl(),
		"translations": get_app_translations(lang) if lang != "en" else {},
		"verse_translation": get_verse_translation(),
		"date_format": get_date_format(),
		"time_format": get_time_format(),
		"first_day_of_the_week": get_first_day_of_the_week(),
		"time_zone": frappe.get_cached_value("User", user, "time_zone") or get_system_timezone(),
		"site_name": frappe.local.site,
	}


def get_user(user: str) -> dict:
	values = frappe.get_cached_value("User", user, ("first_name", "user_image"), as_dict=True)
	return {
		"name": user,
		"key": member.get_person_key(user),
		"first_name": values.first_name,
		"full_name": get_fullname(user),
		"image": values.user_image,
	}


def get_settings() -> dict:
	settings = frappe.get_cached_doc("Eit Settings")
	return {
		"ministry_name": settings.ministry_name or "",
		"first_contact_hours": settings.first_contact_hours,
		"keep_friend_days": settings.keep_friend_days,
		"safe_mode_for_everyone": bool(settings.safe_mode_for_everyone),
		"default_page": settings.default_page or "",
		"document_sharing": not frappe.db.get_single_value("System Settings", "disable_document_sharing"),
	}


def get_member(user: str) -> dict:
	"""The member's own settings, the share key and the age. The first boot makes the share key."""
	return {
		**member.get_settings(user),
		"name_on_links": sharing.has_name_on_links(user),
		"share_key": member.ensure_share_key(user),
		"age": get_age_status(user),
		"adult_age": get_adult_age(get_member_church(user)),
	}


def get_app_translations(lang: str) -> dict[str, str]:
	"""The app's own messages and the site's Translation records: the app shows no other app's words."""
	return {**get_translations_from_apps(lang, ["evangelizeit"]), **get_user_translations(lang)}


def get_verse_translation() -> str:
	"""WEB in the United Kingdom, where the KJV is under Crown letters patent; else the KJV."""
	return "WEB" if frappe.db.get_single_value("System Settings", "country") == "United Kingdom" else "KJV"
