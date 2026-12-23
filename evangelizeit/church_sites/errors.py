# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""What can go wrong with a church website, each with EvangelizeIT's own text."""

import frappe
from frappe import N_, _


class ChurchError(frappe.ValidationError):
	"""A church could not take a call. The message is EvangelizeIT's own translated text and holds no friend data.

	skip_error_log: in developer mode Frappe would else keep the locals of the call, with the contact or
	the token of a sign-in, in an Error Log.
	"""

	skip_error_log = True

	def __init__(self, message: str, code: str):
		super().__init__(message)
		self.code = code


class ChurchUnreachable(ChurchError):
	"""No answer now: nothing came back, the church website is busy, or nobody can read what came back. Try
	again later.
	"""


class ChurchRefused(ChurchError):
	"""The church refused the call. Do not repeat it without a change."""


# The error classes of an HTTP 429 that are kept as codes.
BUSY_CODES = ("DailyCapReached", "TooManyWaiting", "RateLimitExceededError")
UNREACHABLE_CODES = ("unreachable", "WrongClock", "interface", "redirect", "answer", *BUSY_CODES)
NOT_AN_ANSWER = N_("{0} does not answer as a Churchit site that can connect.")
CANNOT_CONNECT = N_("This website cannot connect to EvangelizeIT.")
# {0} is a church website, a church or a field of a reply: never a value that a friend gave.
ERROR_TEXTS = {
	"unreachable": N_("We cannot reach {0} now. The app tries again."),
	"DailyCapReached": N_("{0} takes no more replies today. The app tries again tomorrow."),
	"TooManyWaiting": N_("{0} has too many requests from apps now. Please try again later."),
	"RateLimitExceededError": N_("{0} is busy now. The app tries again."),
	"WrongClock": N_(
		"The clocks of this site and {0} are more than 5 minutes apart. Ask the people who look after this site to check its clock."
	),
	"ConnectedSitesOff": N_("{0} does not take replies from apps now."),
	"UnknownSite": N_("{0} does not know this site now. A leader can connect it again."),
	"SignatureRefused": N_("{0} did not accept the key of this site. A leader can connect it again."),
	"SiteWaiting": N_("{0} has not approved this site yet."),
	"SiteStopped": N_("{0} stopped the connection."),
	"SiteRefused": N_("{0} did not approve this site."),
	"ContactRefused": N_("{0} did not take the reply. A field of the reply is not valid."),
	"ChurchNotInConnection": N_("{0} does not take replies for this church now."),
	"CardOfAnotherSite": N_("{0} has this reply from another app already."),
	"NotInChurch": N_("Your account on {0} cannot connect. Ask your church office."),
	"NotAConnectToken": CANNOT_CONNECT,
	"InvalidRedirect": CANNOT_CONNECT,
	"AppNotAllowed": CANNOT_CONNECT,
	"not_connected": N_("This site is not connected to {0} now."),
	"no_church": N_("This site does not know the church website {0}."),
	"contact": N_("The reply cannot go to a church. Check this field: {0}."),
	"interface": NOT_AN_ANSWER,
	"redirect": NOT_AN_ANSWER,
	"answer": NOT_AN_ANSWER,
}


def get_error(code: str, name: str) -> ChurchError:
	"""The error of a code with EvangelizeIT's own text. name is a church website, a church or a field."""
	error_class = ChurchUnreachable if code in UNREACHABLE_CODES else ChurchRefused
	return error_class(_(ERROR_TEXTS[code]).format(name), code)
