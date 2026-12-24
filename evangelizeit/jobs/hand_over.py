# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The hand-over of replies to their church, and what comes after it: the check, the withdrawal, and the end
when an app is uninstalled.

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
from rq.timeouts import JobTimeoutException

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
# A query of the church app that takes longer counts as no answer.
QUERY_SECONDS = 30
# How long a church may stay silent, or leave a reply waiting, before the hand-over counts as failed.
SILENT_FOR = timedelta(hours=24)
# How long the app tries to send a withdrawal alone. After that, leaders tell the church and it tries daily.
WITHDRAWS_ALONE_FOR = timedelta(days=7)
TRY_AGAIN_AFTER = timedelta(days=1)


def run() -> None:
	"""Every 5 minutes, in this order, because a reply at which the church app hangs ends the run."""
	for row in get_rows({"hand_over": QUEUED}):
		work_on(row.name, hand_over)

	check_replies({"hand_over": SENT, "status": ("!=", CLOSED)})
	for row in get_withdrawals():
		work_on(row.name, tell_after_a_week)
		work_on(row.name, send_withdrawal)

	# Nobody waits for these: the church processed them, or a person looks at them.
	check_replies({"hand_over": ("in", (SENT, FAILED))}, {"hand_over": FAILED, "status": CLOSED})


def run_daily() -> None:
	"""On the long queue, because a call to a church website can take 20 seconds. So these calls come last."""
	delete_late_additions()
	delete_old_downloads()
	has_church_site = frappe.db.exists(connections.SITE, {"status": connections.CONNECTED})
	if not (has_church_site or connections.is_on() or connections.is_available("people")):
		# A restore without the church app calls no hook.
		connections.forget_church()

	frappe.db.commit()  # No lock while a church website takes its time.
	check_withdrawn()


def get_rows(filters: dict, or_filters: dict | list | None = None) -> list:
	"""The replies that nobody touched for the longest time first, so one silent church never blocks the others."""
	return frappe.get_all(
		DOCTYPE,
		filters,
		["name", "record_app", "handed_over_at"],
		or_filters=or_filters,
		order_by="modified asc",
		limit=LIMIT,
	)


def get_withdrawals() -> list:
	"""Every waiting withdrawal, but only once a day after its leaders got a ToDo (reminded_at)."""
	is_due = [["reminded_at", "is", "not set"], ["reminded_at", "<", now_datetime() - TRY_AGAIN_AFTER]]
	return get_rows({"hand_over": WITHDRAWING}, is_due)


def work_on(name: str, step: Callable) -> None:
	"""Run one step on a reply, with its row locked until the commit. A fault of one reply stops no other."""
	try:
		frappe.db.commit()  # The transaction of the list goes on showing other tables as they were then.
		frappe.db.set_execution_timeout(QUERY_SECONDS)  # The time limit of a job cannot end a query.
		step(frappe.get_doc(DOCTYPE, name, for_update=True))
		frappe.db.commit()  # In the try, because what the church app left for the commit can fail too.
	except Exception as error:
		is_out_of_time = isinstance(error, JobTimeoutException)
		if is_out_of_time:
			frappe.db.close()  # After a limit in the middle of a query, this connection takes no other.

		frappe.db.rollback()
		connections.log_fault(f"{DOCTYPE} {name}", error)
		if is_out_of_time:
			put_last(name)
			# RQ raises it once: a job that catches it runs on with no limit. Its frames hold the reply, and
			# Frappe logs what they hold on a developer site.
			raise error.with_traceback(None) from None


def put_last(name: str) -> None:
	"""The church app hangs at this reply, so the next run comes to it last. A person sees one that was on its
	way, but not a withdrawal, which goes on waiting."""
	frappe.db.set_value(DOCTYPE, name, "modified", now_datetime(), update_modified=False)
	reason = _("The church did not answer in time.")
	for state in ({"hand_over": QUEUED}, {"hand_over": SENT, "status": ("!=", CLOSED)}):
		# Since the rollback, the friend can have taken it back.
		unchanged = {"name": name, **state}
		failed = {"hand_over": FAILED, "hand_over_error": reason, "reminded_at": None}
		frappe.db.set_value(DOCTYPE, unchanged, failed, update_modified=False)

	frappe.db.commit()


def hand_over(reply) -> None:
	# Another run or a withdrawal can have changed the reply since the list was made.
	if reply.hand_over != QUEUED:
		return

	is_first_try = not reply.record_app
	if is_first_try:
		reply.find_church()

	try:
		recipient = reply.record_app or connections.get_recipient(reply.church)
		if is_first_try and connections.is_church_site(recipient):
			# A church website can keep the reply while its answer gets lost, so its name goes first.
			sent_to = {"church": reply.church, "record_app": recipient}
			reply.db_set(sent_to, update_modified=False, commit=True)
			reply = frappe.get_doc(DOCTYPE, reply.name, for_update=True)
			if reply.hand_over != QUEUED:
				return

		connections.send_contact(reply.get_contact(), recipient)
	except connections.NotHere:
		# No yes now, or one for another party than the one that may have the reply.
		reply.keep_here()
	except connections.NoAnswer:
		wait(reply, _("{0} cannot answer now.").format(get_church_name(reply) or _("The church")))
	except errors.ChurchUnreachable as error:
		wait(reply, str(error))
	except frappe.ValidationError as error:
		if is_first_try:
			reply.record_app = None  # A church that refuses the first try has nothing of the reply.

		fail(reply, strip_html(str(error)))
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


def check_replies(filters: dict, or_filters: dict | None = None) -> None:
	"""Ask the churches about these replies that went.

	A processed reply is asked about until it is blanked, because the church can erase the person.
	"""
	at_church = {"record_app": ("is", "set"), "first_name": ("is", "set")}
	rows = get_rows({**filters, **at_church}, or_filters)
	statuses = get_site_statuses(rows)
	if len(rows) == LIMIT:
		# There can be more: every reply takes its turn, also when its church did not answer. Fewer replies
		# keep their time, which would else stop a leader who edits one in the desk.
		checked = {"name": ("in", [row.name for row in rows])}
		frappe.db.set_value(DOCTYPE, checked, "modified", now_datetime(), update_modified=False)
		frappe.db.commit()

	for row in rows:
		work_on(row.name, partial(check, status=statuses.get(row.name), sent_at=row.handed_over_at))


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


def check(reply, status: str | None, sent_at: datetime | None) -> None:
	"""Follow a reply that went. status is what its church website said. An app on this site is asked now."""
	if reply.hand_over not in (SENT, FAILED) or not reply.record_app:
		return

	if reply.handed_over_at != sent_at:
		return  # Another run sent it again since the website said that.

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
		fail(reply, reason.format(get_church_name(reply) or _("The church")))
	elif reply.status != CLOSED and is_past(reply.handed_over_at, SILENT_FOR):
		reason = _("{0} has not answered for a day.")
		if status == connections.WAITS:
			reason = _("{0} has the reply, but has not added it to its records yet.")

		fail(reply, reason.format(get_church_name(reply) or _("The church")))
	else:
		return False

	return True


def delete_late_additions() -> None:
	"""Somebody can add a comment or an email to a reply in the moment when its text goes, or later with a
	form that was open."""
	just_blanked = {"first_name": ("is", "not set"), "modified": (">", now_datetime() - timedelta(days=2))}
	for name in frappe.get_all(DOCTYPE, just_blanked, pluck="name"):
		work_on(name, blank_again)


def blank_again(reply) -> None:
	# The ToDos that ask the leaders to tell the church are such rows too, and they stay.
	if reply.hand_over != WITHDRAWING or not reply.reminded_at:
		reply.blank(keep_wants=True)


def delete_old_downloads() -> None:
	"""Frappe never deletes the file of "Download my data". It holds the list of a member and their own
	replies, also one that was taken back since then."""
	old = {"creation": ("<", now_datetime() - timedelta(days=30))}
	for name in frappe.get_all("Personal Data Download Request", old, pluck="name"):
		frappe.delete_doc("Personal Data Download Request", name, force=True, delete_permanently=True)


def check_withdrawn() -> None:
	"""A church website that restores an older backup has a reply again that the friend took back, and nobody
	there knows it. So it is asked for 30 days."""
	withdrawn = {"hand_over": WITHDRAWN, "modified": (">", now_datetime() - timedelta(days=30))}
	rows = frappe.get_all(DOCTYPE, {**withdrawn, "record_app": ("is", "set")}, ["name", "record_app"])
	for name, status in get_site_statuses(rows).items():
		if status in (connections.WAITS, connections.DONE):
			work_on(name, withdraw_again)


def withdraw_again(reply) -> None:
	if reply.hand_over == WITHDRAWN:
		reply.update({"hand_over": WITHDRAWING, "withdraw_asked_at": now_datetime()})
		reply.save(ignore_permissions=True)


def tell_after_a_week(reply) -> None:
	"""Before the next try, because what a step wrote is gone when the church app hangs in it."""
	if reply.hand_over == WITHDRAWING and is_past(reply.withdraw_asked_at, WITHDRAWS_ALONE_FOR):
		tell_leaders(reply)
		reply.save(ignore_permissions=True)


def send_withdrawal(reply) -> None:
	if reply.hand_over != WITHDRAWING:
		return

	try:
		connections.withdraw_contact(reply.record_app, reply.name)
	except (connections.NoAnswer, errors.ChurchUnreachable):
		pass  # It waits, and the save puts it behind the others.
	except frappe.ValidationError as error:
		connections.log_fault(f"{DOCTYPE} {reply.name}", error)
		tell_leaders(reply)
	else:
		reply.update({"hand_over": WITHDRAWN, "reminded_at": None})
		frappe.db.set_value("ToDo", get_todo_filters(reply) | {"status": "Open"}, "status", "Closed")

	reply.save(ignore_permissions=True)


def send_withdrawals(app_name: str) -> None:
	"""before_app_uninstall: the last chance for the withdrawals that wait, while both apps are here. A dry
	run calls this too, and then they only go a little earlier than with the job."""
	if not frappe.db.table_exists(DOCTYPE, cached=False):
		return  # An uninstall of this app that broke off runs again, and the table is gone already.

	is_this_app = app_name == connections.APP
	theirs = {} if is_this_app else {"record_app": app_name}
	for name in frappe.get_all(DOCTYPE, {**theirs, "hand_over": WITHDRAWING}, pluck="name"):
		reply = frappe.get_doc(DOCTYPE, name, for_update=True)
		send_withdrawal(reply)
		if not is_this_app or reply.hand_over == WITHDRAWN:
			continue

		# A leader who told the church by hand closed the ToDo (api/follow_up.finish_withdrawal).
		if not frappe.db.exists("ToDo", get_todo_filters(reply) | {"status": "Closed"}):
			message = _(
				'A friend withdrew a reply, and the church does not know it yet. After the uninstall, nothing could tell them. Please try again later. When the church has not answered for a week, Follow-up in the app shows what to tell them. Then tell them, tap "{0}", and uninstall again.'
			)
			frappe.throw(message.format(_("I told them")))


def close_connection(app_name: str) -> None:
	"""after_app_uninstall: what the church had not processed comes back to our own people."""
	if app_name in frappe.get_installed_apps():
		return  # A dry run calls this too.

	for name in frappe.get_all(DOCTYPE, {"record_app": app_name}, pluck="name"):
		work_on(name, take_over)

	frappe.db.set_execution_timeout(0)  # The limit of work_on. The hooks of other apps come next.
	if app_name == frappe.db.get_single_value(connections.SETTINGS, "people_app"):
		frappe.db.set_single_value(connections.SETTINGS, {"connect_people": 0, "people_app": None})

	frappe.db.commit()  # The uninstall made its own commit before this.


def take_over(reply) -> None:
	"""Nobody can ask that app any more. Only a withdrawal still waits for it, because it can come back with
	its records."""
	if reply.hand_over == WITHDRAWING:
		return

	is_processed = reply.hand_over == SENT and reply.status == CLOSED
	if reply.hand_over in (QUEUED, SENT, FAILED) and not is_processed:
		reply.keep_here()
		reply.save(ignore_permissions=True)

	reply.db_set("record_app", None, update_modified=False)


def tell_leaders(reply) -> None:
	"""A ToDo and an email for the leaders of the church, once: they tell the church by hand."""
	is_told = bool(reply.reminded_at)
	reply.reminded_at = now_datetime()
	if is_told:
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
	church = get_church(reply)
	lines = [
		_(
			"A friend withdrew a reply that went to {0}. The app could not tell the church. Tell the church office, and give them this reply ID: {1}."
		).format(connections.get_church_title(church) or _("the church"), reply.name)
	]
	if contact_line := connections.get_contact_line(church):
		lines.append(_("Contact: {0}").format(contact_line))

	return lines


def get_todo_filters(reply) -> dict:
	"""The ToDos of a withdrawal. The withdrawal deleted all older ones (EitResponse.blank)."""
	return {"reference_type": DOCTYPE, "reference_name": reply.name}


def wait(reply, reason: str) -> None:
	"""No answer now: the reply stays Queued for a day, so the next runs try again. Then a person decides."""
	if is_past(reply.queued_at, SILENT_FOR):
		fail(reply, reason)
	else:
		reply.hand_over_error = reason


def fail(reply, reason: str) -> None:
	"""Its leaders get an email within the hour (jobs/follow_up.py)."""
	reply.update({"hand_over": FAILED, "hand_over_error": reason, "reminded_at": None})


def get_church(reply) -> str | None:
	"""The church that has the reply, or gets it."""
	return get_churches([reply])[reply.name]


def get_churches(replies: list) -> dict[str, str | None]:
	"""The same for many replies, by the name of the reply. It asks the app once. A reply that a church website
	has stays with that church, also after the yes moved to an app on this site."""
	homes = connections.get_home_churches({reply.church for reply in replies})
	hosts = frappe.get_all(connections.SITE, pluck="name")
	return {
		reply.name: reply.church if reply.record_app in hosts else homes[reply.church] for reply in replies
	}


def get_church_name(reply) -> str | None:
	"""None for no church, and while its app cannot say."""
	return connections.get_church_title(get_church(reply))


def is_past(time: datetime | None, limit: timedelta) -> bool:
	return bool(time) and time < now_datetime() - limit
