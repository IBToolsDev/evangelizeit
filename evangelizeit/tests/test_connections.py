# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Each state of another app on this site: absent, gone, too old, broken, refusing, slow and well.
EvangelizeIT works in all of them, nothing is lost, and nothing about a friend goes out without a yes."""

import re
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock, patch

import frappe
from frappe.core.doctype.session_default_settings.session_default_settings import (
	set_session_default_values,
)
from frappe.desk.form.load import run_onload
from frappe.tests import IntegrationTestCase
from frappe.tests.classes.context_managers import patch_hooks
from rq.timeouts import JobTimeoutException

from evangelizeit import connections
from evangelizeit.api import follow_up, guest, numbers, pages, visits
from evangelizeit.api.boot import get_boot
from evangelizeit.api.settings import set_connection
from evangelizeit.connection_states import get_connection_states
from evangelizeit.jobs import hand_over
from evangelizeit.tests import fake_people
from evangelizeit.tests.fake_church_site import FakeChurchSite, make_contact
from evangelizeit.tests.fake_people import APP, use_app, use_fake_people
from evangelizeit.tests.people_contract import FUNCTIONS, get_problems
from evangelizeit.tests.test_share import KEY, ShareTestCase, send_with_link
from evangelizeit.tests.transactions import use_savepoints
from evangelizeit.tests.users import (
	LEADER_USER,
	MEMBER_A,
	MEMBER_B,
	SYSTEM_MANAGER_USER,
	make_test_users,
	make_user,
)

ALL_APPS = {
	**fake_people.HOOKS,
	"ibt_church_finder": [f"{APP}.get_nearby_churches"],
	"ibt_outreach_page": ["/desk/outreach"],
}
NO_APPS = {hook: [] for hook in ALL_APPS}
SWITCHES_OFF = {**dict.fromkeys(connections.SWITCHES.values(), 0), "people_app": None}
REFERENCE = "0b9f7a52-3f7e-4c1e-9d55-7d7f1f9b0c11"
REFUSAL = "We take no replies this week."
CHURCHES = [
	{"church": "TEST-01", "title": "Test Church", "site": None, "is_public": True},
	{"church": "TEST-02", "title": "Test North", "site": None, "is_public": False},
]
PUSH = (MEMBER_A, "2 replies", "Open the app", "/evangelize")

# Every question that shows something: the question, the answer of the fake, and the one while nobody can say.
SHOWN = {
	"churches": (connections.get_churches, CHURCHES, []),
	"churches of a leader": (lambda: connections.get_churches(LEADER_USER), CHURCHES[1:], []),
	"what a leader leads": (lambda: connections.get_leader_churches(LEADER_USER), ["TEST-02"], []),
	"church of a member": (lambda: connections.get_member_church(MEMBER_A), "TEST-02", None),
	"church of a reply": (lambda: connections.get_home_church("TEST-09"), "TEST-01", "TEST-09"),
	"title of a church": (lambda: connections.get_church_title("TEST-02"), "Test North", None),
	"titles of a list": (
		lambda: connections.get_church_titles(["TEST-02", None]),
		{"TEST-02": "Test North", None: None},
		{"TEST-02": None, None: None},
	),
	"title for a guest": (lambda: connections.get_public_church_title("TEST-01"), "Test Church", None),
	"contact line": (lambda: connections.get_contact_line(None), "Test Church, 555 0100", None),
	"adult age": (lambda: connections.get_adult_age(None), 21, 18),
	"adult ages of a list": (
		lambda: connections.get_adult_ages(["TEST-02"]),
		{"TEST-02": 21},
		{"TEST-02": 18},
	),
	"age of a member": (lambda: connections.get_age_status(MEMBER_A), "minor", None),
	"status of a reply": (lambda: connections.get_contact_status(APP, REFERENCE), "unknown", None),
	"colors": (connections.get_palette_style, fake_people.get_palette_style(), ""),
	"push": (lambda: connections.send_push(*PUSH), True, False),
}
# Every question that moves something, or for which a person pressed a button.
MOVING = {
	"reply": lambda: connections.send_contact(make_contact("TEST-01"), APP),
	"withdrawal": lambda: connections.withdraw_contact(APP, REFERENCE),
	"church finder": lambda: connections.get_nearby_churches(51.5, 0.1),
}


def refuse(*args):
	frappe.throw(REFUSAL)


def break_down(*args):
	raise KeyError("Theophilus")


def read_a_missing_record(*args):
	"""For this Frappe raises a class below ValidationError, and leaves a message for the user."""
	frappe.get_doc("User", "nobody@example.com")


def give_all(function) -> dict:
	"""Every function of the fake does the same. None: the fake has none of them."""
	return dict.fromkeys((*FUNCTIONS, "get_palette_style", "get_nearby_churches"), function)


# A leader said yes to the app, and now it cannot answer: the hooks of the site, and the functions of the app.
UNANSWERED = {
	"it is gone": (NO_APPS, {}),
	"it does not load": ({hook: [f"{APP}.moved.{hook}"] for hook in ALL_APPS}, {}),
	"it is too old": (ALL_APPS, give_all(None)),
	"it breaks": (ALL_APPS, give_all(break_down)),
	"Frappe has a fault in it": (ALL_APPS, give_all(read_a_missing_record)),
	"a query takes too long": (ALL_APPS, give_all(Mock(side_effect=frappe.QueryTimeoutError))),
}
# What the member app opens for a leader. Everybody else gets a part of it.
SCREENS = (
	get_boot,
	follow_up.get_follow_up,
	follow_up.get_team,
	numbers.get_numbers,
	pages.get_share_tab,
	visits.get_area_form,
	visits.get_areas,
	visits.get_my_visits,
)


@contextmanager
def use_people(hooks: dict = ALL_APPS, connect: bool = True, **functions):
	"""The fake knows a member and a leader, and has an adult age of its own."""
	with use_fake_people(
		hooks,
		connect=connect,
		ages={MEMBER_A: "minor"},
		member_churches={MEMBER_A: "TEST-02"},
		leader_churches={LEADER_USER: ["TEST-02"]},
		**{"get_adult_age": lambda: 21, **functions},
	) as app:
		yield app


class ConnectionsTestCase(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_test_users()

	def setUp(self):
		frappe.db.set_single_value("Eit Settings", {**SWITCHES_OFF, "contact_line": None})
		connections.forget_church()
		self.log = self.enterContext(patch("frappe.deferred_insert.deferred_insert"))
		self.forget_faults()
		frappe.clear_messages()

	def forget_faults(self) -> None:
		"""An hour later. Each test begins with it, because Redis still knows the faults of the last one."""
		frappe.cache.delete_keys("ibt_fault:")


class TestEveryQuestion(ConnectionsTestCase):
	def setUp(self):
		super().setUp()
		frappe.db.set_single_value("Eit Settings", "connect_church_finder", 1)

	def test_well(self):
		with use_people():
			for name, (ask, answer, _nobody) in SHOWN.items():
				with self.subTest(name):
					self.assertEqual(ask(), answer)

			for ask in MOVING.values():
				ask()

			(record,) = fake_people.RECORDS.values()
			self.assertEqual(record["contact"]["church"], "TEST-01")
			self.assertEqual(fake_people.PUSHES, [PUSH])
			self.assertEqual(
				connections.get_nearby_churches(51.5, 0.1), fake_people.get_nearby_churches(1, 1)
			)

	def test_nobody_can_answer_now(self):
		"""A page leaves it out, and what moves waits. NotHere would give the reply to our own people."""
		for state, (hooks, functions) in UNANSWERED.items():
			with use_people(hooks, **functions):
				self.assert_shown_without(state)
				for name, ask in MOVING.items():
					with (
						self.subTest(state=state, name=name),
						self.assertRaises(connections.NoAnswer) as raised,
					):
						ask()
					if name != "church finder":
						self.assertIs(type(raised.exception), connections.NoAnswer)

			self.assertEqual(frappe.get_message_log(), [], state)

	def test_it_refuses(self):
		"""Only what moves passes the words on, because a person reads them there."""
		with use_people(**give_all(refuse)):
			self.assert_shown_without("it refuses")
			self.assertEqual(frappe.get_message_log(), [])
			for name, ask in MOVING.items():
				with self.subTest(name), self.assertRaises(frappe.ValidationError) as raised:
					ask()
				self.assertIs(type(raised.exception), frappe.ValidationError)
				self.assertEqual(str(raised.exception), REFUSAL)

		self.log.assert_not_called()

	def assert_shown_without(self, state: str) -> None:
		for name, (ask, _answer, nobody) in SHOWN.items():
			with self.subTest(state=state, name=name):
				self.assertEqual(ask(), nobody)

	def test_it_was_never_there(self):
		"""The role of a leader is enough, and our own people follow up."""
		with patch_hooks(NO_APPS):
			for name, (ask, _answer, nobody) in SHOWN.items():
				with self.subTest(name):
					self.assertEqual(ask(), None if name == "what a leader leads" else nobody)

			for name in ("reply", "church finder"):
				self.assertRaises(connections.NotHere, MOVING[name])

			self.assertRaises(connections.NoAnswer, MOVING["withdrawal"])
			self.assertRaises(connections.NotHere, connections.get_recipient, None)

		self.log.assert_not_called()

	def test_nothing_goes_out_without_a_yes(self):
		"""What protects or decorates, the status of a reply that went and its withdrawal need none."""
		frappe.db.set_single_value("Eit Settings", "connect_church_finder", 0)
		with use_people(connect=False):
			for name, (ask, answer, _nobody) in SHOWN.items():
				with self.subTest(name):
					self.assertEqual(ask(), answer if name != "push" else False)

			for name in ("reply", "church finder"):
				self.assertRaises(connections.NotHere, MOVING[name])

			MOVING["withdrawal"]()
			self.assertRaises(connections.NotHere, connections.get_recipient, "TEST-01")
			self.assertFalse(connections.can_hand_over("TEST-01"))
			self.assertEqual((fake_people.RECORDS, fake_people.PUSHES), ({}, []))

	def test_the_yes_belongs_to_one_app(self):
		"""Another app that gives people came later. It hears nothing, also when the first one is gone."""
		new = Mock()
		both = {**ALL_APPS, "ibt_people_provider": [APP, "newchurch"]}
		with use_people(both), use_app("newchurch", "New Church", new):
			MOVING["reply"]()
			self.assertEqual(connections.get_church_title("TEST-01"), "Test Church")
			with patch_hooks({"ibt_people_provider": ["newchurch"]}):
				self.assert_shown_without_people()
				self.assertRaises(connections.NoAnswer, MOVING["reply"])
				self.assertRaises(connections.NoAnswer, MOVING["withdrawal"])

		self.assertEqual(new.mock_calls, [])

	def assert_shown_without_people(self) -> None:
		for name, (ask, _answer, nobody) in SHOWN.items():
			if name != "colors":
				with self.subTest(name):
					self.assertEqual(ask(), nobody)

	def test_a_reply_stays_with_the_app_that_took_it(self):
		"""The yes moved to another app. The status and the withdrawal still go to the first one, and a second
		try goes to nobody."""
		new = Mock()
		both = {**ALL_APPS, "ibt_people_provider": [APP, "newchurch"]}
		contact = make_contact("TEST-01")
		with use_people(both), use_app("newchurch", "New Church", new):
			connections.send_contact(contact, APP)
			frappe.db.set_single_value("Eit Settings", "people_app", "newchurch")
			self.assertEqual(connections.get_contact_status(APP, contact["reference"]), "waiting")
			self.assertRaises(connections.NotHere, connections.send_contact, contact, APP)
			connections.withdraw_contact(APP, contact["reference"])
			self.assertEqual(connections.get_contact_status(APP, contact["reference"]), "gone")

		self.assertEqual(new.mock_calls, [])

	def test_the_time_of_a_job_ran_out(self):
		"""RQ raises this once, so a job that catches it runs on with no limit."""
		with use_people(**give_all(Mock(side_effect=JobTimeoutException))):
			for name, ask in {**{name: ask for name, (ask, *_answers) in SHOWN.items()}, **MOVING}.items():
				with self.subTest(name):
					self.assertRaises(JobTimeoutException, ask)

	def test_an_answer_of_another_type(self):
		for answer in (object(), [object(), object()]):
			with use_people(**give_all(Mock(return_value=answer))):
				self.assert_shown_without(f"it gives {answer}")

		with use_people(get_nearby_churches=Mock(return_value=None)):
			self.assertRaises(connections.NoAnswer, MOVING["church finder"])

		for age in (True, "21", 21.5, 0, -21, None):
			with self.subTest(age=age), use_people(get_adult_age=Mock(return_value=age)):
				self.assertEqual(connections.get_adult_age(None), 18)

		for word in ("teen", "archived", "", None):
			answers = {name: Mock(return_value=word) for name in ("get_age_status", "get_contact_status")}
			with self.subTest(word=word), use_people(**answers):
				self.assertIsNone(connections.get_age_status(MEMBER_A))
				self.assertIsNone(connections.get_contact_status(APP, REFERENCE))

	def test_a_guest_reads_only_the_name_of_a_public_church(self):
		"""Without is_public a church is not public."""
		for is_public in (False, None, 1, "yes"):
			church = {"name": "TEST-01", "title": "Test Church", "is_public": is_public}
			with self.subTest(is_public=is_public), use_people(get_churches=lambda church=church: [church]):
				self.assertIsNone(connections.get_public_church_title("TEST-01"))
				self.assertEqual(connections.get_church_title("TEST-01"), "Test Church")


class TestPages(ShareTestCase):
	def test_every_page_opens_and_the_answer_of_a_friend_is_kept(self):
		"""Also on a site with no name and no contact line of its own."""
		frappe.db.set_single_value("Eit Settings", {"ministry_name": None, "contact_line": None})
		self.enterContext(patch("frappe.deferred_insert.deferred_insert"))
		for state, (hooks, functions) in {**UNANSWERED, "it refuses": (ALL_APPS, give_all(refuse))}.items():
			with self.subTest(state), use_people(hooks, **functions):
				with self.set_user("Guest"):
					link = send_with_link()
				for path in ("/g/romans-road", "/g/yes", link):
					self.open(path, k=KEY)

				for user in (LEADER_USER, SYSTEM_MANAGER_USER):
					with self.set_user(user):
						for screen in SCREENS:
							screen()

				with self.set_user(SYSTEM_MANAGER_USER):
					replies = follow_up.get_follow_up()["replies"]
				self.assertIn(link, [reply["withdraw_link"] for reply in replies])


class TestCall(ConnectionsTestCase):
	def test_a_query_that_hangs_is_no_answer(self):
		"""The time limit of a job cannot end it, and both apps use one database."""
		self.addCleanup(frappe.db.set_execution_timeout, 0)
		frappe.db.set_execution_timeout(1)
		with use_people(receive_contact=lambda contact: frappe.db.sql("select sleep(5)")):
			self.assertRaises(connections.NoAnswer, MOVING["reply"])

	def test_a_fault_leaves_nothing_behind(self):
		def write_and_fail(contact):
			frappe.db.set_single_value("Eit Settings", "contact_line", "written by the other app")
			raise KeyError(contact)

		with use_people(receive_contact=write_and_fail):
			self.assertRaises(connections.NoAnswer, MOVING["reply"])

		self.assertFalse(frappe.db.get_single_value("Eit Settings", "contact_line"))
		error = self.log.call_args.kwargs["records"]
		self.assertIn("write_and_fail", error["error"])
		self.assertNotIn("Theophilus", str(error))

	def test_a_fault_is_logged_once_an_hour(self):
		"""A guest can open a page as often as they like."""
		with use_people(get_contact_line=break_down):
			for count in (1, 2):
				connections.get_contact_line(None)
				connections.get_contact_line(None)
				self.assertEqual(self.log.call_count, count)
				(key,) = frappe.cache.get_keys("ibt_fault:")
				self.assertIn(frappe.cache.ttl(key), range(3500, 3601))
				self.forget_faults()

	def test_a_deadlock_passes(self):
		"""The database ended the whole transaction, so there is nothing to go back to."""

		def deadlock():
			frappe.db.rollback()
			raise frappe.QueryDeadlockError

		with use_people(get_churches=deadlock):
			self.assertRaises(frappe.QueryDeadlockError, connections.get_churches)


class TestAges(ConnectionsTestCase):
	"""Safety: what the church said last counts while it cannot tell, and no login can change it."""

	def get_ages(self) -> tuple:
		return connections.get_age_status(MEMBER_A), connections.get_adult_age(None)

	def test_the_last_word_about_a_login_counts(self):
		"""Only "adult" ends a "minor"."""
		cases = (None, None), ("teen", None), ("minor", "minor"), (None, "minor"), ("teen", "minor")
		with use_people():
			for word, counts in (*cases, ("adult", "adult"), (None, "adult"), ("minor", "minor")):
				with self.subTest(word=word):
					fake_people.AGES[MEMBER_A] = word
					self.assertEqual(connections.get_age_status(MEMBER_A), counts)

			self.assertIsNone(connections.get_age_status(MEMBER_B))

	def test_the_last_adult_age_counts(self):
		with use_people() as app:
			for age, counts in ((None, 18), (21, 21), (None, 21), (0, 21), ("16", 21), (True, 21), (16, 16)):
				with self.subTest(age=age), patch.object(app, "get_adult_age", lambda age=age: age):
					self.assertEqual(connections.get_adult_age(None), counts)

	def test_the_ages_stay_while_the_church_cannot_answer(self):
		"""With its switch off too, because nobody else could end a "minor"."""
		with use_people() as app:
			self.assertEqual(self.get_ages(), ("minor", 21))
			for state, (hooks, functions) in {
				**UNANSWERED,
				"it refuses": (ALL_APPS, give_all(refuse)),
			}.items():
				for is_on in (True, False):
					fake_people.set_switch(is_on)
					with (
						self.subTest(state=state, is_on=is_on),
						patch_hooks(hooks),
						patch.dict(vars(app), functions),
					):
						self.assertEqual(self.get_ages(), ("minor", 21))

	def test_the_ages_end_when_nobody_could_end_a_minor_any_more(self):
		"""The daily job looks, because a restore without the church app calls no hook."""
		for hooks, is_on, has_church_site, ages in (
			(ALL_APPS, False, False, ("minor", 21)),
			(NO_APPS, True, False, ("minor", 21)),
			(NO_APPS, False, True, ("minor", 21)),
			(NO_APPS, False, False, (None, 18)),
		):
			with (
				self.subTest(ages=ages, is_on=is_on, has_church_site=has_church_site),
				use_people(),
				FakeChurchSite() as church,
			):
				self.assertEqual(self.get_ages(), ("minor", 21))
				fake_people.set_switch(is_on)
				status = connections.CONNECTED if has_church_site else connections.STOPPED_BY_THE_CHURCH
				frappe.db.set_value(connections.SITE, church.host, "status", status)
				fake_people.AGES.clear()
				with patch_hooks(hooks), use_savepoints():
					hand_over.run_daily()
					self.assertEqual(self.get_ages(), ages)

	def test_a_login_cannot_change_them(self):
		"""Frappe lets each login write its own defaults."""
		with use_people():
			self.assertEqual(self.get_ages(), ("minor", 21))
			fake_people.AGES.clear()
			with self.set_user(MEMBER_A):
				set_session_default_values({"eit_age": "adult", MEMBER_A: "adult"})
				self.assertEqual(connections.get_age_status(MEMBER_A), "minor")

	def test_an_answer_that_a_page_asked_for_is_kept(self):
		"""Frappe rolls a GET request back without this flag. The same answer again writes nothing."""
		self.addCleanup(frappe.local.flags.pop, "commit", None)
		with use_people():
			for ask in (
				lambda: connections.get_age_status(MEMBER_A),
				lambda: connections.get_adult_age(None),
			):
				for is_new in (True, False):
					frappe.local.flags.commit = False
					ask()
					self.assertEqual(frappe.local.flags.commit, is_new)

	def test_a_page_opens_while_frappe_only_reads(self):
		"""During an update the site still shows its pages, but nobody can write."""
		with use_people(), patch.dict(frappe.flags, {"read_only": True}):
			self.assertEqual(self.get_ages(), ("minor", 21))
			self.assertFalse(frappe.db.exists("DefaultValue", {"parent": connections.CHURCH_AGES}))

	def test_the_last_word_goes_with_the_login(self):
		"""Deleted: the next login with this address starts new. A new address is the same person."""
		old, new = "eit-old-address@example.com", "eit-new-address@example.com"
		for leave, words in (
			(lambda: frappe.delete_doc("User", old), (None, None, "minor")),
			(lambda: frappe.rename_doc("User", old, new, force=True), (None, "minor", "minor")),
		):
			make_user(old, "Eunice")
			with self.subTest(words=words), use_people():
				for word in ("adult", "minor"):
					fake_people.AGES.update({old: word, MEMBER_B: word})
					self.assertEqual(connections.get_age_status(old), word)
					self.assertEqual(connections.get_age_status(MEMBER_B), word)

				leave()
				fake_people.AGES.clear()
				self.assertEqual(
					tuple(connections.get_age_status(user) for user in (old, new, MEMBER_B)), words
				)

	def test_a_login_that_stays_keeps_the_last_word_about_itself(self):
		"""Two logins become one. A last word about the other one only fills a gap."""
		for own, other, kept in (("adult", "minor", "adult"), (None, "minor", "minor")):
			stays, goes = (make_user(f"eit-joins-{number}@example.com", "Eunice") for number in range(2))
			with self.subTest(own=own), use_people():
				fake_people.AGES.update({stays: own, goes: other})
				for user, word in ((stays, own), (goes, other)):
					self.assertEqual(connections.get_age_status(user), word)

				frappe.rename_doc("User", goes, stays, force=True, merge=True)
				fake_people.AGES.clear()
				self.assertEqual(connections.get_age_status(stays), kept)


class TestWhatALeaderSees(ConnectionsTestCase):
	def test_one_church_needs_only_the_leader_role(self):
		churches = fake_people.get_churches()
		for there, leads, seen in (
			([], ["TEST-01"], None),
			(churches[:1], [], None),
			(churches, ["TEST-02"], ["TEST-02"]),
			(churches, [], []),
			# No list is no answer, and a row that nobody can read is a church too.
			(churches, None, []),
			([churches[0], {"title": "No id"}], ["TEST-01"], ["TEST-01"]),
		):
			functions = {
				"get_churches": lambda there=there: there,
				"get_leader_churches": lambda user, leads=leads: leads,
			}
			with self.subTest(there=there, leads=leads), use_people(**functions):
				self.assertEqual(connections.get_leader_churches(LEADER_USER), seen)
				self.assertIsNone(connections.get_leader_churches(SYSTEM_MANAGER_USER))


class TestSwitches(ConnectionsTestCase):
	def test_a_leader_says_yes_to_one_app_by_its_name(self):
		both = {**ALL_APPS, "ibt_people_provider": ["oldchurch", APP]}
		with use_people(both, connect=False), self.set_user(LEADER_USER):
			people = set_connection("people", True)["people"]
			self.assertEqual((people["available"], people["connected"]), (True, True))
			self.assertEqual((people["title"], people["problem"]), (fake_people.TITLE, ""))
			with patch_hooks({"ibt_people_provider": [APP, "newchurch"]}):
				settings = frappe.get_doc("Eit Settings")
				settings.people_app = "newchurch"
				settings.save()
				self.assertEqual(connections.get_connected_app(connections.PEOPLE), APP)

			with patch_hooks(NO_APPS):
				people = get_connection_states()["people"]
				self.assertEqual((people["available"], people["connected"]), (False, True))
				self.assertIn("Fakechurch cannot answer now", people["problem"])
				set_connection("people", False)
				self.assertFalse(connections.is_on())

	def test_each_other_party_has_a_switch_of_its_own(self):
		with use_people(connect=False), self.set_user(LEADER_USER):
			for name in ("outreach", "church_finder"):
				self.assertTrue(set_connection(name, True)[name]["connected"])
				self.assertFalse(connections.is_on())
				with patch_hooks(NO_APPS):
					self.assertFalse(set_connection(name, False)[name]["connected"])

	def test_a_party_that_is_not_there_gets_no_yes(self):
		with patch_hooks(NO_APPS), self.set_user(LEADER_USER):
			for name in connections.SWITCHES:
				with self.subTest(name):
					self.assertRaises(frappe.ValidationError, set_connection, name, True)
					set_connection(name, False)

			settings = frappe.get_doc("Eit Settings", None)
			settings.connect_people = 1
			self.assertRaises(frappe.ValidationError, settings.save)

			states = get_connection_states()
			self.assertFalse(any(state["available"] or state["connected"] for state in states.values()))
			self.assertEqual((states["people"]["title"], states["people"]["problem"]), ("Churchit", ""))

	def test_only_leaders_and_system_managers_connect(self):
		with use_people(connect=False):
			with self.set_user(MEMBER_A):
				self.assertRaises(frappe.PermissionError, set_connection, "people", True)
			with self.set_user(SYSTEM_MANAGER_USER):
				self.assertRaises(frappe.ValidationError, set_connection, "everything", True)
			self.assertFalse(connections.is_on())

	def test_the_form_shows_the_switch_of_a_party_that_is_there_or_connected(self):
		"""So a switch can go off when its app is gone."""

		def get_onload():
			settings = frappe.get_doc("Eit Settings")
			run_onload(settings)
			return settings.get_onload("people"), settings.get_onload("switches")

		with patch_hooks(NO_APPS):
			self.assertEqual(get_onload(), (None, []))

		with use_people(connect=False, withdraw_contact=None):
			people, switches = get_onload()
			self.assertEqual((people["app"], people["title"]), (APP, fake_people.TITLE))
			self.assertIn("An administrator can install its newest version", people["problem"])
			self.assertEqual(switches, ["connect_people", "connect_outreach", "connect_church_finder"])

		frappe.db.set_single_value(
			"Eit Settings", {"connect_people": 1, "people_app": APP, "connect_church_sites": 1}
		)
		with patch_hooks(NO_APPS):
			self.assertEqual(get_onload()[1], ["connect_church_sites", "connect_people"])


class TestTheOtherRoles(ConnectionsTestCase):
	def test_the_finder_shows_its_button_only_while_it_can_answer(self):
		frappe.db.set_single_value("Eit Settings", "connect_church_finder", 1)
		for functions, is_shown in (({}, True), ({"get_nearby_churches": None}, False)):
			with use_people(**functions):
				self.assertEqual(connections.has_church_finder(), is_shown)

		with patch_hooks(NO_APPS):
			self.assertFalse(connections.has_church_finder())

	def test_a_friend_who_looks_for_a_church_reads_why_there_is_no_answer(self):
		"""No answer is not "no church"."""
		frappe.db.set_single_value("Eit Settings", "connect_church_finder", 1)
		for finder, words in ((refuse, REFUSAL), (break_down, "cannot look for churches now")):
			with use_people(get_nearby_churches=finder), self.assertRaises(frappe.ValidationError) as raised:
				guest.get_nearby_churches(51.5, 0.1)
			# The page shows only the words of this class (templates/guest/page.js).
			self.assertIs(type(raised.exception), frappe.ValidationError)
			self.assertIn(words, str(raised.exception))

	def test_outreach_totals_are_empty_while_outreach_is_off(self):
		get_my_totals = frappe.get_attr(frappe.get_hooks("ibt_outreach_totals")[-1])
		with patch_hooks(ALL_APPS):
			self.assertEqual(get_my_totals(MEMBER_A, "2026-01-01", "2026-12-31"), [])


class TestContract(IntegrationTestCase):
	def test_the_fake_keeps_the_contract(self):
		with use_fake_people():
			self.assertEqual(get_problems(fake_people), [])

	def test_only_connections_asks_another_app_and_writes_into_the_error_log(self):
		"""It finds the name of a hook also when it is in a constant. A test may name one. frappe.log_error
		would add the form that a guest sent."""
		package = Path(connections.__file__).parent
		asks_or_logs = re.compile(r"""["']ibt_\w+["'.]|log_error\(""").search
		files = {
			str(path.relative_to(package)) for path in package.rglob("*.py") if asks_or_logs(path.read_text())
		}
		files = {name for name in files if not re.search(r"(^|/)(tests/|test_)", name)}
		self.assertEqual(files, {"connections.py"})
