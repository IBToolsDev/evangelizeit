# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

import re
from html import unescape
from typing import NamedTuple

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, escape_html, get_fullname, get_url, strip_html
from frappe.utils.print_format_generator import get_qr_code

from evangelizeit import connections
from evangelizeit.roles import is_leader

BOTH_SIDES = "Both sides"
ODD_NUMBERS = "Odd numbers"
EVEN_NUMBERS = "Even numbers"
# A door list longer than this is a typing mistake, and it would not fit on a phone.
MAX_DOORS = 1000
# Town and street fit into the door key, which is a Data field of 140 characters.
MAX_NAME_LENGTH = 60
HIGHEST_NUMBER = 99999
# A house number starts with a number, such as 12, 12A or 12/1.
HOUSE_NUMBER = re.compile(r"\d{1,5}[\w /-]{0,5}")


class Door(NamedTuple):
	key: str
	number: str
	street: str
	side: str
	"""'odd' or 'even': the side of the street in the walk."""


class EitArea(Document):
	"""A part of town that a team walks. Deleting an area deletes its door visits, never its refusals."""

	def validate(self):
		self.check_church()
		self.area_name = (self.area_name or "").strip()
		self.town = (self.town or "").strip()
		for row in self.streets:
			self.clean_street(row)
			row.walk_order = row.idx

		if self.streets and not self.town:
			frappe.throw(_("Add the town, so that Do not visit also holds in other areas with this street."))

		check_name_length(_("Town"), self.town)
		if len(self.get_doors()) > MAX_DOORS:
			frappe.throw(_("An area can have up to {0} doors. Please split it.").format(MAX_DOORS))

	def on_update(self):
		if self.has_value_changed("team"):
			self.unassign_others(self.get_team_members())

	def on_trash(self):
		frappe.db.delete("Eit Door Visit", {"area": self.name})
		# Frappe deletes these in a job, and until then the member's visits would name an area that is gone.
		frappe.db.delete("ToDo", {"reference_type": self.doctype, "reference_name": self.name})

	def check_church(self) -> None:
		"""A leader picks one of their own churches. A leader of some churches has to, because an area with no
		church is for every leader. The church that the area has now can stay.
		"""
		before = self.get_doc_before_save()
		if before and (before.church or "") == (self.church or ""):
			return

		user = frappe.session.user
		churches = connections.get_leader_churches(user)
		if self.church:
			is_known = bool(connections.get_church_title(self.church))
			if not (is_known and can_lead_area(user, self.church)):
				frappe.throw(_("You cannot choose this church."), frappe.PermissionError)
		elif churches:
			frappe.throw(_("Choose the church of this area."))
		elif churches is not None:
			frappe.throw(_("You do not lead a church here yet, so you cannot add an area."))

	def clean_street(self, row: Document) -> None:
		row.street = (row.street or "").strip()
		check_name_length(_("Street"), row.street)
		row.side = row.side or BOTH_SIDES
		first, last = cint(row.first_number), cint(row.last_number)
		if not (0 <= first <= HIGHEST_NUMBER and 0 <= last <= HIGHEST_NUMBER):
			frappe.throw(_("{0}: please check the house numbers.").format(row.street))
		if bool(first) != bool(last):
			frappe.throw(_("{0}: give both the first and the last house number.").format(row.street))
		if first > last:
			frappe.throw(_("{0}: the first number must not be higher than the last.").format(row.street))

		extra = split_numbers(row.extra_numbers)
		if not all(HOUSE_NUMBER.fullmatch(number) for number in extra):
			frappe.throw(_("{0}: each extra number starts with a number, such as 12A.").format(row.street))

		row.extra_numbers = ", ".join(extra)
		if not (first or extra):
			frappe.throw(_("{0}: add the house numbers.").format(row.street))

	def get_doors(self) -> list[Door]:
		"""Every door in walk order: street by street, the odd numbers up and the even numbers back."""
		doors = {}
		for row in self.streets:
			for door in get_street_doors(self.town, row):
				doors.setdefault(door.key, door)

		return list(doors.values())

	def has_door(self, door_key: str) -> bool:
		"""A house number on a street of this area. The range may have changed since the phone read it."""
		prefix, separator, number = door_key.rpartition("|")
		if not (separator and HOUSE_NUMBER.fullmatch(number)):
			return False

		return any(f"{prefix}|" == get_door_key(self.town, row.street, "") for row in self.streets)

	def get_team_members(self) -> list[str]:
		return get_team_members(self.team)

	def get_assignments(self) -> list[dict]:
		"""The open assignments of this area: who walks it, on which day, with which note."""
		todos = frappe.get_all(
			"ToDo",
			filters={"reference_type": self.doctype, "reference_name": self.name, "status": "Open"},
			fields=["allocated_to", "date", "description"],
			order_by="date asc, creation asc",
		)
		return [
			{
				"user": todo.allocated_to,
				"full_name": get_fullname(todo.allocated_to),
				"on": str(todo.date or ""),
				"note": self.get_note(todo.description),
			}
			for todo in todos
		]

	def get_note(self, description: str | None) -> str:
		"""The leader's note of an assignment. A ToDo needs a description, so without a note it holds the area name."""
		note = unescape(strip_html(description or "")).strip()
		return "" if note == self.area_name else note

	def assign(self, users: list[str], on: str | None, note: str = "") -> None:
		"""Give the area to these team members for one day. It replaces the earlier assignments."""
		outsiders = set(users) - set(self.get_team_members())
		if outsiders:
			frappe.throw(_("Only members of the team can get this area."))

		self.unassign_others([])
		if not on:
			return

		for user in dict.fromkeys(users):
			frappe.get_doc(
				{
					"doctype": "ToDo",
					"allocated_to": user,
					"assigned_by": frappe.session.user,
					"reference_type": self.doctype,
					"reference_name": self.name,
					"date": on,
					"description": escape_html(note.strip() or self.area_name),
				}
			).insert(ignore_permissions=True)

	def unassign_others(self, members: list[str]) -> None:
		"""Cancel the open assignments of everyone who is not in members."""
		filters = {"reference_type": self.doctype, "reference_name": self.name, "status": "Open"}
		if members:
			filters["allocated_to"] = ("not in", members)

		for name in frappe.get_all("ToDo", filters=filters, pluck="name"):
			todo = frappe.get_doc("ToDo", name)
			todo.status = "Cancelled"
			todo.save(ignore_permissions=True)

	def get_card(self) -> dict:
		"""What the printed area card shows: the doors in walk order, the refusals and a link to the app."""
		refused = get_refused_keys([door.key for door in self.get_doors()])
		streets = [
			{
				"street": row.street,
				"doors": [
					{"number": door.number, "is_refused": door.key in refused}
					for door in get_street_doors(self.town, row)
				],
			}
			for row in self.streets
		]
		link = get_url(f"/evangelize/visits/{self.name}")
		return {"streets": streets, "link": link, "qr_code": get_qr_code(link)}


def check_name_length(label: str, value: str) -> None:
	if len(value) > MAX_NAME_LENGTH:
		frappe.throw(_("{0} can have up to {1} characters.").format(label, MAX_NAME_LENGTH))


def split_numbers(numbers: str | None) -> list[str]:
	return [number.strip() for number in (numbers or "").split(",") if number.strip()]


def get_number_order(number: str) -> tuple[int, str]:
	digits = re.match(r"\d+", number)
	return int(digits.group()), number[digits.end() :].strip().casefold()


def get_street_doors(town: str, row: Document) -> list[Door]:
	"""The doors of one street in walk order. A street with one side only is walked upwards."""
	numbers = split_numbers(row.extra_numbers)
	if cint(row.first_number):
		parities = {BOTH_SIDES: (0, 1), ODD_NUMBERS: (1,), EVEN_NUMBERS: (0,)}[row.side]
		in_range = range(cint(row.first_number), cint(row.last_number) + 1)
		numbers += [str(number) for number in in_range if number % 2 in parities]

	numbers.sort(key=get_number_order)
	if row.side == BOTH_SIDES:
		odd = [number for number in numbers if get_number_order(number)[0] % 2]
		even = [number for number in numbers if not get_number_order(number)[0] % 2]
		sides = [(number, "odd") for number in odd] + [(number, "even") for number in reversed(even)]
	else:
		side = "odd" if row.side == ODD_NUMBERS else "even"
		sides = [(number, side) for number in numbers]

	return [Door(get_door_key(town, row.street, number), number, row.name, side) for number, side in sides]


def get_door_key(town: str | None, street: str, number: str) -> str:
	"""One door, whatever area lists it: "town|street|number" with no case, dots or double spaces."""

	def normalize(value: str | None) -> str:
		return " ".join(re.sub(r"[.,|]", " ", value or "").split()).casefold()

	return f"{normalize(town)}|{normalize(street)}|{normalize(number).replace(' ', '')}"


def get_refused_keys(door_keys: list[str]) -> set[str]:
	"""The doors among door_keys with an active Do not visit."""
	if not door_keys:
		return set()

	filters = {"status": "Active", "door_key": ("in", door_keys)}
	return set(frappe.get_all("Eit Do Not Visit", filters=filters, pluck="door_key"))


def get_user_teams(user: str) -> list[str]:
	filters = {"user": user, "parenttype": "User Group"}
	return frappe.get_all("User Group Member", filters=filters, pluck="parent")


def get_team_members(team: str | None) -> list[str]:
	if not team:
		return []

	filters = {"parenttype": "User Group", "parent": team}
	return frappe.get_all("User Group Member", filters=filters, pluck="user", order_by="idx asc")


def can_lead_area(user: str, church: str | None) -> bool:
	"""Leaders work the areas of their churches. An area with no church is for every leader."""
	if not is_leader(user):
		return False

	churches = connections.get_leader_churches(user)
	return churches is None or not church or church in churches


def is_in_team(user: str, team: str | None) -> bool:
	return bool(team) and team in get_user_teams(user)


def has_area_access(area: str, user: str) -> bool:
	"""The leaders of the area's church and the members of its team read the area and add door visits."""
	row = frappe.db.get_value("Eit Area", area, ["church", "team"], as_dict=True) if area else None
	return bool(row) and (can_lead_area(user, row.church) or is_in_team(user, row.team))


def get_member_door_keys(user: str) -> list[str]:
	"""Every door of every area of the member's teams."""
	teams = get_user_teams(user)
	if not teams:
		return []

	keys = []
	for name in frappe.get_all("Eit Area", filters={"team": ("in", teams)}, pluck="name"):
		keys += [door.key for door in frappe.get_doc("Eit Area", name).get_doors()]

	return keys


def has_permission(doc, ptype=None, user=None) -> bool:
	"""The leaders of the area's church, and to read it also the members of its team.

	The church and the team come from the database, because *doc* holds what a request wants to save.
	"""
	user = user or frappe.session.user
	kept = doc.name and frappe.db.get_value("Eit Area", doc.name, ["church", "team"], as_dict=True)
	area = kept or doc
	if can_lead_area(user, area.church):
		return True

	return ptype in (None, "read", "select") and is_in_team(user, area.team)


def get_permission_query_conditions(user: str | None = None, doctype: str | None = None) -> str:
	"""Leaders list the areas of their churches and those with no church, and everyone the areas of their teams."""
	user = user or frappe.session.user
	options = []
	if is_leader(user):
		churches = connections.get_leader_churches(user)
		if churches is None:
			return ""

		options.append(get_condition("church", ["", *churches]))

	teams = get_user_teams(user)
	if teams:
		options.append(get_condition("team", teams))

	return f"({' or '.join(options)})" if options else "1=0"


def get_condition(fieldname: str, values: list[str]) -> str:
	return f"ifnull(`tabEit Area`.`{fieldname}`, '') in ({', '.join(frappe.db.escape(value) for value in values)})"
