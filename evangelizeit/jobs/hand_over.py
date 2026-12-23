# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The hand-over of replies to their church, and what comes after it: the check and the withdrawal.

The job runs as Administrator with no arguments. It works on one reply at a time under the lock of its row,
and commits after each one, so a run that stops halfway loses nothing. Only evangelizeit.connections knows
whether a church is on this site or on another one.
"""

from collections import defaultdict
from collections.abc import Callable
from datetime import datetime, timedelta
from functools import partial

import frappe
from frappe import _
from frappe.utils import escape_html, now_datetime, strip_html

from evangelizeit import connections
from evangelizeit.church_sites import errors
from evangelizeit.evangelizeit.doctype.eit_response.eit_response import (
	CLOSED,
	CONTACTED,
	FAILED,
	NOT_NEEDED,
	QUEUED,
	SENT,
	WITHDRAWING,
	WITHDRAWN,
)
from evangelizeit.jobs.follow_up import get_leaders, send_notice

DOCTYPE = "Eit Response"
# The most replies of each kind in one run.
LIMIT = 100
SAVEPOINT = "eit_hand_over"
# How long a church may stay silent, or leave a reply waiting, before the hand-over counts as failed.
SILENT_FOR = timedelta(hours=24)
# How long the app tries to send a withdrawal alone. After that, leaders tell the church and it tries daily.
WITHDRAWS_ALONE_FOR = timedelta(days=7)
TRY_AGAIN_AFTER = timedelta(days=1)


def run() -> None:
	"""Every 5 minutes: send withdrawals, hand over Queued replies, and check the replies that went."""
	for name in get_withdrawals():
		work_on(name, send_withdrawal)

	for name in get_names({"hand_over": QUEUED}):
		work_on(name, hand_over)

	check_records()


def get_names(filters: dict, or_filters: dict | None = None) -> list[str]:
	"""The replies that nobody touched for the longest time first, so one silent church never blocks the others."""
	return frappe.get_all(
		DOCTYPE, filters, or_filters=or_filters, pluck="name", order_by="modified asc", limit=LIMIT
	)


def get_withdrawals() -> list[str]:
	"""Every waiting withdrawal, but only once a day after its leaders got a ToDo (reminded_at)."""
	return frappe.get_all(
		DOCTYPE,
		{"hand_over": WITHDRAWING},
		or_filters=[["reminded_at", "is", "not set"], ["reminded_at", "<", now_datetime() - TRY_AGAIN_AFTER]],
		pluck="name",
		order_by="modified asc",
		limit=LIMIT,
	)


def work_on(name: str, step: Callable) -> None:
	"""Run one step on a reply, with its row locked until the commit. A fault of one reply stops no other."""
	try:
		step(frappe.get_doc(DOCTYPE, name, for_update=True))
	except Exception as error:
		frappe.db.rollback()
		log(name, type(error).__name__)

	frappe.db.commit()


def call_church(call: Callable, *args):
	"""Call the connection layer. After an error, nothing that the call wrote on this site stays."""
	frappe.db.savepoint(SAVEPOINT)
	try:
		return call(*args)
	except Exception:
		frappe.db.rollback(save_point=SAVEPOINT)
		raise


def hand_over(reply) -> None:
	# Another run or a withdrawal can have changed the reply since the list was made.
	if reply.hand_over != QUEUED:
		return

	is_first_try = not reply.record_app
	try:
		recipient = reply.record_app or connections.get_recipient(reply.church)
		if is_first_try and connections.is_church_site(recipient):
			# A church website can keep the reply while its answer gets lost, so its name goes first.
			reply.db_set("record_app", recipient, update_modified=False, commit=True)
			reply = frappe.get_doc(DOCTYPE, reply.name, for_update=True)
			if reply.hand_over != QUEUED:
				return

		call_church(connections.send_contact, reply.get_contact(), recipient)
	except connections.NotHere:
		# No yes now, or one for another party than the one that may have the reply. Our own people follow up.
		reply.update({"hand_over": NOT_NEEDED, "hand_over_error": None})
	except connections.NoAnswer as error:
		app = connections.get_people_state()["title"]
		wait(reply, _("{0} cannot answer now.").format(app), get_code(error))
	except errors.ChurchUnreachable as error:
		wait(reply, str(error), error.code)
	except Exception as error:
		if is_first_try and isinstance(error, frappe.ValidationError):
			reply.record_app = None  # A church that refuses the first try has nothing of the reply.

		fail(reply, get_reason(error), get_code(error))
	else:
		reply.update(
			{
				"hand_over": SENT,
				"handed_over_at": now_datetime(),
				"record_app": recipient,
				"hand_over_error": None,
			}
		)

	reply.save(ignore_permissions=True)


def check_records() -> None:
	"""Ask the churches about the replies that went, those that are not processed yet first.

	A processed reply is asked about until it is blanked, because the church can erase the person.
	"""
	at_church = {
		"hand_over": ("in", (SENT, FAILED)),
		"record_app": ("is", "set"),
		"first_name": ("is", "set"),
	}
	waiting = get_names({**at_church, "status": ("!=", CLOSED)})
	done = get_names({**at_church, "status": CLOSED})
	names = waiting + done
	rows = frappe.get_all(DOCTYPE, {"name": ("in", names)}, ["name", "record_app"])
	if not rows:
		return

	statuses = get_site_statuses(rows)
	if LIMIT in (len(waiting), len(done)):
		# There can be more: every reply takes its turn, also when its church did not answer. Fewer replies
		# keep their time, which would else stop a leader who edits one in the desk.
		checked = {"name": ("in", names)}
		frappe.db.set_value(DOCTYPE, checked, "modified", now_datetime(), update_modified=False)
		frappe.db.commit()

	for row in rows:
		work_on(row.name, partial(check, status=statuses.get(row.name)))


def get_site_statuses(rows: list) -> dict[str, str]:
	"""What the church websites say. Asked before any row is locked, because a call can take 20 seconds."""
	references = defaultdict(list)
	for row in rows:
		references[row.record_app].append(row.name)

	statuses = {}
	for record_app, names in references.items():
		if connections.is_church_site(record_app):
			statuses |= connections.get_site_statuses(record_app, names)

	return statuses


def check(reply, status: str | None) -> None:
	"""Follow a reply that went. status is what its church website said. An app on this site is asked now."""
	if reply.hand_over not in (SENT, FAILED) or not reply.record_app:
		return

	if not connections.is_church_site(reply.record_app):
		status = connections.get_contact_status(reply.record_app, reply.name)

	if apply_status(reply, status):
		reply.save(ignore_permissions=True)


def apply_status(reply, status: str | None) -> bool:
	"""Keep what the church says, or that it said nothing (None) for a day. True when that changes the reply.

	A Failed reply is still asked about, so it can end by itself.
	"""
	if status == connections.GONE:
		reply.blank()
		reply.update({"hand_over": SENT, "status": CLOSED})
	elif status == connections.DONE:
		if reply.hand_over == SENT and reply.status == CLOSED:
			return False

		reply.update({"hand_over": SENT, "status": CLOSED, "hand_over_error": None})
		# A Failed one whose first answer got lost has no time yet, and its 30 days start now.
		reply.handed_over_at = reply.handed_over_at or now_datetime()
	elif reply.hand_over == FAILED:
		return False
	elif status == connections.UNKNOWN:
		# It never came, or the church restored an older backup. Its text is still here, so a person decides.
		reply.status = CONTACTED if reply.status == CLOSED else reply.status
		reason = _("{0} has no record of this reply.")
		fail(reply, reason.format(get_church_name(reply) or _("The church")), status)
	elif reply.status != CLOSED and is_past(reply.handed_over_at, SILENT_FOR):
		reason = _("{0} has not answered for a day.")
		if status == connections.WAITS:
			reason = _("{0} has the reply, but has not added it to its records yet.")

		fail(reply, reason.format(get_church_name(reply) or _("The church")), status or "no answer")
	else:
		return False

	return True


def send_withdrawal(reply) -> None:
	if reply.hand_over != WITHDRAWING:
		return

	try:
		call_church(connections.withdraw_contact, reply.record_app, reply.name)
	except (connections.NoAnswer, errors.ChurchUnreachable) as error:
		if is_past(reply.withdraw_asked_at, WITHDRAWS_ALONE_FOR):
			tell_leaders(reply, get_code(error))
	except Exception as error:
		tell_leaders(reply, get_code(error))
	else:
		reply.update({"hand_over": WITHDRAWN, "reminded_at": None})
		frappe.db.set_value("ToDo", get_todo_filters(reply) | {"status": "Open"}, "status", "Closed")

	reply.save(ignore_permissions=True)


def tell_leaders(reply, code: str) -> None:
	"""A ToDo and an email for the leaders of the church, once: they tell the church by hand."""
	reply.reminded_at = now_datetime()
	log(reply.name, code)
	if frappe.db.exists("ToDo", get_todo_filters(reply)):
		return

	lines = get_withdrawal_lines(reply)
	for user in get_leaders({reply.church})[reply.church] or ["Administrator"]:
		frappe.get_doc(
			{
				"doctype": "ToDo",
				"allocated_to": user,
				# As their own ToDo, so Frappe sends no notice with a link to the desk.
				"assigned_by": user,
				"reference_type": DOCTYPE,
				"reference_name": reply.name,
				"description": "".join(f"<p>{escape_html(line)}</p>" for line in lines),
				"priority": "High",
			}
		).insert(ignore_permissions=True)
		account = frappe.db.get_value("User", user, ("email", "language"), as_dict=True)
		try:
			send_notice(
				account,
				_("Please tell the church about a withdrawal", account.language),
				lines,
				frappe.utils.get_url("/evangelize/follow-up"),
			)
		except frappe.OutgoingEmailError:
			# The site has no outgoing Email Account. Follow-up shows the ToDo.
			continue


def get_withdrawal_lines(reply) -> list[str]:
	"""The friend's details are gone by now, so the church finds its record by the reply ID."""
	lines = [
		_(
			"A friend withdrew a reply that went to {0}. The app could not tell the church. Tell the church office, and give them this reply ID: {1}."
		).format(get_church_name(reply) or _("the church"), reply.name)
	]
	if contact_line := connections.get_contact_line(reply.church):
		lines.append(_("Contact: {0}").format(contact_line))

	return lines


def get_todo_filters(reply) -> dict:
	"""The ToDos of a withdrawal. The withdrawal deleted all older ones (EitResponse.blank)."""
	return {"reference_type": DOCTYPE, "reference_name": reply.name}


def wait(reply, reason: str, code: str) -> None:
	"""No answer now: the reply stays Queued for a day, so the next runs try again. Then a person decides."""
	if is_past(reply.queued_at, SILENT_FOR):
		fail(reply, reason, code)
	else:
		reply.hand_over_error = reason


def fail(reply, reason: str, code: str) -> None:
	reply.update({"hand_over": FAILED, "hand_over_error": reason})
	log(reply.name, code)


def get_reason(error: Exception) -> str:
	"""The words of the church app when it refused the reply. A fault in its code gives no words to show."""
	if isinstance(error, frappe.ValidationError) and str(error):
		return strip_html(str(error))

	return _(
		"The church app could not take the reply. Try again, or ask the people who look after this site."
	)


def get_code(error: Exception) -> str:
	return getattr(error, "code", None) or type(error).__name__


def get_church_name(reply) -> str | None:
	"""None for no church, and while its app cannot say."""
	return connections.get_church_title(connections.get_home_church(reply.church))


def is_past(time: datetime | None, limit: timedelta) -> bool:
	return bool(time) and time < now_datetime() - limit


def log(name: str, code: str) -> None:
	"""One line with the reply ID and a code. A traceback could hold the friend's details."""
	frappe.log_error(title="Hand-over of a reply", message=f"{name} {code}")
