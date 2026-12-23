# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""A login is an email address, so the app gives each person a key and a name in its place."""

import pkgutil
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import today

from evangelizeit import api
from evangelizeit.api import boot, follow_up, friends, logs, numbers, pages, visits
from evangelizeit.evangelizeit.doctype.eit_area.eit_area import get_team_members
from evangelizeit.evangelizeit.doctype.eit_page.eit_page import insert_starter_pages
from evangelizeit.evangelizeit.doctype.eit_response.test_eit_response import make_reply
from evangelizeit.member import get_person_key
from evangelizeit.roles import LEADER
from evangelizeit.tests.users import (
	LEADER_USER,
	MEMBER_A,
	MEMBER_B,
	get_person_keys,
	make_test_users,
	make_user,
)

NAMELESS = "eit-no-name@example.com"
# Some sign-in services give the address as the name.
NAMED_BY_ADDRESS = "eit-address@example.com"
GONE = "eit-gone@example.com"
IN_WORDS = "Someone without a name"
NAMES = {MEMBER_A: "Anna", MEMBER_B: "Ben", NAMELESS: IN_WORDS, NAMED_BY_ADDRESS: IN_WORDS}
TEAM = "_Test Eit Team of Names"
FOR_LEADERS = {
	follow_up.get_team,
	numbers.get_desk_total,
	numbers.get_numbers,
	visits.get_area_form,
	visits.get_areas,
}


def get_reading_endpoints() -> set:
	"""Every endpoint of the app that a GET may call."""
	for module in pkgutil.iter_modules(api.__path__):
		frappe.get_module(f"{api.__name__}.{module.name}")

	return {
		endpoint
		for endpoint, methods in frappe.allowed_http_methods_for_whitelisted_func.items()
		if "GET" in methods and endpoint.__module__.startswith("evangelizeit.")
	}


class TestPersonKeys(IntegrationTestCase):
	"""Everybody of the team shares a link and helps a friend. The person without a name plans a walk."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_test_users()
		make_user(NAMELESS, "Nobody", (LEADER,))
		frappe.db.set_value("User", NAMELESS, {"first_name": "", "full_name": ""})
		make_user(NAMED_BY_ADDRESS, NAMED_BY_ADDRESS)
		insert_starter_pages()
		frappe.db.delete("Eit Response")
		frappe.db.set_single_value("System Settings", "disable_document_sharing", 0)

		# In the desk a team can have anybody.
		members = [{"user": user} for user in (*NAMES, "Administrator")]
		frappe.get_doc({"doctype": "User Group", "__newname": TEAM, "user_group_members": members}).insert()
		with cls.set_user(NAMELESS):
			streets = [{"street": "Test Name Street", "extra_numbers": "1"}]
			cls.area = visits.save_area("Test Names", "Testfield", streets, team=TEAM)
			visits.assign_area(cls.area, get_person_keys(MEMBER_A, MEMBER_B), today())

		for sharer in (MEMBER_B, NAMELESS, NAMED_BY_ADDRESS):
			make_reply(shared_by=sharer)
			with cls.set_user(LEADER_USER):
				follow_up.assign(make_reply(shared_by=sharer).name, get_person_key(MEMBER_A))

		make_reply().db_set("helper", GONE)

		with cls.set_user(MEMBER_A):
			friend = frappe.get_doc({"doctype": "Eit Friend", "first_name": "Tomasz"}).insert()
			frappe.get_doc({"doctype": "Eit Log", "kind": "Talked", "friend": friend.name}).insert()
		cls.friend = friend.name

	def test_no_answer_holds_the_address_of_somebody_else(self):
		reads = {
			boot.get_boot: {},
			follow_up.get_follow_up: {},
			follow_up.get_team: {},
			friends.get_friends: {},
			friends.get_my_list: {},
			logs.get_timeline: {"friend": self.friend},
			numbers.get_desk_total: {"filters": {"total": "replies"}},
			numbers.get_numbers: {},
			pages.get_page: {"name": "romans-road"},
			pages.get_share_tab: {},
			visits.get_area: {"area": self.area},
			visits.get_area_form: {"area": self.area},
			visits.get_areas: {},
			visits.get_my_visits: {},
		}
		self.assertEqual(get_reading_endpoints(), set(reads))
		addresses = frappe.get_all("User", {"name": ("like", "%@%")}, pluck="name")
		for user in (MEMBER_A, LEADER_USER):
			for read, values in reads.items():
				with self.subTest(user=user, endpoint=read.__name__), self.set_user(user):
					if user == MEMBER_A and read in FOR_LEADERS:
						self.assertRaises(frappe.PermissionError, read, **values)
						continue

					answer = frappe.as_json(read(**values))
					self.assertEqual([one for one in addresses if one != user and one in answer], [])

	def test_a_leader_reads_a_key_and_a_name_for_each_person(self):
		names = {get_person_key(user): name for user, name in NAMES.items()}
		administrator = get_person_key("Administrator")
		with self.set_user(LEADER_USER):
			replies = follow_up.get_follow_up()["replies"]
			team = {row["value"]: row["label"] for row in follow_up.get_team()}
			form = visits.get_area_form(self.area)

		helpers = {reply["assigned_to"]: reply["assigned_name"] for reply in replies}
		self.assertEqual(helpers, {**names, get_person_key(GONE): IN_WORDS})
		self.assertEqual({key: team.get(key) for key in names}, names)
		self.assertNotIn(administrator, team)
		people = {row["user"]: row["full_name"] for row in form["people"]}
		self.assertEqual({key: people.get(key) for key in names}, names)
		self.assertEqual(people[administrator], "Administrator")
		self.assertIn({"name": TEAM, "members": [*names, administrator]}, form["teams"])
		self.assertEqual(form["area"]["assignment"]["users"], get_person_keys(MEMBER_A, MEMBER_B))

	def test_a_member_reads_who_shared_a_link_and_who_planned_a_walk(self):
		def get_planner() -> str:
			return visits.get_my_visits()["areas"][0]["assignment"]["planned_by"]

		with self.set_user(MEMBER_A):
			replies = follow_up.get_follow_up()["replies"]
			self.assertEqual({reply["assigned_to"] for reply in replies}, {boot.get_boot()["user"]["key"]})
			self.assertEqual(
				{reply["source_label"] for reply in replies},
				{f"The link of {name}, The Romans Road" for name in ("Ben", IN_WORDS)},
			)
			self.assertEqual(get_planner(), IN_WORDS)
			# Frappe empties it when that user is deleted.
			frappe.db.set_value("ToDo", {"reference_name": self.area}, "assigned_by", None)
			self.assertEqual(get_planner(), "")

	def test_a_team_that_is_saved_as_the_app_shows_it_stays_as_it_is(self):
		with self.set_user(LEADER_USER):
			teams = {team["name"]: team["members"] for team in visits.get_area_form(self.area)["teams"]}
			visits.save_team(TEAM, teams[TEAM])
		self.assertEqual(get_team_members(TEAM), [*NAMES, "Administrator"])

	def test_nobody_can_work_out_a_key_from_an_address(self):
		"""It takes the secret of the site, so a key also tells nothing on another site."""
		key = get_person_key(MEMBER_A)
		with patch.dict(frappe.local.conf, encryption_key="another site"):
			self.assertNotEqual(get_person_key(MEMBER_A), key)

	def test_only_the_key_of_somebody_who_may_be_chosen_works(self):
		reply = make_reply(shared_by=None).name
		disabled = make_user("eit-disabled@example.com", "Diotrephes")
		frappe.db.set_value("User", disabled, "enabled", 0)
		with self.set_user(LEADER_USER):
			for key in (MEMBER_B, "", *get_person_keys(disabled, GONE, "Guest")):
				with self.subTest(key=key):
					for change in (
						lambda: follow_up.assign(reply, key),
						lambda: visits.save_team(TEAM, [key]),
						lambda: visits.assign_area(self.area, [key], today()),
					):
						self.assertRaises(frappe.ValidationError, change)

			administrator = get_person_key("Administrator")
			self.assertRaises(frappe.ValidationError, follow_up.assign, reply, administrator)
