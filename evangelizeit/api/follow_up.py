# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Follow-up: the replies that wait for a first contact, for leaders and for the person who makes it.

Everyone who may work a reply changes it only through these methods, under the lock of its row, so the job
that hands replies over (jobs/hand_over.py) never works on the same reply at the same time. A person is a key
here, never a login (evangelizeit.member).
"""

from html import unescape
from zoneinfo import ZoneInfo

import frappe
from frappe import _
from frappe.desk.form import assign_to
from frappe.utils import add_to_date, cint, get_system_timezone, now_datetime, strip_html
from frappe.utils.user import get_users_with_role

from evangelizeit import connections
from evangelizeit.evangelizeit.doctype.eit_response.eit_response import (
	CLOSED,
	FAILED,
	OPEN_STATUSES,
	SENT,
	WITHDRAWING,
	can_lead,
	withdraw,
)
from evangelizeit.jobs.hand_over import get_churches
from evangelizeit.member import MINOR, get_names, get_person_key, get_users_by_key
from evangelizeit.roles import LEADER, SYSTEM_MANAGER, is_leader

DOCTYPE = "Eit Response"
LIST_FIELDS = (
	"name",
	"first_name",
	"last_name",
	"contact",
	"address",
	"wants",
	"message",
	"is_adult",
	"source",
	"source_label",
	"page",
	"shared_by",
	"church",
	"status",
	"helper",
	"outcome",
	"result_note",
	"hand_over",
	"hand_over_error",
	"record_app",
	"creation",
)
# The users who can make a first contact.
MEMBERS = {"enabled": 1, "name": ("not in", ("Guest", "Administrator"))}


@frappe.whitelist(methods=["GET"])
def get_follow_up() -> dict:
	"""The replies that the user may work, newest first. The permission hooks choose them: a leader gets the
	replies of their churches, and everyone else only the ones assigned to them. A blanked reply is not here."""
	rows = frappe.get_list(
		DOCTYPE,
		filters={"first_name": ("is", "set")},
		fields=list(LIST_FIELDS),
		order_by="creation desc",
		limit=0,
	)
	return {"replies": get_replies(rows), "withdrawals": get_withdrawals() if is_leader() else []}


def get_replies(rows: list) -> list[dict]:
	"""The rows as the app shows them, with the titles and names that their ids stand for."""
	pages = get_titles("Eit Page", "title", {row.page for row in rows})
	# No role reads them (permission level 1), so the list has none.
	tokens = get_titles(DOCTYPE, "withdraw_token", {row.name for row in rows})
	helpers = get_helpers([row.name for row in rows if row.status not in OPEN_STATUSES])
	people = {row.shared_by for row in rows} | {row.helper for row in rows} | set(helpers.values())
	names = get_names(people)
	churches = get_churches(rows)
	titles = connections.get_church_titles(churches.values())
	adult_ages = connections.get_adult_ages(churches.values())
	facts = {
		church: {
			"church_title": titles[church] or "",
			"can_hand_over": connections.can_hand_over(church),
			"adult_age": adult_ages[church],
		}
		for church in titles
	}
	user_leads = is_leader()
	site_zone = ZoneInfo(get_system_timezone())
	replies = []
	for row in rows:
		helper = row.helper or helpers.get(row.name)
		replies.append(
			{
				"name": row.name,
				"first_name": row.first_name,
				"last_name": row.last_name or "",
				"contact": row.contact or "",
				"address": row.address or "",
				"wants": (row.wants or "").split(),
				"message": row.message or "",
				"is_adult": bool(row.is_adult),
				"source_label": get_source_line(row, pages, names),
				# With its zone, so that "3 h ago" is right on a phone in another one.
				"creation": row.creation.replace(tzinfo=site_zone).isoformat(timespec="seconds"),
				"status": get_list_status(row),
				"assigned_to": get_person_key(helper) if helper else None,
				"assigned_name": names.get(helper, ""),
				"outcome": row.outcome or "",
				"result_note": row.result_note or "",
				"hand_over": row.hand_over,
				"hand_over_error": (row.hand_over_error or "") if user_leads else "",
				"is_with_church": row.hand_over == SENT and row.status == CLOSED,
				**facts[churches[row.name]],
				"withdraw_link": f"/g/withdraw/{tokens[row.name]}",
			}
		)

	return replies


def get_list_status(row) -> str:
	"""Waiting, Assigned or Contacted: the three lists. A closed reply stays under Contacted until it is blanked."""
	if row.status not in OPEN_STATUSES:
		return "Contacted"

	return "Assigned" if row.helper else "Waiting"


def get_titles(doctype: str, fieldname: str, names: set) -> dict[str, str]:
	"""Read past the permissions: the user may see the reply, and so what it names."""
	rows = frappe.get_all(
		doctype, {"name": ("in", [*filter(None, names)])}, ["name", fieldname], as_list=True
	)
	return dict(rows)


def get_helpers(names: list[str]) -> dict[str, str]:
	"""Who made the first contact of the replies that are done: the last person who closed the ToDo."""
	if not names:
		return {}

	rows = frappe.get_all(
		"ToDo",
		filters={"reference_type": DOCTYPE, "reference_name": ("in", names), "status": "Closed"},
		fields=["reference_name", "allocated_to"],
		order_by="modified asc",
		as_list=True,
	)
	return dict(rows)


def get_source_line(row, pages: dict, names: dict) -> str:
	"""Where the answer came from, such as "Anna's link, The Romans Road"."""
	sharer = names.get(row.shared_by)
	if row.source == "Personal link" and row.shared_by == frappe.session.user:
		source = _("Your link")
	elif row.source == "Personal link" and sharer:
		source = _("The link of {0}").format(sharer)
	elif row.source == "Told a member" and sharer:
		source = _("Told {0}").format(sharer)
	else:
		source = _(row.source) if row.source else ""

	return ", ".join(filter(None, [source, row.source_label, pages.get(row.page)]))


def get_withdrawals() -> list[dict]:
	"""The withdrawals that this leader has to tell the church by hand (jobs/hand_over.py), as text."""
	rows = frappe.get_all(
		"ToDo",
		filters={"reference_type": DOCTYPE, "allocated_to": frappe.session.user, "status": "Open"},
		fields=["reference_name", "description"],
	)
	waiting = frappe.get_all(
		DOCTYPE,
		{"name": ("in", [row.reference_name for row in rows]), "hand_over": WITHDRAWING},
		pluck="name",
	)
	return [
		{"name": row.reference_name, "text": get_lines(row.description)}
		for row in rows
		if row.reference_name in waiting
	]


def get_lines(description: str) -> str:
	"""The paragraphs of a ToDo as lines of plain text."""
	return unescape(strip_html(description.replace("</p>", "\n"))).strip()


@frappe.whitelist(methods=["GET"])
def get_team() -> list[dict]:
	"""The people who can make a first contact, for a leader to choose from: members of the leader's churches.

	While document sharing is off, only leaders can.
	"""
	frappe.only_for((LEADER, SYSTEM_MANAGER))
	filters = MEMBERS
	if is_sharing_off():
		leaders = {*get_users_with_role(LEADER), *get_users_with_role(SYSTEM_MANAGER)}
		filters = [["enabled", "=", 1], ["name", "in", [*leaders]]]

	users = frappe.get_all("User", filters, pluck="name", order_by="full_name asc")
	churches = connections.get_leader_churches(frappe.session.user)
	if churches is not None:
		users = [user for user in users if is_in_church(user, churches)]

	return [{"value": get_person_key(user), "label": name} for user, name in get_names(users).items()]


def is_in_church(user: str, churches: list[str]) -> bool:
	"""The user is a member of one of these churches, or leads one. A friend's details go to nobody of another
	church. A member with no church counts as one of any church."""
	if not churches:
		return False

	if connections.get_member_church(user) in (None, *churches):
		return True

	leads = connections.get_leader_churches(user) if is_leader(user) else []
	return leads is None or any(church in leads for church in churches)


def is_sharing_off() -> bool:
	return bool(frappe.db.get_single_value("System Settings", "disable_document_sharing"))


@frappe.whitelist(methods=["POST"])
def assign(name: str, user: str) -> None:
	"""A leader gives a reply to one person, who makes the first contact. *user* is the key of that person."""
	reply = lock_open_reply(name, leaders_only=True)
	helper = get_users_by_key(frappe.get_all("User", MEMBERS, pluck="name")).get(user)
	check_helper(helper, reply.church)
	if reply.helper == helper:
		return

	now = now_datetime()
	# Nobody needs an email about what they took themselves (jobs/follow_up.py).
	reply.update(
		{
			"status": "Assigned",
			"helper": helper,
			"reminded_at": now if helper == frappe.session.user else None,
		}
	)
	if not reply.due_at or reply.due_at < now:
		hours = cint(frappe.db.get_single_value("Eit Settings", "first_contact_hours"))
		reply.due_at = add_to_date(now, hours=hours)

	reply.save(ignore_permissions=True)
	remove_helper(reply)
	assign_to.add(
		{
			"doctype": DOCTYPE,
			"name": name,
			"assign_to": [helper],
			"description": _("A friend waits for your first contact."),
			"date": reply.due_at.date(),
			# As their own ToDo, so Frappe sends no notice with a link to the desk, which members cannot open.
			"assigned_by": helper,
		}
	)


def check_helper(user: str | None, church: str | None) -> None:
	if not user:
		frappe.throw(_("This person cannot sign in, so choose someone else."))

	if is_sharing_off() and not is_leader(user):
		frappe.throw(_("Only leaders can be assigned while document sharing is off."))

	if connections.get_age_status(user) == MINOR:
		frappe.throw(_("Choose someone who is {0} or older.").format(connections.get_adult_age(church)))

	church = connections.get_home_church(church)
	if church and not is_in_church(user, [church]):
		frappe.throw(_("Choose someone from the church that this reply belongs to."))


def remove_helper(reply) -> None:
	"""Take the reply away from whoever has it."""
	for user in frappe.get_all(
		"ToDo",
		{"reference_type": DOCTYPE, "reference_name": reply.name, "status": "Open"},
		pluck="allocated_to",
	):
		assign_to._remove(DOCTYPE, reply.name, user, ignore_permissions=True)


@frappe.whitelist(methods=["POST"])
def give_back(name: str) -> None:
	"""The reply waits for the team again: "I can't this week", or a leader who takes it back or taps Undo."""
	reply = lock_open_reply(name)
	if not reply.helper:
		return

	reply.update({"status": "Waiting", "helper": None, "reminded_at": None})
	reply.save(ignore_permissions=True)
	remove_helper(reply)


@frappe.whitelist(methods=["POST"])
def close(
	name: str = "", outcome: str = "", note: str = "", last_name: str = "", to_church: bool = False
) -> None:
	"""The first contact is made. The assignee closes only their own reply, a leader every reply of their church.

	A phone can send this twice, when the first answer got lost. Then the second call changes nothing.

	It forgets the form first, and each argument has a default, as in guest.send_reply.
	"""
	frappe.local.form_dict.clear()
	if is_closed_by_user(name, outcome):
		return

	note = note.strip()[:500]
	reply = lock_reply(name)
	if reply.closed_at and reply.outcome == outcome and (reply.result_note or "") == note:
		return

	check_open(reply)
	reply.close(outcome, note, last_name.strip()[:140], to_church)
	reply.save(ignore_permissions=True)


def is_closed_by_user(name: str, outcome: str) -> bool:
	todo = {"reference_type": DOCTYPE, "reference_name": name, "allocated_to": frappe.session.user}
	return bool(
		frappe.db.exists(DOCTYPE, {"name": name, "outcome": outcome, "closed_at": ("is", "set")})
		and frappe.db.exists("ToDo", {**todo, "status": "Closed"})
	)


@frappe.whitelist(methods=["POST"])
def withdraw_reply(name: str) -> bool:
	"""The friend asked the assignee or a leader to withdraw. True when the church is told too."""
	lock_reply(name)
	frappe.db.commit()  # withdraw has to come first in a transaction, after the wait for the job.
	return withdraw(name)


@frappe.whitelist(methods=["POST"])
def retry(name: str) -> None:
	"""A leader sends a reply again after its hand-over failed."""
	reply = lock_reply(name, leaders_only=True)
	if reply.hand_over != FAILED:
		return

	if not reply.can_go_to_church:
		frappe.throw(_("This reply cannot go to a church now. Check the connection, then try again."))

	reply.queue()
	reply.save(ignore_permissions=True)


@frappe.whitelist(methods=["POST"])
def keep_here(name: str) -> None:
	"""A leader ends a reply after its hand-over failed: our own people follow it up. The church can have it
	all the same, so a withdrawal still goes there."""
	reply = lock_reply(name, leaders_only=True)
	if reply.hand_over != FAILED:
		return

	reply.keep_here()
	reply.save(ignore_permissions=True)


@frappe.whitelist(methods=["POST"])
def finish_withdrawal(name: str) -> None:
	"""A leader told the church by hand that the friend withdrew."""
	reply = lock_reply(name, leaders_only=True)
	assign_to.close_all_assignments(DOCTYPE, reply.name, ignore_permissions=True)


def lock_reply(name: str, leaders_only: bool = False):
	"""The reply under its row lock, for a leader of its church or for its assignee. Everyone else gets the
	same answer for a reply that exists and one that does not."""
	if frappe.db.exists(DOCTYPE, name):
		reply = frappe.get_doc(DOCTYPE, name, for_update=True)
		user = frappe.session.user
		if can_lead(user, reply.church) or (not leaders_only and reply.helper == user):
			return reply

	frappe.throw(_("You cannot open this reply."), frappe.PermissionError)


def lock_open_reply(name: str, leaders_only: bool = False):
	reply = lock_reply(name, leaders_only)
	check_open(reply)
	return reply


def check_open(reply) -> None:
	if reply.is_blank:
		frappe.throw(_("This friend's details are deleted, so there is nothing more to do here."))

	if reply.status not in OPEN_STATUSES:
		frappe.throw(_("Someone already made the first contact with this friend."))
