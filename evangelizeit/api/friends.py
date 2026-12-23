# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The signed-in member's own list of friends.

A phone sends a new friend through REST with a UUID name. The phone keeps the other changes in its
outbox and can send one twice, so each method here is safe to repeat: a change to a friend that is gone
changes nothing. Today's order of the friends is made on the phone, because it must work with no signal
and also covers the friends that stay on the phone only.
"""

import frappe
from frappe import _

from evangelizeit.api.logs import LOG_FIELDS, get_own_rows
from evangelizeit.evangelizeit.doctype.eit_friend.eit_friend import EitFriend
from evangelizeit.private import delete_user_records

FRIEND_FIELDS = (
	"name",
	"first_name",
	"how_known",
	"on_prayer_list",
	"verse",
	"next_step",
	"next_on",
	"last_prayed_on",
	"last_touched_on",
	"keep_until",
	"response_id",
	"link_sent_on",
	"creation",
)
CHANGEABLE_FIELDS = (
	"first_name",
	"how_known",
	"on_prayer_list",
	"verse",
	"next_step",
	"next_on",
	"response_id",
	"link_sent_on",
)


@frappe.whitelist(methods=["GET"])
def get_friends() -> list[dict]:
	"""The member's friends, newest first."""
	return get_own_rows("Eit Friend", FRIEND_FIELDS, "creation desc")


@frappe.whitelist(methods=["POST"])
def update_friend(name: str = "", changes: dict | None = None) -> None:
	"""Change a friend's details or next step. A change is a touch, so the keep date moves on.

	It forgets the form first, and each argument has a default, as in guest.send_reply.
	"""
	frappe.local.form_dict.clear()
	friend = get_own_friend(name)
	if not friend or changes is None:
		return

	for fieldname in changes:
		if fieldname not in CHANGEABLE_FIELDS:
			frappe.throw(_("{0} cannot be changed here.").format(fieldname))

	friend.update(changes)
	friend.touch()
	friend.save()


@frappe.whitelist(methods=["POST"])
def keep_friend(name: str) -> None:
	"""Keep a friend on the list: the keep date moves on, as after any touch."""
	friend = get_own_friend(name)
	if friend:
		friend.touch()
		friend.save()


@frappe.whitelist(methods=["POST"])
def remove_friend(name: str) -> None:
	"""Remove a friend for good. No Deleted Document keeps a copy, and the friend's logs keep no name or note."""
	if get_own_friend(name):
		frappe.delete_doc("Eit Friend", name, delete_permanently=True)


@frappe.whitelist(methods=["GET"])
def get_my_list() -> dict:
	"""Everything on the member's list, for "Download my list": the friends and the logs."""
	logs = get_own_rows("Eit Log", LOG_FIELDS, "occurred_at desc")
	return {"friends": get_friends(), "logs": logs}


@frappe.whitelist(methods=["POST"])
def delete_my_list() -> None:
	"""Delete all of the member's friends and logs for good, with no Deleted Document."""
	delete_user_records(frappe.get_doc("User", frappe.session.user))


def get_own_friend(name: str) -> EitFriend | None:
	"""The member's friend, or None when it is gone. Another member's friend fails with a PermissionError,
	also for Administrator, who can read every row.
	"""
	if not frappe.db.exists("Eit Friend", name):
		return None

	friend = frappe.get_doc("Eit Friend", name)
	if friend.owner != frappe.session.user:
		raise frappe.PermissionError
	friend.check_permission("write")
	return friend
