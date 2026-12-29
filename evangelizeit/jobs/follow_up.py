# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Follow-up reminders and the blanking of closed replies.

An email holds counts only, never a name: a System Manager can read the Email Queue.
"""

from collections import defaultdict
from collections.abc import Callable
from datetime import datetime, timedelta
from functools import partial

import frappe
from frappe import N_, _
from frappe.utils import add_days, escape_html, get_url, now_datetime
from frappe.utils.user import get_users_with_role
from rq.timeouts import JobTimeoutException

from evangelizeit.evangelizeit.doctype.eit_response.eit_response import CLOSED, OPEN_STATUSES
from evangelizeit.faults import log_fault
from evangelizeit.roles import LEADER, SYSTEM_MANAGER

DOCTYPE = "Eit Response"
KEEP_DAYS = 30
# How long after its due time a first contact counts as overdue, and how long a reply may wait for a taker.
OVERDUE_AFTER = timedelta(hours=1)
UNASSIGNED_AFTER = timedelta(hours=24)

# Each kind of reminder, the last to come first, with its words for one reply and for more.
OVERDUE = "overdue"
UNASSIGNED = "unassigned"
ASSIGNED = "assigned"
LINES = {
	OVERDUE: (N_("1 first contact is overdue."), N_("{0} first contacts are overdue.")),
	UNASSIGNED: (
		N_("1 friend has waited over a day for someone to contact them."),
		N_("{0} friends have waited over a day for someone to contact them."),
	),
	ASSIGNED: (N_("1 friend waits for your first contact."), N_("{0} friends wait for your first contact.")),
}


def send_follow_up_reminders() -> None:
	"""Hourly: one email to each person with something new to do. reminded_at is saved with the emails."""
	now = now_datetime()
	counts = defaultdict(lambda: defaultdict(int))
	reminded = []
	assignees = set()
	replies = frappe.get_all(
		DOCTYPE,
		filters={"status": ("in", OPEN_STATUSES)},
		fields=["name", "helper", "creation", "due_at", "reminded_at"],
	)
	leaders = get_leaders()
	for reply in replies:
		kind = get_due_reminder(reply, now)
		if not kind:
			continue

		reminded.append(reply.name)
		users = {reply.helper} if reply.helper else set()
		assignees |= users
		if kind != ASSIGNED:
			users = users.union(leaders)

		for user in users:
			counts[user][kind] += 1

	for user, user_counts in counts.items():
		try:
			send_reminder(user, user_counts, user in assignees)
		except frappe.OutgoingEmailError:
			# The site has no outgoing Email Account yet, so no reminder can go to anyone.
			return

	if reminded:
		frappe.db.set_value(DOCTYPE, {"name": ("in", reminded)}, "reminded_at", now, update_modified=False)


def get_due_reminder(reply, now: datetime) -> str | None:
	"""The latest reminder whose time has come and that has not gone out: reminded_at is empty or older."""
	times = []
	if reply.due_at:
		times.append((OVERDUE, reply.due_at + OVERDUE_AFTER))
	if reply.helper:
		# assign empties reminded_at, so a new assignee always hears once.
		times.append((ASSIGNED, reply.creation))
	else:
		times.append((UNASSIGNED, reply.creation + UNASSIGNED_AFTER))

	for kind, time in times:
		if time <= now and (not reply.reminded_at or reply.reminded_at < time):
			return kind

	return None


def get_leaders() -> list[str]:
	"""The leaders who can sign in. The System Managers when there are none."""
	return get_users_with_role(LEADER) or get_users_with_role(SYSTEM_MANAGER)


def send_reminder(user: str, counts: dict[str, int], is_assignee: bool) -> None:
	"""One email with counts."""
	account = frappe.db.get_value("User", user, ("enabled", "email", "language"), as_dict=True)
	if not account or not account.enabled:
		return

	lines = []
	for kind, (one, more) in LINES.items():
		if count := counts.get(kind):
			lines.append(_(one, account.language) if count == 1 else _(more, account.language).format(count))

	subject = _("Friends are waiting to hear from you", account.language)
	url = get_url("/evangelize" if is_assignee else "/evangelize/follow-up")
	message = "".join(f"<p>{escape_html(line)}</p>" for line in lines)
	message += f'<p><a href="{url}">{_("Open Evangelizeit", account.language)}</a></p>'
	frappe.sendmail(recipients=[account.email], subject=subject, message=message, add_unsubscribe_link=0)


def blank_closed_replies() -> None:
	"""Daily: a reply keeps the friend's details for 30 days after it closed."""
	cutoff = add_days(now_datetime(), -KEEP_DAYS)
	closed = {"first_name": ("is", "set"), "closed_at": ("<", cutoff)}
	for name in frappe.get_all(DOCTYPE, closed, pluck="name"):
		work_on(name, partial(blank_old, cutoff=cutoff))


def blank_old(reply, cutoff: datetime) -> None:
	# Another job or a leader can have changed the reply since the list was made.
	if reply.is_blank or not reply.closed_at or reply.closed_at >= cutoff:
		return

	reply.blank(keep_wants=True)
	reply.status = CLOSED
	reply.save(ignore_permissions=True)


def delete_late_additions() -> None:
	"""Daily: somebody can add a comment or an email to a reply in the moment when its text goes, or later with
	a form that was open."""
	just_blanked = {"first_name": ("is", "not set"), "modified": (">", now_datetime() - timedelta(days=2))}
	for name in frappe.get_all(DOCTYPE, just_blanked, pluck="name"):
		work_on(name, lambda reply: reply.blank(keep_wants=True))


def work_on(name: str, step: Callable) -> None:
	"""Run one step on a reply, with its row locked until the commit. A fault of one reply stops no other."""
	try:
		frappe.db.commit()  # The transaction of the list goes on showing other tables as they were then.
		step(frappe.get_doc(DOCTYPE, name, for_update=True))
		frappe.db.commit()
	except Exception as error:
		is_out_of_time = isinstance(error, JobTimeoutException)
		if is_out_of_time:
			frappe.db.close()  # After a limit in the middle of a query, this connection takes no other.

		frappe.db.rollback()
		log_fault(f"{DOCTYPE} {name}", error)
		if is_out_of_time:
			# RQ raises it once: a job that catches it runs on with no limit. Its frames hold the reply, and
			# Frappe logs what they hold on a developer site.
			raise error.with_traceback(None) from None
