# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Numbers: totals of the last 8 full weeks for leaders.

Each total is counted from the rows when someone asks. There is no totals record. Every row counts for the
whole church. A log also counts for the teams of its owner, a door visit for the team of its area, and a reply
for the teams of its sharer. A leader sees a value from 1 to 4 as "fewer than 5", no answer holds a user or a
name, and a team of fewer than 5 members has no totals of its own.
"""

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from typing import NamedTuple

import frappe
from frappe import _
from frappe.query_builder.functions import Count, Date
from frappe.utils import cint, get_datetime, getdate

WEEKS = 8
FEWEST_SHOWN = 5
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


class RowFilter(NamedTuple):
	"""Which rows count: every row, or those of a team and of its members."""

	team: str | None = None
	members: frozenset | None = None

	def has_member(self, user: str | None) -> bool:
		"""A log or a reply of this member counts."""
		return self.members is None or user in self.members

	def has_area(self, team: str | None) -> bool:
		return self.team is None or team == self.team


def show(value: int) -> int | str:
	"""A count as a leader sees it: a value from 1 to 4 is "fewer than 5", so no one person's work shows."""
	return _("fewer than {0}").format(FEWEST_SHOWN) if 0 < value < FEWEST_SHOWN else value


def get_week_starts(today: date | None = None) -> list[date]:
	"""The Mondays of the last 8 full weeks. A week is full when its Sunday is over."""
	today = getdate(today)
	last_sunday = today - timedelta(days=today.weekday() + 1)
	first_monday = last_sunday - timedelta(days=7 * WEEKS - 1)
	return [first_monday + timedelta(weeks=week) for week in range(WEEKS)]


def get_numbers(scope: str = "") -> dict:
	"""The answer of the Numbers screen for a leader. scope is "" (the whole church) or "team:<User Group>". It
	holds no user and no name: only titles of teams and pages.
	"""
	week_starts = get_week_starts()
	teams = get_teams()
	counts = count_rows(week_starts[0], get_row_filter(scope, teams))
	return {
		"from": str(week_starts[0]),
		"to": str(week_starts[-1] + timedelta(days=6)),
		"scope": scope,
		"scopes": [
			{"value": "", "label": _("Whole church")},
			*({"value": TEAM + team, "label": team} for team in teams),
		],
		**get_totals(counts, week_starts),
	}


def get_total(total: str) -> int | str:
	"""One total of the last 8 full weeks, for a desk number card."""
	if total not in DESK_TOTALS:
		frappe.throw(_("There is no total named {0}.").format(total))

	counts = count_rows(get_week_starts()[0], RowFilter())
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


def get_teams() -> dict[str, frozenset]:
	"""Each User Group with 5 or more enabled members, with those members."""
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
		members[row.parent].add(row.user)

	return {team: frozenset(users) for team, users in sorted(members.items()) if len(users) >= FEWEST_SHOWN}


def get_row_filter(scope: str, teams: dict[str, frozenset]) -> RowFilter:
	"""The filter of a scope. A team of fewer than 5 members is refused."""
	if not scope:
		return RowFilter()

	team = scope.removeprefix(TEAM)
	if not scope.startswith(TEAM) or team not in teams:
		frappe.throw(_("A team of fewer than 5 members has no totals of its own."), frappe.PermissionError)

	return RowFilter(team, teams[team])


def count_rows(first_day: date, row_filter: RowFilter) -> defaultdict:
	"""The counts for each week: a log kind, ("door", outcome), ("tract", page), "replies" and "contacted"."""
	start = datetime.combine(first_day, time.min)
	end = start + timedelta(weeks=WEEKS)
	counts = defaultdict(lambda: [0] * WEEKS)

	for row in get_log_rows(start, end):
		if row_filter.has_member(row.owner):
			week = (getdate(row.day) - first_day).days // 7
			counts[row.kind][week] += row.count
			if row.kind == GAVE_A_TRACT:
				counts[("tract", row.page)][week] += row.count

	for row in get_visit_rows(start, end):
		if row_filter.has_area(row.team):
			week = (getdate(row.day) - first_day).days // 7
			counts[("door", row.outcome)][week] += row.count
			if row.outcome == LEFT_A_TRACT:
				counts[("tract", row.page)][week] += row.count

	count_replies(counts, start, end, row_filter)
	return counts


def count_replies(counts: defaultdict, start: datetime, end: datetime, row_filter: RowFilter) -> None:
	"""Replies that arrived in each week, and those of them with a first contact in time (Eit Settings)."""
	hours = cint(frappe.db.get_single_value("Eit Settings", "first_contact_hours")) or 48
	response = frappe.qb.DocType("Eit Response")
	rows = (
		frappe.qb.from_(response)
		.select(response.shared_by, response.creation, response.contacted_at)
		.where((response.creation >= start) & (response.creation < end))
		.run(as_dict=True)
	)
	for row in rows:
		if not row_filter.has_member(row.shared_by):
			continue

		week = (get_datetime(row.creation) - start).days // 7
		counts[REPLIES][week] += 1
		if row.contacted_at and get_datetime(row.contacted_at) <= row.creation + timedelta(hours=hours):
			counts[CONTACTED][week] += 1


def get_log_rows(start: datetime, end: datetime) -> list:
	"""Logs of the kinds that count, as (owner, kind, page, day, count)."""
	log = frappe.qb.DocType("Eit Log")
	day = Date(log.occurred_at)
	return (
		frappe.qb.from_(log)
		.select(log.owner, log.kind, log.page, day.as_("day"), Count("*").as_("count"))
		.where((log.occurred_at >= start) & (log.occurred_at < end) & log.kind.isin(LOG_KINDS))
		.groupby(log.owner, log.kind, log.page, day)
		.run(as_dict=True)
	)


def get_visit_rows(start: datetime, end: datetime) -> list:
	"""Door visits as (team, outcome, page, day, count), with the team of the area."""
	visit = frappe.qb.DocType("Eit Door Visit")
	area = frappe.qb.DocType("Eit Area")
	day = Date(visit.occurred_at)
	return (
		frappe.qb.from_(visit)
		.left_join(area)
		.on(area.name == visit.area)
		.select(area.team, visit.outcome, visit.page, day.as_("day"), Count("*").as_("count"))
		.where((visit.occurred_at >= start) & (visit.occurred_at < end))
		.groupby(area.team, visit.outcome, visit.page, day)
		.run(as_dict=True)
	)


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
