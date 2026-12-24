# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""A reply that the friend took back: what the friend wrote, and who they are, is nowhere in the database.

TestWholeDatabase works a reply as people do, with all that Frappe keeps about it, takes it back and searches
every text column of every table. TestEveryFieldAndTable fills each field of a reply, and plants a row in each
table that can name one, which it reads from the metadata. So a field or a table that comes later fails here
until it goes with the text too, or until a list below says why it stays. TestMyData takes a reply back with
Frappe's own "Delete my data".
"""

import json
import os
import re
from collections import defaultdict
from collections.abc import Iterator
from unittest.mock import patch
from urllib.parse import quote

import frappe
from frappe.automation.doctype.reminder.reminder import create_new_reminder
from frappe.core.doctype.communication.email import make as send_email
from frappe.custom.doctype.property_setter.property_setter import make_property_setter
from frappe.desk.doctype.tag.tag import DocTags
from frappe.desk.form import assign_to
from frappe.desk.like import toggle_like
from frappe.model import display_fieldtypes, table_fields
from frappe.model.meta import Meta
from frappe.utils import add_days, now_datetime
from frappe.utils.global_search import sync_global_search
from frappe.website.doctype.personal_data_download_request.personal_data_download_request import get_user_data

from evangelizeit import member
from evangelizeit.api import follow_up, guest
from evangelizeit.evangelizeit.doctype.eit_response.eit_response import (
	ADDED_DOCTYPES,
	LOG_DOCTYPES,
	search_text,
	withdraw,
)
from evangelizeit.evangelizeit.doctype.eit_response.test_eit_response import (
	BY_EMAIL,
	get_open_todos,
	make_reply,
)
from evangelizeit.jobs.hand_over import run_daily
from evangelizeit.tests import fake_people
from evangelizeit.tests.fake_church_site import FakeChurchSite
from evangelizeit.tests.test_follow_up import make_email_account
from evangelizeit.tests.test_hand_over import HandOverTestCase, use_church_app
from evangelizeit.tests.users import DESK_LEADER_USER, MEMBER_A, SYSTEM_MANAGER_USER, make_user

DOCTYPE = "Eit Response"
# A friend who has a login here and is signed in.
FRIEND = "eit-friend@example.com"
# What the friend writes, in words that no site holds before.
DETAILS = {
	"first_name": "Zylphaxa",
	"contact": "brontavix@example.com",
	"address": "16 Vrimsolt Lane",
	"message": "Is the glorvex for me too?",
	"wants": "question\nvisit",
}
WORDS = ("Zylphaxa", "Quorvendish", "brontavix", "Vrimsolt", "glorvex")
# What people write about it.
NOTE = "Zylphaxa Quorvendish of 16 Vrimsolt Lane asks about the glorvex."

# What stays filled in a reply that was taken back. None of it says who the friend is or what they said.
KEPT_FIELDS = {
	"language",
	"consent_method",
	"consented_at",
	"is_adult",
	"withdraw_token",
	"source",
	"page",
	"shared_by",
	"church",
	"status",
	"outcome",
	"due_at",
	"contacted_at",
	"closed_at",
	"hand_over",
	"handed_over_at",
	"queued_at",
	"withdraw_asked_at",
	"record_app",
}
# The ways to name a reply, or what was added to one, in a row that stays, by why.
KEPT_ROWS = {
	"It holds a key, a right, a state or a setting.": {
		"Auto Repeat.reference_document",
		"Document Share Key.reference_docname",
		"Permission Log.for_document",
		"Permission Log.reference",
		"User Permission.for_value",
		"Workflow Action.reference_name",
	},
	"It is the private list of a member, who knows the friend.": {"Eit Friend.response_id"},
	"Neither the form of a reply nor Frappe makes such a row about one.": {
		"Activity Log.link_name",
		"Activity Log.reference_name",
		"Activity Log.timeline_name",
		"Discussion Topic.reference_docname",
		"Dynamic Link.link_name",
		"Event Participants.reference_docname",
		"Event.reference_docname",
		"Integration Request.reference_docname",
		"Notification Log.source_name",
	},
	"It has a reference beside this field, and goes by that.": {"Automation Event Subscription.resume_queue"},
	"A file that somebody attached is no folder.": {"File.folder"},
	"A reply is blank before Frappe writes this.": {"Deleted Document.deleted_name"},
}
# A text that TestEveryFieldAndTable plants.
WORD = "mirquat"


def find(*words: str) -> dict[str, dict[str, int]]:
	"""The text columns of the whole database that hold one of the words: {table: {column: rows}}."""
	columns = defaultdict(list)
	for table, column in frappe.db.sql(
		"""select table_name, column_name from information_schema.columns
		where table_schema = database() and character_set_name is not null"""
	):
		columns[table].append(column)

	found = {}
	for table, names in columns.items():
		counts = [f"sum({' or '.join([f'`{name}` like %s'] * len(words))})" for name in names]
		values = [f"%{word}%" for _name in names for word in words]
		hits = frappe.db.sql(f"select {', '.join(counts)} from `{table}`", values)[0]
		if rows := {name: int(count) for name, count in zip(names, hits, strict=True) if count}:
			found[table.removeprefix("tab")] = rows

	return found


def clean_up() -> None:
	"""The search index waits in Redis, and no rollback changes its table or the Error Log (MyISAM)."""
	sync_global_search()
	for word in (*WORDS, WORD):
		frappe.db.delete("__global_search", {"content": ("like", f"%{word}%")})
		frappe.db.delete("Error Log", {"metadata": ("like", f"%{word}%")})


def get_ways_to_name(doctype: str) -> Iterator[tuple[str, str | None, str]]:
	"""(table, type field, name field) of each way in which a row of Frappe or Evangelizeit names a record."""
	modules = frappe.get_all("Module Def", {"app_name": ("in", ("frappe", "evangelizeit"))}, pluck="name")
	tables = {"module": ("in", modules), "issingle": 0, "is_virtual": 0}
	for table in frappe.get_all("DocType", tables, pluck="name"):
		meta = frappe.get_meta(table)
		for field in meta.fields:
			if field.fieldtype == "Link" and field.options == doctype:
				yield table, None, field.fieldname
			elif field.fieldtype == "Dynamic Link" and can_name(meta.get_field(field.options), doctype):
				yield table, field.options, field.fieldname
			elif field.fieldtype == "Data" and (type_field := get_type_field(meta, field.fieldname)):
				yield table, type_field, field.fieldname
			elif field.fieldtype == "Data" and field.fieldname == f"{doctype.split()[-1].lower()}_id":
				yield table, None, field.fieldname


def can_name(type_field, doctype: str) -> bool:
	return type_field.fieldtype != "Select" or doctype in (type_field.options or "").split("\n")


def get_type_field(meta: Meta, name_field: str) -> str | None:
	"""The field with the doctype of the record that a text field such as attached_to_name names."""
	match = re.fullmatch(r"(.*?)_?(?:docname|name|document)", name_field)
	of_links = [field.options for field in meta.fields if field.fieldtype == "Dynamic Link"]
	return next(
		(
			field.fieldname
			for field in meta.fields
			if match
			and (field.options == "DocType" or field.fieldname.endswith("_doctype"))
			and field.fieldname not in of_links
			and field.fieldname.startswith(match[1])
		),
		None,
	)


def plant(table: str, name: str, **values) -> str:
	"""A row with a text of its own in each field that takes one."""
	row = frappe.new_doc(table)
	row.update({field.fieldname: get_value(field, name) for field in row.meta.fields if is_text(field)})
	row.update(values)
	row.set_new_name(force=True)
	row.db_insert()
	return row.name


def plant_parent(table: str, name: str) -> dict[str, str]:
	"""A record for a row of this child table, as the fields of the row that name it."""
	of_table = {"options": table, "fieldtype": ("in", table_fields)}
	doctype, fieldname = frappe.db.get_value("DocField", of_table, ["parent", "fieldname"])
	return {"parenttype": doctype, "parentfield": fieldname, "parent": plant(doctype, name)}


def is_text(field) -> bool:
	column, _length = frappe.db.type_map.get(field.fieldtype, ("", ""))
	is_choice = field.fieldtype in ("Link", "Dynamic Link", "Select")
	return column in ("varchar", "text", "longtext", "json") and not is_choice


def get_value(field, name: str):
	"""A value for a field of any type. A long text names the record too, because the log of a form that
	failed names it only in there."""
	column, _length = frappe.db.type_map[field.fieldtype]
	if field.fieldtype == "Link":
		return frappe.db.get_value(field.options, {})

	if field.fieldtype == "Select":
		return field.options.split("\n")[-1]

	if column in ("varchar", "text"):
		return f"{WORD}{frappe.generate_hash(length=10)}@example.com"

	if column in ("longtext", "json"):
		return json.dumps({"reference_name": name, "text": WORD})

	return now_datetime() if column in ("date", "datetime") else 1


class TestWholeDatabase(HandOverTestCase):
	def setUp(self):
		super().setUp()
		make_user(FRIEND, "Fred")
		make_email_account()
		self.addCleanup(setattr, frappe.local, "outgoing_email_account", {})
		# A church can track the changes of a reply and add fields, also a table (Customize Form).
		make_property_setter(DOCTYPE, None, "track_changes", 1, "Check", for_doctype=True)
		field = {"fieldname": "neighbors", "fieldtype": "Table", "options": "Contact Email"}
		frappe.get_doc({"doctype": "Custom Field", "dt": DOCTYPE, "label": "Neighbors", **field}).insert()
		self.addCleanup(frappe.clear_cache, doctype=DOCTYPE)
		self.addCleanup(frappe.db.delete, "Property Setter", {"doc_type": DOCTYPE})
		self.addCleanup(frappe.db.delete, "Custom Field", {"dt": DOCTYPE})
		clean_up()
		self.addCleanup(clean_up)

	def attach(self, doctype: str, name: str) -> str:
		"""A file about the friend. The answer is its path on the disk."""
		file = {"file_name": f"glorvex-{name}.txt", "content": f"{NOTE} {name}", "is_private": 1}
		reference = {"attached_to_doctype": doctype, "attached_to_name": name}
		doc = frappe.get_doc({"doctype": "File", **file, **reference}).insert(ignore_permissions=True)
		return doc.get_full_path()

	def comment_on(self, doc) -> None:
		"""Two comments that name another leader: one is changed later, and one is deleted by hand."""
		text = f'<span class="mention" data-id="{DESK_LEADER_USER}">@Dorcas</span> {NOTE}'
		comment = doc.add_comment("Comment", text)
		comment.content = f"{text} Nobody answers."
		comment.save(ignore_version=False)
		frappe.delete_doc("Comment", doc.add_comment("Comment", text).name, ignore_permissions=True)

	def write_emails(self, name: str) -> set[str]:
		"""Two emails with a file, one that is sent from the form of each, the answer of the friend, and two
		addresses that want no more. Somebody deletes the second email and the second address by hand."""
		message = {"subject": NOTE, "content": NOTE, "recipients": DETAILS["contact"], "send_email": True}
		email, deleted = (send_email(DOCTYPE, name, **message)["name"] for _number in range(2))
		paths = {self.attach("Communication", email), self.attach("Communication", deleted)}
		for first in (email, deleted):
			send_email("Communication", first, in_reply_to=first, **message)

		frappe.delete_doc("Communication", deleted, ignore_permissions=True)
		# About a member, with a copy to the address by which Frappe adds an email to the form of the reply.
		frappe.db.set_value("Email Account", {"default_outgoing": 1}, "enable_automatic_linking", 1)
		send_email("User", MEMBER_A, cc=f"church+{quote(DOCTYPE)}={name}@example.com", **message)

		answer = {
			"sent_or_received": "Received",
			"sender": DETAILS["contact"],
			"subject": NOTE,
			"content": NOTE,
			"reference_doctype": "Communication",
			"reference_name": email,
		}
		frappe.get_doc({"doctype": "Communication", **answer}).insert(ignore_permissions=True)
		leaves = {"doctype": "Email Unsubscribe", "reference_doctype": DOCTYPE, "reference_name": name}
		for address in (DETAILS["contact"], f"my.{DETAILS['contact']}"):
			row = frappe.get_doc({**leaves, "email": address}).insert(ignore_permissions=True)
		frappe.delete_doc("Email Unsubscribe", row.name)
		return paths

	def assign(self, name: str) -> None:
		assign_to.add(
			{"doctype": DOCTYPE, "name": name, "assign_to": [DESK_LEADER_USER], "description": NOTE}
		)
		todo = frappe.get_last_doc("ToDo", {"reference_name": name, "allocated_to": DESK_LEADER_USER})
		self.comment_on(todo)
		todo.description = f"{NOTE} Soon."
		todo.save(ignore_version=False)

	def log_failed_save(self, doc) -> None:
		"""Frappe keeps the whole form."""
		request = frappe._dict(method="POST", path="/api/method/frappe.desk.form.save.savedocs")
		form = frappe._dict(doc=doc.as_json(), action="Save")
		with (
			patch.object(frappe.local, "request", request, create=True),
			patch.object(frappe.local, "form_dict", form),
		):
			frappe.log_error("A save that failed")

	def work_on(self, name: str) -> set[str]:
		"""What staff leave on a reply. The answer is the paths of their files."""
		doc = frappe.get_doc(DOCTYPE, name)
		doc.message += NOTE
		doc.append("neighbors", {"email_id": DETAILS["contact"]})
		doc.save(ignore_version=False)
		self.comment_on(doc)
		self.assign(name)
		DocTags(DOCTYPE).add(name, "_Test Eit Tag")
		toggle_like(DOCTYPE, name, "Yes")
		create_new_reminder(str(add_days(now_datetime(), 1)), NOTE, DOCTYPE, name)
		self.log_failed_save(doc)
		return {self.attach(DOCTYPE, name)} | self.write_emails(name)

	def test_nothing_is_left_of_a_reply_that_people_worked_on(self):
		self.assertEqual(find(*WORDS), {}, "Words that this site already holds prove nothing.")
		of_the_login = find(FRIEND)
		with use_church_app():
			fake_people.LEADER_CHURCHES[DESK_LEADER_USER] = ["TEST-01"]
			with self.set_user(FRIEND):
				reply = make_reply(**DETAILS)

			with self.set_user(SYSTEM_MANAGER_USER):
				paths = self.work_on(reply.name)

			with self.set_user(MEMBER_A):
				follow_up.close(reply.name, "Reached", NOTE, "Quorvendish", to_church=True)

			self.assertEqual(self.run_job(reply).hand_over, "Sent")
			sync_global_search()
			# This text waits for the search index while the friend takes the reply back.
			frappe.get_last_doc("ToDo", {"description": ("like", "%Soon.")}).save(ignore_version=False)
			self.assertLessEqual(
				{
					DOCTYPE,
					"Comment",
					"Communication",
					"Contact Email",
					"Deleted Document",
					"Email Queue",
					"Email Queue Recipient",
					"Email Unsubscribe",
					"Error Log",
					"File",
					"Notification Log",
					"Reminder",
					"ToDo",
					"Version",
					"__global_search",
				},
				set(find(*WORDS)),
				"People and Frappe left these copies.",
			)
			self.assertTrue(any(os.path.exists(path) for path in paths))

			with self.set_user(FRIEND):
				guest.withdraw_reply(reply.withdraw_token)
			self.assertEqual(self.run_job(reply).hand_over, "Withdrawn")

		sync_global_search()
		# The email of a notice names no record. Frappe deletes it after 30 days.
		self.assertEqual(set(find(*WORDS)), {"Email Queue"})
		notices = {"message": ("like", "%glorvex%"), "reference_name": ("is", "set")}
		self.assertFalse(frappe.db.exists("Email Queue", notices))
		self.assertEqual({path for path in paths if os.path.exists(path)}, set())
		self.assertEqual((reply.owner, reply.modified_by), ("Guest", "Guest"))
		self.assertEqual(find(FRIEND), of_the_login)

	def test_nothing_is_left_of_a_reply_that_somebody_deleted(self):
		of_the_login = find(FRIEND)
		with self.set_user(FRIEND):
			reply = make_reply(**DETAILS)

		self.work_on(reply.name)

		frappe.delete_doc(DOCTYPE, reply.name)

		sync_global_search()
		self.assertTrue(frappe.db.exists("Deleted Document", {"deleted_name": reply.name}))
		self.assertEqual(set(find(*WORDS)), {"Email Queue"})
		self.assertEqual(find(FRIEND), of_the_login)

	def test_what_the_transaction_did_not_see_goes_the_next_day(self):
		"""It reads the database as it was when it began, and others work on the reply meanwhile."""
		reply = make_reply(**DETAILS)
		self.work_on(reply.name)
		get_all, unseen = frappe.get_all, {doctype for doctype, *_fields in ADDED_DOCTYPES}

		def get_old(doctype, *args, **kwargs):
			return [] if doctype in unseen else get_all(doctype, *args, **kwargs)

		with patch("frappe.get_all", get_old), patch(f"{withdraw.__module__}.search_text", return_value=[]):
			withdraw(reply.name)

		self.assertIn("Communication", find(*WORDS))

		run_daily()
		sync_global_search()
		self.assertEqual(set(find(*WORDS)), {"Email Queue"})

	def test_the_save_that_blanks_a_reply_makes_no_version(self):
		reply = make_reply(**DETAILS)
		reply.blank()
		reply.save(ignore_version=False)
		self.assertFalse(frappe.db.exists("Version", {"docname": reply.name}))


class TestEveryFieldAndTable(HandOverTestCase):
	def setUp(self):
		super().setUp()
		self.addCleanup(clean_up)

	def test_every_field_is_empty_but_those_listed(self):
		reply = make_reply()
		fields = [field for field in reply.meta.fields if field.fieldtype not in display_fieldtypes]
		reply.db_set({field.fieldname: get_value(field, reply.name) for field in fields})
		self.assertFalse([field.fieldname for field in fields if not reply.get(field.fieldname)])
		reply.db_set({"hand_over": "Sent", "outcome": "Reached"})

		withdraw(reply.name)

		reply.reload()
		self.assertEqual({field.fieldname for field in fields if reply.get(field.fieldname)}, KEPT_FIELDS)

	def test_no_row_about_the_reply_is_left_but_those_listed(self):
		reply = make_reply()
		planted = self.plant_rows(DOCTYPE, reply.name)
		# And about each of these rows, such as an answer that was sent from the form of an email.
		for way, table, name in list(planted):
			if table in {doctype for doctype, *_fields in ADDED_DOCTYPES} and way not in get_kept_ways():
				planted += self.plant_rows(table, name)

		withdraw(reply.name)

		left = {way for way, table, name in planted if frappe.db.exists(table, name)}
		self.assertEqual(left, get_kept_ways())

	def test_an_answer_on_another_record_stays(self):
		"""Frappe lists the emails of a reply on the Contact with this address too. What a leader sends from the
		form of the Contact belongs there."""
		reply = make_reply()
		email = plant("Communication", reply.name, reference_doctype=DOCTYPE, reference_name=reply.name)
		on_the_contact = {"reference_doctype": "Contact", "reference_name": "Lydia", "in_reply_to": email}
		answer = plant("Communication", reply.name, **on_the_contact)

		withdraw(reply.name)

		self.assertFalse(frappe.db.exists("Communication", email))
		self.assertTrue(frappe.db.exists("Communication", answer))

	def test_a_withdrawal_names_each_row_that_it_deletes(self):
		"""A delete that searches a table locks all of it. Then the database stops one of two friends who take
		their replies back at the same moment."""
		reply = make_reply()
		self.plant_rows(DOCTYPE, reply.name)
		with (
			# Frappe's own search for the rows of a deleted record, which is a job outside tests.
			patch("frappe.model.delete_doc.delete_dynamic_links"),
			patch.object(frappe.db, "delete", wraps=frappe.db.delete) as delete,
		):
			withdraw(reply.name)

		logs = {doctype for doctype, *_fields in LOG_DOCTYPES}
		deletes = [call.args for call in delete.mock_calls if call.args[0] in logs]
		self.assertEqual({doctype for doctype, _filters in deletes}, logs)
		self.assertEqual({tuple(filters) for _doctype, filters in deletes}, {("name",)})

	def test_more_comments_need_no_more_searches(self):
		"""Only the text of a deleted record names the reply, so a search reads each of them, and the friend
		waits for it."""
		counts = []
		for number in (1, 5):
			reply = make_reply()
			for _comment in range(number):
				reply.add_comment("Comment", WORD)

			with patch(f"{withdraw.__module__}.search_text", side_effect=search_text) as search:
				withdraw(reply.name)

			counts.append(search.call_count)

		self.assertEqual(counts[0], counts[1])

	def plant_rows(self, doctype: str, name: str) -> list[tuple[str, str, str]]:
		"""(way, table, name) of a row for each way to name this record. A child row comes with its parent."""
		planted = []
		for table, type_field, name_field in get_ways_to_name(doctype):
			values = {name_field: name} | ({type_field: doctype} if type_field else {})
			way = f"{table}.{name_field}"
			if frappe.get_meta(table).istable:
				values |= plant_parent(table, name)
				planted.append((way, values["parenttype"], values["parent"]))

			planted.append((way, table, plant(table, name, **values)))

		return planted


def get_kept_ways() -> set[str]:
	return set().union(*KEPT_ROWS.values())


class TestMyData(HandOverTestCase):
	"""A member who once sent an answer for themselves, and who saved one for a friend."""

	def setUp(self):
		super().setUp()
		make_user(FRIEND, "Fred")
		# With other capitals than their login.
		self.own = self.make_queued(contact="Eit-Friend@example.com")
		with self.set_user(FRIEND):
			self.of_a_friend = make_reply(from_guest_page=False, consent_method="Told a member", **BY_EMAIL)

	def test_download_my_data_shows_only_what_they_sent_for_themselves(self):
		data = json.loads(get_user_data(FRIEND))
		self.assertEqual([row["name"] for row in data[DOCTYPE]], [self.own.name])

	def test_the_file_of_a_download_goes_after_30_days(self):
		download = frappe.get_doc({"doctype": "Personal Data Download Request", "user": FRIEND})
		with patch("frappe.sendmail"):
			download.insert(ignore_permissions=True)

		file = frappe.get_doc("File", {"attached_to_name": download.name})
		self.assertIn(self.own.name, file.get_content())
		for days, is_there in ((29, True), (31, False)):
			download.db_set("creation", add_days(now_datetime(), -days))
			run_daily()
			self.assertEqual(bool(frappe.db.exists("File", file.name)), is_there)
			self.assertEqual(os.path.exists(file.get_full_path()), is_there)

	def delete_my_data(self) -> str:
		"""What Frappe does after a System Manager approved it. The answer is the new name of the login."""
		request = frappe.get_doc({"doctype": "Personal Data Deletion Request", "email": FRIEND})
		with patch("frappe.sendmail"):
			request.insert(ignore_permissions=True)
			request.db_set("status", "Pending Approval")
			self.assertEqual(self.own.reload().first_name, "Maria", "Nobody has approved it yet.")

			request.trigger_data_deletion()

		self.assertEqual(request.reload().status, "Deleted")
		return request.name

	def test_delete_my_data_takes_back_only_what_they_sent_for_themselves(self):
		with FakeChurchSite() as church:
			link = church.link(FRIEND, age="minor")
			member.set_value(FRIEND, member.SAFE_MODE, "1")
			self.own.db_set({"hand_over": "Queued", "church": church.id("CHR-01")})
			self.assertEqual(self.run_job(self.own).hand_over, "Sent")

			login = self.delete_my_data()

			self.assertEqual(self.run_job(self.own).hand_over, "Withdrawn")
			self.assertEqual(church.cards[self.own.name]["status"], "gone")
			self.assertFalse(self.own.first_name)
			link.reload()
			self.assertEqual((link.user, link.status), (None, "Unlinking"))

		self.of_a_friend.reload()
		self.assertEqual((self.of_a_friend.first_name, self.of_a_friend.outcome), ("Maria", None))
		self.assertFalse(frappe.db.exists("DefaultValue", {"defvalue": "minor"}))
		# Frappe gives the login the name of the request, and the settings move with it.
		kept = {"parent": ("in", (FRIEND, login)), "defkey": member.SAFE_MODE}
		self.assertFalse(frappe.db.exists("DefaultValue", kept))
		self.assertEqual([table for table in find(FRIEND) if table.startswith("Eit ")], [])

	def test_delete_my_data_leaves_their_first_contacts_to_the_team(self):
		reply = make_reply(shared_by=FRIEND)
		self.assertEqual(get_open_todos(reply), [FRIEND])

		self.delete_my_data()

		reply.reload()
		self.assertEqual((reply.status, reply.helper, reply.shared_by), ("Waiting", None, None))
		self.assertEqual(get_open_todos(reply), [])
		self.assertEqual([table for table in find(FRIEND) if table.startswith("Eit ")], [])
