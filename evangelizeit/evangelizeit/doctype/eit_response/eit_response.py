# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

from datetime import datetime
from zoneinfo import ZoneInfo

import frappe
from frappe import _
from frappe.desk.form.assign_to import close_all_assignments
from frappe.model import optional_fields, table_fields
from frappe.model.document import Document
from frappe.utils import (
	add_days,
	add_to_date,
	get_datetime,
	get_system_timezone,
	now_datetime,
	sanitize_html,
	validate_email_address,
	validate_phone_number,
)
from frappe.utils.global_search import sync_global_search

from evangelizeit import connections
from evangelizeit.church_sites import errors
from evangelizeit.contact import ON_THE_PAGE, TOLD_A_MEMBER, check_contact, is_email
from evangelizeit.evangelizeit.doctype.eit_friend.eit_friend import refuse_minor_member
from evangelizeit.member import MINOR
from evangelizeit.roles import is_leader
from evangelizeit.sharing import get_consent_wording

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
# hand_over. A Sent reply is Contacted until the church has processed its record, then Closed.
NOT_NEEDED = "Not needed"
WAITING = "Waiting"
QUEUED = "Queued"
SENT = "Sent"
FAILED = "Failed"
WITHDRAWING = "Withdrawing"
# What stays when the friend's details go. Every other field goes too, also one that a church adds (Customize
# Form).
KEPT_FIELDS = (
	"church",
	"closed_at",
	"consent_method",
	"consented_at",
	"contacted_at",
	"due_at",
	"hand_over",
	"handed_over_at",
	"is_adult",
	"language",
	"outcome",
	"page",
	"queued_at",
	"record_app",
	"shared_by",
	"source",
	"status",
	"withdraw_asked_at",
	"withdraw_token",
)
# What only the app sets. A save by a person, in the desk or through REST, cannot change these.
APP_FIELDS = (
	"church",
	"church_news",
	"closed_at",
	"consent_method",
	"consent_wording",
	"consented_at",
	"hand_over",
	"handed_over_at",
	"helper",
	"is_adult",
	"queued_at",
	"record_app",
	"reminded_at",
	"shared_by",
	"withdraw_asked_at",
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
	"""A reply from a friend. The leaders of its church and the person it is assigned to follow it up."""

	def check_if_latest(self):
		"""Forget the form first, as private.PrivateDocument does: it holds what the friend wrote."""
		frappe.local.form_dict.clear()
		super().check_if_latest()

	def before_insert(self):
		if not self.flags.from_guest_page:
			refuse_minor_member(frappe.session.user)

		self.set_source()
		self.check_wants()
		self.start_follow_up()

	def validate(self):
		# A church can make a field mandatory (Customize Form). No page, button or job of the app knows it, so
		# only the form in the desk asks for it.
		self.flags.ignore_mandatory = True
		self.email = self.contact if is_email(self.contact) else None
		if self.is_new():
			if not self.flags.from_guest_page:
				self.ask_church()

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
		if self.hand_over == WITHDRAWING and not self.flags.ignore_permissions:
			frappe.throw(_("The church does not know yet that this friend withdrew. Please delete it later."))

		# Frappe would keep the emails, and write the reply into a Deleted Document.
		self.blank()
		self.update({"owner": "Guest", "modified_by": "Guest"})

	def set_source(self) -> None:
		"""The guest page names the sharer itself. A member adds replies only as the one who shares."""
		if not self.flags.from_guest_page and not is_leader():
			self.update({"shared_by": frappe.session.user, "church": None})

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
		"""The server sets the state of a new reply, whatever a request sends. It asks no other app."""
		if not self.flags.from_guest_page:
			self.withdraw_token = frappe.generate_hash(length=32)

		# Permission level 1: Frappe empties it in an insert by somebody who may not read it.
		self.flags.ignore_permlevel_for_fields = ["withdraw_token"]
		self.consented_at = now_datetime()
		self.consent_method = self.consent_method or TOLD_A_MEMBER
		self.status = "Waiting"
		hours = frappe.db.get_single_value("Eit Settings", "first_contact_hours")
		self.due_at = add_to_date(now_datetime(), hours=hours)
		self.hand_over = NOT_NEEDED
		for fieldname in (
			"helper",
			"outcome",
			"result_note",
			"contacted_at",
			"closed_at",
			"reminded_at",
			"queued_at",
			"handed_over_at",
			"withdraw_asked_at",
			"record_app",
			"hand_over_error",
		):
			self.set(fieldname, None)

	def ask_church(self) -> None:
		"""Whose reply this is, who answers it, and whether it goes to the church. A reply from a guest page
		is saved before this (evangelizeit.api.guest)."""
		self.find_church()
		if self.is_for_sharer:
			self.update({"status": "Assigned", "helper": self.shared_by})

		self.start_hand_over()

	def find_church(self) -> None:
		"""Ask for the church of the member. The job asks again just before a reply goes, because the sharer
		of a link can have moved. A church that a leader chose stays, while there is such a church. No answer
		changes nothing."""
		is_from_link = self.shared_by and self.consent_method == ON_THE_PAGE
		if is_from_link or not self.church or connections.get_home_church(self.church) != self.church:
			self.church = connections.get_member_church(self.shared_by or self.owner) or self.church

	@property
	def is_for_sharer(self) -> bool:
		"""A friend who answers a page of a member hears from that member.

		A friend who says yes to the church (no page, or told in person) waits for the leaders. So does a
		reply of someone under the adult age, so that a leader decides on the first contact, and a reply to a
		member under it, who gets no contact details of a stranger. While document sharing is off, a member
		cannot be assigned, so then every reply waits for the leaders.
		"""
		if not (self.is_adult and self.shared_by and self.page and self.consent_method == ON_THE_PAGE):
			return False

		if connections.get_age_status(self.shared_by) == MINOR:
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

	@property
	def never_went(self) -> bool:
		"""It failed the check when it arrived, so the job never sent it."""
		return self.hand_over == FAILED and not self.queued_at

	@property
	def can_go_to_church(self) -> bool:
		return not self.is_blank and connections.can_hand_over(self.church)

	@property
	def may_be_handed_over(self) -> bool:
		"""After the first contact. The friend's consent covers a hand-over after no answer too. A wrong
		contact, or a friend who is not interested, stays here."""
		is_wanted = self.outcome == REACHED or (self.outcome == NO_REPLY and self.consent_method)
		return bool(is_wanted and self.can_go_to_church)

	def start_hand_over(self) -> None:
		"""A new reply waits for the first contact, or goes to the church at once when the church chose that.

		A reply that the church can never take shows why now, and still waits here for its first contact.
		"""
		if not self.can_go_to_church:
			return

		try:
			check_contact(self.get_contact())
		except errors.ChurchRefused as error:
			self.hand_over = FAILED
			self.hand_over_error = str(error)
			return

		is_at_once = frappe.db.get_single_value("Eit Settings", "hand_over_at_once")
		if is_at_once and self.has_current_consent:
			self.queue()
		else:
			self.hand_over = WAITING

	@property
	def has_current_consent(self) -> bool:
		"""An answer that a friend gave on a member's phone can wait there for a signal, and a leader can change
		the consent text meanwhile. The older text may not name the church, so a person looks first."""
		if self.consent_method != ON_THE_PAGE:
			return True

		return self.consent_wording == get_consent_wording(self.language or "en")

	def queue(self) -> None:
		"""The next run of the job (jobs/hand_over.py) hands the reply to its church."""
		self.update({"hand_over": QUEUED, "queued_at": now_datetime(), "hand_over_error": None})
		if self.status == CLOSED:
			self.status = CONTACTED  # Closed would say that the church processed it.

	def keep_here(self) -> None:
		"""It does not go to the church, so our own people follow up. Their 30 days begin now, because
		validate notes the time again."""
		self.update({"hand_over": NOT_NEEDED, "hand_over_error": None, "closed_at": None})

	def get_contact(self) -> dict:
		"""The reply as a church takes it, with None for what is empty (evangelizeit.contact)."""
		is_email = "@" in (self.contact or "")
		source = frappe.db.get_value("Eit Page", self.page, "title") if self.page else self.source
		# With the zone of this site, because a church website can be in another one.
		zone = ZoneInfo(get_system_timezone())
		consented_at = self.consented_at and get_datetime(self.consented_at).replace(tzinfo=zone).isoformat()
		return {
			"reference": self.name,
			"source_app": "Evangelizeit",
			"first_name": self.first_name,
			"last_name": self.last_name or None,
			"email": self.contact if is_email else None,
			"phone": self.contact if self.contact and not is_email else None,
			"address": self.address or None,
			"message": self.message or None,
			"wants": (self.wants or "").split(),
			"how_heard": f"Evangelizeit: {source}"[:140] if source else "Evangelizeit",
			"church": self.church or None,
			"language": self.language or None,
			"church_news": bool(self.church_news),
			"consent_method": self.consent_method or None,
			"consent_wording": self.consent_wording or None,
			"consented_at": consented_at,
			"is_adult": bool(self.is_adult),
		}

	def close(self, outcome: str, note: str, last_name: str, to_church: bool) -> None:
		"""Keep how the first contact went. *to_church* asks to hand the reply over; validate queues it."""
		if outcome not in OUTCOMES:
			frappe.throw(_("Choose how the first contact went."))

		self.update({"outcome": outcome, "result_note": note or None})
		if last_name:
			self.last_name = last_name

		to_church = to_church and self.may_be_handed_over
		is_started = self.hand_over in (QUEUED, SENT, FAILED) and not self.never_went
		if not is_started or (to_church and self.hand_over == FAILED):
			self.hand_over = WAITING if to_church else NOT_NEEDED

		self.status = CONTACTED if outcome == REACHED or self.hand_over != NOT_NEEDED else CLOSED

	def finish_first_contact(self) -> None:
		"""A reply that is contacted or closed, in the app or in the desk, goes to its church when it can."""
		self.helper = None
		self.closed_at = self.closed_at or now_datetime()
		if self.outcome in OUTCOMES or self.status == CONTACTED:
			self.contacted_at = self.contacted_at or now_datetime()

		if self.hand_over != WAITING or self.outcome not in OUTCOMES:
			return

		if self.may_be_handed_over:
			self.queue()
		else:
			self.hand_over = NOT_NEEDED

	def refuse_filling_in_again(self) -> None:
		"""What a friend took back must not come back, from the list or from a form that was open."""
		if self.get_doc_before_save().is_blank:
			frappe.throw(_("This friend's details are deleted, so there is nothing more to do here."))

	def refuse_app_fields(self) -> None:
		"""A read-only field is only read only in the form, so REST could name another church or a record."""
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
		"""Log Settings: delete replies older than the retention, with no Deleted Document. One whose
		withdrawal waits stays, or the church would never hear of it."""
		old = {"creation": ("<", add_days(now_datetime(), -days)), "hand_over": ("!=", WITHDRAWING)}
		for name in frappe.get_all("Eit Response", old, pluck="name"):
			frappe.delete_doc(
				"Eit Response", name, force=True, ignore_permissions=True, delete_permanently=True
			)


def delete_added(reply: str, since: datetime) -> None:
	"""Delete everything that people and Frappe added to a reply that came at *since*.

	What others save meanwhile is not visible here. It keeps its reference, so the daily job finds it
	(jobs/hand_over.py). Frappe's delete_dynamic_links would only unlink such an email.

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


def withdraw(name: str) -> bool:
	"""The friend takes the reply back: blank it and close it. Safe to call twice.

	Lock the reply and commit before this, because the job can hold the reply for long. Only a new
	transaction shows what people added meanwhile, and that has to go too.

	True when the church can have the reply already. The hand-over job then tells the church, so this
	function never calls another app.
	"""
	reply = frappe.get_doc("Eit Response", name, for_update=True)
	is_at_church = bool(reply.record_app) and reply.hand_over != WITHDRAWN
	if reply.outcome == WITHDRAWN:
		return is_at_church

	reply.blank()
	reply.update({"status": CLOSED, "outcome": WITHDRAWN, "closed_at": now_datetime()})
	if is_at_church:
		# The job counts its own reminders from here (jobs/hand_over.py).
		reply.update({"hand_over": WITHDRAWING, "withdraw_asked_at": now_datetime(), "reminded_at": None})
	else:
		reply.hand_over = NOT_NEEDED

	reply.save(ignore_permissions=True)
	# The list of the member who asked for help says that the team has the name, as long as this is set.
	for friend in frappe.get_all("Eit Friend", {"response_id": name}, pluck="name"):
		frappe.db.set_value("Eit Friend", friend, "response_id", None, update_modified=False)

	return is_at_church


def withdraw_own(deletion, method=None) -> None:
	"""Personal Data Deletion Request on_change: take back what this individual sent for themselves. Their
	address has the name of the request by then, and before that this finds nothing. A friend whose reply they
	saved can still take it back with its own link."""
	for name in frappe.get_all("Eit Response", {"email": deletion.name}, pluck="name"):
		withdraw(name)


def get_status_word(reply: dict) -> str:
	"""What the sharer may know about a reply: one word. A reply is with the church once the church processed it."""
	if reply["hand_over"] == SENT and reply["status"] == CLOSED:
		return "With the church"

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


def can_lead(user: str, church: str | None) -> bool:
	"""The user leads the church that the reply belongs to."""
	return is_leader(user) and has_reply(
		connections.get_leader_churches(user), connections.get_home_church(church)
	)


def has_reply(churches: list[str] | None, home: str | None) -> bool:
	"""A reply of the church *home* is for a leader of *churches* (None: of every church).

	With church websites, a reply that names no church is for every leader, such as one from before the
	connection. An app on this site gives it to its main church, and is silent when home is None.
	"""
	return churches is None or home in churches or (not home and connections.uses_church_sites())


def has_permission(doc, ptype=None, user=None) -> bool:
	"""Every member adds a reply (before_insert sets who shared it). Leaders of its church work it, and the
	person it is assigned to reads it.

	The church and the assignee come from the database, because *doc* holds what a request wants to save.
	The assignee is the helper field, not _assign: any member can make a ToDo on a reply and get into _assign.
	It is not named assigned_to, because Frappe's own assignment writes a field of that name with no check.
	"""
	user = user or frappe.session.user
	if ptype == "create":
		return user != "Guest"

	kept = doc.name and frappe.db.get_value(doc.doctype, doc.name, ["church", "helper"], as_dict=True)
	reply = kept or doc
	if can_lead(user, reply.church):
		return True

	return ptype in (None, "read") and bool(reply.helper) and reply.helper == user


def get_permission_query_conditions(user: str | None = None, doctype: str | None = None) -> str:
	"""Leaders list the replies of their churches, and everyone the replies assigned to them."""
	user = user or frappe.session.user
	table = "`tabEit Response`"
	assigned = f"{table}.helper = {frappe.db.escape(user)}"
	if not is_leader(user):
		return assigned

	churches = connections.get_leader_churches(user)
	if churches is None:
		return ""

	options = [assigned]
	if churches:
		options.append(f"{table}.church in ({escape_all(churches)})")

	# See has_reply.
	ids = connections.get_church_ids()
	if ids and ids[0] in churches:
		options.append(f"ifnull({table}.church, '') not in ({escape_all(ids)})")
	elif connections.uses_church_sites():
		options.append(f"ifnull({table}.church, '') = ''")

	return f"({' or '.join(options)})"


def escape_all(values: list[str]) -> str:
	return ", ".join(frappe.db.escape(value) for value in values)
