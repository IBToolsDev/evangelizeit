# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Visits: walk order, door visits, Do not visit, who sees what, and the leader's endpoints."""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, today

from evangelizeit.api import follow_up, visits
from evangelizeit.evangelizeit.doctype.eit_area.eit_area import get_door_key, get_team_members
from evangelizeit.evangelizeit.doctype.eit_do_not_visit.eit_do_not_visit import get_door_record_name
from evangelizeit.member import get_person_key
from evangelizeit.roles import LEADER
from evangelizeit.tests.fake_people import use_fake_people
from evangelizeit.tests.users import (
	LEADER_USER,
	MEMBER_A,
	MEMBER_B,
	NORTH_LEADER,
	SYSTEM_MANAGER_USER,
	get_person_keys,
	make_test_users,
	make_user,
)

OUTSIDER = "eit-outsider@example.com"
TOWN = "Testfield"


def ago(minutes: int = 0) -> str:
	"""A time as the phone sends it: UTC, ISO."""
	return (datetime.now(timezone.utc) - timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_team(members: list[str]) -> str:
	return visits.save_team(f"Team {uuid4().hex[:8]}", get_person_keys(*members), is_new=True)


def make_area(street: str, team: str, first: int = 1, last: int = 9, **values) -> str:
	streets = [{"street": street, "side": "Both sides", "first_number": first, "last_number": last}]
	return visits.save_area(f"Area of {street}", TOWN, streets, team=team, **values)


def knock(area: str, street: str, number: int, outcome: str, **values) -> str:
	name = str(uuid4())
	values.setdefault("occurred_at", ago())
	visits.add_visit(name, area, get_door_key(TOWN, street, str(number)), outcome, **values)
	return name


def get_doors(pack: dict) -> list[dict]:
	return [door for street in pack["streets"] for door in street["doors"]]


def get_door(area: str, number: int) -> dict:
	return next(door for door in get_doors(visits.get_area(area)) if door["number"] == str(number))


def get_refusal(street: str, number: int) -> dict:
	name = get_door_record_name(get_door_key(TOWN, street, str(number)))
	return frappe.db.get_value("Eit Do Not Visit", name, ["status", "lift_reason", "channel"], as_dict=True)


def count_refusals(street: str) -> int:
	return frappe.db.count("Eit Do Not Visit", {"door_key": ("like", f"%|{street.casefold()}|%")})


class VisitsCase(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_test_users()
		make_user(OUTSIDER, "Olive")

	def setUp(self):
		frappe.set_user(LEADER_USER)
		self.team = make_team([MEMBER_A])
		self.other_team = make_team([MEMBER_B])

	def tearDown(self):
		frappe.set_user("Administrator")


class TestWalkOrder(VisitsCase):
	def test_both_sides_give_the_odd_numbers_up_and_the_even_numbers_back(self):
		area = make_area("Test Maple Street", self.team, 101, 161)

		numbers = [int(door["number"]) for door in get_doors(visits.get_area(area))]

		self.assertEqual(len(numbers), 61)
		self.assertEqual(numbers, [*range(101, 162, 2), *range(160, 101, -2)])

	def test_extra_numbers_walk_in_their_place_and_one_side_walks_up(self):
		streets = [
			{
				"street": "Test Elm Court",
				"side": "Both sides",
				"first_number": 1,
				"last_number": 4,
				"extra_numbers": "2B, 3A,, 2A",
			},
			{"street": "Test Birch Lane", "side": "Even numbers", "first_number": 1, "last_number": 6},
		]
		area = visits.save_area("Test Court", TOWN, streets, team=self.team)

		numbers = [door["number"] for door in get_doors(visits.get_area(area))]

		self.assertEqual(numbers, ["1", "3", "3A", "4", "2B", "2A", "2", "2", "4", "6"])

	def test_wrong_house_numbers_are_refused(self):
		for street in (
			{"street": "Test A", "first_number": 9, "last_number": 1},
			{"street": "Test A", "first_number": 9},
			{"street": "Test A"},
			{"street": "Test A", "extra_numbers": "B12"},
			{"street": "Test A", "first_number": 1, "last_number": 5000},
		):
			with self.subTest(street=street), self.assertRaises(frappe.ValidationError):
				visits.save_area("Test Wrong", TOWN, [street])

		with self.assertRaises(frappe.ValidationError):
			visits.save_area("Test No Town", " ", [{"street": "Test A", "extra_numbers": "1"}])

	def test_a_door_has_one_key_whatever_the_spelling(self):
		self.assertEqual(
			get_door_key("Testfield", "Maple St.", "12 A"), get_door_key(" testfield", "maple  st", "12a")
		)


class TestDoorVisits(VisitsCase):
	def test_the_newest_visit_of_a_door_shows_whatever_order_they_arrive_in(self):
		area = make_area("Test Oak Street", self.team)
		frappe.set_user(MEMBER_A)

		knock(area, "Test Oak Street", 1, "Talked", occurred_at=ago(5))
		knock(area, "Test Oak Street", 1, "No answer", occurred_at=ago(20))

		self.assertEqual(get_door(area, 1)["outcome"], "Talked")
		self.assertEqual(frappe.db.count("Eit Door Visit", {"area": area}), 2)

	def test_sixty_taps_make_sixty_rows_and_a_second_send_adds_none(self):
		area = make_area("Test Long Road", self.team, 1, 60)
		frappe.set_user(MEMBER_A)
		taps = [(str(uuid4()), number) for number in range(1, 61)]

		for _round in range(2):
			for name, number in taps:
				visits.add_visit(
					name, area, get_door_key(TOWN, "Test Long Road", str(number)), "No answer", ago()
				)

		self.assertEqual(frappe.db.count("Eit Door Visit", {"area": area}), 60)

	def test_a_visit_keeps_only_what_its_outcome_needs(self):
		area = make_area("Test Ash Street", self.team)
		frappe.set_user(MEMBER_A)
		with self.assertRaises(frappe.ValidationError):
			knock(area, "Test Ash Street", 1, "Come back")

		name = knock(area, "Test Ash Street", 1, "No answer", come_back_on=today(), page="no-such-page")

		row = frappe.db.get_value("Eit Door Visit", name, ["come_back_on", "page"], as_dict=True)
		self.assertEqual((row.come_back_on, row.page), (None, None))

	def test_a_time_in_the_future_counts_as_now(self):
		area = make_area("Test Yew Street", self.team)
		frappe.set_user(MEMBER_A)

		name = knock(area, "Test Yew Street", 1, "Talked", occurred_at=ago(-600))

		occurred_at = frappe.db.get_value("Eit Door Visit", name, "occurred_at")
		self.assertLessEqual(occurred_at, frappe.utils.now_datetime())

	def test_a_member_cannot_name_a_door_on_another_street(self):
		area = make_area("Test Fir Street", self.team)
		frappe.set_user(MEMBER_A)

		with self.assertRaises(frappe.ValidationError):
			knock(area, "Test Other Street", 1, "Do not visit")

		self.assertEqual(count_refusals("Test Other Street"), 0)

	def test_door_records_have_no_free_text_and_no_name_field(self):
		for doctype in ("Eit Door Visit", "Eit Do Not Visit"):
			fields = frappe.get_meta(doctype).fields
			text = [
				field.fieldname
				for field in fields
				if field.fieldtype in ("Data", "Small Text", "Text", "Long Text", "Text Editor")
			]
			with self.subTest(doctype=doctype):
				self.assertEqual(text, ["door_key"])
				self.assertFalse([field.fieldname for field in fields if "name" in field.fieldname])


class TestDoNotVisit(VisitsCase):
	def test_two_phones_that_refuse_one_door_make_one_row(self):
		area = make_area("Test Pine Street", self.team)
		frappe.set_user(MEMBER_A)

		knock(area, "Test Pine Street", 3, "Do not visit", occurred_at=ago(30))
		knock(area, "Test Pine Street", 3, "Do not visit", occurred_at=ago(20))

		self.assertEqual(count_refusals("Test Pine Street"), 1)
		self.assertEqual(get_refusal("Test Pine Street", 3).status, "Active")
		self.assertEqual(frappe.db.count("Eit Door Visit", {"area": area}), 2)

	def test_a_refusal_holds_in_another_teams_area_and_after_its_area_is_deleted(self):
		first = make_area("Test Cedar Street", self.team)
		second = make_area("Test Cedar Street", self.other_team)
		frappe.set_user(MEMBER_A)
		knock(first, "Test Cedar Street", 5, "Do not visit")

		frappe.set_user(MEMBER_B)
		self.assertTrue(get_door(second, 5)["is_refused"])

		frappe.set_user(LEADER_USER)
		visits.delete_area(first)

		self.assertFalse(frappe.db.exists("Eit Door Visit", {"area": first}))
		self.assertEqual(get_refusal("Test Cedar Street", 5).status, "Active")
		self.assertTrue(get_door(second, 5)["is_refused"])

	def test_a_visit_after_a_refusal_is_refused_for_a_member_and_flagged_for_a_leader(self):
		area = make_area("Test Holly Street", self.team)
		frappe.set_user(MEMBER_A)
		knock(area, "Test Holly Street", 7, "Do not visit")

		with self.assertRaises(frappe.ValidationError):
			knock(area, "Test Holly Street", 7, "No answer")

		frappe.set_user(LEADER_USER)
		name = knock(area, "Test Holly Street", 7, "No answer")
		self.assertTrue(frappe.db.get_value("Eit Door Visit", name, "is_after_refusal"))
		self.assertTrue(get_door(area, 7)["is_flagged"])

	def test_a_visit_that_a_phone_made_before_the_server_knew_is_kept(self):
		area = make_area("Test Larch Street", self.team)
		frappe.set_user(MEMBER_A)
		knock(area, "Test Larch Street", 1, "Do not visit", occurred_at=ago(60))

		later = knock(area, "Test Larch Street", 1, "No answer", occurred_at=ago(30))
		earlier = knock(area, "Test Larch Street", 1, "Talked", occurred_at=ago(90))

		self.assertTrue(frappe.db.get_value("Eit Door Visit", later, "is_after_refusal"))
		self.assertFalse(frappe.db.get_value("Eit Door Visit", earlier, "is_after_refusal"))

	def test_only_a_leader_lifts_a_refusal_with_a_reason_from_the_list(self):
		area = make_area("Test Alder Street", self.team)
		door_key = get_door_key(TOWN, "Test Alder Street", "9")
		frappe.set_user(MEMBER_A)
		knock(area, "Test Alder Street", 9, "Do not visit", occurred_at=ago(30))

		with self.assertRaises(frappe.PermissionError):
			visits.lift_refusal(door_key, "Mistake")
		refusal = frappe.get_doc("Eit Do Not Visit", get_door_record_name(door_key))
		refusal.status, refusal.lift_reason = "Lifted", "Mistake"
		with self.assertRaises(frappe.PermissionError):
			refusal.save()

		frappe.set_user(LEADER_USER)
		for reason in ("", "Just because"):
			with self.subTest(reason=reason), self.assertRaises(frappe.ValidationError):
				visits.lift_refusal(door_key, reason)

		visits.lift_refusal(door_key, "Resident asked")
		visits.lift_refusal(door_key, "Resident asked")
		self.assertEqual(get_refusal("Test Alder Street", 9).status, "Lifted")
		self.assertFalse(get_door(area, 9)["is_refused"])

		frappe.set_user(MEMBER_A)
		name = knock(area, "Test Alder Street", 9, "Do not visit")
		self.assertTrue(frappe.db.exists("Eit Door Visit", name))
		self.assertEqual(get_refusal("Test Alder Street", 9).status, "Active")
		self.assertIsNone(get_refusal("Test Alder Street", 9).lift_reason)
		self.assertEqual(count_refusals("Test Alder Street"), 1)


class TestWhoSeesWhat(VisitsCase):
	def test_a_member_outside_the_team_lists_nothing(self):
		area = make_area("Test Willow Street", self.team)
		frappe.set_user(MEMBER_A)
		knock(area, "Test Willow Street", 1, "Do not visit")
		self.assertEqual(len(frappe.get_list("Eit Area", filters={"name": area})), 1)
		self.assertEqual(len(frappe.get_list("Eit Door Visit", filters={"area": area})), 1)
		self.assertEqual(len(get_listed_refusals("Test Willow Street")), 1)

		frappe.set_user(OUTSIDER)

		self.assertEqual(frappe.get_list("Eit Area"), [])
		self.assertEqual(frappe.get_list("Eit Door Visit"), [])
		self.assertEqual(frappe.get_list("Eit Do Not Visit"), [])
		with self.assertRaises(frappe.PermissionError):
			visits.get_area(area)
		with self.assertRaises(frappe.PermissionError):
			knock(area, "Test Willow Street", 3, "No answer")

	def test_a_member_gets_the_refusals_of_the_doors_of_their_areas_only(self):
		mine = make_area("Test Poplar Street", self.team)
		theirs = make_area("Test Rowan Street", self.other_team)
		knock(mine, "Test Poplar Street", 1, "Do not visit")
		knock(theirs, "Test Rowan Street", 1, "Do not visit")

		frappe.set_user(MEMBER_A)

		self.assertEqual(len(get_listed_refusals("Test Poplar Street")), 1)
		self.assertEqual(get_listed_refusals("Test Rowan Street"), [])
		name = get_door_record_name(get_door_key(TOWN, "Test Rowan Street", "1"))
		self.assertFalse(frappe.get_doc("Eit Do Not Visit", name).has_permission("read"))

	def test_leader_endpoints_refuse_a_member(self):
		area = make_area("Test Beech Street", self.team)
		frappe.set_user(MEMBER_A)
		calls = (
			lambda: visits.get_areas(),
			lambda: visits.get_area_form(area),
			lambda: visits.save_area("Test", TOWN, [], area=area),
			lambda: visits.delete_area(area),
			lambda: visits.save_team(self.team, get_person_keys(MEMBER_A, OUTSIDER)),
			lambda: visits.assign_area(area, get_person_keys(MEMBER_A), today()),
		)
		for call in calls:
			with self.assertRaises(frappe.PermissionError):
				call()


class TestSeveralChurches(VisitsCase):
	"""Lydia leads Test Church and Nora leads Test North. Anna is of the first church, Ben of the second."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_user(NORTH_LEADER, "Nora", (LEADER,))

	def setUp(self):
		super().setUp()
		people = {LEADER_USER: "TEST-01", MEMBER_A: "TEST-01", NORTH_LEADER: "TEST-02", MEMBER_B: "TEST-02"}
		leaders = {LEADER_USER: ["TEST-01"], NORTH_LEADER: ["TEST-02"]}
		self.enterContext(use_fake_people(member_churches=people, leader_churches=leaders))

	def test_a_leader_works_the_areas_of_their_own_church(self):
		street = "Test Cedar Street"
		area = make_area(street, self.team, church="TEST-01")
		knock(area, street, 1, "Do not visit")
		self.assertIn(area, [row["name"] for row in visits.get_areas()])

		frappe.set_user(NORTH_LEADER)

		self.assertNotIn(area, [row["name"] for row in visits.get_areas()])
		self.assertNotIn(area, frappe.get_list("Eit Area", pluck="name", limit=0))
		self.assertEqual(frappe.get_list("Eit Door Visit", filters={"area": area}), [])
		doc = frappe.get_doc("Eit Area", area)
		doc.church = "TEST-02"
		calls = (
			lambda: visits.get_area(area),
			lambda: visits.get_area_form(area),
			lambda: visits.save_area("Mine", TOWN, [], area=area, church="TEST-02"),
			lambda: doc.save(),
			lambda: visits.assign_area(area, get_person_keys(MEMBER_A), today()),
			lambda: visits.delete_area(area),
			lambda: knock(area, street, 3, "No answer"),
		)
		for call in calls:
			with self.assertRaises(frappe.PermissionError):
				call()

		# It holds for every team of every church.
		self.assertEqual(len(get_listed_refusals(street)), 1)

	def test_a_refused_area_says_why(self):
		area = make_area("Test Rowan Street", self.team, church="TEST-01")
		frappe.set_user(NORTH_LEADER)
		frappe.clear_messages()

		with self.assertRaises(frappe.PermissionError):
			visits.get_area(area)

		# The app shows the first message.
		self.assertIn("another church or team", frappe.get_message_log()[0].message)

	def test_a_leader_in_a_team_of_another_church_only_walks_its_area(self):
		area = make_area("Test Aspen Street", self.team, church="TEST-01")
		frappe.set_user("Administrator")
		visits.save_team(self.team, get_person_keys(MEMBER_A, NORTH_LEADER))

		frappe.set_user(NORTH_LEADER)

		knock(area, "Test Aspen Street", 1, "Talked")
		self.assertEqual(get_door(area, 1)["outcome"], "Talked")
		self.assertNotIn(area, [row["name"] for row in visits.get_areas()])
		with self.assertRaises(frappe.PermissionError):
			visits.get_area_form(area)

	def test_an_area_with_no_church_is_for_every_leader_and_only_a_system_manager_makes_one(self):
		with self.assertRaises(frappe.ValidationError):
			make_area("Test Linden Street", self.team)

		frappe.set_user(SYSTEM_MANAGER_USER)
		area = make_area("Test Linden Street", self.team)

		for leader in (LEADER_USER, NORTH_LEADER):
			frappe.set_user(leader)
			self.assertIn(area, [row["name"] for row in visits.get_areas()])
			visits.save_area(
				"Linden", TOWN, [{"street": "Test Linden Street", "extra_numbers": "1"}], area=area
			)

	def test_a_leader_chooses_from_their_own_church(self):
		form = visits.get_area_form()

		self.assertTrue(form["needs_church"])
		self.assertEqual([church["church"] for church in form["churches"]], ["TEST-01"])
		people = {person["user"] for person in form["people"]}
		self.assertIn(get_person_key(MEMBER_A), people)
		self.assertNotIn(get_person_key(MEMBER_B), people)
		teams = {team["name"] for team in form["teams"]}
		self.assertIn(self.team, teams)
		self.assertNotIn(self.other_team, teams)

		with self.assertRaises(frappe.PermissionError):
			make_area("Test Olive Street", self.team, church="TEST-02")
		with self.assertRaises(frappe.PermissionError):
			visits.save_team(self.other_team, get_person_keys(MEMBER_A))
		with self.assertRaises(frappe.ValidationError):
			visits.save_team(self.team, get_person_keys(MEMBER_A, MEMBER_B))

	def test_a_team_of_two_churches_shows_everyone_in_it(self):
		frappe.set_user("Administrator")
		team = make_team([MEMBER_A, MEMBER_B])

		frappe.set_user(LEADER_USER)
		form = visits.get_area_form()

		self.assertIn({"name": team, "members": get_person_keys(MEMBER_A, MEMBER_B)}, form["teams"])
		self.assertIn(get_person_key(MEMBER_B), [person["user"] for person in form["people"]])


class TestMyVisits(VisitsCase):
	def test_an_assigned_area_and_visit_reply_show_and_outsiders_cannot_be_assigned(self):
		area = make_area("Test Laurel Street", self.team)
		make_area("Test Myrtle Street", self.team)
		with self.assertRaises(frappe.ValidationError):
			visits.assign_area(area, get_person_keys(OUTSIDER), today())

		visits.assign_area(
			area, get_person_keys(MEMBER_A), add_days(today(), 3), "Meet at the church parking lot"
		)
		reply = make_visit_reply(MEMBER_A)
		frappe.set_user(MEMBER_A)
		mine = visits.get_my_visits()

		self.assertEqual([pack["name"] for pack in mine["areas"]], [area])
		self.assertEqual(mine["areas"][0]["assignment"]["on"], str(add_days(today(), 3)))
		self.assertEqual(mine["areas"][0]["assignment"]["note"], "Meet at the church parking lot")
		self.assertEqual([row["name"] for row in mine["replies"]], [reply])
		self.assertEqual(mine["replies"][0]["address"], "14 Test Oak Street")

		frappe.set_user(MEMBER_B)
		self.assertEqual(visits.get_my_visits(), {"areas": [], "replies": []})

	def test_a_todo_that_a_member_makes_opens_no_reply(self):
		reply = make_visit_reply(LEADER_USER)
		frappe.set_user(OUTSIDER)
		todo = {"allocated_to": OUTSIDER, "reference_type": "Eit Response", "reference_name": reply}
		frappe.get_doc({"doctype": "ToDo", "description": "Mine", **todo}).insert()

		self.assertEqual(visits.get_my_visits()["replies"], [])

	def test_a_team_with_a_disabled_member_can_still_change(self):
		team = make_team([MEMBER_A, OUTSIDER])
		frappe.db.set_value("User", OUTSIDER, "enabled", 0)
		self.addCleanup(frappe.db.set_value, "User", OUTSIDER, "enabled", 1)

		members = next(row["members"] for row in visits.get_area_form()["teams"] if row["name"] == team)
		self.assertEqual(members, get_person_keys(MEMBER_A))
		visits.save_team(team, [*members, get_person_key(MEMBER_B)])

		self.assertEqual(get_team_members(team), [MEMBER_A, MEMBER_B])

	def test_a_member_who_leaves_the_team_loses_the_assignment(self):
		area = make_area("Test Hazel Street", self.team)
		visits.assign_area(area, get_person_keys(MEMBER_A), today())

		visits.save_team(self.team, get_person_keys(MEMBER_B))

		frappe.set_user(MEMBER_A)
		self.assertEqual(visits.get_my_visits()["areas"], [])

	def test_a_deleted_area_leaves_no_assignment_behind(self):
		area = make_area("Test Juniper Street", self.team)
		visits.assign_area(area, get_person_keys(MEMBER_A), today())

		# Frappe deletes the ToDos of a deleted record in a job, and the member may open Visits before it runs.
		with patch("frappe.model.delete_doc.delete_dynamic_links"):
			visits.delete_area(area)

		frappe.set_user(MEMBER_A)
		self.assertNotIn(area, [pack["name"] for pack in visits.get_my_visits()["areas"]])
		self.assertFalse(frappe.db.exists("ToDo", {"reference_name": area}))

	def test_a_note_comes_back_as_the_leader_wrote_it(self):
		area = make_area("Test Rose Street", self.team)
		note = "Meet at <Joe's> at 10 & bring tracts"
		for _round in range(2):
			visits.assign_area(area, get_person_keys(MEMBER_A), today(), note)
			self.assertEqual(visits.get_area_form(area)["area"]["assignment"]["note"], note)

		visits.delete_area(area)

	def test_a_new_day_replaces_the_old_one_and_no_day_clears_it(self):
		area = make_area("Test Spruce Street", self.team)
		visits.assign_area(area, get_person_keys(MEMBER_A), today())
		visits.assign_area(area, get_person_keys(MEMBER_A), add_days(today(), 7))

		self.assertEqual(
			visits.get_area_form(area)["area"]["assignment"],
			{"on": str(add_days(today(), 7)), "note": "", "users": get_person_keys(MEMBER_A)},
		)

		visits.assign_area(area, get_person_keys(MEMBER_A), None)
		self.assertIsNone(visits.get_area_form(area)["area"]["assignment"])


class TestAreaCard(VisitsCase):
	def test_the_card_lists_the_doors_and_crosses_out_refusals(self):
		area = make_area("Test Cherry Street", self.team)
		knock(area, "Test Cherry Street", 3, "Do not visit")

		html = frappe.get_print("Eit Area", area, "Eit Area Card", no_letterhead=True)

		self.assertIn("Test Cherry Street", html)
		self.assertIn('<span class="door refused">3</span>', html)
		self.assertIn('<span class="door">4</span>', html)
		self.assertIn("data:image/svg+xml;base64,", html)

	def test_the_card_shows_names_as_text(self):
		area = make_area("Test <b>Bold</b> Street", self.team)

		html = frappe.get_print("Eit Area", area, "Eit Area Card", no_letterhead=True)

		self.assertTrue("<h2>Test &lt;b&gt;Bold&lt;/b&gt; Street</h2>" in html)
		self.assertFalse("<b>Bold</b>" in html.partition("eit-card")[2])


def get_listed_refusals(street: str) -> list:
	return frappe.get_list("Eit Do Not Visit", filters={"door_key": ("like", f"%|{street.casefold()}|%")})


def make_visit_reply(assignee: str) -> str:
	reply = frappe.get_doc(
		{
			"doctype": "Eit Response",
			"first_name": "Robert",
			"contact": "robert@example.com",
			"address": "14 Test Oak Street",
			"wants": "visit",
			"is_adult": 1,
			"consent_method": "Told a member",
		}
	).insert()
	follow_up.assign(reply.name, get_person_key(assignee))
	return reply.name
