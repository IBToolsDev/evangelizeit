# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The member's daily digest email (P1): counts only, never a name, because a System Manager can read the
Email Queue and a push goes through Apple and Google."""

from datetime import date

import frappe
from frappe import _
from frappe.query_builder.functions import Count, Sum
from frappe.utils import add_days, cint, escape_html, get_url, getdate, now_datetime
from pypika.terms import Case

from evangelizeit import connections, member

# The member sees the Keep prompt in the app this many days before a friend leaves the list.
KEEP_PROMPT_DAYS = 7


def send_member_digests() -> None:
	"""Hourly: one digest a day at each member's reminder hour (site time zone), when something is due."""
	now = now_datetime()
	today = now.date()
	for counts in get_due_counts(today):
		user = counts.owner
		if not is_digest_time(user, now.hour, today):
			continue

		account = frappe.db.get_value("User", user, ("enabled", "email", "language"), as_dict=True)
		if not account or not account.enabled:
			continue

		lines = get_digest_lines(user, counts, account.language)
		if not lines:
			continue

		try:
			send_digest(account.email, lines, account.language)
		except frappe.OutgoingEmailError:
			# The site has no outgoing Email Account yet, so no digest can go to anyone.
			return

		member.set_value(user, member.LAST_DIGEST_ON, str(today))
		# Only a connected church app sends a push. It says the same counts.
		connections.send_push(
			user, _("Your prayer reminder", account.language), " ".join(lines), get_app_url()
		)


def get_due_counts(today: date) -> list[dict]:
	"""For each member with a list on the server: the counts that a digest can tell, with no names."""
	friend = frappe.qb.DocType("Eit Friend")
	prayer = friend.on_prayer_list == 1
	rows = (
		frappe.qb.from_(friend)
		.select(
			friend.owner,
			Count(friend.name).as_("friends"),
			Sum(Case().when(prayer, 1).else_(0)).as_("praying"),
			Sum(Case().when(prayer & (friend.last_prayed_on == today), 1).else_(0)).as_("prayed"),
			Sum(Case().when(friend.next_on <= today, 1).else_(0)).as_("steps"),
			Sum(Case().when(friend.keep_until <= add_days(today, KEEP_PROMPT_DAYS), 1).else_(0)).as_(
				"leaving"
			),
		)
		.groupby(friend.owner)
	)
	return rows.run(as_dict=True)


def is_digest_time(user: str, hour: int, today: date) -> bool:
	"""True at the member's reminder hour, once a day, while reminders are on."""
	settings = member.get_settings(user)
	if not settings["reminders_on"] or settings["reminder_hour"] != hour:
		return False

	last = member.get_value(user, member.LAST_DIGEST_ON)
	return not last or getdate(last) < today


def get_digest_lines(user: str, counts: dict, lang: str | None) -> list[str]:
	people_per_day = member.get_settings(user)["people_per_day"]
	waiting = max(min(people_per_day, cint(counts.praying)) - cint(counts.prayed), 0)
	steps = cint(counts.steps)
	leaving = cint(counts.leaving)

	lines = []
	if waiting:
		lines.append(
			_("1 person waits for your prayer today.", lang)
			if waiting == 1
			else _("{0} people wait for your prayer today.", lang).format(waiting)
		)
	if steps:
		lines.append(
			_("1 next step is due.", lang) if steps == 1 else _("{0} next steps are due.", lang).format(steps)
		)
	if leaving:
		lines.append(
			_("1 person leaves your list soon. Keep them or let them go.", lang)
			if leaving == 1
			else _("{0} people leave your list soon. Keep them or let them go.", lang).format(leaving)
		)
	return lines


def send_digest(email: str, lines: list[str], lang: str | None) -> None:
	message = "".join(f"<p>{escape_html(line)}</p>" for line in lines)
	message += f'<p><a href="{get_app_url()}">{_("Open EvangelizeIT", lang)}</a></p>'
	message += (
		f"<p>{_('To stop these emails, turn off Prayer reminder in the app, under your name.', lang)}</p>"
	)
	frappe.sendmail(
		recipients=[email], subject=_("Your prayer reminder", lang), message=message, add_unsubscribe_link=0
	)


def get_app_url() -> str:
	return get_url("/evangelize")
