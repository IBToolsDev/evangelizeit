# /// script
# requires-python = ">=3.10"
# dependencies = ["playwright==1.63.0", "pillow"]
# ///
# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Take the screenshots that ibtools.org shows on the Evangelizeit page.

Run it against a test site that holds only the sample data. The sample logins have no password, so give the
two that it uses one, the same as the email address:

    bench --site <site> execute evangelizeit.setup.sample_data.create_sample_data
    bench --site <site> set-password eit-sample-andrew@example.com eit-sample-andrew@example.com
    bench --site <site> set-password eit-sample-lydia@example.com eit-sample-lydia@example.com

Then, from the root of this repository:

    uvx --from playwright==1.63.0 playwright install chromium     # once
    uv run docs/screenshots.py                                    # every screenshot
    uv run docs/screenshots.py today people                      # some of them
    uv run docs/screenshots.py --url https://test.example.org     # another site

Each one is taken on a computer and on a phone, in light and dark, and written to
docs/assets/screenshots/<name>-<desktop|mobile>-<light|dark>.webp. The website loads the pictures from
that folder on the develop branch, so keep the names: a picture taken again shows up there by itself.
"""

import argparse
import io
import itertools
from dataclasses import dataclass
from pathlib import Path

SCREENSHOTS = Path(__file__).parent / "assets" / "screenshots"
DEFAULT_URL = "http://evangelizeit.localhost:8000"

# Logins of the sample data (evangelizeit/setup/sample_data.py).
MEMBER = "eit-sample-andrew@example.com"
LEADER = "eit-sample-lydia@example.com"

DEVICES = {
	"desktop": {"viewport": {"width": 1280, "height": 800}, "device_scale_factor": 2},
	"mobile": {
		"viewport": {"width": 390, "height": 844},
		"device_scale_factor": 2,
		"is_mobile": True,
		"has_touch": True,
	},
}
THEMES = ("light", "dark")


@dataclass
class Shot:
	name: str
	path: str
	user: str | None = None  # None: a visitor who is not signed in


SHOTS = [
	Shot("today", "/evangelize", MEMBER),
	Shot("people", "/evangelize/people", MEMBER),
	Shot("share", "/evangelize/share", MEMBER),
	Shot("follow-up", "/evangelize/follow-up", LEADER),
	Shot("numbers", "/evangelize/numbers", LEADER),
]


def capture(base_url, shots):
	from playwright.sync_api import sync_playwright

	SCREENSHOTS.mkdir(parents=True, exist_ok=True)
	with sync_playwright() as playwright:
		browser = playwright.chromium.launch()
		for shot, device, theme in itertools.product(shots, DEVICES, THEMES):
			take(browser, base_url, shot, device, theme)
		browser.close()


def take(browser, base_url, shot, device, theme):
	context = browser.new_context(base_url=base_url, color_scheme=theme, **DEVICES[device])
	page = context.new_page()
	if shot.user:
		log_in(page, shot.user)
	response = page.goto(shot.path)
	if not response.ok:
		raise SystemExit(f"{shot.path} answered {response.status}. Is Evangelizeit on {base_url}?")
	page.wait_for_load_state("networkidle")
	page.evaluate("document.fonts.ready")
	page.wait_for_timeout(1000)
	save(
		page.screenshot(animations="disabled", caret="hide"),
		SCREENSHOTS / f"{shot.name}-{device}-{theme}.webp",
	)
	context.close()


def log_in(page, user):
	"""Sign in as a sample user, whose password is the email address."""
	response = page.request.post("/api/method/login", form={"usr": user, "pwd": user})
	if not response.ok:
		raise SystemExit(f"Could not sign in as {user} ({response.status}). See the top of this file.")


def save(png, path):
	from PIL import Image

	Image.open(io.BytesIO(png)).save(path, quality=85, method=6)
	print(f"Saved {path.relative_to(SCREENSHOTS.parents[2])}")


def main():
	parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
	parser.add_argument("names", nargs="*", help="screenshots to take (default: all)")
	parser.add_argument("--url", default=DEFAULT_URL, help=f"site to photograph (default: {DEFAULT_URL})")
	args = parser.parse_args()
	unknown = set(args.names) - {shot.name for shot in SHOTS}
	if unknown:
		parser.error(f"unknown screenshots: {', '.join(sorted(unknown))}")
	capture(args.url, [shot for shot in SHOTS if not args.names or shot.name in args.names])


if __name__ == "__main__":
	main()
