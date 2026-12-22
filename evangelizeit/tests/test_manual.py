# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The user manual in manual/, which Frappe Wiki syncs from the repository.

The wiki shows a page with a broken link, a missing picture or a wrapped paragraph as it is, and nobody hears
about it. So the rules of the format are checked here.
"""

import json
import re
import runpy
from itertools import pairwise
from pathlib import Path

import frappe
from frappe.tests import IntegrationTestCase
from frappe.website.utils import get_frontmatter

APP_ROOT = Path(frappe.get_app_source_path("evangelizeit")).resolve()
MANUAL = APP_ROOT / "manual"
PICTURES = APP_ROOT / "evangelizeit" / "public" / "manual"

CALLOUT_OPENER = re.compile(r"(note|tip|caution|danger)(\[[^\]]+\])?")
PICTURE = re.compile(
	r'<picture>\n  <source srcset="([^"]+)-dark\.webp" media="\(prefers-color-scheme: dark\)">\n'
	r'  <img src="([^"]+)-light\.webp" alt="[^"]+"(?: width="\d+")?>\n</picture>'
)
# A line of text, and not a heading, a list item, a table row, a callout or HTML.
TEXT_LINE = re.compile(r"\s*(?!#|- |\d+\. |\||:::|<)\S")


def get_folders() -> list[Path]:
	return sorted(path for path in MANUAL.iterdir() if path.is_dir())


def read_pages() -> dict[Path, str]:
	return {path: path.read_text(encoding="utf-8") for path in sorted(MANUAL.rglob("*.md"))}


def get_name(page: Path) -> str:
	return str(page.relative_to(MANUAL))


def is_folder_intro(page: Path) -> bool:
	"""The wiki never shows the README of a folder: the address of the folder opens its first page."""
	return page.name == "README.md" and page.parent != MANUAL


def get_anchors(page: Path) -> set[str]:
	"""The ids that the wiki gives the headings of a page (slugify in its wiki/markdown.py)."""
	anchors = set()
	for heading in re.findall(r"^#{2,6} (.+)$", page.read_text(encoding="utf-8"), re.M):
		anchor = re.sub(r"[^\w\-]", "", re.sub(r"\s+", "-", heading.lower())).strip("-")
		anchors.add(re.sub(r"-+", "-", anchor))
	return anchors


def is_link_broken(page: Path, target: str) -> bool:
	"""Whether *target*, linked from *page*, is neither a website nor a page and heading of the manual."""
	if target.startswith("https://"):
		return False
	path, _, anchor = target.partition("#")
	linked = (page.parent / path).resolve() if path else page
	if linked not in MANUAL.rglob("*.md") or is_folder_intro(linked):
		return True
	return bool(anchor) and anchor not in get_anchors(linked)


class TestManual(IntegrationTestCase):
	def test_every_page_has_a_title_and_a_place_in_the_sidebar(self):
		for folder in (MANUAL, *get_folders()):
			pages = {
				path.name: get_frontmatter(path.read_text(encoding="utf-8"))["attributes"]
				for path in folder.glob("*.md")
			}
			with self.subTest(folder=folder.name):
				self.assertIn("title", pages.pop("README.md"))
				for key in ("title", "sidebar_position"):
					values = [attributes.get(key) for attributes in pages.values()]
					self.assertNotIn(None, values, f"A page has no {key}")
					self.assertEqual(len(values), len(set(values)), f"Two pages have the same {key}")

	def test_the_sidebar_lists_every_folder(self):
		sidebar = json.loads((MANUAL / ".wiki.json").read_text(encoding="utf-8"))["sidebar"]
		listed = [entry["autogenerate"]["directory"] for entry in sidebar if isinstance(entry, dict)]

		self.assertEqual(sorted(listed), [folder.name for folder in get_folders()])

	def test_every_link_opens_a_page_of_the_manual_or_a_website(self):
		"""An address of the app, such as /evangelize, opens nothing on the wiki, which is a site of its own."""
		broken = [
			(get_name(page), target)
			for page, text in read_pages().items()
			for target in re.findall(r"\]\(([^)\s]+)\)", text)
			if is_link_broken(page, target)
		]
		self.assertEqual(broken, [])

	def test_every_callout_is_closed_and_of_a_type_that_the_wiki_draws(self):
		for page, text in read_pages().items():
			fences = re.findall(r"^:::(.*)$", text, re.M)
			with self.subTest(page=get_name(page)):
				self.assertEqual(len(fences) % 2, 0)
				self.assertFalse(any(fences[1::2]))
				self.assertTrue(all(CALLOUT_OPENER.fullmatch(opener) for opener in fences[0::2]), fences)

	def test_a_paragraph_is_one_line(self):
		"""The wiki makes a line break of every line end, so a wrapped paragraph shows in pieces."""
		wrapped = [
			(get_name(page), line)
			for page, text in read_pages().items()
			for before, line in pairwise(get_frontmatter(text)["body"].split("\n"))
			if before.strip() and not before.startswith(":::") and TEXT_LINE.match(line)
		]
		self.assertEqual(wrapped, [])

	def test_every_picture_is_one_that_the_script_takes(self):
		"""A Markdown image is refused, because it has no dark version."""
		shown = set()
		for page, text in read_pages().items():
			with self.subTest(page=get_name(page)):
				self.assertNotRegex(PICTURE.sub("", text), r"<picture|<img|!\[")
				for dark, light in PICTURE.findall(text):
					self.assertEqual(dark, light)
					shown.add(str((page.parent / light).resolve().relative_to(PICTURES)))

		shots = runpy.run_path(str(APP_ROOT / "docs" / "screenshots.py"))["MANUAL_SHOTS"]
		self.assertEqual(shown, {shot.name for shot in shots})
		self.assertEqual(
			{str(path.relative_to(PICTURES)) for path in PICTURES.rglob("*.webp")},
			{f"{name}-{theme}.webp" for name in shown for theme in ("light", "dark")},
		)
