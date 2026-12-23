# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The hand-over of replies to their church, and what comes after it: the check and the withdrawal.

The job runs as Administrator with no arguments. It works on one reply at a time under the lock of its row,
and commits after each one, so a run that stops halfway loses nothing. Only evangelizeit.connections knows
whether a church is on this site or on another one.
"""

from collections.abc import Callable
from datetime import datetime, timedelta

import frappe
from frappe import _
from frappe.utils import escape_html, now_datetime, strip_html

from evangelizeit import connections
from evangelizeit.church_sites import errors
from evangelizeit.evangelizeit.doctype.eit_response.eit_response import (
	CLOSED,
	FAILED,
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
# How long a church may stay silent before the hand-over counts as failed.
SILENT_FOR = timedelta(hours=24)
# How long a church may take to process its record.
PROCESSED_WITHIN = timedelta(hours=1)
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

	try:
		record = call_church(connections.receive_contact, reply.get_contact())
	except errors.ChurchUnreachable as error:
		if is_past(reply.queued_at, SILENT_FOR):
			fail(reply, str(error), error.code)
		else:
			reply.hand_over_error = str(error)
	except Exception as error:
		fail(reply, get_reason(error), get_code(error))
	else:
		reply.update(
			{
				"hand_over": SENT,
				"handed_over_at": now_datetime(),
				"record_type": record["doctype"],
				"record": record["name"],
				"hand_over_error": None,
			}
		)

	reply.save(ignore_permissions=True)


def check_records() -> None:
	"""Ask the churches about the replies that went, those that are not processed yet first.

	A processed reply is asked about until it is blanked, because the church can erase the person.
	"""
	at_church = {"hand_over": ("in", (SENT, FAILED)), "record": ("is", "set"), "first_name": ("is", "set")}
	waiting = get_names({**at_church, "status": ("!=", CLOSED)})
	done = get_names({**at_church, "status": CLOSED})
	names = waiting + done
	rows = frappe.get_all(DOCTYPE, {"name": ("in", names)}, ["name", "record_type", "record"])
	if not rows:
		return

	statuses = connections.get_contact_statuses([(row.record_type, row.record) for row in rows])
	if LIMIT in (len(waiting), len(done)):
		# There can be more: every reply takes its turn, also when its church did not answer. Fewer replies
		# keep their time, which would else stop a leader who edits one in the desk.
		checked = {"name": ("in", names)}
		frappe.db.set_value(DOCTYPE, checked, "modified", now_datetime(), update_modified=False)
		frappe.db.commit()

	for row in rows:
		if status := statuses.get(row.record):
			work_on(row.name, lambda reply, status=status: apply_status(reply, status))


def apply_status(reply, status: str) -> None:
	"""Keep what the church says about its record: "waiting", "done" or "gone"."""
	if reply.hand_over not in (SENT, FAILED) or not reply.record:
		return

	if status == connections.GONE:
		reply.blank()
		reply.update({"hand_over": SENT, "status": CLOSED})
	elif status == "done":
		if reply.hand_over == SENT and reply.status == CLOSED:
			return
		reply.update({"hand_over": SENT, "status": CLOSED, "hand_over_error": None})
	elif reply.hand_over == SENT and is_past(reply.handed_over_at, PROCESSED_WITHIN):
		church = get_church_name(reply)
		fail(reply, _("{0} has the reply, but has not added it to its records yet.").format(church), status)
	else:
		return

	reply.save(ignore_permissions=True)


def send_withdrawal(reply) -> None:
	if reply.hand_over != WITHDRAWING:
		return

	try:
		if reply.record:
			call_church(connections.withdraw_contact, reply.record_type, reply.record)
		else:
			call_church(connections.withdraw_contact_by_reference, reply.church, reply.name)
	except errors.ChurchUnreachable as error:
		if is_past(reply.withdraw_asked_at, WITHDRAWS_ALONE_FOR):
			tell_leaders(reply, error.code)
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
	for user in get_leaders(reply.church) or ["Administrator"]:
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
		).format(get_church_name(reply), reply.name)
	]
	if reply.record:
		lines.append(_("The record at the church: {0}.").format(reply.record))

	if contact_line := connections.get_contact_line(reply.church):
		lines.append(_("Contact: {0}").format(contact_line))

	return lines


def get_todo_filters(reply) -> dict:
	"""The ToDos of a withdrawal. The withdrawal deleted all older ones (EitResponse.blank)."""
	return {"reference_type": DOCTYPE, "reference_name": reply.name}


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


def get_church_name(reply) -> str:
	return connections.get_church_title(reply.church) or _("the church")


def is_past(time: datetime | None, limit: timedelta) -> bool:
	return bool(time) and time < now_datetime() - limit


def log(name: str, code: str) -> None:
	"""One line with the reply ID and a code. A traceback could hold the friend's details."""
	frappe.log_error(title="Hand-over of a reply", message=f"{name} {code}")
