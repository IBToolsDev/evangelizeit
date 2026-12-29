# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Numbers: hand counts of fixture rows, "fewer than 5", and team scopes."""

import json
from datetime import date, datetime, time, timedelta
from uuid import uuid4

import frappe
from frappe.tests import IntegrationTestCase

from evangelizeit import numbers
from evangelizeit.api import visits
from evangelizeit.api.numbers import get_desk_total, get_numbers
from evangelizeit.tests.users import (
	LEADER_USER,
	MEMBER_A,
	SYSTEM_MANAGER_USER,
	get_person_keys,
	make_test_users,
	make_user,
)

MEMBERS = tuple(f"eit-numbers-{number}@example.com" for number in range(1, 7))
M1, M2, M3, M4, M5, M6 = MEMBERS
FIRST_NAMES = ("Abel", "Bethany", "Caleb", "Dinah", "Eli", "Felix")
TEAM_OF_FIVE = "_Test Eit Team of Five"
TEAM_OF_FOUR = "_Test Eit Team of Four"
PAGE = "_test-eit-numbers-tract"
PAGE_TITLE = "Test Numbers Tract"
FRIEND_NAME = "Rhoda"
FEWER = "fewer than 5"
SAVEPOINT = "eit_numbers_test"
# Every table that Numbers reads is emptied in the savepoint of each test.
TABLES = ("Eit Log", "Eit Door Visit", "Eit Area", "Eit Response", "User Group Member", "User Group")
PRIVATE_KEYS = {"user", "owner", "name", "first_name", "last_name", "full_name", "email", "shared_by"}


def at(week: int, day: int = 2, hour: int = 10) -> datetime:
	"""A time in one of the 8 counted weeks: 0 is the first, 7 the last full week."""
	return datetime.combine(numbers.get_week_starts()[week] + timedelta(days=day), time(hour))


def insert(doctype: str, owner: str, when: datetime, **values) -> str:
	"""A row with this owner and creation time, with no controller: a fixture only."""
	doc = frappe.get_doc({"doctype": doctype, **values})
	doc.update({"owner": owner, "modified_by": owner, "creation": when, "modified": when})
	doc.db_insert()
	return doc.name


def add_logs(owner: str, kind: str, count: int, when: datetime, **values) -> None:
	for _row in range(count):
		insert("Eit Log", owner, when, kind=kind, occurred_at=when, **values)


def add_visits(area: str, outcome: str, count: int, when: datetime, owner: str = M5, **values) -> None:
	for row in range(count):
		insert(
			"Eit Door Visit",
			owner,
			when,
			area=area,
			door_key=f"door-{outcome}-{row}",
			outcome=outcome,
			occurred_at=when,
			**values,
		)


def add_area(team: str | None = None) -> str:
	return insert("Eit Area", LEADER_USER, at(0), area_name="Test Street Area", team=team)


def add_reply(when: datetime, contacted_after_hours: int | None = None, **values) -> str:
	contacted_at = (
		when + timedelta(hours=contacted_after_hours) if contacted_after_hours is not None else None
	)
	return insert(
		"Eit Response",
		"Guest",
		when,
		first_name="Ruth",
		contact="ruth@example.com",
		status="Waiting",
		contacted_at=contacted_at,
		**values,
	)


def add_team(name: str, members: tuple[str, ...]) -> None:
	frappe.get_doc(
		{
			"doctype": "User Group",
			"__newname": name,
			"user_group_members": [{"user": user} for user in members],
		}
	).insert(ignore_permissions=True)


def add_base_rows() -> None:
	"""The rows that the hand counts of TestNumbers name."""
	add_logs(M1, "Prayed", 3, at(7))
	add_logs(M1, "Prayed", 1, datetime.combine(date.today(), time(0, 1)))  # this week is not full yet
	add_logs(M1, "Prayed", 1, at(0, day=0, hour=0) - timedelta(seconds=1))  # before the first week
	add_logs(M1, "Talked", 2, at(7))
	add_logs(M2, "Talked", 4, at(6))
	add_logs(M2, "Shared the gospel", 5, at(5))
	add_logs(M3, "Gave a tract", 6, at(7), page=PAGE)
	add_logs(M3, "Gave a tract", 1, at(0))
	add_logs(M4, "Invited", 1, at(7))
	add_logs(M5, "Helped", 2, at(7))

	area = add_area()
	add_visits(area, "No answer", 5, at(7))
	add_visits(area, "Left a tract", 2, at(7), page=PAGE)
	add_visits(area, "Talked", 1, at(7))
	add_visits(area, "Come back", 1, at(7))
	add_visits(area, "Do not visit", 1, at(7))

	for hours in (1, 2, 24, 47, 48, 50):
		add_reply(at(7), contacted_after_hours=hours, shared_by=M1)
	add_reply(at(0, day=0, hour=0) - timedelta(hours=1), contacted_after_hours=1)


def by_title(rows: list[dict]) -> dict:
	return {row["title"]: row["value"] for row in rows}


def by_label(rows: list[dict]) -> dict:
	return {row["label"]: row["value"] for row in rows}


def get_keys(value) -> set:
	if isinstance(value, dict):
		return set(value).union(*(get_keys(item) for item in value.values()))

	if isinstance(value, list):
		return set().union(*(get_keys(item) for item in value))

	return set()


class NumbersTestCase(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_test_users()
		for email, first_name in zip(MEMBERS, FIRST_NAMES, strict=True):
			make_user(email, first_name)

	def setUp(self):
		super().setUp()
		frappe.db.savepoint(SAVEPOINT)
		for doctype in TABLES:
			frappe.db.delete(doctype)

		if not frappe.db.exists("Eit Page", PAGE):
			insert(
				"Eit Page",
				"Administrator",
				at(0),
				name=PAGE,
				title=PAGE_TITLE,
				kind="Tract",
				audience="For a friend",
				language="en",
				rights="Written for Evangelizeit",
			)

	def tearDown(self):
		frappe.db.rollback(save_point=SAVEPOINT)
		super().tearDown()

	def get_answer(self, user: str = SYSTEM_MANAGER_USER, scope: str = "") -> dict:
		with self.set_user(user):
			return get_numbers(scope)


class TestNumbers(NumbersTestCase):
	def setUp(self):
		super().setUp()
		add_base_rows()

	def test_the_last_8_full_weeks_end_on_the_last_sunday(self):
		monday = numbers.get_week_starts(date(2026, 12, 21))
		self.assertEqual((monday[0], monday[-1]), (date(2026, 10, 26), date(2026, 12, 14)))
		sunday = numbers.get_week_starts(date(2026, 12, 20))
		self.assertEqual((sunday[0], sunday[-1]), (date(2026, 10, 19), date(2026, 12, 7)))

	def test_totals_equal_a_hand_count_of_the_rows(self):
		answer = self.get_answer()
		totals = by_title(answer["totals"])
		self.assertEqual(totals["Prayers"], FEWER)
		self.assertEqual(totals["Conversations"], 6)
		self.assertEqual(totals["Gospel shared"], 5)
		self.assertEqual(totals["Invited"], FEWER)
		self.assertEqual(totals["Replies"], 6)
		self.assertEqual(totals["First contact within 48 hours"], "5 of 6")

		trends = {row["title"]: row["trend"] for row in answer["totals"] if "trend" in row}
		self.assertEqual(trends["Gospel shared"], [0, 0, 0, 0, 0, 5, 0, 0])
		self.assertEqual([week["count"] for week in answer["weeks"]], [0, 0, 0, 0, 0, 0, FEWER, FEWER])
		self.assertEqual(answer["weeks"][0]["week"], answer["from"])

		doors, tracts = answer["groups"]
		self.assertEqual((doors["total"], doors["summary"]), (10, "10 doors knocked"))
		self.assertEqual(
			by_label(doors["rows"]),
			{
				"No answer": 5,
				"Left a tract": FEWER,
				"Talked": FEWER,
				"Come back": FEWER,
				"Do not visit added": FEWER,
			},
		)
		self.assertEqual(tracts["total"], 9)
		self.assertEqual(
			[(row["label"], row["value"]) for row in tracts["rows"]], [(PAGE_TITLE, 8), ("No title", FEWER)]
		)

	def test_the_answer_holds_no_user_and_no_name(self):
		answer = self.get_answer()
		self.assertFalse(get_keys(answer) & PRIVATE_KEYS)
		text = json.dumps(answer)
		for value in (*MEMBERS, *FIRST_NAMES, "Ruth", "example.com"):
			self.assertNotIn(value, text)

	def test_a_deleted_page_keeps_its_slug_as_its_title(self):
		frappe.db.delete("Eit Page", {"name": PAGE})
		tracts = self.get_answer()["groups"][1]
		self.assertEqual(tracts["rows"][0], {"label": PAGE, "value": 8})

	def test_the_desk_cards_show_the_same_totals(self):
		with self.set_user(SYSTEM_MANAGER_USER):
			values = {
				total: get_desk_total(json.dumps({"total": total}))
				for total in (
					"prayers",
					"conversations",
					"gospel_shared",
					"tracts_given",
					"doors_knocked",
					"replies",
				)
			}
			self.assertEqual(get_desk_total({"total": "prayers"}), FEWER)
			self.assertRaises(frappe.ValidationError, get_desk_total, {"total": "decisions"})

		expected = {
			"prayers": FEWER,
			"conversations": 6,
			"gospel_shared": 5,
			"tracts_given": 9,
			"doors_knocked": 10,
			"replies": 6,
		}
		self.assertEqual(values, expected)

	def test_only_leaders_and_system_managers_see_numbers(self):
		self.assertEqual(by_title(self.get_answer(LEADER_USER)["totals"])["Conversations"], 6)
		for user in (MEMBER_A, M1, "Guest"):
			with self.subTest(user=user), self.set_user(user):
				self.assertRaises(frappe.PermissionError, get_numbers)
				self.assertRaises(frappe.PermissionError, get_desk_total, {"total": "prayers"})

	def test_deleting_a_friend_leaves_the_totals_the_same(self):
		friend = insert("Eit Friend", M1, at(6), first_name=FRIEND_NAME)
		add_logs(M1, "Prayed", 5, at(6), friend=friend)
		add_logs(M1, "Gave a tract", 2, at(7), friend=friend, page=PAGE, note="Gave the tract at work")
		before = self.get_answer()

		with self.set_user(M1):
			frappe.delete_doc("Eit Friend", friend)

		self.assertFalse(frappe.db.exists("Eit Log", {"friend": friend}))
		self.assertEqual(self.get_answer(), before)


class TestTeams(NumbersTestCase):
	def test_a_team_of_five_has_totals_and_a_team_of_four_has_none(self):
		add_team(TEAM_OF_FIVE, MEMBERS[:5])
		add_team(TEAM_OF_FOUR, MEMBERS[:4])
		add_logs(M1, "Prayed", 2, at(7))
		add_logs(M5, "Prayed", 3, at(7))
		add_logs(M6, "Prayed", 4, at(7))
		add_visits(add_area(team=TEAM_OF_FIVE), "No answer", 5, at(7))
		add_visits(add_area(team=TEAM_OF_FOUR), "No answer", 3, at(7))
		for sharer in (M2, M2, M3, M4, M5, M6):
			add_reply(at(7), shared_by=sharer)

		scopes = [scope["value"] for scope in self.get_answer()["scopes"]]
		self.assertEqual(scopes, ["", f"team:{TEAM_OF_FIVE}"])

		team = self.get_answer(scope=f"team:{TEAM_OF_FIVE}")
		self.assertEqual(by_title(team["totals"])["Prayers"], 5)
		self.assertEqual(by_title(team["totals"])["Replies"], 5)
		self.assertEqual(team["groups"][0]["total"], 5)
		with self.set_user(SYSTEM_MANAGER_USER):
			self.assertRaises(frappe.PermissionError, get_numbers, f"team:{TEAM_OF_FOUR}")

	def test_door_visits_from_the_app_count_for_the_team_of_their_area(self):
		"""The rows come from the endpoints of Visits."""
		with self.set_user(SYSTEM_MANAGER_USER):
			five = visits.save_team(TEAM_OF_FIVE, get_person_keys(*MEMBERS[:5]), is_new=True)
			four = visits.save_team(TEAM_OF_FOUR, get_person_keys(*MEMBERS[:4]), is_new=True)
			areas = [
				self.save_area(street, team)
				for street, team in (("Test Grace Street", five), ("Test North Street", four))
			]

		for area, street, doors in zip(areas, ("grace", "north"), (6, 7), strict=True):
			self.knock_doors(area, f"testfield|test {street} street", doors)

		self.assertEqual(self.get_answer()["groups"][0]["total"], 13)
		team = self.get_answer(LEADER_USER, f"team:{five}")["groups"][0]
		self.assertEqual((team["total"], by_label(team["rows"])["Do not visit added"]), (6, FEWER))

	def save_area(self, street: str, team: str) -> str:
		streets = [{"street": street, "side": "Both sides", "first_number": 1, "last_number": 9}]
		return visits.save_area(street, "Testfield", streets, team=team)

	def knock_doors(self, area: str, street_key: str, doors: int) -> None:
		"""A member knocks in the last full week. The first door asks for no visits."""
		with self.set_user(M1):
			for number in range(1, doors + 1):
				outcome = "Do not visit" if number == 1 else "No answer"
				visits.add_visit(str(uuid4()), area, f"{street_key}|{number}", outcome, str(at(7)))
