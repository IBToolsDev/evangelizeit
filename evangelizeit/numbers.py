# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Numbers: totals of the last 8 full weeks for leaders, and a member's own totals for missionsit.

Each total is counted from the rows when someone asks. There is no totals record. A log counts for the
church of its owner and for the teams of its owner, a door visit for the church and the team of its area,
and a reply for the church that it belongs to (connections.get_home_church) and for the teams of its sharer.
A log of a member with no church counts only for a leader who sees every church. A leader sees a value from
1 to 4 as "fewer than 5", no answer holds a user or a name, and a team of fewer than 5 members has no totals
of its own.
"""

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from typing import NamedTuple

import frappe
from frappe import _
from frappe.query_builder.functions import Count, Date
from frappe.utils import cint, get_datetime, getdate

from evangelizeit import connections

WEEKS = 8
FEWEST_SHOWN = 5
CHURCH = "church:"
TEAM = "team:"

# Eit Log kinds that Numbers counts
PRAYED = "Prayed"
TALKED = "Talked"
SHARED = "Shared the gospel"
GAVE_A_TRACT = "Gave a tract"
INVITED = "Invited"
LOG_KINDS = (PRAYED, TALKED, SHARED, GAVE_A_TRACT, INVITED)
# Eit Door Visit outcomes, in the order of the door group
OUTCOMES = ("No answer", "Left a tract", "Talked", "Come back", "Do not visit")
LEFT_A_TRACT = "Left a tract"
DO_NOT_VISIT = "Do not visit"
# Keys of the weekly counts that are not a log kind
REPLIES = "replies"
CONTACTED = "contacted"
# The totals that a desk number card can show (number_card/*.json, filters_json "total")
DESK_TOTALS = ("prayers", "conversations", "gospel_shared", "tracts_given", "doors_knocked", "replies")


class MemberChurches(dict):
	"""The church of each member, asked from the connection layer once for each member in a request."""

	def __missing__(self, user: str) -> str | None:
		self[user] = connections.get_member_church(user)
		return self[user]


class RowFilter(NamedTuple):
	"""Which rows count: churches None counts every church and the rows with no church."""

	churches: frozenset | None
	team: str | None = None
	members: frozenset | None = None

	def has_church(self, church: str | None) -> bool:
		return self.churches is None or church in self.churches

	def has_member(self, user: str | None, member_churches: MemberChurches) -> bool:
		"""A log or a reply of this member counts: the member is in the team, or is of a church that counts."""
		if self.members is not None:
			return user in self.members

		return self.has_church(member_churches[user] if user else None)

	def has_area(self, church: str | None, team: str | None) -> bool:
		return self.has_church(church) and (self.team is None or team == self.team)


def show(value: int) -> int | str:
	"""A count as a leader sees it: a value from 1 to 4 is "fewer than 5", so no one person's work shows."""
	return _("fewer than {0}").format(FEWEST_SHOWN) if 0 < value < FEWEST_SHOWN else value


def get_week_starts(today: date | None = None) -> list[date]:
	"""The Mondays of the last 8 full weeks. A week is full when its Sunday is over."""
	today = getdate(today)
	last_sunday = today - timedelta(days=today.weekday() + 1)
	first_monday = last_sunday - timedelta(days=7 * WEEKS - 1)
	return [first_monday + timedelta(weeks=week) for week in range(WEEKS)]


def get_numbers(user: str, scope: str = "") -> dict:
	"""The answer of the Numbers screen for a leader. scope is "" (all that the leader sees), "church:<id>"
	or "team:<User Group>". It holds no user and no name: only titles of churches, teams and pages.
	"""
	week_starts = get_week_starts()
	member_churches = MemberChurches()
	allowed = connections.get_leader_churches(user)
	teams = get_teams(allowed, member_churches)
	scopes = get_scopes(user, allowed, teams)
	answer = {
		"from": str(week_starts[0]),
		"to": str(week_starts[-1] + timedelta(days=6)),
		"scope": scope,
		"scopes": scopes,
	}
	if not scopes:
		return {**answer, "totals": [], "weeks": [], "groups": []}

	row_filter = get_row_filter(scope, scopes, allowed, teams)
	counts = count_rows(week_starts[0], row_filter, member_churches)
	return {**answer, **get_totals(counts, week_starts)}


def get_total(user: str, total: str) -> int | str:
	"""One total of the last 8 full weeks, of all that the leader sees, for a desk number card."""
	if total not in DESK_TOTALS:
		frappe.throw(_("There is no total named {0}.").format(total))

	allowed = connections.get_leader_churches(user)
	row_filter = RowFilter(None if allowed is None else frozenset(allowed))
	counts = count_rows(get_week_starts()[0], row_filter, MemberChurches())
	tracts = sum(sum(weeks) for key, weeks in counts.items() if isinstance(key, tuple) and key[0] == "tract")
	values = {
		"prayers": sum(counts[PRAYED]),
		"conversations": sum(counts[TALKED]),
		"gospel_shared": sum(counts[SHARED]),
		"tracts_given": tracts,
		"doors_knocked": sum(sum(counts[("door", outcome)]) for outcome in OUTCOMES),
		"replies": sum(counts[REPLIES]),
	}
	return show(values[total])


def get_teams(allowed: list[str] | None, member_churches: MemberChurches) -> dict[str, frozenset]:
	"""Each User Group with 5 or more enabled members whose logs this leader may count, with those members."""
	group_member = frappe.qb.DocType("User Group Member")
	user = frappe.qb.DocType("User")
	rows = (
		frappe.qb.from_(group_member)
		.join(user)
		.on(user.name == group_member.user)
		.select(group_member.parent, group_member.user)
		.where((group_member.parenttype == "User Group") & (user.enabled == 1))
		.run(as_dict=True)
	)
	members = defaultdict(set)
	for row in rows:
		if allowed is None or member_churches[row.user] in allowed:
			members[row.parent].add(row.user)

	return {team: frozenset(users) for team, users in sorted(members.items()) if len(users) >= FEWEST_SHOWN}


def get_scopes(user: str, allowed: list[str] | None, teams: dict[str, frozenset]) -> list[dict]:
	"""What the leader can pick: all that the leader sees, each church when there are two or more, each team."""
	churches = connections.get_churches(user)
	scopes = []
	if allowed is None or allowed:
		scopes.append({"value": "", "label": get_whole_label(allowed, churches)})

	if len(churches) > 1:
		titles = [church["title"] for church in churches]
		scopes += [
			{"value": CHURCH + church["church"], "label": get_church_label(church, titles)}
			for church in churches
		]

	return scopes + [{"value": TEAM + team, "label": team} for team in teams]


def get_whole_label(allowed: list[str] | None, churches: list[dict]) -> str:
	if allowed is None:
		return _("All churches") if len(churches) > 1 else _("Whole church")

	return churches[0]["title"] if len(churches) == 1 else _("All my churches")


def get_church_label(church: dict, titles: list[str]) -> str:
	"""The title of a church, with its website when another church has the same title."""
	if church["site"] and titles.count(church["title"]) > 1:
		return _("{0} ({1})").format(church["title"], church["site"])

	return church["title"]


def get_row_filter(scope: str, scopes: list[dict], allowed: list[str] | None, teams: dict) -> RowFilter:
	"""The filter of a scope that the leader may pick. A team under 5 members is refused."""
	if scope not in {option["value"] for option in scopes}:
		if scope.startswith(TEAM):
			frappe.throw(
				_("A team of fewer than 5 members has no totals of its own."), frappe.PermissionError
			)

		frappe.throw(_("You cannot see the totals of this church."), frappe.PermissionError)

	churches = None if allowed is None else frozenset(allowed)
	if scope.startswith(CHURCH):
		return RowFilter(frozenset([scope.removeprefix(CHURCH)]))

	if scope.startswith(TEAM):
		team = scope.removeprefix(TEAM)
		return RowFilter(churches, team, teams[team])

	return RowFilter(churches)


def count_rows(first_day: date, row_filter: RowFilter, member_churches: MemberChurches) -> defaultdict:
	"""The counts for each week: a log kind, ("door", outcome), ("tract", page), "replies" and "contacted"."""
	start = datetime.combine(first_day, time.min)
	end = start + timedelta(weeks=WEEKS)
	counts = defaultdict(lambda: [0] * WEEKS)

	for row in get_log_rows(start, end):
		if row_filter.has_member(row.owner, member_churches):
			week = (getdate(row.day) - first_day).days // 7
			counts[row.kind][week] += row.count
			if row.kind == GAVE_A_TRACT:
				counts[("tract", row.page)][week] += row.count

	for row in get_visit_rows(start, end):
		if row_filter.has_area(row.church, row.team):
			week = (getdate(row.day) - first_day).days // 7
			counts[("door", row.outcome)][week] += row.count
			if row.outcome == LEFT_A_TRACT:
				counts[("tract", row.page)][week] += row.count

	count_replies(counts, start, end, row_filter, member_churches)
	return counts


def count_replies(
	counts: defaultdict,
	start: datetime,
	end: datetime,
	row_filter: RowFilter,
	member_churches: MemberChurches,
) -> None:
	"""Replies that arrived in each week, and those of them with a first contact in time (Eit Settings)."""
	hours = cint(frappe.db.get_single_value("Eit Settings", "first_contact_hours")) or 48
	response = frappe.qb.DocType("Eit Response")
	rows = (
		frappe.qb.from_(response)
		.select(response.church, response.shared_by, response.creation, response.contacted_at)
		.where((response.creation >= start) & (response.creation < end))
		.run(as_dict=True)
	)
	churches = connections.get_home_churches({row.church for row in rows})
	for row in rows:
		in_team = row_filter.members is None or row.shared_by in row_filter.members
		if not (in_team and row_filter.has_church(churches[row.church])):
			continue

		week = (get_datetime(row.creation) - start).days // 7
		counts[REPLIES][week] += 1
		if row.contacted_at and get_datetime(row.contacted_at) <= row.creation + timedelta(hours=hours):
			counts[CONTACTED][week] += 1


def get_log_rows(start: datetime, end: datetime, owner: str | None = None) -> list:
	"""Logs of the kinds that count, as (owner, kind, page, day, count)."""
	log = frappe.qb.DocType("Eit Log")
	day = Date(log.occurred_at)
	query = (
		frappe.qb.from_(log)
		.select(log.owner, log.kind, log.page, day.as_("day"), Count("*").as_("count"))
		.where((log.occurred_at >= start) & (log.occurred_at < end) & log.kind.isin(LOG_KINDS))
		.groupby(log.owner, log.kind, log.page, day)
	)
	if owner:
		query = query.where(log.owner == owner)

	return query.run(as_dict=True)


def get_visit_rows(start: datetime, end: datetime, owner: str | None = None) -> list:
	"""Door visits as (church, team, outcome, page, day, count), with the church and the team of the area."""
	visit = frappe.qb.DocType("Eit Door Visit")
	area = frappe.qb.DocType("Eit Area")
	day = Date(visit.occurred_at)
	query = (
		frappe.qb.from_(visit)
		.left_join(area)
		.on(area.name == visit.area)
		.select(area.church, area.team, visit.outcome, visit.page, day.as_("day"), Count("*").as_("count"))
		.where((visit.occurred_at >= start) & (visit.occurred_at < end))
		.groupby(area.church, area.team, visit.outcome, visit.page, day)
	)
	if owner:
		query = query.where(visit.owner == owner)

	return query.run(as_dict=True)


def get_totals(counts: defaultdict, week_starts: list[date]) -> dict:
	"""The cards, the weekly chart and the groups of the answer, each value as a leader may see it."""
	return {
		"totals": [
			get_card(_("Prayers"), counts[PRAYED], trend=True),
			get_card(_("Conversations"), counts[TALKED], trend=True),
			get_card(_("Gospel shared"), counts[SHARED], trend=True),
			get_card(_("Invited"), counts[INVITED]),
			get_card(_("Replies"), counts[REPLIES]),
			get_contact_card(sum(counts[CONTACTED]), sum(counts[REPLIES])),
		],
		"weeks": [
			{"week": str(start), "count": show(count)}
			for start, count in zip(week_starts, counts[TALKED], strict=True)
		],
		"groups": [get_door_group(counts), get_tract_group(counts)],
	}


def get_card(title: str, weeks: list[int], trend: bool = False) -> dict:
	card = {"title": title, "value": show(sum(weeks))}
	if trend:
		card["trend"] = [show(count) for count in weeks]

	return card


def get_contact_card(contacted: int, replies: int) -> dict:
	"""First contacts in time, as "11 of 13" when there are 5 replies or more."""
	hours = cint(frappe.db.get_single_value("Eit Settings", "first_contact_hours")) or 48
	value = _("{0} of {1}").format(show(contacted), replies) if replies >= FEWEST_SHOWN else show(contacted)
	return {"title": _("First contact within {0} hours").format(hours), "value": value}


def get_door_group(counts: defaultdict) -> dict:
	totals = {outcome: sum(counts[("door", outcome)]) for outcome in OUTCOMES}
	knocked = sum(totals.values())
	labels = {DO_NOT_VISIT: _("Do not visit added")}
	return {
		"title": _("At the door"),
		"summary": _("{0} doors knocked").format(show(knocked)),
		"total": show(knocked),
		"rows": [
			{"label": labels.get(outcome) or _(outcome), "value": show(value)}
			for outcome, value in totals.items()
		],
	}


def get_tract_group(counts: defaultdict) -> dict:
	"""Tracts by title. Titles with 5 or more come first, the most given first; the others by title."""
	by_page = {
		key[1]: sum(weeks) for key, weeks in counts.items() if isinstance(key, tuple) and key[0] == "tract"
	}
	titles = get_page_titles([page for page in by_page if page])
	rows = [(titles.get(page) or _("No title"), value) for page, value in by_page.items() if value]
	rows.sort(key=lambda row: (row[1] < FEWEST_SHOWN, -row[1] if row[1] >= FEWEST_SHOWN else 0, row[0]))
	total = sum(by_page.values())
	return {
		"title": _("Tracts given"),
		"summary": _("By title, at doors and in person"),
		"total": show(total),
		"rows": [{"label": title, "value": show(value)} for title, value in rows],
	}


def get_page_titles(pages: list[str]) -> dict[str, str]:
	"""The title of each page. A page that was deleted keeps its slug as its title."""
	if not pages:
		return {}

	titles = dict(
		frappe.get_all("Eit Page", filters={"name": ("in", pages)}, fields=["name", "title"], as_list=True)
	)
	return {page: titles.get(page) or page for page in pages}


def get_member_totals(user: str, from_date: str, to_date: str) -> list[dict]:
	"""A member's own totals from from_date to to_date, both inclusive; [] when every total is 0."""
	start = datetime.combine(getdate(from_date), time.min)
	end = datetime.combine(getdate(to_date) + timedelta(days=1), time.min)
	logs = defaultdict(int)
	for row in get_log_rows(start, end, owner=user):
		logs[row.kind] += row.count

	doors = defaultdict(int)
	for row in get_visit_rows(start, end, owner=user):
		doors[row.outcome] += row.count

	totals = [
		(_("Prayers"), logs[PRAYED]),
		(_("Conversations"), logs[TALKED]),
		(_("Gospel shared"), logs[SHARED]),
		(_("Tracts given"), logs[GAVE_A_TRACT] + doors[LEFT_A_TRACT]),
		(_("Invited"), logs[INVITED]),
		(_("Doors knocked"), sum(doors.values())),
	]
	if not any(value for _label, value in totals):
		return []

	return [{"label": label, "value": int(value)} for label, value in totals]
