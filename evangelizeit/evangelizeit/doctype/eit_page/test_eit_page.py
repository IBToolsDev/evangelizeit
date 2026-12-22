# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

import json
from pathlib import Path

import frappe
from frappe.tests import IntegrationTestCase

from evangelizeit import member
from evangelizeit.evangelizeit.doctype.eit_page.eit_page import (
	PAGE_FOLDERS,
	get_family,
	insert_starter_pages,
	pick_variant,
	render_text,
)
from evangelizeit.tests.users import DESK_LEADER_USER, LEADER_USER, MEMBER_A, make_test_users


def make_page(name: str, **values):
	return frappe.get_doc(
		{"doctype": "Eit Page", "name": name, "title": name.title(), "is_published": 1, **values}
	).insert()


def get_files() -> list[dict]:
	return [
		json.loads(path.read_text(encoding="utf-8"))
		for folder in PAGE_FOLDERS
		for path in Path(frappe.get_app_path("evangelizeit", folder)).glob("*.json")
	]


class IntegrationTestEitPage(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_test_users()
		insert_starter_pages()

	def test_members_read_published_pages_only_and_guests_read_none(self):
		page = make_page("test-shown")
		draft = make_page("test-hidden", is_published=0)
		with self.set_user(MEMBER_A):
			self.assertTrue(page.has_permission("read"))
			self.assertFalse(draft.has_permission("read"))
			names = frappe.get_list("Eit Page", pluck="name", limit=0)
			self.assertIn("test-shown", names)
			self.assertNotIn("test-hidden", names)
			self.assertRaises(frappe.PermissionError, page.save)

		with self.set_user("Guest"):
			self.assertFalse(page.has_permission("read"))

	def test_a_leader_reads_drafts_and_only_a_page_editor_changes_pages(self):
		draft = make_page("test-draft", is_published=0)
		with self.set_user(LEADER_USER):
			self.assertTrue(draft.has_permission("read"))
			self.assertFalse(draft.has_permission("write"))
		with self.set_user(DESK_LEADER_USER):
			self.assertTrue(draft.has_permission("write"))

	def test_a_variant_points_to_a_base_page(self):
		make_page("test-base")
		variant = make_page("test-variant", variant_of="test-base")
		self.assertEqual(variant.base_name, "test-base")
		with self.assertRaises(frappe.ValidationError):
			make_page("test-second", variant_of="test-variant")

	def test_the_variant_fits_the_language_and_then_the_bible_text(self):
		rows = get_family("romans-road")
		for language, translation, name in (
			("en", "KJV", "romans-road"),
			("en", "WEB", "romans-road-web"),
			("es", "KJV", "romans-road-es"),
			("es-MX", "WEB", "romans-road-es"),
			("fr", "KJV", "romans-road"),
		):
			with self.subTest(language=language, translation=translation):
				self.assertEqual(pick_variant(rows, language, translation).name, name)

		self.assertEqual(get_family("romans-road-es"), rows)

	def test_every_library_and_starter_page_installs_once_and_keeps_the_churchs_changes(self):
		files = get_files()
		names = [values["name"] for values in files]
		self.assertGreaterEqual(len(names), 29)
		frappe.db.delete("Eit Page", {"name": ("in", names)})
		frappe.db.delete("Eit Page Step", {"parent": ("in", names)})

		insert_starter_pages()
		for values in files:
			with self.subTest(page=values["name"]):
				page = frappe.get_doc("Eit Page", values["name"])
				self.assertTrue(page.is_published)
				self.assertEqual(len(page.steps), len(values["steps"]))
				self.assertEqual(page.asks_for_reply, int(page.audience == "For a friend"))
				self.assertTrue(page.source_note)

		frappe.db.set_value("Eit Page", "romans-road", "title", "Our own title")
		insert_starter_pages()
		self.assertEqual(frappe.db.get_value("Eit Page", "romans-road", "title"), "Our own title")

	def test_starter_verses_name_their_public_domain_source(self):
		for values in get_files():
			if values["rights"] != "Written for EvangelizeIT":
				continue
			with self.subTest(page=values["name"]):
				self.assertIn("No text from another presentation", values["source_note"])
				has_verse = any(step.get("verse_text") for step in values["steps"])
				self.assertEqual(has_verse, bool(values["translation"]))
				if has_verse:
					self.assertIn("eBible.org, public domain", values["source_note"])

	def test_markdown_gives_safe_html(self):
		html = render_text("**Bold** <script>alert(1)</script><img src=x onerror=alert(1)>")
		self.assertIn("<strong>Bold</strong>", html)
		self.assertNotIn("<script", html)
		self.assertNotIn("onerror", html)

	def test_a_printed_card_carries_the_members_link_and_the_church_card_no_key(self):
		page = frappe.get_doc("Eit Page", "romans-road")
		member.set_value(MEMBER_A, member.SHARE_KEY, "testkey")
		with self.set_user(MEMBER_A):
			self.assertTrue(page.get_print_card()["link"].endswith("/g/romans-road?k=testkey"))
			self.assertTrue(page.get_print_card(church_link=True)["link"].endswith("/g/romans-road"))
			self.assertTrue(page.get_print_card()["qr_code"].startswith("data:image/svg+xml"))

	def test_a_member_with_no_desk_opens_both_print_formats(self):
		with self.set_user(MEMBER_A):
			page = frappe.get_doc("Eit Page", "romans-road")
			cards = frappe.get_print("Eit Page", page.name, "Eit QR Cards", doc=page)
			pamphlet = frappe.get_print("Eit Page", page.name, "Eit Pamphlet", doc=page)
		self.assertEqual(cards.count('class="eit-card"'), 8)
		self.assertIn("eit-back", pamphlet)
