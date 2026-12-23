# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""IBTools connections: the other IBTools apps on this site. No other module here asks one."""

import traceback
from collections.abc import Callable, Iterable
from typing import Any, NamedTuple

import frappe
from frappe import _
from frappe.utils import cint
from rq.timeouts import JobTimeoutException

from evangelizeit import member
from evangelizeit.church_sites import client
from evangelizeit.church_sites.errors import ChurchError, get_error
from evangelizeit.contact import check_contact
from evangelizeit.roles import SYSTEM_MANAGER

APP = "evangelizeit"
# The settings with the switch and people_app. None in an app that has no such switch.
SETTINGS = "Eit Settings"
PEOPLE = "ibt_people_provider"
# What this app needs from the people app. Settings asks for an update when one is missing.
NEEDS = (
	"get_churches",
	"get_member_church",
	"get_leader_churches",
	"get_adult_age",
	"get_age_status",
	"get_contact_line",
	"send_push",
	"receive_contact",
	"get_contact_status",
	"withdraw_contact",
)


class NoAnswer(Exception):
	"""The other app cannot answer now: it does not load, is too old or broke. Keep your data and ask again."""

	skip_error_log = True  # When nothing catches it, Frappe would write the whole form into the Error Log.


class NotHere(NoAnswer):
	"""No app on this site gives this, and none is connected. A record that went can still be somewhere."""


def ask(question: str, *args, app: str | None = None, default=None) -> Any:
	"""The answer, for something to show. No answer, a refusal and an answer of another type than the default give the
	default, so the page still opens. Only a fault that ended the transaction passes, such as a deadlock."""
	messages = len(frappe.local.message_log)
	try:
		answer = call(question, *args, app=app)
	except (NoAnswer, frappe.ValidationError):
		del frappe.local.message_log[messages:]
		return default

	return answer if default is None or isinstance(answer, type(default)) else default


def call(question: str, *args, app: str | None = None) -> Any:
	"""The answer, for data that moves, for safety, and for a button that a person pressed. After an error, nothing that
	the other app wrote stays.

	A plain frappe.ValidationError passes: the other app refused, and its text is for a person.
	"""
	function = find(question, app)
	savepoint = f"ibt_{frappe.generate_hash(length=8)}"
	messages = len(frappe.local.message_log)
	frappe.db.savepoint(savepoint)
	try:
		return function(*args)
	except JobTimeoutException:
		raise  # RQ raises it once. A job that catches it runs on with no limit.
	except Exception as error:
		try:
			frappe.db.rollback(save_point=savepoint)
		except (frappe.db.OperationalError, frappe.db.InternalError):
			raise error from None  # A deadlock or a commit ended the transaction. There is nothing to go back to.

		# frappe.throw(sentence) raises exactly this class. The classes below it are Frappe's own faults: a
		# missing doctype, a required field, a document that somebody else saved.
		if type(error) is frappe.ValidationError:
			raise

		del frappe.local.message_log[messages:]
		log_fault(question, error)
		raise NoAnswer(question) from None


def find(question: str, app: str | None = None) -> Callable:
	"""The function that answers "<hook>.<function>", or "<hook>" when the hook names the function itself."""
	hook, dot, function = question.partition(".")
	path = get_path(hook, app)
	if not path:
		raise NoAnswer(question) if app or get_connected_app(hook) else NotHere(question)

	module, dot, name = f"{path}{dot}{function}".rpartition(".")
	try:
		found = getattr(frappe.get_module(module), name, None)
	except JobTimeoutException:
		raise
	except Exception as error:
		log_fault(question, error)
		raise NoAnswer(question) from None

	if not found:
		raise NoAnswer(question)

	return found


def get_path(hook: str, app: str | None = None) -> str | None:
	"""What the app names in the hook: the app that took a record, else the connected one, else the last one."""
	paths = {path.split(".")[0]: path for path in frappe.get_hooks(hook)}
	app = app or get_connected_app(hook)
	return paths.get(app) if app else next(reversed(paths.values()), None)


def get_connected_app(hook: str) -> str | None:
	"""The app that a person said yes to in Settings. Only the people role moves personal data and needs one."""
	return frappe.db.get_single_value(SETTINGS, "people_app") if SETTINGS and hook == PEOPLE else None


def log_fault(title: str, error: Exception) -> None:
	"""One Error Log an hour with the class and the place. frappe.log_error would add the form that a guest sent."""
	method = f"{title}: {type(error).__name__}"
	if frappe.cache.get_value(f"ibt_fault:{method}"):
		return

	frappe.cache.set_value(f"ibt_fault:{method}", 1, expires_in_sec=3600)
	place = "".join(traceback.format_tb(error.__traceback__))
	frappe.get_doc({"doctype": "Error Log", "method": method, "error": place}).deferred_insert()


# Above this line the file is the same in every app, but for the imports and the values of APP, SETTINGS and NEEDS.
# Below is what EvangelizeIT asks.

# Two parties can take a reply: the app on this site that gives people, and churchit on another website, which
# is an Eit Church Site. Only evangelizeit.church_sites calls such a church website. Each party has a switch
# of its own in Eit Settings, and nothing about a friend goes to it before a leader turns that on. While the
# app on this site has the yes, it answers for this site and the church websites do not.
#
# These need no yes: an age, the church of a member, the churches of a leader, the contact line, the colors,
# and the status and the withdrawal of a reply that went.
#
# A church id is opaque text: empty (no church), "CHR-01" (the app on this site) or "<host>/CHR-01" (a church
# website). Only this module reads its parts.

FINDER = "ibt_church_finder"
SITE = "Eit Church Site"
SITE_CHURCH = "Eit Church Site Church"
LINK = "Eit Church Link"
# Eit Church Site.status. WAITING is also a status of Eit Church Link.
REGISTERED = "Registered"
WAITING = "Waiting"
CONNECTED = "Connected"
STOPPED_BY_THE_CHURCH = "Stopped by the church"
STOPPED_HERE = "Stopped here"
NOT_APPROVED = "Not approved"
REMOVED_BY_THE_CHURCH = "Removed by the church"
# Eit Church Link.status
LINKED = "Linked"
UNLINKING = "Unlinking"

# From which age somebody is an adult until a church says another one.
ADULT_AGE = 18
# What a church said last: the adult age of the app on this site, and the age of each login. The parent is no
# login, so no login can write them.
CHURCH_AGES = "eit_church_ages"

# What a church says about a reply that went there. Any other word counts as no answer.
STATUSES = WAITS, DONE, GONE, UNKNOWN = ("waiting", "done", "gone", "unknown")
STATUS_BATCH = 100


class Connection(NamedTuple):
	switch: str
	hook: str
	title: str
	learn_more: str


CONNECTIONS = {
	"people": Connection("connect_people", PEOPLE, "Churchit", "https://churchit.app"),
	"outreach": Connection(
		"connect_outreach", "ibt_outreach_page", "MissionsIT", "https://github.com/IBToolsDev/missionsit"
	),
	"church_finder": Connection(
		"connect_church_finder", FINDER, "MissionsIT", "https://github.com/IBToolsDev/missionsit"
	),
}
# The switch of each party in Eit Settings. The one of the church websites is the yes for each of them.
SWITCHES = {
	"church_sites": "connect_church_sites",
	**{name: connection.switch for name, connection in CONNECTIONS.items()},
}


def is_on() -> bool:
	"""A leader said yes to the app on this site that gives people."""
	return bool(get_connected_app(PEOPLE))


def is_available(name: str) -> bool:
	"""The other party is there: an app on this site, or a church website that somebody found."""
	if name == "church_sites":
		return bool(frappe.db.count(SITE))

	return bool(get_path(CONNECTIONS[name].hook))


def is_switch_on(name: str) -> bool:
	return bool(frappe.db.get_single_value(SETTINGS, SWITCHES[name]))


def is_connected(name: str) -> bool:
	"""The app of this connection has the yes. Look at this before anything goes to it."""
	return is_on() if name == "people" else is_available(name) and is_switch_on(name)


def uses_church_sites() -> bool:
	"""The church websites answer for this site: no app here has the yes, and they have it or no app here
	gives people."""
	return not is_on() and (is_switch_on("church_sites") or not is_available("people"))


def set_connection(name: str, connected: bool) -> None:
	"""Turn a connection on or off. Off always works. On is refused while the other party is not there."""
	if name not in SWITCHES:
		frappe.throw(_("There is no connection named {0}.").format(name))

	if connected and not is_available(name):
		frappe.throw(
			_("Connect a church website first.")
			if name == "church_sites"
			else _("{0} is not on this site.").format(CONNECTIONS[name].title)
		)

	settings = frappe.get_doc(SETTINGS)
	settings.set(SWITCHES[name], int(connected))
	settings.save()


def get_people_state() -> dict | None:
	"""The app on this site that gives people, its title and its problem, for Eit Settings and the boot. None
	while there is no such app and none is connected."""
	path = get_path(PEOPLE)
	app = path.split(".")[0] if path else get_connected_app(PEOPLE)
	if not app:
		return None

	title = (frappe.get_hooks("app_title", app_name=app) or [app])[0] if path else app.title()
	problem = _(
		"{0} cannot answer now. Nothing is lost. An administrator can install its newest version, or look in the Error Log."
	).format(title)
	return {"app": app, "title": title, "problem": "" if is_working() else problem}


def is_working() -> bool:
	"""The app that gives people knows all that EvangelizeIT needs, and answers a small question now."""
	try:
		for function in NEEDS:
			find(f"{PEOPLE}.{function}")
	except NoAnswer:
		return False

	return ask(f"{PEOPLE}.get_churches") is not None


def get_age_status(user: str) -> str | None:
	"""The age of a member: "adult" (from the adult age of the church), "minor" or None for unknown.
	EvangelizeIT never asks a member, so unknown counts as an adult.

	It is a safety rule, so the app on this site is asked with its switch off too. The church website of the
	member's link says it as well. The one that answers for this site comes first. While neither can tell,
	what a church said last counts.
	"""
	words = [ask(f"{PEOPLE}.get_age_status", user), get_linked_value(user, "age_status")]
	if uses_church_sites():
		words.reverse()

	return keep_last(user, next((word for word in words if word in (member.ADULT, member.MINOR)), None))


def get_adult_age(church: str | None) -> int:
	"""The age from which this church counts someone as an adult, a whole number above 0. While the app on
	this site cannot answer, its last number counts. The row of a church website keeps the last one there."""
	if parts := split_id(church):
		return frappe.db.get_value(SITE, parts[0], "adult_age") or ADULT_AGE

	age = ask(f"{PEOPLE}.get_adult_age")
	return cint(keep_last("adult_age", str(age) if type(age) is int and age > 0 else None)) or ADULT_AGE


def get_adult_ages(churches: Iterable[str | None]) -> dict[str | None, int]:
	"""The same for many churches. It asks the app once."""
	here = get_adult_age(None)
	return {church: get_adult_age(church) if split_id(church) else here for church in churches}


def keep_last(key: str, answer: str | None) -> str | None:
	"""What a church says now, else what it said last."""
	kept = {"parent": CHURCH_AGES, "defkey": key}
	last_answer = frappe.db.get_value("DefaultValue", kept, "defvalue", order_by="creation desc")
	if answer and answer != last_answer and not frappe.flags.read_only:
		# A new row, because set_default locks, and two requests at once would end in a deadlock.
		frappe.defaults.add_default(key, answer, CHURCH_AGES)
		frappe.local.flags.commit = True  # Frappe rolls a GET request back.

	return answer or last_answer


def forget_church() -> None:
	"""For a site that asks no church any more. Nobody could end a kept "minor" there, so everybody counts as
	an adult again, from the age of 18."""
	frappe.defaults.clear_default(parent=CHURCH_AGES)


def forget_login(user, method=None) -> None:
	"""User on_trash, and the end of a data deletion request: the next login with this address starts new."""
	frappe.defaults.clear_default(user.name, parent=CHURCH_AGES)


def move_login(user, method, old_name, *args) -> None:
	"""User after_rename: it is the same individual with a new address, so a minor stays a minor. When two
	logins become one, the one that stays keeps the last word about itself."""
	if not frappe.db.exists("DefaultValue", {"parent": CHURCH_AGES, "defkey": user.name}):
		frappe.db.set_value("DefaultValue", {"parent": CHURCH_AGES, "defkey": old_name}, "defkey", user.name)


def get_member_church(user: str | None) -> str | None:
	"""The church id of a member. With church websites it is the church of their own link, else the church of
	this site. A reply with no sharer (user None) has only the church of this site.
	"""
	if uses_church_sites():
		return get_linked_value(user, "church") or get_site_church()

	return (ask(f"{PEOPLE}.get_member_church", user, default="") or None) if user else None


def get_leader_churches(user: str) -> list[str] | None:
	"""The church ids whose replies the leader may see; None means every reply. It does not check the role.

	With one church or none the leader role is enough. While the app on this site cannot say what a leader
	leads, the list is empty, so the leader sees only what is assigned to them.
	"""
	if SYSTEM_MANAGER in frappe.get_roles(user):
		return None

	if uses_church_sites():
		# Every row of every church website counts, listed or not: an old reply can belong to it.
		has_one_church = frappe.db.count(SITE_CHURCH, {"parenttype": SITE}) <= 1
		return None if has_one_church else get_linked_leader_churches(user)

	churches = ask(f"{PEOPLE}.get_churches")
	if not isinstance(churches, list):
		return []

	if len(churches) <= 1:
		return None

	leads = ask(f"{PEOPLE}.get_leader_churches", user, default=[])
	return [church for church in leads if isinstance(church, str)]


def get_linked_leader_churches(user: str) -> list[str]:
	"""The churches that a church website says this member leads, while it is connected."""
	fields = ["site", "leader_churches"]
	link = frappe.db.get_value(LINK, {"user": user, "status": LINKED}, fields, as_dict=True)
	if not link or frappe.db.get_value(SITE, link.site, "status") != CONNECTED:
		return []

	return frappe.parse_json(link.leader_churches or "[]")


def get_linked_value(user: str | None, fieldname: str):
	"""A fact of the member's Linked church website link, or None."""
	if not user:
		return None

	return frappe.db.get_value(LINK, {"user": user, "status": LINKED}, fieldname)


def get_site_church() -> str | None:
	return frappe.db.get_single_value(SETTINGS, "site_church") or None


def get_churches(user: str | None = None) -> list[dict]:
	"""[{"church", "title", "site", "is_public"}]: the churches of the app on this site (site None), its main
	church first, or the ones that the Connected church websites list (site is the host). With a user, only
	the churches of get_leader_churches(user).
	"""
	if uses_church_sites():
		connected = set(frappe.get_all(SITE, filters={"status": CONNECTED}, pluck="name"))
		churches = [
			{
				"church": f"{row.parent}/{row.church_id}",
				"title": row.title,
				"site": row.parent,
				"is_public": bool(row.is_public),
			}
			for row in get_listed_rows()
			if row.parent in connected
		]
	else:
		churches = get_app_churches() or []

	allowed = get_leader_churches(user) if user else None
	if allowed is None:
		return churches

	return [church for church in churches if church["church"] in allowed]


def get_app_churches() -> list[dict] | None:
	"""The churches of the app on this site, connected or not. None while it cannot say. A row with no id or
	no title is skipped."""
	churches = ask(f"{PEOPLE}.get_churches")
	if not isinstance(churches, list):
		return None

	return [
		{
			"church": church["name"],
			"title": church["title"],
			"site": None,
			"is_public": church.get("is_public") is True,
		}
		for church in churches
		if isinstance(church, dict)
		and all(church.get(key) and isinstance(church[key], str) for key in ("name", "title"))
	]


def get_listed_rows() -> list:
	"""This site's copies of the churches that the church websites list, in their order."""
	return frappe.get_all(
		SITE_CHURCH,
		filters={"parenttype": SITE, "is_listed": 1},
		fields=["parent", "church_id", "title", "is_public"],
		order_by="parent asc, idx asc",
	)


def get_church_ids() -> list[str]:
	"""The churches that the app on this site names, its main church first. Empty while it cannot say, and
	while church websites answer for this site: none of them is its main church."""
	return [] if uses_church_sites() else [row["church"] for row in get_app_churches() or []]


def get_home_church(church: str | None) -> str | None:
	"""The church that a reply belongs to. For the app on this site: the one that the reply names, else its
	main church, also when the app no longer names that one. While the app cannot say, and with church
	websites, the church stays as the reply names it.
	"""
	return get_home_churches([church])[church]


def get_home_churches(churches: Iterable[str | None]) -> dict[str | None, str | None]:
	"""The same for many replies, by the church that each one names. It asks the app once."""
	ids = get_church_ids()
	return {church: church if church in ids or not ids else ids[0] for church in churches}


def get_church_title(church: str | None) -> str | None:
	"""The title of a church id. None for no church, an unknown id, and while the app here cannot say."""
	return get_church(church).get("title")


def get_church_titles(churches: Iterable[str | None]) -> dict[str | None, str | None]:
	"""The same for many churches. It asks the app once."""
	here = {row["church"]: row["title"] for row in get_app_churches() or []}
	return {church: get_church_title(church) if split_id(church) else here.get(church) for church in churches}


def get_public_church_title(church: str | None) -> str | None:
	"""The same for a guest, who reads only the name of a church that is public."""
	values = get_church(church)
	return values["title"] if values.get("is_public") else None


def get_contact_line(church: str | None) -> str | None:
	"""The public contact line of a church, else Eit Settings.contact_line, else None.

	It never calls another site, so a guest page can call it. Escape the value in a template.
	"""
	if split_id(church):
		values = get_church(church)
		line = values["contact_line"] if values.get("is_public") else None
	else:
		line = ask(f"{PEOPLE}.get_contact_line", church or None, default="")

	return line or frappe.db.get_single_value(SETTINGS, "contact_line") or None


def get_church(church: str | None) -> dict:
	"""{"title", "is_public"} of a church id: what the app on this site says, or this site's copy of a church
	of a church website, in any status, listed or not, with its "contact_line" too. {} for an unknown one.
	"""
	if parts := split_id(church):
		filters = {"parenttype": SITE, "parent": parts[0], "church_id": parts[1]}
		fields = ["title", "contact_line", "is_public"]
		return frappe.db.get_value(SITE_CHURCH, filters, fields, as_dict=True) or {}

	churches = get_app_churches() if church else None
	return next((row for row in churches or [] if row["church"] == church), {})


def split_id(value: str | None) -> tuple[str, str] | None:
	"""(host, id there) of a church id of another site; None for one of this site."""
	host, separator, remote = (value or "").partition("/")
	return (host, remote) if host and separator and remote else None


def can_hand_over(church: str | None) -> bool:
	"""A reply of this church can go to a church now: the app on this site has the yes, or the church websites
	have it and one that is connected lists the church. Ask again when the reply closes.
	"""
	return is_on() or (is_switch_on("church_sites") and is_listed_church(church))


def is_listed_church(church: str | None) -> bool:
	"""The id names a church that a Connected church website lists."""
	parts = split_id(church)
	if not parts:
		return False

	host, church_id = parts
	filters = {"parenttype": SITE, "parent": host, "church_id": church_id, "is_listed": 1}
	return frappe.db.get_value(SITE, host, "status") == CONNECTED and bool(
		frappe.db.exists(SITE_CHURCH, filters)
	)


def get_recipient(church: str | None) -> str:
	"""Who takes a reply of this church now: the app on this site that has the yes, or the host of its church
	website.

	NotHere when neither has the yes, and for a reply with no church on a website. ChurchRefused when its
	church website does not take it any more.
	"""
	if app := get_connected_app(PEOPLE):
		return app

	parts = split_id(church)
	if not (parts and is_switch_on("church_sites")):
		raise NotHere(PEOPLE)

	site = get_site(parts[0])
	if not is_listed_church(church):
		raise get_error("not_connected", site.title or site.name)

	return site.name


def is_church_site(record_app: str) -> bool:
	"""The reply is at a church website, not at an app on this site."""
	return bool(frappe.db.exists(SITE, record_app))


def get_site(host: str):
	"""The Eit Church Site of a host, else ChurchRefused with the code no_church."""
	if not frappe.db.exists(SITE, host):
		raise get_error("no_church", host)

	return frappe.get_doc(SITE, host)


def send_contact(contact: dict, record_app: str) -> None:
	"""Hand one reply to the party that get_recipient named. Job only: a call can take 20 seconds.

	NotHere when that party has no yes any more. The contact check runs first on both paths, and the same
	reference makes no second record. A church website can keep the reply even when this raises
	ChurchUnreachable.
	"""
	check_contact(contact)
	church = contact["church"]
	if record_app != get_recipient(church):
		raise NotHere(PEOPLE)

	if is_church_site(record_app):
		client.receive_contact(get_site(record_app), {**contact, "church": split_id(church)[1]})
	else:
		call(f"{PEOPLE}.receive_contact", {**contact, "church": get_home_church(church)}, app=record_app)


def get_contact_status(app: str, reference: str) -> str | None:
	"""What an app on this site says about a reply that it took: one of STATUSES, or None when it cannot say
	now. Job only, with the switch off too."""
	status = ask(f"{PEOPLE}.get_contact_status", reference, app=app)
	return status if status in STATUSES else None


def get_site_statuses(host: str, references: list[str]) -> dict[str, str]:
	"""The same for the replies that one church website took, by reference. Job only.

	A reply that it does not speak about is left out. The first problem is noted on the site and ends the
	calls to it this time: ask again on the next run.
	"""
	site = get_site(host)
	statuses = {}
	for start in range(0, len(references), STATUS_BATCH):
		try:
			statuses |= client.get_contact_statuses(site, references[start : start + STATUS_BATCH])
		except ChurchError as error:
			frappe.db.set_value(SITE, host, "last_error", error.code, update_modified=False)
			break

	return {reference: status for reference, status in statuses.items() if status in STATUSES}


def withdraw_contact(record_app: str, reference: str) -> None:
	"""Take a reply back from the party that has it, with its switch off too. Job only, and safe to repeat. It
	raises until that party has taken it back.

	A church website takes this call in every status, also for a reply that it never got.
	"""
	if is_church_site(record_app):
		client.withdraw_contact(get_site(record_app), reference)
	else:
		call(f"{PEOPLE}.withdraw_contact", reference, app=record_app)


def send_push(user: str, title: str, body: str, url: str) -> bool:
	"""A notice on a member's phone, through the app on this site while it has the yes. False: none went."""
	return is_on() and ask(f"{PEOPLE}.send_push", user, title, body, url, default=False)


def get_palette_style() -> str:
	"""The <style> with the colors of the website, or "" for the colors of Frappe UI."""
	return ask("ibt_palette_style", default="")


def has_church_finder() -> bool:
	"""A guest page can show the button that looks for churches near the friend."""
	if not is_connected("church_finder"):
		return False

	try:
		find(FINDER)
	except NoAnswer:
		return False

	return True


def get_nearby_churches(latitude: float, longitude: float) -> list[dict]:
	"""The churches near the friend who pressed that button. A refusal passes, because its words are for a
	person. The caller turns NoAnswer into words of its own: no answer never means that there is no church."""
	if not is_connected("church_finder"):
		raise NotHere(FINDER)

	churches = call(FINDER, latitude, longitude)
	if not isinstance(churches, list):
		raise NoAnswer(FINDER)

	return [church for church in churches if isinstance(church, dict)]


def get_my_totals(user: str, from_date: str, to_date: str) -> list[dict]:
	"""ibt_outreach_totals: the user's own totals as [{"label", "value"}], [] while connect_outreach is off.

	from_date and to_date are ISO dates, both inclusive. The labels are translated and each value is an int.
	"""
	if not is_connected("outreach"):
		return []

	# Imported here: evangelizeit.numbers imports this module.
	from evangelizeit.numbers import get_member_totals

	return get_member_totals(user, from_date, to_date)
