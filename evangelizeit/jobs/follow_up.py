# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Follow-up reminders and the blanking of closed replies.

An email or a push holds counts only, never a name: a System Manager can read the Email Queue, and a push
goes through Apple and Google.
"""

from collections import defaultdict
from datetime import datetime, timedelta
from functools import partial

import frappe
from frappe import N_, _
from frappe.utils import add_days, escape_html, get_url, now_datetime
from frappe.utils.user import get_users_with_role

from evangelizeit import connections
from evangelizeit.evangelizeit.doctype.eit_response.eit_response import (
	CLOSED,
	FAILED,
	OPEN_STATUSES,
	QUEUED,
	SENT,
	WITHDRAWING,
	has_reply,
)
from evangelizeit.roles import LEADER, SYSTEM_MANAGER

DOCTYPE = "Eit Response"
KEEP_DAYS = 30
# These wait for the job or for a person, however long that takes.
UNFINISHED = (QUEUED, FAILED, WITHDRAWING)
# How long after its due time a first contact counts as overdue, and how long a reply may wait for a taker.
OVERDUE_AFTER = timedelta(hours=1)
UNASSIGNED_AFTER = timedelta(hours=24)

# Each kind of reminder, the last to come first, with its words for one reply and for more.
OVERDUE = "overdue"
UNASSIGNED = "unassigned"
ASSIGNED = "assigned"
NOT_SENT = "not sent"
LINES = {
	OVERDUE: (N_("1 first contact is overdue."), N_("{0} first contacts are overdue.")),
	UNASSIGNED: (
		N_("1 friend has waited over a day for someone to contact them."),
		N_("{0} friends have waited over a day for someone to contact them."),
	),
	ASSIGNED: (N_("1 friend waits for your first contact."), N_("{0} friends wait for your first contact.")),
	NOT_SENT: (
		N_("1 reply is not in the church's records yet."),
		N_("{0} replies are not in the church's records yet."),
	),
}


def send_follow_up_reminders() -> None:
	"""Hourly: one email to each person with something new to do. reminded_at is saved with the emails."""
	now = now_datetime()
	counts = defaultdict(lambda: defaultdict(int))
	reminded = []
	assignees = set()
	replies = frappe.get_all(
		DOCTYPE,
		or_filters={"status": ("in", OPEN_STATUSES), "hand_over": FAILED},
		fields=["name", "status", "church", "helper", "creation", "due_at", "closed_at", "reminded_at"],
	)
	leaders = get_leaders({reply.church for reply in replies})
	for reply in replies:
		kind = get_due_reminder(reply, now)
		if not kind:
			continue

		reminded.append(reply.name)
		users = {reply.helper} if reply.helper else set()
		assignees |= users
		if kind != ASSIGNED:
			users = users.union(leaders[reply.church])

		for user in users:
			counts[user][kind] += 1

	for user, user_counts in counts.items():
		try:
			send_reminder(user, user_counts, user in assignees)
		except frappe.OutgoingEmailError:
			# The site has no outgoing Email Account yet, so no reminder can go to anyone.
			return

	if reminded:
		# The hand-over job holds the reply at which the church app hangs: that one is due again in an hour. A
		# friend can have taken a reply back meanwhile, and a withdrawal counts its own reminders.
		filters = {"name": ("in", reminded), "hand_over": ("!=", WITHDRAWING)}
		free = frappe.db.get_values(DOCTYPE, filters, for_update=True, skip_locked=True, pluck=True)
		frappe.db.set_value(DOCTYPE, {"name": ("in", free)}, "reminded_at", now, update_modified=False)


def get_due_reminder(reply, now: datetime) -> str | None:
	"""The latest reminder whose time has come and that has not gone out: reminded_at is empty or older."""
	if reply.status not in OPEN_STATUSES:
		# It failed. The job empties reminded_at each time (jobs/hand_over.py), and a reminder from before the
		# close was about the first contact.
		return None if reply.reminded_at and reply.reminded_at > reply.closed_at else NOT_SENT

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


def get_leaders(churches: set[str | None]) -> dict[str | None, list[str]]:
	"""The leaders of each church who can sign in. The System Managers for one that has none."""
	leads = {user: connections.get_leader_churches(user) for user in get_users_with_role(LEADER)}
	managers = get_users_with_role(SYSTEM_MANAGER)
	return {
		church: [user for user, own in leads.items() if has_reply(own, home)] or managers
		for church, home in connections.get_home_churches(churches).items()
	}


def send_reminder(user: str, counts: dict[str, int], is_assignee: bool) -> None:
	"""One email. An assignee with a connected church app also gets a push with the same counts."""
	account = frappe.db.get_value("User", user, ("enabled", "email", "language"), as_dict=True)
	if not account or not account.enabled:
		return

	lines = []
	for kind, (one, more) in LINES.items():
		if count := counts.get(kind):
			lines.append(_(one, account.language) if count == 1 else _(more, account.language).format(count))

	subject = _("Friends are waiting to hear from you", account.language)
	url = get_url("/evangelize" if is_assignee else "/evangelize/follow-up")
	send_notice(account, subject, lines, url)
	if is_assignee:
		connections.send_push(user, subject, " ".join(lines), url)


def send_notice(account, subject: str, lines: list[str], url: str) -> None:
	message = "".join(f"<p>{escape_html(line)}</p>" for line in lines)
	message += f'<p><a href="{url}">{_("Open Evangelizeit", account.language)}</a></p>'
	frappe.sendmail(recipients=[account.email], subject=subject, message=message, add_unsubscribe_link=0)


def blank_closed_replies() -> None:
	"""Daily: a reply keeps the friend's details for 30 days after its church got them, or after it closed here."""
	# Imported here: evangelizeit.jobs.hand_over imports this module.
	from evangelizeit.jobs.hand_over import work_on

	cutoff = add_days(now_datetime(), -KEEP_DAYS)
	for name in frappe.get_all(
		DOCTYPE,
		filters={"first_name": ("is", "set"), "hand_over": ("not in", UNFINISHED)},
		or_filters={"handed_over_at": ("<", cutoff), "closed_at": ("<", cutoff)},
		pluck="name",
	):
		work_on(name, partial(blank_old, cutoff=cutoff))


def blank_old(reply, cutoff: datetime) -> None:
	# Another job or a leader can have changed the reply since the list was made.
	kept_from = reply.handed_over_at if reply.hand_over == SENT else reply.closed_at
	if reply.is_blank or reply.hand_over in UNFINISHED or not kept_from or kept_from >= cutoff:
		return

	reply.blank(keep_wants=True)
	reply.status = CLOSED
	reply.save(ignore_permissions=True)
