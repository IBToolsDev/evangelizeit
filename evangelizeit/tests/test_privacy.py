# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The privacy tests: a member's friends and logs reach no one else.

Every later phase runs it. Not here: the offline open of /evangelize and the content type of the
service worker (frontend checks), and install on Frappe 16.50, the latest 16 or with churchit (this
bench has Frappe 16.54 only).
"""

import json
import uuid
from unittest.mock import patch

import frappe
import frappe.client
import frappe.share
from frappe.custom.doctype.custom_field.custom_field import create_custom_field
from frappe.custom.doctype.property_setter.property_setter import make_property_setter
from frappe.desk.doctype.tag.tag import add_tag
from frappe.desk.form import assign_to, linked_with
from frappe.desk.form.load import getdoc
from frappe.desk.form.utils import add_comment
from frappe.desk.reportview import export_query
from frappe.desk.reportview import get as get_report_view
from frappe.desk.search import search_link
from frappe.model.document import Document, get_controller
from frappe.share import add_docshare
from frappe.tests import IntegrationTestCase
from frappe.utils import set_request
from frappe.utils.error import get_error_metadata
from frappe.website.doctype.personal_data_download_request.personal_data_download_request import (
	get_user_data,
)

from evangelizeit.api import follow_up, friends, guest, logs
from evangelizeit.private import (
	PRIVATE_DOCTYPES,
	REFERENCE_FIELDS,
	PrivateDocument,
	PrivateRecordError,
	refuse_private_reference,
)
from evangelizeit.tests.users import (
	LEADER_USER,
	MEMBER_A,
	MEMBER_B,
	SYSTEM_MANAGER_USER,
	make_test_users,
	make_user,
)

OTHERS = (MEMBER_B, SYSTEM_MANAGER_USER, LEADER_USER)
FRIEND_FIELDS = '["`tabEit Friend`.`name`", "`tabEit Friend`.`first_name`"]'


def insert_friend(first_name: str, **values) -> PrivateDocument:
	return frappe.get_doc({"doctype": "Eit Friend", "first_name": first_name, **values}).insert()


def insert_log(kind: str, **values) -> PrivateDocument:
	return frappe.get_doc({"doctype": "Eit Log", "kind": kind, **values}).insert()


def call_with_form(method, **form):
	"""Call a desk endpoint that reads its arguments from frappe.local.form_dict."""
	response = frappe.local.response
	frappe.local.form_dict = frappe._dict(form)
	try:
		return method()
	finally:
		frappe.local.form_dict = frappe._dict()
		frappe.local.response = response


def export_friends() -> str:
	"""The file that a Report view export gives the session user, or "" when the export is refused."""
	response = frappe.local.response
	frappe.local.response = frappe._dict()
	frappe.local.form_dict = frappe._dict(doctype="Eit Friend", fields=FRIEND_FIELDS, file_format_type="CSV")
	try:
		export_query()
		return frappe.safe_decode(frappe.local.response.get("filecontent") or "")
	except frappe.PermissionError:
		return ""
	finally:
		frappe.local.form_dict = frappe._dict()
		frappe.local.response = response


def is_hidden(call) -> bool:
	"""The call fails for lack of permission, or it returns nothing."""
	try:
		return not call()
	except frappe.PermissionError:
		return True


class TestPrivateRecords(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_test_users()
		with cls.set_user(MEMBER_A):
			cls.friend = insert_friend("Tomasz", how_known="Work").name
			cls.log = insert_log("Talked", friend=cls.friend, note="Talked about Easter").name

	def test_others_cannot_list_get_count_search_or_report_a_friend(self):
		for user in OTHERS:
			for doctype, name in (("Eit Friend", self.friend), ("Eit Log", self.log)):
				with self.subTest(user=user, doctype=doctype), self.set_user(user):
					self.assertTrue(is_hidden(lambda: frappe.get_list(doctype, fields=["name"])))
					self.assertTrue(is_hidden(lambda: frappe.client.get_list(doctype, fields=["name"])))
					self.assertTrue(is_hidden(lambda: frappe.client.get_count(doctype)))
					self.assertTrue(
						is_hidden(lambda: frappe.client.get_value(doctype, "name", {"name": name}))
					)
					self.assertTrue(is_hidden(lambda: search_link(doctype, "")))
					self.assertTrue(
						is_hidden(lambda: call_with_form(get_report_view, doctype=doctype, fields='["name"]'))
					)
					with self.assertRaises(frappe.PermissionError):
						frappe.client.get(doctype, name)
					with self.assertRaises(frappe.PermissionError):
						getdoc(doctype, name)
					with self.assertRaises(frappe.PermissionError):
						linked_with.get(doctype, name)

	def test_no_one_exports_a_friend_not_even_the_owner(self):
		# A System Manager may export any doctype, but the export holds no row of another user.
		with self.set_user(MEMBER_A), self.assertRaises(frappe.PermissionError):
			call_with_form(export_query, doctype="Eit Friend", fields=FRIEND_FIELDS, file_format_type="CSV")

		for user in OTHERS:
			with self.subTest(user=user), self.set_user(user):
				exported = export_friends()
				self.assertNotIn(self.friend, exported)
				self.assertNotIn("Tomasz", exported)

	def test_no_one_comments_on_or_tags_a_friend(self):
		# A new tag for each call: add_tag writes _user_tags before its permission check, and a
		# test keeps that write where a refused request rolls it back.
		for number, user in enumerate(OTHERS):
			with self.subTest(user=user), self.set_user(user):
				with self.assertRaises(frappe.PermissionError):
					add_comment("Eit Friend", self.friend, "A note", user, "Someone")
				with self.assertRaises(frappe.PermissionError):
					add_tag(f"_test-eit-{number}", "Eit Friend", self.friend)

		with self.set_user(MEMBER_A):
			with self.assertRaises(PrivateRecordError):
				add_comment("Eit Friend", self.friend, "A note", MEMBER_A, "Anna")
			with self.assertRaises(PrivateRecordError):
				add_tag("_test-eit-owner", "Eit Friend", self.friend)

		self.assertFalse(frappe.db.exists("Comment", {"reference_doctype": "Eit Friend"}))
		self.assertFalse(frappe.db.exists("Tag Link", {"document_type": "Eit Friend"}))

	def test_a_friend_cannot_be_shared(self):
		with self.set_user(MEMBER_A), self.assertRaises((frappe.PermissionError, PrivateRecordError)):
			frappe.share.add("Eit Friend", self.friend, MEMBER_B)

		with self.assertRaises(PrivateRecordError):
			add_docshare("Eit Friend", self.friend, MEMBER_B, flags={"ignore_share_permission": True})

		self.assertFalse(frappe.db.exists("DocShare", {"share_doctype": "Eit Friend"}))

	def test_a_friend_cannot_be_assigned(self):
		for user in (MEMBER_A, "Administrator"):
			with self.subTest(user=user), self.set_user(user), self.assertRaises(PrivateRecordError):
				assign_to.add({"assign_to": [MEMBER_B], "doctype": "Eit Friend", "name": self.friend})

		self.assertFalse(frappe.db.exists("ToDo", {"reference_type": "Eit Friend"}))

	def test_the_owner_and_administrator_list_friends(self):
		with self.set_user(MEMBER_A):
			self.assertIn(self.friend, frappe.get_list("Eit Friend", pluck="name"))

		with self.set_user("Administrator"):
			self.assertIn(self.friend, frappe.get_list("Eit Friend", pluck="name"))

	def test_a_rest_delete_leaves_no_text_in_the_deleted_document(self):
		with self.set_user(MEMBER_A):
			friend = insert_friend("Wojciech", how_known="Gym", next_step="Invite to lunch")
			frappe.client.delete("Eit Friend", friend.name)

		data = frappe.db.get_value(
			"Deleted Document", {"deleted_doctype": "Eit Friend", "deleted_name": friend.name}, "data"
		)
		self.assertTrue(data)
		for text in ("Wojciech", "Gym", "Invite to lunch"):
			self.assertNotIn(text, data)

		self.assertFalse(frappe.db.exists("Comment", {"reference_name": friend.name}))

	def test_the_apps_delete_leaves_no_deleted_document(self):
		with self.set_user(MEMBER_A):
			friend = insert_friend("Bartosz")
			frappe.delete_doc("Eit Friend", friend.name, delete_permanently=True)

		self.assertFalse(frappe.db.exists("Eit Friend", friend.name))
		self.assertFalse(frappe.db.exists("Deleted Document", {"deleted_name": friend.name}))

	def test_deleting_a_friend_keeps_the_owner_kind_date_and_page_of_its_logs(self):
		# The page stays so that the totals by title do not change when a friend goes.
		page = frappe.get_doc({"doctype": "Eit Page", "name": "test-private-tract", "title": "Test"}).insert()
		with self.set_user(MEMBER_A):
			friend = insert_friend("Kasia")
			log = insert_log("Gave a tract", friend=friend.name, page=page.name, note="Gave Kasia a tract")
			frappe.client.delete("Eit Friend", friend.name)

		kept = frappe.db.get_value(
			"Eit Log", log.name, ["owner", "kind", "occurred_at", "page", "friend", "note"], as_dict=True
		)
		self.assertEqual(
			(kept.owner, kept.kind, kept.page, kept.friend, kept.note),
			(MEMBER_A, "Gave a tract", page.name, None, None),
		)
		self.assertTrue(kept.occurred_at)

	def test_saving_a_friend_sends_no_realtime_event(self):
		with self.set_user(MEMBER_A), patch("frappe.realtime.publish_realtime") as publish:
			friend = insert_friend("Zofia")
			friend.next_step = "Pray"
			friend.save()
			frappe.client.delete("Eit Friend", friend.name)

		self.assertNotIn("Eit Friend", str(publish.call_args_list))

	def test_reading_and_saving_a_friend_leaves_no_version_view_or_seen_record(self):
		with self.set_user(MEMBER_A):
			friend = insert_friend("Ola")
			friend.next_step = "Care"
			friend.save()
			call_with_form(lambda: getdoc("Eit Friend", friend.name))

		self.assertFalse(frappe.db.exists("Version", {"ref_doctype": "Eit Friend", "docname": friend.name}))
		self.assertFalse(frappe.db.exists("View Log", {"reference_name": friend.name}))
		self.assertFalse(frappe.db.has_column("Eit Friend", "_seen"))

	def test_a_second_insert_with_the_same_uuid_is_a_duplicate(self):
		name = str(uuid.uuid4())
		with self.set_user(MEMBER_A):
			insert_friend("Marek", name=name)
			with self.assertRaises(frappe.DuplicateEntryError):
				insert_friend("Marek", name=name)

		self.assertEqual(frappe.db.count("Eit Friend", {"name": name}), 1)

	def test_a_save_that_fails_leaves_no_form_in_the_error_log(self):
		"""Frappe writes the form of the request there. A save first waits for the row, and that can fail."""
		self.addCleanup(setattr, frappe.local, "request", None)
		metadata = []

		def wait_too_long(self, **options):
			metadata.append(get_error_metadata())
			raise frappe.QueryTimeoutError

		for doc in (
			{"doctype": "Eit Friend", "first_name": "Tomasz"},
			{"doctype": "Eit Log", "kind": "Talked", "note": "Tomasz asked about Easter"},
			{"doctype": "Eit Response", "first_name": "Tomasz", "contact": "tomasz@example.com"},
		):
			with (
				self.subTest(doc["doctype"]),
				self.set_user(MEMBER_A),
				patch.object(Document, "load_doc_before_save", wait_too_long),
				self.assertRaises(frappe.QueryTimeoutError),
			):
				set_request(method="POST", path="/api/method/frappe.client.insert")
				call_with_form(lambda: frappe.client.insert(**frappe.local.form_dict), doc=doc)

			self.assertIn("frappe.client.insert", metadata[-1])
			self.assertNotIn("tomasz", metadata[-1].lower())

	def test_an_endpoint_forgets_its_form_before_anything_can_fail(self):
		"""Also when an argument is missing. Frappe writes the form of a failed request into the Error Log."""
		name = str(uuid.uuid4())
		forms = {
			logs.add_log: {"name": name, "kind": "Talked", "note": "Maria has hope"},
			friends.update_friend: {"name": name, "changes": {"how_known": "Maria from work"}},
			follow_up.close: {"name": name, "outcome": "Reached", "note": "Maria has hope"},
			guest.get_nearby_churches: {"latitude": 51.5, "longitude": 7.25},
		}
		for endpoint, form in forms.items():
			for missing in ("", *form):
				with self.subTest(endpoint.__name__, missing=missing):
					values = frappe._dict((key, value) for key, value in form.items() if key != missing)
					with (
						patch.object(frappe.local, "form_dict", values),
						patch.object(frappe.db, "sql", side_effect=ConnectionError),
					):
						self.assertRaises(Exception, endpoint, **values)
						self.assertEqual(frappe.local.form_dict, {})

	def test_a_log_is_never_changed(self):
		with self.set_user(MEMBER_A), self.assertRaises(frappe.PermissionError):
			frappe.client.set_value("Eit Log", self.log, "note", "Changed")

	def test_a_log_names_only_a_friend_of_its_owner(self):
		with self.set_user(MEMBER_B), self.assertRaises(PrivateRecordError):
			insert_log("Prayed", friend=self.friend)

	def test_a_notification_webhook_or_knowledge_source_on_a_private_doctype_is_refused(self):
		for doctype in PRIVATE_DOCTYPES:
			with self.subTest(doctype=doctype):
				with self.assertRaises(PrivateRecordError):
					frappe.get_doc(
						{
							"doctype": "Notification",
							"name": f"_Test Eit {doctype}",
							"subject": "New",
							"document_type": doctype,
							"event": "New",
							"channel": "System Notification",
							"message": "New",
							"recipients": [{"receiver_by_document_field": "owner"}],
						}
					).insert()
				with self.assertRaises(PrivateRecordError):
					frappe.get_doc(
						{
							"doctype": "Webhook",
							"name": f"_Test Eit {doctype}",
							"webhook_doctype": doctype,
							"webhook_docevent": "after_insert",
							"request_url": "https://example.com/hook",
							"request_method": "POST",
							"request_structure": "Form URL-Encoded",
						}
					).insert()
				# Flow is not on this bench, so its hook is called as Frappe calls it.
				with self.assertRaises(PrivateRecordError):
					refuse_private_reference(
						frappe._dict(doctype="Flow Knowledge Source", reference_doctype=doctype)
					)

	def test_no_report_automation_milestone_or_duckdb_copy_uses_a_private_doctype(self):
		# An Auto Email Report runs a saved Report with the permissions of any user that it names,
		# so a Report Manager or a System Manager could get the rows of member A by email.
		for doctype in PRIVATE_DOCTYPES:
			records = (
				{
					"doctype": "Report",
					"report_name": f"_Test Eit {doctype}",
					"ref_doctype": doctype,
					"report_type": "Report Builder",
					"is_standard": "No",
				},
				{
					"doctype": "Automation Flow",
					"title": f"_Test Eit {doctype}",
					"document_type": doctype,
					"trigger_type": "Doc Created",
				},
				{"doctype": "Milestone Tracker", "document_type": doctype, "track_field": "owner"},
				{"doctype": "DuckDB Sync", "doc_type": doctype},
			)
			for record in records:
				with (
					self.subTest(doctype=doctype, record=record["doctype"]),
					self.set_user(SYSTEM_MANAGER_USER),
					self.assertRaises(PrivateRecordError),
				):
					frappe.get_doc(record).insert()

	def test_customize_form_cannot_change_a_private_doctype(self):
		# Track changes would copy each friend into a Version, and a custom field would hold data
		# that the privacy rules do not cover.
		for doctype in PRIVATE_DOCTYPES:
			with self.subTest(doctype=doctype), self.assertRaises(PrivateRecordError):
				make_property_setter(doctype, None, "track_changes", 1, "Check", for_doctype=True)

			with self.subTest(doctype=doctype), self.assertRaises(PrivateRecordError):
				create_custom_field(doctype, {"fieldname": "phone", "label": "Phone", "fieldtype": "Data"})

		self.assertFalse(frappe.get_meta("Eit Friend").track_changes)

	def test_a_member_downloads_only_their_own_friends(self):
		names = {row["name"] for row in json.loads(get_user_data(MEMBER_A))["Eit Friend"]}
		self.assertIn(self.friend, names)

		other = json.loads(get_user_data(MEMBER_B)).get("Eit Friend", [])
		self.assertNotIn(self.friend, {row["name"] for row in other})

	def test_deleting_a_user_deletes_the_users_rows(self):
		user = make_user("eit-member-c@example.com", "Clara")
		with self.set_user(user):
			friend = insert_friend("Piotr")
			log = insert_log("Prayed", friend=friend.name)

		with patch.object(frappe.local, "login_manager", None, create=True):
			frappe.delete_doc("User", user)

		self.assertFalse(frappe.db.exists("Eit Friend", friend.name))
		self.assertFalse(frappe.db.exists("Eit Log", log.name))
		self.assertTrue(frappe.db.exists("Eit Friend", self.friend))


class TestPrivateDoctypeRules(IntegrationTestCase):
	"""What a private doctype must never get (AGENTS.md, "Private records")."""

	def test_each_private_doctype_has_one_owner_row_and_nothing_that_shows_it_to_others(self):
		for doctype in PRIVATE_DOCTYPES:
			with self.subTest(doctype=doctype):
				meta = frappe.get_meta(doctype)
				self.assertEqual(meta.autoname, "UUID")
				self.assertEqual(
					[(row.role, row.if_owner) for row in meta.permissions],
					[("All", 1)],
					"one row: All, if owner",
				)
				row = meta.permissions[0]
				for right in ("share", "export", "email", "print", "report", "import"):
					self.assertFalse(row.get(right), right)
				for flag in (
					"track_changes",
					"track_seen",
					"track_views",
					"allow_import",
					"allow_rename",
					"allow_auto_repeat",
					"show_name_in_global_search",
					"email_append_to",
					"has_web_view",
				):
					self.assertFalse(meta.get(flag), flag)
				self.assertFalse(meta.title_field)
				self.assertFalse([df.fieldname for df in meta.fields if df.in_global_search])
				self.assertTrue(issubclass(get_controller(doctype), PrivateDocument))

	def test_no_private_doctype_links_outside_evangelizeit(self):
		for doctype in PRIVATE_DOCTYPES:
			for df in frappe.get_meta(doctype).get_link_fields():
				self.assertTrue(df.options.startswith("Eit "), f"{doctype}.{df.fieldname}")

	def test_the_private_hooks_cover_every_private_doctype(self):
		hooks = frappe.get_hooks()
		data_doctypes = {row["doctype"] for row in hooks.user_data_fields}
		for doctype in PRIVATE_DOCTYPES:
			with self.subTest(doctype=doctype):
				self.assertEqual(hooks.has_permission[doctype], ["evangelizeit.private.has_permission"])
				self.assertEqual(
					hooks.permission_query_conditions[doctype],
					["evangelizeit.private.get_permission_query_conditions"],
				)
				self.assertIn(doctype, data_doctypes)

		self.assertIn("Eit Log", hooks.ignore_links_on_delete)
		self.assertIn("evangelizeit.private.delete_user_records", hooks.doc_events["User"]["on_trash"])

	def test_every_doctype_that_points_to_records_refuses_the_private_ones(self):
		doc_events = frappe.get_hooks("doc_events")
		for doctype in REFERENCE_FIELDS:
			with self.subTest(doctype=doctype):
				self.assertIn(
					"evangelizeit.private.refuse_private_reference", doc_events[doctype]["validate"]
				)

	def test_no_links_dialog_counts_logs(self):
		self.assertNotIn("Eit Log", linked_with.get_linked_doctypes("Eit Page"))
