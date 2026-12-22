# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

import frappe
from frappe import _
from frappe.desk.form.assign_to import close_all_assignments
from frappe.model.document import Document
from frappe.utils import (
	add_days,
	add_to_date,
	now_datetime,
	validate_email_address,
	validate_phone_number,
)

from evangelizeit import connections
from evangelizeit.roles import is_leader

WANTS = ("trusted", "question", "pray", "visit")
# The team can answer these only with a phone number or an email address.
WANTS_WITH_CONTACT = {"question", "visit"}
ON_THE_PAGE = "On the page"
WITHDRAWN = "Withdrawn"
# The friend's own details, which a withdrawal blanks.
FRIEND_FIELDS = (
	"first_name",
	"last_name",
	"contact",
	"address",
	"wants",
	"message",
	"source_label",
	"result_note",
	"hand_over_error",
)
# The church can have a record of the reply. Failed counts too: an answer of the church can get lost.
MAYBE_AT_CHURCH = ("Queued", "Sent", "Failed", "Withdrawing")


class EitResponse(Document):
	"""A reply from a friend. Leaders of its church and its assignee follow it up (P3)."""

	def before_insert(self):
		self.set_source()
		self.check_age()
		self.check_wants()
		self.start_follow_up()

	def after_insert(self):
		if self.status == "Assigned":
			self.assign_to_sharer()

	def set_source(self) -> None:
		"""The guest page names the sharer itself. A member adds replies only as the one who shares."""
		if self.flags.from_guest_page:
			self.church = connections.get_member_church(self.shared_by)
		elif not is_leader():
			self.shared_by = frappe.session.user
			self.church = connections.get_member_church(self.shared_by)
		else:
			self.church = self.church or connections.get_member_church(self.shared_by or frappe.session.user)

	def check_age(self) -> None:
		"""Someone under 18 leaves only a first name and "Please pray for me"."""
		wants = [want for want in (self.wants or "").split() if want in WANTS]
		if self.is_adult:
			self.wants = "\n".join(wants)
			return

		if WANTS_WITH_CONTACT.intersection(wants):
			frappe.throw(
				_(
					"We can answer a question or visit you only when you are 18 or older. We can still pray for you."
				)
			)

		self.wants = "pray"
		self.church_news = 0
		for fieldname in ("last_name", "contact", "address", "message"):
			self.set(fieldname, None)

	def check_wants(self) -> None:
		if not (self.first_name or "").strip():
			frappe.throw(_("Please give a first name."))

		self.contact = (self.contact or "").strip()
		if self.contact and not is_contact(self.contact):
			frappe.throw(_("Please check the phone number or the email address."))

		needs_contact = WANTS_WITH_CONTACT.intersection(self.wants.split()) or not self.wants
		if needs_contact and not self.contact:
			frappe.throw(_("Please give a phone number or an email address, so that we can answer."))

		if not self.contact:
			self.church_news = 0

	def start_follow_up(self) -> None:
		"""The server sets the state of a new reply, whatever a request sends."""
		self.withdraw_token = frappe.generate_hash(length=32)
		self.consented_at = now_datetime()
		self.status = "Assigned" if self.is_for_sharer else "Waiting"
		hours = frappe.db.get_single_value("Eit Settings", "first_contact_hours")
		self.due_at = add_to_date(now_datetime(), hours=hours)
		self.hand_over = "Not needed"
		for fieldname in ("outcome", "contacted_at", "closed_at", "reminded_at", "record_type", "record"):
			self.set(fieldname, None)

	@property
	def is_for_sharer(self) -> bool:
		"""A friend who answers a page of a member hears from that member.

		A friend who says yes to the church (no page, or told in person) waits for the leaders. So does
		every reply while document sharing is off, because then a member cannot be assigned.
		"""
		if not (self.shared_by and self.page and self.consent_method == ON_THE_PAGE):
			return False

		return not frappe.get_system_settings("disable_document_sharing")

	def assign_to_sharer(self) -> None:
		"""A ToDo for the sharer, who also counts as the one who assigned it. So Frappe sends no notice: the
		daily digest tells the member how many friends wait, with no name. (assign_to.add checks the rights
		of the session, and here that is a guest.)"""
		frappe.get_doc(
			{
				"doctype": "ToDo",
				"allocated_to": self.shared_by,
				"assigned_by": self.shared_by,
				"reference_type": self.doctype,
				"reference_name": self.name,
				"description": _("A friend answered your link. Please make the first contact."),
				"date": self.due_at.date(),
			}
		).insert(ignore_permissions=True)

	def blank(self) -> None:
		"""Remove everything that tells who the friend is or what the friend said."""
		for fieldname in FRIEND_FIELDS:
			self.set(fieldname, None)

	@staticmethod
	def clear_old_logs(days: int = 730) -> None:
		"""Log Settings: delete replies older than the retention, with no Deleted Document."""
		cutoff = add_days(now_datetime(), -days)
		for name in frappe.get_all("Eit Response", {"creation": ("<", cutoff)}, pluck="name"):
			frappe.delete_doc(
				"Eit Response", name, force=True, ignore_permissions=True, delete_permanently=True
			)


def is_contact(value: str) -> bool:
	"""One plain email address, or a phone number that Frappe accepts."""
	if "@" in value:
		return "," not in value and validate_email_address(value) == value

	return validate_phone_number(value)


def withdraw(name: str) -> bool:
	"""The friend takes the reply back: blank it and close it. Safe to call twice.

	True when the church can have the reply already. The hand-over job then tells the church, so this
	function never calls another app.
	"""
	reply = frappe.get_doc("Eit Response", name, for_update=True)
	is_at_church = reply.hand_over in MAYBE_AT_CHURCH
	if reply.outcome == WITHDRAWN:
		return is_at_church

	reply.blank()
	reply.update({"status": "Closed", "outcome": WITHDRAWN, "closed_at": now_datetime(), "church_news": 0})
	if is_at_church:
		reply.update({"hand_over": "Withdrawing", "withdraw_asked_at": now_datetime()})
	else:
		reply.hand_over = "Not needed"

	reply.save(ignore_permissions=True)
	close_all_assignments(reply.doctype, reply.name, ignore_permissions=True)
	return is_at_church


def get_status_word(reply: dict) -> str:
	"""What the sharer may know about a reply: one word."""
	if reply["hand_over"] == "Sent":
		return "With the church"

	return reply["status"] if reply["status"] in ("Contacted", "Closed") else "Waiting"


def forget_sharer(user, method=None) -> None:
	"""User on_trash: a reply keeps no link to a deleted member, so the link does not stop the delete."""
	response = frappe.qb.DocType("Eit Response")
	frappe.qb.update(response).set(response.shared_by, None).where(response.shared_by == user.name).run()


def has_permission(doc, ptype=None, user=None) -> bool:
	"""Every member adds a reply (before_insert sets who shared it). Leaders and the assignee read it.

	P3 narrows leaders to the replies of their churches.
	"""
	user = user or frappe.session.user
	if ptype == "create":
		return user != "Guest"

	return is_leader(user) or (
		ptype in (None, "read") and user in frappe.parse_json(doc.get("_assign") or "[]")
	)


def get_permission_query_conditions(user: str | None = None, doctype: str | None = None) -> str:
	"""Leaders list every reply (P3 stub: P3 narrows leaders to their churches and adds the assignee)."""
	return "" if is_leader(user) else "1=0"
