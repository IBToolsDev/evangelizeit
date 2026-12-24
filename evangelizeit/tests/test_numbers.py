# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Numbers: hand counts of fixture rows, "fewer than 5", church and team scopes, and a member's own totals."""

import json
from collections import Counter
from datetime import date, datetime, time, timedelta
from unittest.mock import patch
from uuid import uuid4

import frappe
from frappe.tests import IntegrationTestCase

from evangelizeit import connections, numbers
from evangelizeit.api import visits
from evangelizeit.api.numbers import get_desk_total, get_numbers
from evangelizeit.tests.fake_church_site import FakeChurchSite
from evangelizeit.tests.fake_people import use_fake_people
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


def add_area(church: str | None = None, team: str | None = None) -> str:
	return insert("Eit Area", LEADER_USER, at(0), area_name="Test Street Area", church=church, team=team)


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

	def set_switch(self, fieldname: str, value: int) -> None:
		"""Set an Eit Settings switch for this test. The cleanup sets it back after the rollback."""
		self.addCleanup(
			frappe.db.set_single_value,
			"Eit Settings",
			fieldname,
			frappe.db.get_single_value("Eit Settings", fieldname),
		)
		frappe.db.set_single_value("Eit Settings", fieldname, value)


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
		with self.patch_hooks({"ibt_people_provider": []}):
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


class TestChurchesAndTeams(NumbersTestCase):
	def test_a_log_counts_for_the_church_of_its_owner(self):
		add_logs(M1, "Prayed", 5, at(7))
		add_logs(M2, "Prayed", 6, at(7))
		add_logs(M6, "Prayed", 7, at(7))
		add_visits(add_area(church="TEST-02"), "No answer", 5, at(7))
		add_visits(add_area(), "No answer", 6, at(7))
		add_reply(at(7), church="TEST-02")
		add_reply(at(7))

		churches = {M1: "TEST-01", M2: "TEST-02"}
		with use_fake_people(member_churches=churches, leader_churches={LEADER_USER: ["TEST-02"]}):
			self.assertFalse(connections.is_connected("people"))
			answer = self.get_answer()
			self.assertEqual(
				[scope["value"] for scope in answer["scopes"]], ["", "church:TEST-01", "church:TEST-02"]
			)
			self.assertEqual(by_title(answer["totals"])["Prayers"], 18)
			self.assertEqual(answer["groups"][0]["total"], 11)
			self.assertEqual(by_title(self.get_answer(scope="church:TEST-01")["totals"])["Prayers"], 5)

			leader = self.get_answer(LEADER_USER)
			self.assertEqual(leader["scopes"], [{"value": "", "label": "Test North"}])
			self.assertEqual(by_title(leader["totals"])["Prayers"], 6)
			self.assertEqual(leader["groups"][0]["total"], 5)
			self.assertEqual(by_title(leader["totals"])["Replies"], FEWER)
			with self.set_user(LEADER_USER):
				self.assertRaises(frappe.PermissionError, get_numbers, "church:TEST-01")

	def test_a_reply_that_names_no_church_of_the_app_counts_for_its_main_church(self):
		for church, count in (("TEST-01", 1), (None, 2), ("TEST-09", 3), ("TEST-02", 5)):
			for _reply in range(count):
				add_reply(at(7), church=church)

		with use_fake_people(leader_churches={LEADER_USER: ["TEST-01"]}):
			for user, scope, replies in (
				(SYSTEM_MANAGER_USER, "", 11),
				(SYSTEM_MANAGER_USER, "church:TEST-01", 6),
				(SYSTEM_MANAGER_USER, "church:TEST-02", 5),
				(LEADER_USER, "", 6),
			):
				with self.subTest(user=user, scope=scope):
					self.assertEqual(by_title(self.get_answer(user, scope)["totals"])["Replies"], replies)

	def test_the_church_of_each_owner_is_asked_once_in_a_request(self):
		add_logs(M1, "Prayed", 2, at(7))
		add_logs(M1, "Talked", 2, at(6))
		add_logs(M2, "Prayed", 3, at(5))
		add_team(TEAM_OF_FIVE, MEMBERS[:5])
		with (
			use_fake_people(member_churches={M1: "TEST-02"}, leader_churches={LEADER_USER: ["TEST-02"]}),
			patch.object(connections, "get_member_church", wraps=connections.get_member_church) as asked,
		):
			self.get_answer(LEADER_USER)

		counts = Counter(call.args[0] for call in asked.call_args_list)
		self.assertEqual(set(counts.values()), {1})
		self.assertLessEqual({M1, M2}, set(counts))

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

		with self.patch_hooks({"ibt_people_provider": []}):
			scopes = [scope["value"] for scope in self.get_answer()["scopes"]]
			self.assertEqual(scopes, ["", f"team:{TEAM_OF_FIVE}"])

			team = self.get_answer(scope=f"team:{TEAM_OF_FIVE}")
			self.assertEqual(by_title(team["totals"])["Prayers"], 5)
			self.assertEqual(by_title(team["totals"])["Replies"], 5)
			self.assertEqual(team["groups"][0]["total"], 5)
			with self.set_user(SYSTEM_MANAGER_USER):
				self.assertRaises(frappe.PermissionError, get_numbers, f"team:{TEAM_OF_FOUR}")

	def test_door_visits_from_the_app_count_for_the_church_and_team_of_their_area(self):
		"""The rows come from the endpoints of Visits, for a church on another website."""
		self.enterContext(self.patch_hooks({"ibt_people_provider": []}))
		with FakeChurchSite(churches=[("CHR-01", "Grace Church"), ("CHR-02", "Grace North")]) as church:
			church.link(LEADER_USER, church="CHR-01", leader_churches=["CHR-01"])
			grace = f"church:{church.id('CHR-01')}"
			with self.set_user(SYSTEM_MANAGER_USER):
				team = visits.save_team(TEAM_OF_FIVE, get_person_keys(*MEMBERS[:5]), is_new=True)
				areas = [
					self.save_area(street, church.id(church_id), team)
					for street, church_id in (
						("Test Grace Street", "CHR-01"),
						("Test North Street", "CHR-02"),
					)
				]

			for area, street, doors in zip(areas, ("grace", "north"), (6, 7), strict=True):
				self.knock_doors(area, f"testfield|test {street} street", doors)

			self.assertEqual(self.get_answer()["groups"][0]["total"], 13)
			self.assertEqual(self.get_answer(scope=grace)["groups"][0]["total"], 6)
			self.assertEqual(self.get_answer(scope=f"team:{team}")["groups"][0]["total"], 13)

			leader = self.get_answer(LEADER_USER)["groups"][0]
			self.assertEqual((leader["total"], by_label(leader["rows"])["Do not visit added"]), (6, FEWER))

	def save_area(self, street: str, church: str, team: str) -> str:
		streets = [{"street": street, "side": "Both sides", "first_number": 1, "last_number": 9}]
		return visits.save_area(street, "Testfield", streets, church=church, team=team)

	def knock_doors(self, area: str, street_key: str, doors: int) -> None:
		"""A member knocks in the last full week. The first door asks for no visits."""
		with self.set_user(M1):
			for number in range(1, doors + 1):
				outcome = "Do not visit" if number == 1 else "No answer"
				visits.add_visit(str(uuid4()), area, f"{street_key}|{number}", outcome, str(at(7)))

	def test_a_leader_counts_only_the_team_members_of_the_own_church(self):
		add_team(TEAM_OF_FIVE, MEMBERS[:5])
		churches = {M1: "TEST-01", M2: "TEST-02", M3: "TEST-02", M4: "TEST-02", M5: "TEST-02"}
		with use_fake_people(member_churches=churches, leader_churches={LEADER_USER: ["TEST-02"]}):
			self.assertEqual([scope["value"] for scope in self.get_answer(LEADER_USER)["scopes"]], [""])
			self.assertIn(f"team:{TEAM_OF_FIVE}", [scope["value"] for scope in self.get_answer()["scopes"]])

	def test_a_leader_of_no_church_gets_no_totals(self):
		add_logs(M1, "Prayed", 5, at(7))
		with use_fake_people(member_churches={M1: "TEST-01"}):
			answer = self.get_answer(LEADER_USER)

		self.assertEqual((answer["scopes"], answer["totals"], answer["groups"]), ([], [], []))


class TestMemberTotals(NumbersTestCase):
	def setUp(self):
		super().setUp()
		self.set_switch("connect_outreach", 1)

	def test_a_member_gets_the_own_totals_of_the_months_both_dates_inclusive(self):
		first, last = date(2026, 1, 1), date(2026, 12, 21)
		add_logs(M1, "Prayed", 1, datetime.combine(first, time.min))
		add_logs(M1, "Prayed", 1, datetime.combine(last, time(23, 59, 59)))
		add_logs(M1, "Prayed", 1, datetime.combine(first, time.min) - timedelta(seconds=1))
		add_logs(M1, "Prayed", 1, datetime.combine(last + timedelta(days=1), time.min))
		add_logs(M1, "Gave a tract", 2, datetime(2026, 6, 1, 9))
		add_logs(M2, "Prayed", 3, datetime(2026, 6, 1, 9))
		add_visits(add_area(), "Left a tract", 1, datetime(2026, 6, 2, 9), owner=M1)
		add_visits(add_area(), "No answer", 2, datetime(2026, 6, 2, 9), owner=M1)

		with self.patch_hooks({"ibt_outreach_page": ["/desk/outreach"]}):
			totals = connections.get_my_totals(M1, str(first), str(last))
			self.assertEqual(connections.get_my_totals(M6, str(first), str(last)), [])

		self.assertEqual(
			by_label(totals),
			{
				"Prayers": 2,
				"Conversations": 0,
				"Gospel shared": 0,
				"Tracts given": 3,
				"Invited": 0,
				"Doors knocked": 3,
			},
		)
		self.assertTrue(all(isinstance(row["value"], int) for row in totals))

	def test_no_totals_while_the_outreach_connection_is_off(self):
		add_logs(M1, "Prayed", 2, at(7))
		with self.patch_hooks({"ibt_outreach_page": []}):
			self.assertEqual(connections.get_my_totals(M1, "2026-01-01", "2026-12-31"), [])

		self.set_switch("connect_outreach", 0)
		with self.patch_hooks({"ibt_outreach_page": ["/desk/outreach"]}):
			self.assertEqual(connections.get_my_totals(M1, "2026-01-01", "2026-12-31"), [])
