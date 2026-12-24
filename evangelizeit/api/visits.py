# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Visits: a member's areas and doors, and the leader's areas and teams.

The door rules live in the controllers of Eit Area, Eit Door Visit and Eit Do Not Visit, so they also
hold for REST and the desk. A phone can send a door visit twice, so add_visit is safe to repeat. A person
is a key here, never a login (evangelizeit.member).
"""

from datetime import datetime
from zoneinfo import ZoneInfo

import frappe
from frappe import _
from frappe.permissions import has_permission
from frappe.utils import add_days, cint, get_system_timezone, getdate, today

from evangelizeit import connections
from evangelizeit.api.follow_up import is_in_church
from evangelizeit.evangelizeit.doctype.eit_area.eit_area import (
	get_refused_keys,
	get_street_doors,
	get_team_members,
)
from evangelizeit.evangelizeit.doctype.eit_do_not_visit.eit_do_not_visit import (
	LIFTED,
	get_door_record_name,
)
from evangelizeit.member import get_names, get_person_key, get_users_by_key
from evangelizeit.roles import is_leader

# A walk that was not finished stays on Visits for a week.
DAYS_KEPT = 6
STREET_FIELDS = ("name", "street", "side", "first_number", "last_number", "extra_numbers")


@frappe.whitelist(methods=["GET"])
def get_my_visits() -> dict:
	"""The areas assigned to the member with their doors, and the visit replies assigned to the member.

	The phone keeps the areas for a walk with no signal. It does not keep the replies.
	"""
	user = frappe.session.user
	filters = {
		"reference_type": "Eit Area",
		"allocated_to": user,
		"status": "Open",
		"date": (">=", add_days(today(), -DAYS_KEPT)),
	}
	todos = frappe.get_all(
		"ToDo",
		filters=filters,
		fields=["reference_name", "date", "description", "assigned_by"],
		order_by="date asc, creation asc",
	)
	names = get_names({todo.assigned_by for todo in todos})
	areas = []
	for todo in todos:
		area = frappe.get_doc("Eit Area", todo.reference_name)
		if not area.has_permission("read") or any(pack["name"] == area.name for pack in areas):
			continue

		assignment = {
			"on": str(todo.date),
			"note": area.get_note(todo.description),
			"planned_by": names.get(todo.assigned_by, ""),
		}
		areas.append(get_pack(area, assignment))

	return {"areas": areas, "replies": get_visit_replies(user)}


@frappe.whitelist(methods=["GET"])
def get_area(area: str) -> dict:
	"""The doors of one area, for its team and for leaders."""
	return get_pack(get_checked_area(area, "read"))


def get_checked_area(area: str, permission_type: str):
	"""The area, or a refusal in words that a member understands, which Frappe's own check does not have."""
	doc = frappe.get_doc("Eit Area", area)
	if not has_permission("Eit Area", permission_type, doc, print_logs=False):
		message = _("You cannot open this area. It belongs to another church or team.")
		frappe.throw(message, frappe.PermissionError)

	return doc


def get_pack(area, assignment: dict | None = None) -> dict:
	"""The streets and doors of an area with the newest outcome of each door and the active refusals.

	A walk starts on its assigned day, so an older outcome does not count as done. It holds no names.
	"""
	visits = frappe.get_all(
		"Eit Door Visit",
		filters={"area": area.name},
		fields=["door_key", "outcome", "occurred_at", "come_back_on", "page", "is_after_refusal"],
		order_by="occurred_at desc, creation desc",
	)
	latest = {}
	for visit in visits:
		latest.setdefault(visit.door_key, visit)

	refused = get_refused_keys([door.key for door in area.get_doors()])
	flagged = {visit.door_key for visit in visits if visit.is_after_refusal} if is_leader() else set()
	since = min(assignment["on"], today()) if assignment else today()
	return {
		"name": area.name,
		"area_name": area.area_name,
		"town": area.town or "",
		"church_title": connections.get_church_title(area.church),
		"since": to_utc(datetime.combine(getdate(since), datetime.min.time())),
		"assignment": assignment,
		"streets": [get_street(area, row, latest, refused, flagged) for row in area.streets],
	}


def get_street(area, row, latest: dict, refused: set, flagged: set) -> dict:
	doors = []
	for door in get_street_doors(area.town, row):
		visit = latest.get(door.key) or frappe._dict()
		doors.append(
			{
				"key": door.key,
				"number": door.number,
				"side": door.side,
				"outcome": visit.outcome,
				"occurred_at": to_utc(visit.occurred_at),
				"come_back_on": str(visit.come_back_on) if visit.come_back_on else None,
				"page": visit.page,
				"is_refused": door.key in refused,
				"is_flagged": door.key in flagged,
			}
		)

	return {
		"name": row.name,
		"street": row.street,
		"side": row.side,
		"first_number": row.first_number,
		"last_number": row.last_number,
		"extra_numbers": row.extra_numbers or "",
		"doors": doors,
	}


def to_utc(time: datetime | None) -> str | None:
	"""A time of the site as UTC text, which every phone reads the same way."""
	if not time:
		return None

	aware = time.replace(tzinfo=ZoneInfo(get_system_timezone()))
	return aware.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_visit_replies(user: str) -> list[dict]:
	"""The open replies that ask for a visit and that the member helps with.

	The helper field decides, not a ToDo: any member can make a ToDo on a reply.
	"""
	replies = frappe.get_all(
		"Eit Response",
		filters={"helper": user, "status": ("in", ("Waiting", "Assigned"))},
		fields=["name", "first_name", "address", "wants", "due_at"],
		order_by="due_at asc",
	)
	return [
		{
			"name": reply.name,
			"first_name": reply.first_name,
			"address": reply.address or "",
			"due_on": str(getdate(reply.due_at)) if reply.due_at else today(),
		}
		for reply in replies
		if "visit" in (reply.wants or "").split()
	]


@frappe.whitelist(methods=["POST"])
def add_visit(
	name: str,
	area: str,
	door_key: str,
	outcome: str,
	occurred_at: str | None = None,
	come_back_on: str | None = None,
	page: str | None = None,
) -> None:
	"""Add a door visit that a phone made, with its UUID. A visit that exists changes nothing, and a page
	that is gone leaves no page.
	"""
	if frappe.db.exists("Eit Door Visit", name):
		return

	if not frappe.db.exists("Eit Area", area):
		frappe.throw(_("This area is not there any more."))

	if page and not frappe.db.exists("Eit Page", page):
		page = None

	frappe.get_doc(
		{
			"doctype": "Eit Door Visit",
			"name": name,
			"area": area,
			"door_key": door_key,
			"outcome": outcome,
			"occurred_at": occurred_at,
			"come_back_on": come_back_on,
			"page": page,
		}
	).insert()


@frappe.whitelist(methods=["POST"])
def lift_refusal(door_key: str, reason: str) -> None:
	"""A leader lifts a Do not visit, with a reason from the list. Safe to repeat."""
	check_leader()
	refusal = frappe.get_doc("Eit Do Not Visit", get_door_record_name(door_key), for_update=True)
	if refusal.status == LIFTED:
		return

	refusal.status = LIFTED
	refusal.lift_reason = reason
	refusal.save()


@frappe.whitelist(methods=["GET"])
def get_areas() -> list[dict]:
	"""The areas that the leader may change, with their door counts and next visit days."""
	check_leader()
	areas = []
	for name in frappe.get_list("Eit Area", pluck="name", order_by="area_name asc", limit=0):
		area = frappe.get_doc("Eit Area", name)
		if not area.has_permission("write"):
			continue

		days = [assignment["on"] for assignment in area.get_assignments() if assignment["on"] >= today()]
		areas.append(
			{
				"name": area.name,
				"area_name": area.area_name,
				"town": area.town or "",
				"team": area.team or "",
				"church_title": connections.get_church_title(area.church),
				"doors": len(area.get_doors()),
				"next_on": min(days, default=None),
			}
		)

	return areas


@frappe.whitelist(methods=["GET"])
def get_area_form(area: str | None = None) -> dict:
	"""What the area editor shows: the area, the churches, the teams and the people who can join a team."""
	check_leader()
	doc = get_checked_area(area, "write") if area else None
	teams, people = get_choices(doc and doc.team)
	return {
		"area": doc and get_form_values(doc),
		"churches": get_church_options(doc),
		"needs_church": connections.get_leader_churches(frappe.session.user) is not None,
		"teams": [
			{"name": team, "members": [*map(get_person_key, members)]} for team, members in teams.items()
		],
		"people": [
			{"user": get_person_key(user), "full_name": name} for user, name in get_names(people).items()
		],
	}


def get_choices(chosen_team: str | None = None) -> tuple[dict[str, list[str]], list[str]]:
	"""The teams with their members, and the people, that the leader can choose from.

	A leader of some churches gets the people of those churches, the teams that one of them is in, and the
	team that the area has now. The others in such a team can be chosen too, also Administrator.
	"""
	filters = {"enabled": 1, "name": ("!=", "Guest")}
	users = frappe.get_all("User", filters, pluck="name", order_by="full_name asc")
	enabled = set(users)
	churches = connections.get_leader_churches(frappe.session.user)
	own = {user for user in users if churches is None or is_in_church(user, churches)} - {"Administrator"}
	teams = {}
	for team in frappe.get_all("User Group", pluck="name", order_by="name asc"):
		members = [user for user in get_team_members(team) if user in enabled]
		if churches is None or team == chosen_team or own.intersection(members):
			teams[team] = members

	known = own.union(*teams.values())
	return teams, [user for user in users if user in known]


def get_form_values(area) -> dict:
	assignments = area.get_assignments()
	return {
		"name": area.name,
		"area_name": area.area_name,
		"town": area.town or "",
		"church": area.church or "",
		"team": area.team or "",
		"streets": [{field: row.get(field) for field in STREET_FIELDS} for row in area.streets],
		"assignment": {
			"on": assignments[0]["on"],
			"note": assignments[0]["note"],
			"users": [get_person_key(assignment["user"]) for assignment in assignments],
		}
		if assignments
		else None,
	}


def get_church_options(area) -> list[dict]:
	"""The churches that the leader may pick, and the church that the area has now."""
	churches = connections.get_churches(frappe.session.user)
	options = [
		{"church": row["church"], "title": row["title"], "site": row["site"] or ""} for row in churches
	]
	if area and area.church and all(option["church"] != area.church for option in options):
		title = connections.get_church_title(area.church) or area.church
		options.append({"church": area.church, "title": title, "site": ""})

	return options


@frappe.whitelist(methods=["POST"])
def save_area(
	area_name: str,
	town: str,
	streets: list[dict],
	area: str | None = None,
	church: str | None = None,
	team: str | None = None,
) -> str:
	"""Make or change an area. The order of the streets is the order of the walk."""
	check_leader()
	doc = frappe.get_doc("Eit Area", area) if area else frappe.new_doc("Eit Area")
	if not town.strip():
		frappe.throw(_("Add the town, so that Do not visit also holds in other areas with this street."))

	doc.update({"area_name": area_name, "town": town, "church": church or None, "team": team or None})
	rows = {row.name: row for row in doc.streets}
	doc.set("streets", [])
	for street in streets:
		values = {field: street.get(field) for field in STREET_FIELDS}
		values["first_number"] = cint(values["first_number"])
		values["last_number"] = cint(values["last_number"])
		# A row that stays keeps its name, so a street page on a phone stays valid.
		if values["name"] not in rows:
			values.pop("name")
		doc.append("streets", values)

	doc.save()
	return doc.name


@frappe.whitelist(methods=["POST"])
def delete_area(area: str) -> None:
	"""Delete an area and its door visits. Every Do not visit stays."""
	check_leader()
	frappe.delete_doc("Eit Area", area)


@frappe.whitelist(methods=["POST"])
def save_team(team: str, members: list[str], is_new: bool = False) -> str:
	"""Make a team (a User Group), or change its members."""
	check_leader()
	team = team.strip()
	if not team or not members:
		frappe.throw(_("Give the team a name and at least one member."))

	teams, people = get_choices()
	users = get_users_by_key(people)
	if set(members) - set(users):
		frappe.throw(_("Choose members from the list."))

	members = [users[key] for key in dict.fromkeys(members)]

	if is_new and frappe.db.exists("User Group", team):
		frappe.throw(_("There is a team with this name already."), frappe.DuplicateEntryError)

	if not is_new and team not in teams:
		frappe.throw(_("You cannot change this team."), frappe.PermissionError)

	group = frappe.new_doc("User Group") if is_new else frappe.get_doc("User Group", team)
	group.set("user_group_members", [{"user": user} for user in members])
	if is_new:
		group.insert(ignore_permissions=True, set_name=team)
	else:
		group.save(ignore_permissions=True)

	for name in frappe.get_all("Eit Area", filters={"team": team}, pluck="name"):
		frappe.get_doc("Eit Area", name).unassign_others(members)

	return group.name


@frappe.whitelist(methods=["POST"])
def assign_area(area: str, users: list[str], on: str | None = None, note: str = "") -> None:
	"""Give an area to members of its team for one day. With no day, nobody has it."""
	check_leader()
	doc = get_checked_area(area, "write")
	members = get_users_by_key(doc.get_team_members())
	# The key of somebody else gives None, which assign refuses.
	doc.assign([members.get(key) for key in users], str(getdate(on)) if on else None, note)


def check_leader() -> None:
	if not is_leader():
		raise frappe.PermissionError
