# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

from datetime import datetime

import frappe
from frappe import _
from frappe.desk.form.assign_to import close_all_assignments
from frappe.model import optional_fields, table_fields
from frappe.model.document import Document
from frappe.utils import (
	add_days,
	add_to_date,
	now_datetime,
	sanitize_html,
	validate_email_address,
	validate_phone_number,
)
from frappe.utils.global_search import sync_global_search

from evangelizeit.roles import is_leader

WANTS = ("trusted", "question", "pray", "visit")
# The team can answer these only with a phone number or an email address.
WANTS_WITH_CONTACT = {"question", "visit"}
# status
OPEN_STATUSES = ("Waiting", "Assigned")
CONTACTED = "Contacted"
CLOSED = "Closed"
# outcome
REACHED = "Reached"
NO_REPLY = "No reply"
OUTCOMES = (REACHED, NO_REPLY, "Wrong contact", "Not interested")
WITHDRAWN = "Withdrawn"
# consent_method
ON_THE_PAGE = "On the page"
TOLD_A_MEMBER = "Told a member"
# What stays when the friend's details go. Every other field goes too, also one that a church adds (Customize
# Form).
KEPT_FIELDS = (
	"closed_at",
	"consent_method",
	"consented_at",
	"contacted_at",
	"due_at",
	"is_adult",
	"language",
	"outcome",
	"page",
	"shared_by",
	"source",
	"status",
	"withdraw_token",
)
# What only the app sets. A save by a person, in the desk or through REST, cannot change these.
APP_FIELDS = (
	"church_news",
	"closed_at",
	"consent_method",
	"consent_wording",
	"consented_at",
	"helper",
	"is_adult",
	"reminded_at",
	"shared_by",
	"withdraw_token",
)
# What people and Frappe add to a reply, or to something that was added. It can name the friend, so it goes
# when the reply is blanked.
ADDED_DOCTYPES = (
	("File", "attached_to_doctype", "attached_to_name"),
	("Communication", "reference_doctype", "reference_name"),
	("Communication", "timeline_links.link_doctype", "timeline_links.link_name"),
	# When somebody deletes an email by hand, Frappe takes its answers off it. This field keeps the name.
	("Communication", None, "in_reply_to"),
	("Email Queue", "reference_doctype", "reference_name"),
	("Email Queue", None, "communication"),
	("ToDo", "reference_type", "reference_name"),
	("Comment", "reference_doctype", "reference_name"),
	("Tag Link", "document_type", "document_name"),
	("Reminder", "reminder_doctype", "reminder_docname"),
	("Milestone", "reference_type", "reference_name"),
	("Automation Run", "reference_doctype", "reference_name"),
	("Automation Trigger Queue", "ref_doctype", "ref_name"),
	("Automation Event Subscription", None, "run"),
	("Webhook Request Log", "reference_doctype", "reference_document"),
	("Error Log", "reference_doctype", "reference_name"),
)
# What only Frappe adds. Nothing is ever added to such a row, so no controller has to delete it.
LOG_DOCTYPES = (
	("Version", "ref_doctype", "docname"),
	("Notification Log", "document_type", "document_name"),
	("Email Unsubscribe", "reference_doctype", "reference_name"),
	("DocShare", "share_doctype", "share_name"),
	("Document Follow", "ref_doctype", "ref_docname"),
	("View Log", "reference_doctype", "reference_name"),
	("Submission Queue", "ref_doctype", "ref_docname"),
)


class EitResponse(Document):
	"""A reply from a friend. The leaders and the person it is assigned to follow it up."""

	def check_if_latest(self):
		"""Forget the form first, as private.PrivateDocument does: it holds what the friend wrote."""
		frappe.local.form_dict.clear()
		super().check_if_latest()

	def before_insert(self):
		self.set_source()
		self.check_wants()
		self.start_follow_up()

	def validate(self):
		# A church can make a field mandatory (Customize Form). No page, button or job of the app knows it, so
		# only the form in the desk asks for it.
		self.flags.ignore_mandatory = True
		self.email = self.contact if "@" in (self.contact or "") and is_contact(self.contact) else None
		if self.is_new():
			if not self.flags.from_guest_page:
				self.choose_helper()

			return

		if not self.flags.ignore_permissions:
			self.refuse_filling_in_again()
			self.refuse_app_fields()
			if self.has_value_changed("first_name"):
				self.check_first_name()

		if self.status in OPEN_STATUSES:
			self.closed_at = None
		else:
			self.finish_first_contact()

	def on_update(self):
		if self.status not in OPEN_STATUSES and self.has_value_changed("status"):
			close_all_assignments(self.doctype, self.name, ignore_permissions=True)

		if self.is_blank:
			# The friend can be signed in, and a version would keep the texts.
			self.db_set({"owner": "Guest", "modified_by": "Guest"}, update_modified=False)
			self.flags.ignore_version = True

	def after_insert(self):
		if self.status == "Assigned":
			self.assign_to_sharer()

	def on_trash(self):
		# Frappe would keep the emails, and write the reply into a Deleted Document.
		self.blank()
		self.update({"owner": "Guest", "modified_by": "Guest"})

	def set_source(self) -> None:
		"""The guest page names the sharer itself. A member adds replies only as the one who shares."""
		if not self.flags.from_guest_page and not is_leader():
			self.shared_by = frappe.session.user

	def check_first_name(self) -> None:
		"""Without one, a reply counts as blanked. Frappe empties a name such as <Lydia> after this check."""
		if not (sanitize_html(self.first_name) or "").strip():
			frappe.throw(_("Please give a first name."))

	def check_wants(self) -> None:
		self.check_first_name()
		self.wants = "\n".join(want for want in (self.wants or "").split() if want in WANTS)
		self.contact = (self.contact or "").strip()
		if self.contact and not is_contact(self.contact):
			frappe.throw(_("Please check the phone number or the email address."))

		needs_contact = WANTS_WITH_CONTACT.intersection(self.wants.split()) or not self.wants
		if needs_contact and not self.contact:
			frappe.throw(_("Please give a phone number or an email address, so that we can answer."))

		if not (self.contact and self.is_adult):
			self.church_news = 0

	def start_follow_up(self) -> None:
		"""The server sets the state of a new reply, whatever a request sends."""
		if not self.flags.from_guest_page:
			self.withdraw_token = frappe.generate_hash(length=32)

		# Permission level 1: Frappe empties it in an insert by somebody who may not read it.
		self.flags.ignore_permlevel_for_fields = ["withdraw_token"]
		self.consented_at = now_datetime()
		self.consent_method = self.consent_method or TOLD_A_MEMBER
		self.status = "Waiting"
		hours = frappe.db.get_single_value("Eit Settings", "first_contact_hours")
		self.due_at = add_to_date(now_datetime(), hours=hours)
		for fieldname in (
			"helper",
			"outcome",
			"result_note",
			"contacted_at",
			"closed_at",
			"reminded_at",
		):
			self.set(fieldname, None)

	def choose_helper(self) -> None:
		"""Who answers it. A reply from a guest page is saved before this (evangelizeit.api.guest)."""
		if self.is_for_sharer:
			self.update({"status": "Assigned", "helper": self.shared_by})

	@property
	def is_for_sharer(self) -> bool:
		"""A friend who answers a page of a member hears from that member.

		A friend who says yes to the church (no page, or told in person) waits for the leaders. So does a
		reply of someone under the adult age, so that a leader decides on the first contact. While document
		sharing is off, a member cannot be assigned, so then every reply waits for the leaders.
		"""
		if not (self.is_adult and self.shared_by and self.page and self.consent_method == ON_THE_PAGE):
			return False

		return not frappe.db.get_single_value("System Settings", "disable_document_sharing")

	def assign_to_sharer(self) -> None:
		"""A ToDo for the sharer, who also counts as the one who assigned it. So Frappe sends no notice with a
		link to the desk: Today shows the reply. (assign_to.add checks the rights of the session, and here
		that is a guest.)"""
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

	@property
	def is_blank(self) -> bool:
		"""The friend's details are gone. Every reply has a first name until then."""
		return not self.first_name

	def close(self, outcome: str, note: str) -> None:
		"""Keep how the first contact went."""
		if outcome not in OUTCOMES:
			frappe.throw(_("Choose how the first contact went."))

		self.update({"outcome": outcome, "result_note": note or None})
		self.status = CONTACTED if outcome == REACHED else CLOSED

	def finish_first_contact(self) -> None:
		"""A reply that is contacted or closed, in the app or in the desk, has no helper any more."""
		self.helper = None
		self.closed_at = self.closed_at or now_datetime()
		if self.outcome in OUTCOMES or self.status == CONTACTED:
			self.contacted_at = self.contacted_at or now_datetime()

	def refuse_filling_in_again(self) -> None:
		"""What a friend took back must not come back, from the list or from a form that was open."""
		if self.get_doc_before_save().is_blank:
			frappe.throw(_("This friend's details are deleted, so there is nothing more to do here."))

	def refuse_app_fields(self) -> None:
		"""A read-only field is only read only in the form, so REST could change it."""
		changed = next((field for field in APP_FIELDS if self.has_value_changed(field)), None)
		if changed:
			label = _(self.meta.get_label(changed))
			frappe.throw(_("{0} is set by the app, so you cannot change it.").format(label))

		if self.outcome == WITHDRAWN and self.has_value_changed("outcome"):
			frappe.throw(_("To withdraw this reply, use its delete link or Follow-up in the app."))

	def blank(self, keep_wants: bool = False) -> None:
		"""Remove everything that tells who the friend is or what the friend said, also what was added.

		After 30 days the reply keeps what the friend asked for (keep_wants). A withdrawal keeps nothing.
		"""
		kept = (*KEPT_FIELDS, "wants") if keep_wants else KEPT_FIELDS
		for field in self.meta.fields:
			if field.fieldname not in kept:
				self.set(field.fieldname, [] if field.fieldtype in table_fields else None)

		for fieldname in optional_fields:
			self.set(fieldname, None)

		sync_global_search()  # A text that waits for the search index would come back after this.
		delete_added(self.name, self.creation)

		# A save does not write these, and a tag can name the friend.
		desk_fields = {"_user_tags": None, "_comments": None, "_assign": None}
		frappe.db.set_value(self.doctype, self.name, desk_fields, update_modified=False)

	@staticmethod
	def clear_old_logs(days: int = 730) -> None:
		"""Log Settings: delete replies older than the retention, with no Deleted Document."""
		old = {"creation": ("<", add_days(now_datetime(), -days))}
		for name in frappe.get_all("Eit Response", old, pluck="name"):
			frappe.delete_doc(
				"Eit Response", name, force=True, ignore_permissions=True, delete_permanently=True
			)


def delete_added(reply: str, since: datetime) -> None:
	"""Delete everything that people and Frappe added to a reply that came at *since*.

	What others save meanwhile is not visible here. It keeps its reference, so the daily job finds it
	(jobs/follow_up.py). Frappe's delete_dynamic_links would only unlink such an email.

	A delete that has to search can lock the whole table, and somebody else can take a reply back right now. So
	search first and delete by name.
	"""
	added = get_added(reply, since)
	doctypes, names = zip(*added, strict=True)
	for doctype, name in reversed(added[1:]):  # The reply itself stays.
		# In its on_trash, Frappe lets nobody but Administrator delete an email that was sent.
		options = {"ignore_on_trash": doctype == "Email Queue", "delete_permanently": True}
		frappe.delete_doc(doctype, name, force=True, ignore_permissions=True, **options)

	for log_doctype, type_field, name_field in LOG_DOCTYPES:
		filters = {type_field: ("in", doctypes), name_field: ("in", names)}
		for log in frappe.get_all(log_doctype, filters, pluck="name"):
			frappe.db.delete(log_doctype, {"name": log})

	frappe.db.delete("__global_search", {"doctype": ("in", doctypes), "name": ("in", names)})

	# Frappe noted the name of each file, and who deleted the rest. That can be the friend.
	subjects = [f"{_(doctype)} {name}" for doctype, name in added]
	notes = {"reference_name": ("in", names), "subject": ("in", subjects)}
	about = {"reference_doctype": ("in", doctypes)}
	for note in frappe.get_all("Comment", about, or_filters=notes, pluck="name"):
		frappe.db.delete("Comment", {"name": note})


def get_added(reply: str, since: datetime) -> list[tuple[str, str]]:
	"""The reply, what was added to it, and what was added to that, each as doctype and name: an answer sent
	from the form of an email names the email, not the reply. Also what somebody deleted by hand, and the copy
	that Frappe kept of it.

	Each round finds in one go what names anything from the last round, because a search in a text reads every
	row, and the friend waits for it.
	"""
	kinds = [row[0] for row in (*ADDED_DOCTYPES, *LOG_DOCTYPES)]
	added, new = [], [("Eit Response", reply)]
	while new:
		added += new
		doctypes, names = zip(*new, strict=True)
		new = []
		for doctype, type_field, name_field in ADDED_DOCTYPES:
			filters = {name_field: ("in", names)}
			if type_field:
				filters[type_field] = ("in", doctypes)
			elif name_field == "in_reply_to":
				# An answer on another record, such as a Contact, stays.
				filters["reference_name"] = ("is", "not set")

			new += [(doctype, name) for name in frappe.get_all(doctype, filters, pluck="name")]

		for log in search_text("Error Log", "metadata", names, since):  # A form that failed.
			new.append(("Error Log", log.name))

		for copy in search_text("Deleted Document", "data", names, since):
			if copy.deleted_doctype in kinds:
				new += [("Deleted Document", copy.name), (copy.deleted_doctype, copy.deleted_name)]

		new = [row for row in dict.fromkeys(new) if row not in added]

	return added


def search_text(doctype: str, field: str, names: tuple[str, ...], since: datetime) -> list[dict]:
	"""The rows since then whose text holds one of these names. A name is random, so nothing else holds it."""
	table = frappe.qb.DocType(doctype)
	query = frappe.qb.from_(table).select("*").where(table.creation >= since)
	return query.where(table[field].rlike(f'"({"|".join(names)})')).run(as_dict=True)


def is_contact(value: str) -> bool:
	"""One plain email address, or a phone number that Frappe accepts."""
	if "@" in value:
		return "," not in value and validate_email_address(value) == value

	return validate_phone_number(value)


def withdraw(name: str) -> None:
	"""The friend takes the reply back: blank it and close it. Safe to call twice.

	Lock the reply and commit before this, because the job can hold the reply for long. Only a new
	transaction shows what people added meanwhile, and that has to go too.
	"""
	reply = frappe.get_doc("Eit Response", name, for_update=True)
	if reply.outcome == WITHDRAWN:
		return

	reply.blank()
	reply.update({"status": CLOSED, "outcome": WITHDRAWN, "closed_at": now_datetime()})
	reply.save(ignore_permissions=True)
	# The list of the member who asked for help says that the team has the name, as long as this is set.
	for friend in frappe.get_all("Eit Friend", {"response_id": name}, pluck="name"):
		frappe.db.set_value("Eit Friend", friend, "response_id", None, update_modified=False)


def withdraw_own(deletion, method=None) -> None:
	"""Personal Data Deletion Request on_change: take back what this individual sent for themselves. Their
	address has the name of the request by then, and before that this finds nothing. A friend whose reply they
	saved can still take it back with its own link."""
	for name in frappe.get_all("Eit Response", {"email": deletion.name}, pluck="name"):
		withdraw(name)


def get_status_word(reply: dict) -> str:
	"""What the sharer may know about a reply: one word."""
	return reply["status"] if reply["status"] in (CONTACTED, CLOSED) else "Waiting"


def forget_sharer(user, method=None) -> None:
	"""User on_trash, and the end of a data deletion request, which only renames the login and turns it off:
	no reply keeps a link to the member, so nothing stops the delete.

	What that member had to answer waits for the team again.
	"""
	response = frappe.qb.DocType("Eit Response")
	frappe.qb.update(response).set(response.shared_by, None).where(response.shared_by == user.name).run()
	assigned = response.helper == user.name
	frappe.qb.update(response).set(response.status, "Waiting").set(response.reminded_at, None).where(
		assigned & (response.status == "Assigned")
	).run()
	# Frappe leaves the old address in _assign, and the ToDo open.
	frappe.qb.update(response).set(response.helper, None).set(response._assign, None).where(assigned).run()
	frappe.db.delete("ToDo", {"reference_type": "Eit Response", "allocated_to": user.name, "status": "Open"})


def has_permission(doc, ptype=None, user=None) -> bool:
	"""Every member adds a reply (before_insert sets who shared it). Leaders work it, and the person it is
	assigned to reads it.

	The assignee comes from the database, because *doc* holds what a request wants to save.
	The assignee is the helper field, not _assign: any member can make a ToDo on a reply and get into _assign.
	It is not named assigned_to, because Frappe's own assignment writes a field of that name with no check.
	"""
	user = user or frappe.session.user
	if ptype == "create":
		return user != "Guest"

	if is_leader(user):
		return True

	kept = doc.name and frappe.db.get_value(doc.doctype, doc.name, ["helper"], as_dict=True)
	reply = kept or doc
	return ptype in (None, "read") and bool(reply.helper) and reply.helper == user


def get_permission_query_conditions(user: str | None = None, doctype: str | None = None) -> str:
	"""Leaders list every reply, and everyone else the replies assigned to them."""
	user = user or frappe.session.user
	return "" if is_leader(user) else f"`tabEit Response`.helper = {frappe.db.escape(user)}"
