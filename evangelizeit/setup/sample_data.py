# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Sample data for trying out EvangelizeIT: a leader, members, a team, a street to walk and 8 weeks of work.

Every person is made up and has an example.com address, and no login has a password. Run it from the
command line:

    pilot -b dev frappe --site <site> execute evangelizeit.setup.sample_data.create_sample_data

delete_sample_data removes it again.
"""

import json
from datetime import datetime, time, timedelta

import frappe
from frappe import _
from frappe.utils import get_datetime, getdate, now_datetime, today

from evangelizeit import connections, numbers, sharing
from evangelizeit.api import follow_up
from evangelizeit.api.member import set_settings
from evangelizeit.roles import LEADER

LEADER_EMAIL = "eit-sample-lydia@example.com"
MEMBERS = {
	"eit-sample-andrew@example.com": "Andrew",
	"eit-sample-beulah@example.com": "Beulah",
	"eit-sample-cornelius@example.com": "Cornelius",
	"eit-sample-damaris@example.com": "Damaris",
	"eit-sample-enoch@example.com": "Enoch",
	"eit-sample-phoebe@example.com": "Phoebe",
}
TEAM = "Sample Maple Street team"
AREA = "Sample: Maple Street"
STREET = "Sample Maple Street"
# The pin on the map of areas: longitude, then latitude.
PLACE = [-93.2923, 37.209]
# Friends of each member: first name, how the member knows them and the next step.
FRIENDS = (
	("Marcus", "Neighbor", "Ask about his new job"),
	("Priya", "Work", "Bring the invite to lunch"),
	("Tom", "Football club", ""),
)
# What the members did in each of the 8 weeks, all together.
WEEKLY = {
	"Prayed": (10, 14, 12, 15, 13, 18, 16, 19),
	"Talked": (5, 8, 6, 9, 7, 12, 10, 13),
}
# What one member did in some weeks only: the log kind and every how many weeks.
NOW_AND_THEN = (("Shared the gospel", 2), ("Gave a tract", 3), ("Invited", 4))
# The doors of one walk, in walk order.
OUTCOMES = ("No answer", "No answer", "Left a tract", "No answer", "Talked", "Left a tract", "Come back")
# The page that the friends in REPLIES answered, and the tract that members left. A church can delete both.
PAGE = "romans-road"
TRACT = "reality"
WALK_NOTE = "Meet at the church at 10:00"
# A friend who answered the link of a member: first name, hours until the first contact (None: not yet) and week.
REPLIES = (
	("Joanna", 5, 1),
	("Samuel", 30, 2),
	("Naomi", 70, 3),
	("Luke", 12, 4),
	("Esther", 40, 5),
	("Caleb", 20, 6),
	("Hannah", None, 7),
)
# A friend who filled in a paper card. Nobody has it yet.
CARD_NAME = "Silas"


def create_sample_data() -> None:
	"""Make the sample data. A second run changes nothing."""
	if frappe.db.exists("User", LEADER_EMAIL):
		print(_("The sample data is here already."))
		return

	user = frappe.session.user
	try:
		make_people()
		area = make_area()
		frappe.set_user(LEADER_EMAIL)
		set_settings(has_started=True)
		frappe.get_doc("Eit Area", area).assign(list(MEMBERS), get_next_saturday(), WALK_NOTE)
		for number, member in enumerate(MEMBERS):
			frappe.set_user(member)
			set_settings(has_started=True)
			add_friends_and_logs(number)

		add_door_visits(area)
		add_replies()
	finally:
		frappe.set_user(user)


def delete_sample_data() -> None:
	"""Remove the sample data: its replies, street, team and people, and everything those people added."""
	members = [LEADER_EMAIL, *MEMBERS]
	delete_replies(members)
	delete_area()
	if frappe.db.exists("User Group", TEAM):
		frappe.delete_doc("User Group", TEAM, ignore_permissions=True, delete_permanently=True)

	# Deleting a user deletes the user's friends, logs and settings (hooks.py, User on_trash).
	for email in members:
		if frappe.db.exists("User", email):
			frappe.delete_doc("User", email, ignore_permissions=True, delete_permanently=True)


def make_people() -> None:
	make_user(LEADER_EMAIL, "Lydia", [LEADER])
	for email, first_name in MEMBERS.items():
		make_user(email, first_name, [])

	frappe.get_doc(
		{
			"doctype": "User Group",
			"__newname": TEAM,
			"user_group_members": [{"user": email} for email in MEMBERS],
		}
	).insert(ignore_permissions=True)


def make_user(email: str, first_name: str, roles: list[str]) -> None:
	frappe.get_doc(
		{
			"doctype": "User",
			"email": email,
			"first_name": first_name,
			"last_name": "Sample",
			"send_welcome_email": 0,
			"roles": [{"role": role} for role in roles],
		}
	).insert(ignore_permissions=True)


def make_area() -> str:
	area = frappe.get_doc(
		{
			"doctype": "Eit Area",
			"area_name": AREA,
			"town": "Sampletown",
			"team": TEAM,
			"church": connections.get_member_church(LEADER_EMAIL),
			"location": json.dumps(
				{
					"type": "FeatureCollection",
					"features": [
						{
							"type": "Feature",
							"properties": {},
							"geometry": {"type": "Point", "coordinates": PLACE},
						}
					],
				}
			),
			"streets": [{"street": STREET, "side": "Both sides", "first_number": 1, "last_number": 24}],
		}
	)
	return area.insert(ignore_permissions=True).name


def get_next_saturday() -> str:
	"""The day of the next walk: today on a Saturday."""
	day = getdate(today())
	return str(day + timedelta(days=(5 - day.weekday()) % 7))


def get_time(week: int, day: int, hour: int = 18) -> datetime:
	"""A time in one of the last 8 full weeks: week 0 is the oldest, day 0 its Monday."""
	return datetime.combine(numbers.get_week_starts()[week] + timedelta(days=day), time(hour))


def add_friends_and_logs(number: int) -> None:
	"""The friends of the signed-in member and what the member did in each of the last 8 full weeks."""
	friends = [
		frappe.get_doc(
			{"doctype": "Eit Friend", "first_name": first_name, "how_known": how_known, "next_step": step}
		)
		.insert()
		.name
		for first_name, how_known, step in FRIENDS
	]
	for week in range(numbers.WEEKS):
		day = (number + week) % 5
		for kind, totals in WEEKLY.items():
			share, rest = divmod(totals[week], len(MEMBERS))
			for row in range(share + (number < rest)):
				when = get_time(week, (day + row) % 7)
				add_log(kind, when, friends[(number + week + row) % len(friends)])

		for kind, every in NOW_AND_THEN:
			if (number + week) % every == 0:
				add_log(kind, get_time(week, day), friends[week % len(friends)])


def add_log(kind: str, when: datetime, friend: str) -> None:
	values = {"doctype": "Eit Log", "kind": kind, "occurred_at": when, "friend": friend}
	if kind == "Gave a tract" and frappe.db.exists("Eit Page", TRACT):
		values["page"] = TRACT

	frappe.get_doc(values).insert()


def add_door_visits(area: str) -> None:
	"""One walk a week, by a different member each time, and one Do not visit."""
	doors = [door.key for door in frappe.get_doc("Eit Area", area).get_doors()]
	members = list(MEMBERS)
	for week in range(numbers.WEEKS):
		frappe.set_user(members[week % len(members)])
		for index, outcome in enumerate(OUTCOMES):
			door = doors[(week * len(OUTCOMES) + index) % (len(doors) - 1)]
			add_visit(area, door, outcome, get_time(week, 5, 10))

	# The last door of the walk asks for no visits, after the last walk.
	add_visit(area, doors[-1], "Do not visit", get_time(numbers.WEEKS - 1, 5, 11))


def add_visit(area: str, door: str, outcome: str, when: datetime) -> None:
	values = {
		"doctype": "Eit Door Visit",
		"area": area,
		"door_key": door,
		"outcome": outcome,
		"occurred_at": when,
	}
	if outcome == "Left a tract" and frappe.db.exists("Eit Page", TRACT):
		values["page"] = TRACT
	if outcome == "Come back":
		values["come_back_on"] = (when + timedelta(weeks=1)).date()

	frappe.get_doc(values).insert(ignore_permissions=True)


def add_replies() -> None:
	"""A reply to the Romans Road link of a member in each week, and a paper card from today."""
	members = list(MEMBERS)
	source = {"source": "Told a member", "consent_method": "Told a member"}
	if frappe.db.exists("Eit Page", PAGE):
		source = {
			"source": "Personal link",
			"consent_method": "On the page",
			"consent_wording": sharing.get_consent_wording("en"),
			"page": PAGE,
		}

	for index, (first_name, hours, week) in enumerate(REPLIES):
		frappe.set_user(members[index % len(members)])
		name = add_reply(first_name, message="I read your page. Can we talk about it?", **source)
		# Without the page the reply waits for the leaders, and then only a leader can close it.
		frappe.set_user(LEADER_EMAIL)
		date_reply(name, get_time(week, 1, 9), hours)

	name = add_reply(CARD_NAME, source="Paper card", consent_method="Told a member")
	date_reply(name, now_datetime(), None)


def add_reply(first_name: str, **values) -> str:
	contact = f"{first_name.lower()}@example.com"
	reply = {"doctype": "Eit Response", "first_name": first_name, "contact": contact, "wants": "question"}
	return frappe.get_doc({**reply, "is_adult": 1, **values}).insert().name


def date_reply(name: str, arrived: datetime, hours: int | None) -> None:
	"""Move a sample reply into the past and, with hours, record its first contact."""
	values = {"creation": arrived, "consented_at": arrived, "due_at": arrived + timedelta(hours=48)}
	if hours is None:
		values["due_at"] = get_datetime(today()) + timedelta(days=1, hours=9)
		values["creation"] = values["consented_at"] = now_datetime() - timedelta(hours=3)
	else:
		follow_up.close(name, "Reached")
		values["contacted_at"] = arrived + timedelta(hours=hours)

	frappe.db.set_value("Eit Response", name, values, update_modified=False)


def delete_replies(members: list[str]) -> None:
	theirs = {"shared_by": ("in", members), "owner": ("in", members)}
	for name in frappe.get_all("Eit Response", or_filters=theirs, pluck="name"):
		frappe.db.delete("ToDo", {"reference_type": "Eit Response", "reference_name": name})
		frappe.delete_doc("Eit Response", name, force=True, ignore_permissions=True, delete_permanently=True)


def delete_area() -> None:
	"""The sample street, its visits and the refusals of its doors."""
	for area in frappe.get_all("Eit Area", {"area_name": AREA, "town": "Sampletown"}, pluck="name"):
		doors = frappe.get_all("Eit Door Visit", {"area": area}, pluck="door_key", distinct=True)
		if doors:
			frappe.db.delete("Eit Do Not Visit", {"door_key": ("in", doors)})

		frappe.db.delete("Eit Door Visit", {"area": area})
		frappe.delete_doc("Eit Area", area, force=True, ignore_permissions=True, delete_permanently=True)
