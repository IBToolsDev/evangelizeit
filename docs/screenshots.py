# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

# /// script
# requires-python = ">=3.10"
# dependencies = ["playwright==1.63.0", "pillow"]
# ///
"""Take the pictures of the manual and of ibtools.org.

Each ManualShot is one picture in manual/, cropped to the part of the screen that the text talks about.
Every picture is taken in both themes, and the reader sees the one that matches theirs. Run it on a site
that holds only the sample data, after you give the three users in USERS one password:

    bench --site <site> execute evangelizeit.setup.sample_data.create_sample_data
    bench --site <site> set-password <user> <password>              # once for each user
    uvx --from playwright==1.63.0 playwright install chromium       # once

    uv run docs/screenshots.py --url http://<site>:8000 --password <password>
    uv run docs/screenshots.py members --url ... --password ...         # the pictures of one folder
    uv run docs/screenshots.py members/today --url ... --password ...   # one picture

    uv run docs/screenshots.py website --url ... --password ...         # the pictures of ibtools.org

The pictures go to evangelizeit/public/manual/<folder>/<page>-<light|dark>.webp. A picture keeps its file
name when it is taken again: the wiki notices that its content changed.

Each WebsiteShot is a whole screen, on a computer and on a phone, for the page about the app on ibtools.org.
They go to docs/assets/screenshots/<name>-<desktop|mobile>-<light|dark>.webp. The website loads them from
that folder on develop, so keep the names.
"""

import argparse
import io
import itertools
import os
from collections.abc import Callable
from dataclasses import dataclass

APP_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PICTURES = os.path.join(APP_ROOT, "evangelizeit", "public", "manual")
WEBSITE_PICTURES = os.path.join(APP_ROOT, "docs", "assets", "screenshots")

LEADER = "eit-sample-lydia@example.com"
MEMBER = "eit-sample-andrew@example.com"
# Works in the desk, and is new to the app, so the first screen shows as a new member sees it.
EDITOR = "Administrator"
USERS = (LEADER, MEMBER, EDITOR)

THEMES = ("light", "dark")
WIDTH = 1280
PHONE_WIDTH = 390
# The screens of the website's pictures.
DEVICES = {
	"desktop": {"viewport": {"width": WIDTH, "height": 800}},
	"mobile": {"viewport": {"width": PHONE_WIDTH, "height": 844}, "is_mobile": True, "has_touch": True},
}
# Page around the parts of a picture, in CSS pixels.
PADDING = 12

# The desk opens its Getting Started panel for a new login, and a form has a side panel that the text
# does not talk about. A dialog gets square corners, so that no page shows behind them.
STYLE = """
	.onb-panel, .layout-side-section, .sidebar-edge { display: none !important; }
	[role=dialog] { border-radius: 0 !important; }
"""

# What a picture stays inside: the page without the sidebar, or the dialog without the dimmed page behind it.
MAIN = "main"
DESK_PAGE = ".main-section"
DESK_BODY = ".page-body:visible"
DIALOG = "[role=dialog]"


@dataclass
class ManualShot:
	"""A picture for a manual page: the box around the parts of a screen that the text talks about."""

	name: str  # <folder>/<page>, such as members/today
	path: str
	parts: tuple[str, ...]  # Playwright selectors; every element that one matches is in the picture
	prepare: Callable | None = None
	user: str = MEMBER
	height: int = 900  # the window, which also cuts a part that runs further down
	frame: str = MAIN
	width: int = WIDTH

	def get_image_path(self, theme: str) -> str:
		return os.path.join(PICTURES, f"{self.name}-{theme}.webp")


@dataclass
class WebsiteShot:
	"""A whole screen for ibtools.org."""

	name: str
	path: str
	user: str = MEMBER

	def get_image_path(self, device: str, theme: str) -> str:
		return os.path.join(WEBSITE_PICTURES, f"{self.name}-{device}-{theme}.webp")


def add_first_names(page):
	for name in ("Marcus", "Priya"):
		page.get_by_label("First name").fill(name)
		page.get_by_role("button", name="Add", exact=True).click()


def open_log(page):
	page.get_by_role("button", name="Log", exact=True).click()
	page.locator(DIALOG).get_by_role("button", name="Talked").click()
	page.locator(DIALOG).get_by_role("button", name="Marcus").click()


def open_reply_of_hannah(page):
	page.get_by_role("button", name="Contact Hannah").click()


def ask_for_help(page):
	page.get_by_role("button", name="Ask the church to help").click()


def open_doors(page):
	page.get_by_role("link", name="Sample Maple Street").first.click()
	page.get_by_role("heading", name="Odd side").wait_for()


def open_area(page):
	page.get_by_role("link", name="Sample: Maple Street").click()
	page.get_by_label("Town").wait_for()


def open_refused_door(page):
	open_area(page)
	page.get_by_role("button", name="View doors").click()
	page.get_by_role("button", name="Do not visit").first.click()


def open_church_website(page):
	page.get_by_role("button", name="Lydia Sample").click()
	page.get_by_role("button", name="Connect a church website").click()


def show_library(page):
	page.locator("section[aria-label=Library]").evaluate(
		"section => { section.style.scrollMarginTop = '24px'; section.scrollIntoView(); }"
	)


def answer_as_a_friend(page):
	"""Open the member's own link and fill in the reply form at the end of the page."""
	boot = page.request.get("/api/method/evangelizeit.api.boot.get_boot").json()["message"]
	page.goto(f"/g/romans-road?k={boot['member']['share_key']}")
	form = page.locator("form#reply")
	form.scroll_into_view_if_needed()
	form.get_by_text("I have a question").click()
	form.get_by_label("First name").fill("Joanna")


MANUAL_SHOTS = [
	ManualShot("getting-started/first-steps", "/evangelize/start", (MAIN,), add_first_names, EDITOR, 660),
	ManualShot(
		"members/today", "/evangelize", ("section[aria-labelledby=pray-title]", "section[aria-label=Next]")
	),
	ManualShot("members/people", "/evangelize/people", (MAIN,), height=608),
	ManualShot("members/log", "/evangelize", (DIALOG,), open_log, frame=DIALOG),
	ManualShot("members/share", "/evangelize/share", ("section[aria-labelledby=present-title]",), height=468),
	ManualShot("members/when-a-friend-answers", "/evangelize", (DIALOG,), open_reply_of_hannah, frame=DIALOG),
	ManualShot("members/ask-the-church-to-help", "/evangelize/people", (DIALOG,), ask_for_help, frame=DIALOG),
	ManualShot("members/visits", "/evangelize/visits", (MAIN,), open_doors, height=580),
	ManualShot("leaders/follow-up", "/evangelize/follow-up", (MAIN,), user=LEADER, height=545),
	ManualShot("leaders/areas", "/evangelize/areas", ("form",), open_area, LEADER, 760),
	ManualShot(
		"leaders/do-not-visit", "/evangelize/areas", (DIALOG,), open_refused_door, LEADER, frame=DIALOG
	),
	ManualShot("leaders/numbers", "/evangelize/numbers", (MAIN,), user=LEADER, height=530),
	ManualShot(
		"leaders/the-desk", "/desk/evangelizeit", (".layout-main-section",), None, EDITOR, 672, DESK_BODY
	),
	ManualShot(
		"page-editors/make-a-page",
		"/desk/eit-page/romans-road",
		(".page-head", ".form-section:visible >> nth=0"),
		user=EDITOR,
		frame=DESK_PAGE,
	),
	ManualShot(
		"page-editors/what-your-friend-sees",
		"/evangelize",
		("body",),
		answer_as_a_friend,
		height=844,
		frame="body",
		width=PHONE_WIDTH,
	),
	ManualShot(
		"page-editors/library",
		"/evangelize/share",
		("section[aria-label=Library]",),
		show_library,
		height=394,
	),
	ManualShot(
		"page-editors/settings",
		"/desk/eit-settings",
		(".form-section:visible >> nth=0", ".form-section:visible >> nth=1"),
		user=EDITOR,
		frame=DESK_BODY,
	),
	ManualShot(
		"connections/churchit-on-its-own-website",
		"/evangelize",
		(DIALOG,),
		open_church_website,
		LEADER,
		frame=DIALOG,
	),
]


WEBSITE_SHOTS = [
	WebsiteShot("today", "/evangelize"),
	WebsiteShot("people", "/evangelize/people"),
	WebsiteShot("share", "/evangelize/share"),
	WebsiteShot("follow-up", "/evangelize/follow-up", LEADER),
	WebsiteShot("numbers", "/evangelize/numbers", LEADER),
]


def capture(base_url: str, password: str, shots: list[ManualShot], website_shots: list[WebsiteShot]) -> None:
	from playwright.sync_api import sync_playwright

	with sync_playwright() as playwright:
		browser = playwright.chromium.launch()
		for theme in THEMES:
			for user in USERS:
				own_shots = [shot for shot in shots if shot.user == user]
				if own_shots:
					take(browser, base_url, password, user, theme, own_shots)
			for shot, device in itertools.product(website_shots, DEVICES):
				take_screen(browser, base_url, password, shot, device, theme)
		browser.close()


def take(browser, base_url: str, password: str, user: str, theme: str, shots: list[ManualShot]) -> None:
	"""The pictures of one user in one theme, with one sign-in."""
	context = browser.new_context(base_url=base_url, color_scheme=theme, device_scale_factor=2)
	log_in(context, user, password)
	for shot in shots:
		page = context.new_page()
		page.set_viewport_size({"width": shot.width, "height": shot.height})
		open_shot(page, shot, theme)
		png = page.screenshot(clip=get_clip(page, shot), animations="disabled", caret="hide")
		save(png, shot.get_image_path(theme))
		page.close()
	context.close()


def take_screen(browser, base_url: str, password: str, shot: WebsiteShot, device: str, theme: str) -> None:
	context = browser.new_context(
		base_url=base_url, color_scheme=theme, device_scale_factor=2, **DEVICES[device]
	)
	log_in(context, shot.user, password)
	page = context.new_page()
	page.goto(shot.path)
	page.wait_for_load_state("networkidle")
	page.evaluate("document.fonts.ready")
	page.wait_for_timeout(600)
	save(page.screenshot(animations="disabled", caret="hide"), shot.get_image_path(device, theme))
	context.close()


def log_in(context, user: str, password: str) -> None:
	response = context.request.post("/api/method/login", form={"usr": user, "pwd": password})
	if not response.ok:
		raise SystemExit(f"Could not log in as {user} ({response.status}). Is the sample data there?")


def open_shot(page, shot: ManualShot, theme: str) -> None:
	page.goto(shot.path)
	page.wait_for_load_state("networkidle")
	if shot.prepare:
		shot.prepare(page)
		page.wait_for_load_state("networkidle")
	page.add_style_tag(content=STYLE)
	if shot.path.startswith("/desk"):
		set_desk_theme(page, theme)
	page.evaluate("document.activeElement?.blur()")
	page.evaluate("document.fonts.ready")
	page.wait_for_timeout(600)


def set_desk_theme(page, theme: str) -> None:
	"""Flip the desk the way its own switch does, without saving the choice to the user. The app itself
	follows the color scheme of the browser."""
	page.evaluate(
		"""theme => {
			document.documentElement.setAttribute("data-theme-mode", theme);
			document.documentElement.setAttribute("data-theme", theme);
		}""",
		theme,
	)


def get_clip(page, shot: ManualShot) -> dict:
	"""The box around every element that the parts of *shot* match, with some page around it, inside the frame."""
	boxes = [element.bounding_box() for selector in shot.parts for element in page.locator(selector).all()]
	boxes = [box for box in boxes if box and box["width"] and box["height"]]
	if not boxes:
		raise SystemExit(f"{shot.name}: nothing on {shot.path} matches {shot.parts}")

	frame = page.locator(shot.frame).first.bounding_box()
	left = max(min(box["x"] for box in boxes) - PADDING, frame["x"])
	top = max(min(box["y"] for box in boxes) - PADDING, frame["y"], 0)
	right = min(max(box["x"] + box["width"] for box in boxes) + PADDING, frame["x"] + frame["width"])
	bottom = min(
		max(box["y"] + box["height"] for box in boxes) + PADDING, frame["y"] + frame["height"], shot.height
	)
	return {"x": left, "y": top, "width": right - left, "height": bottom - top}


def save(png: bytes, path: str) -> None:
	from PIL import Image

	os.makedirs(os.path.dirname(path), exist_ok=True)
	Image.open(io.BytesIO(png)).save(path, quality=85, method=6)
	print(f"Saved {os.path.relpath(path, APP_ROOT)}")


def main() -> None:
	parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
	parser.add_argument("names", nargs="*", help="folders or pictures to take, or website (default: all)")
	parser.add_argument("--url", required=True, help="the site with the sample data")
	parser.add_argument("--password", required=True, help="the password of the users in USERS")
	args = parser.parse_args()

	names = set(args.names)
	known = {shot.name for shot in MANUAL_SHOTS} | {shot.name.split("/")[0] for shot in MANUAL_SHOTS}
	if unknown := names - known - {"website"}:
		parser.error(f"unknown pictures: {', '.join(sorted(unknown))}")

	shots = [shot for shot in MANUAL_SHOTS if not names or {shot.name, shot.name.split("/")[0]} & names]
	capture(args.url, args.password, shots, WEBSITE_SHOTS if not names or "website" in names else [])


if __name__ == "__main__":
	main()
