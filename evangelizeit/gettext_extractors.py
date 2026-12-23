# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Translation extraction that Frappe's own extractors miss (see babel_extractors.csv).

A copy of churchit's extract_vue: Evangelizeit never imports another app.
"""

import re

# __("...") in a .vue file. Frappe's regex reads a call only when it fits on one line and its string
# has no escaped quote, and a formatter breaks long calls over several lines.
VUE_CALL = re.compile(r"""\b__\(\s*(?P<quote>["'`])(?P<message>(?:\\.|(?!(?P=quote)).)*?)(?P=quote)""", re.S)
ESCAPE = re.compile(r"\\(.)", re.S)


def extract_vue(fileobj, keywords, comment_tags, options):
	"""The first argument of each `__()` call in a Vue file, wherever its arguments break lines."""
	code = fileobj.read().decode("utf-8")
	for match in VUE_CALL.finditer(code):
		message = match.group("message")
		if match.group("quote") == "`" and "${" in message:
			continue
		yield code.count("\n", 0, match.start()) + 1, "_", ESCAPE.sub(r"\1", message), []
