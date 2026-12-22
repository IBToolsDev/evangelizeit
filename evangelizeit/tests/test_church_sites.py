# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The connection layer alone, with a people provider and with a church website (cross_site.md 8.1)."""

import json
import time
import uuid
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils.password import set_encrypted_password

from evangelizeit import connections, member
from evangelizeit.api.settings import set_connection
from evangelizeit.church_sites import client, web
from evangelizeit.evangelizeit.doctype.eit_church_link.eit_church_link import forget_user
from evangelizeit.jobs import church_sites
from evangelizeit.tests import fake_church_site, fake_people_provider
from evangelizeit.tests.fake_church_site import CARD, CHURCH_TEXT, FakeChurchSite, make_contact
from evangelizeit.tests.fake_people_provider import use_fake_provider
from evangelizeit.tests.users import (
	LEADER_USER,
	MEMBER_A,
	MEMBER_B,
	SYSTEM_MANAGER_USER,
	make_test_users,
	make_user,
)

NO_PROVIDER = {"ibt_people_provider": [], "ibt_palette_style": []}
TWO_CHURCHES = (("CHR-01", "Grace Church"), ("CHR-02", "Grace North"))
FRIEND_DATA = ("Theophilus", "Testwell", "theophilus.testwell@example.com", "555 0142")
FRIEND_TEXT = " ".join(FRIEND_DATA)
DELETED_MEMBER = "eit-member-deleted@example.com"


class ChurchSiteTestCase(IntegrationTestCase):
	"""Each test starts alone: no provider, no church website, the switch off and no site church."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_test_users()

	def setUp(self):
		frappe.db.set_single_value(
			"Eit Settings", {"connect_people": 0, "site_church": None, "contact_line": None}
		)
		for user in (MEMBER_A, MEMBER_B):
			member.set_value(user, member.AGE, None)

		self.enterContext(self.patch_hooks(NO_PROVIDER))


class TestAlone(ChurchSiteTestCase):
	def test_every_lookup_answers_for_one_site_with_no_church(self):
		member.set_age_answer(MEMBER_A, True)
		frappe.db.set_single_value("Eit Settings", "contact_line", "Call 555 0100")

		self.assertEqual(connections.get_age_status(MEMBER_A), "adult")
		self.assertIsNone(connections.get_age_status(MEMBER_B))
		self.assertIsNone(connections.get_member_church(MEMBER_A))
		self.assertIsNone(connections.get_member_church(None))
		self.assertIsNone(connections.get_leader_churches(LEADER_USER))
		self.assertEqual(connections.get_churches(), [])
		self.assertEqual(connections.get_churches(LEADER_USER), [])
		self.assertIsNone(connections.get_church_title("CHR-01"))
		self.assertIsNone(connections.get_church_title("grace.example.org/CHR-01"))
		self.assertEqual(connections.get_contact_line(None), "Call 555 0100")
		self.assertEqual(connections.get_contact_line("grace.example.org/CHR-01"), "Call 555 0100")
		self.assertFalse(connections.can_hand_over(None))
		self.assertFalse(connections.send_push(MEMBER_A, "2 replies", "Open the app", "/evangelize"))

	def test_nothing_goes_to_a_church(self):
		frappe.db.set_single_value("Eit Settings", "connect_people", 1)
		with self.assertRaises(connections.ChurchRefused) as context:
			connections.receive_contact(make_contact())

		self.assertEqual(context.exception.code, "not_connected")
		self.assertEqual(connections.get_contact_statuses([("Test Card", "TC-0001")]), {"TC-0001": "gone"})
		self.assertIsNone(connections.withdraw_contact("Test Card", "TC-0001"))
		self.assertIsNone(connections.withdraw_contact_by_reference(None, make_contact()["reference"]))

	def test_an_id_of_an_unknown_church_website_is_refused(self):
		frappe.db.set_single_value("Eit Settings", "connect_people", 1)
		church, record = "unknown.example.org/CHR-01", "unknown.example.org/CONN-00001"
		calls = {
			"receive_contact": lambda: connections.receive_contact(make_contact(church)),
			"withdraw_contact": lambda: connections.withdraw_contact(CARD, record),
			"withdraw_contact_by_reference": lambda: connections.withdraw_contact_by_reference(
				church, "reference"
			),
		}
		for name, call in calls.items():
			with self.subTest(function=name), self.assertRaises(connections.ChurchRefused) as context:
				call()

			self.assertEqual(context.exception.code, "no_church")

		self.assertFalse(connections.can_hand_over(church))
		self.assertEqual(connections.get_contact_statuses([(CARD, record)]), {record: "gone"})

	def test_the_boot_and_the_desk_show_no_church_website(self):
		with self.set_user(LEADER_USER):
			people = connections.get_connection_states()["people"]

		self.assertEqual(
			{key: people[key] for key in ("switch_on", "other_sites", "site_church", "church_link", "sites")},
			{"switch_on": False, "other_sites": True, "site_church": None, "church_link": None, "sites": []},
		)
		bootinfo = frappe._dict()
		connections.extend_bootinfo(bootinfo)
		self.assertFalse(bootinfo.evangelizeit_connections["people"])


class TestSameSite(ChurchSiteTestCase):
	"""A people provider on this site answers, and wins over a church website (D9)."""

	def test_the_lookups_ask_the_provider_connected_or_not(self):
		state = {
			"ages": {MEMBER_A: "minor"},
			"member_churches": {MEMBER_A: "TEST-02"},
			"leader_churches": {LEADER_USER: ["TEST-02"]},
			"contact_lines": {"TEST-02": "Test North · 555 0102"},
		}
		with use_fake_provider(**state):
			self.assertEqual(connections.get_age_status(MEMBER_A), "minor")
			self.assertEqual(connections.get_member_church(MEMBER_A), "TEST-02")
			self.assertIsNone(connections.get_member_church(None))
			self.assertEqual(connections.get_leader_churches(LEADER_USER), ["TEST-02"])
			self.assertIsNone(connections.get_leader_churches(MEMBER_B))
			self.assertIsNone(connections.get_leader_churches(SYSTEM_MANAGER_USER))
			self.assertEqual(
				connections.get_churches(),
				[
					{"church": "TEST-01", "title": "Test Church", "site": None},
					{"church": "TEST-02", "title": "Test North", "site": None},
				],
			)
			self.assertEqual(
				connections.get_churches(LEADER_USER),
				[{"church": "TEST-02", "title": "Test North", "site": None}],
			)
			self.assertEqual(connections.get_church_title("TEST-02"), "Test North")
			self.assertIsNone(connections.get_church_title("TEST-09"))
			self.assertIsNone(connections.get_church_title(None))
			self.assertEqual(connections.get_contact_line("TEST-02"), "Test North · 555 0102")
			self.assertIsNone(connections.get_contact_line("TEST-01"))

	def test_a_reply_goes_to_the_provider_only_while_connected(self):
		with use_fake_provider() as provider:
			contact = make_contact("TEST-01")
			self.assertFalse(connections.can_hand_over("TEST-01"))
			self.assertFalse(connections.send_push(MEMBER_A, "2 replies", "Open the app", "/evangelize"))
			with self.assertRaises(connections.ChurchRefused) as context:
				connections.receive_contact(contact)

			self.assertEqual(context.exception.code, "not_connected")
			self.assertEqual(provider.CARDS, {})

			frappe.db.set_single_value("Eit Settings", "connect_people", 1)
			self.assertTrue(connections.can_hand_over("TEST-01"))
			self.assertTrue(connections.can_hand_over(None))
			record = connections.receive_contact(contact)
			self.assertEqual(record, {"doctype": "Test Card", "name": "TC-0001"})
			self.assertEqual(connections.receive_contact(contact), record)
			self.assertTrue(connections.send_push(MEMBER_A, "2 replies", "Open the app", "/evangelize"))
			self.assertEqual(provider.PUSHES, [(MEMBER_A, "2 replies", "Open the app", "/evangelize")])

	def test_statuses_and_withdrawals_go_whatever_the_switch_says(self):
		with use_fake_provider() as provider:
			frappe.db.set_single_value("Eit Settings", "connect_people", 1)
			waiting = connections.receive_contact(make_contact("TEST-01"))["name"]
			done = connections.receive_contact(make_contact("TEST-01"))["name"]
			provider.process(done)
			frappe.db.set_single_value("Eit Settings", "connect_people", 0)

			pairs = [("Test Card", waiting), ("Test Card", done), ("Test Card", "TC-0099")]
			statuses = connections.get_contact_statuses(pairs)
			self.assertEqual(statuses, {waiting: "waiting", done: "done", "TC-0099": "gone"})

			connections.withdraw_contact("Test Card", waiting)
			connections.withdraw_contact("Test Card", done)
			self.assertEqual(provider.CARDS[waiting]["status"], "gone")
			self.assertTrue(provider.CARDS[done]["withdrawn"])

			connections.withdraw_contact_by_reference("TEST-01", "reference")
			connections.withdraw_contact_by_reference(None, "reference")
			self.assertEqual(len(provider.CARDS), 2)

	def test_the_providers_own_error_passes_through(self):
		frappe.db.set_single_value("Eit Settings", "connect_people", 1)
		with use_fake_provider(refuse="The test people app refused this reply."):
			with self.assertRaises(frappe.ValidationError) as context:
				connections.receive_contact(make_contact())

		self.assertNotIsInstance(context.exception, connections.ChurchError)
		self.assertEqual(str(context.exception), "The test people app refused this reply.")

	def test_the_provider_wins_over_a_church_website(self):
		with FakeChurchSite() as church, use_fake_provider(member_churches={MEMBER_A: "TEST-01"}):
			church.link(MEMBER_A, church="CHR-01", age="minor")
			self.assertEqual(connections.get_member_church(MEMBER_A), "TEST-01")
			self.assertIsNone(connections.get_age_status(MEMBER_A))
			self.assertEqual([church["site"] for church in connections.get_churches()], [None, None])
			self.assertFalse(connections.get_connection_states()["people"]["other_sites"])

	def test_the_provider_wins_over_the_site_church_and_the_leader_churches_of_a_link(self):
		with FakeChurchSite(churches=TWO_CHURCHES) as church:
			save_site_church(church.id("CHR-01"))
			church.link(LEADER_USER, church="CHR-02", leader_churches=["CHR-02"])
			with use_fake_provider(leader_churches={LEADER_USER: ["TEST-01"]}):
				self.assertIsNone(connections.get_member_church(None))
				self.assertIsNone(connections.get_member_church(MEMBER_A))
				self.assertEqual(connections.get_leader_churches(LEADER_USER), ["TEST-01"])

	def test_none_and_an_empty_list_of_leader_churches_stay_apart(self):
		with use_fake_provider(leader_churches={LEADER_USER: []}):
			self.assertEqual(connections.get_leader_churches(LEADER_USER), [])
			self.assertEqual(connections.get_churches(LEADER_USER), [])
			self.assertIsNone(connections.get_leader_churches(MEMBER_B))
			self.assertEqual(len(connections.get_churches(MEMBER_B)), 2)


class TestAnotherSite(ChurchSiteTestCase):
	"""A church website: the lookups read this site's copy, and only the four job functions call it."""

	def test_the_lookups_read_this_sites_copy_and_call_nothing(self):
		frappe.db.set_single_value("Eit Settings", "contact_line", "Call 555 0100")
		lines = {"CHR-02": "Grace North · 555 0102"}
		with FakeChurchSite(churches=TWO_CHURCHES, contact_lines=lines) as church:
			self.assertEqual(
				connections.get_churches(),
				[
					{"church": church.id("CHR-01"), "title": "Grace Church", "site": church.host},
					{"church": church.id("CHR-02"), "title": "Grace North", "site": church.host},
				],
			)
			self.assertEqual(connections.get_church_title(church.id("CHR-02")), "Grace North")
			self.assertIsNone(connections.get_church_title(church.id("CHR-09")))
			self.assertEqual(connections.get_contact_line(church.id("CHR-02")), "Grace North · 555 0102")
			self.assertEqual(connections.get_contact_line(church.id("CHR-01")), "Call 555 0100")
			self.assertIsNone(connections.get_member_church(MEMBER_A))
			self.assertIsNone(connections.get_age_status(MEMBER_A))
			self.assertEqual(church.calls, [])

	def test_can_hand_over_needs_the_switch_a_connected_site_and_a_listed_church(self):
		with FakeChurchSite(churches=TWO_CHURCHES, switch_on=False) as church:
			self.assertFalse(connections.can_hand_over(church.id("CHR-01")))

			frappe.db.set_single_value("Eit Settings", "connect_people", 1)
			self.assertTrue(connections.can_hand_over(church.id("CHR-01")))
			self.assertFalse(connections.can_hand_over(church.id("CHR-09")))
			self.assertFalse(connections.can_hand_over("CHR-01"))
			self.assertFalse(connections.can_hand_over(None))

			unlist(church, "CHR-02")
			self.assertFalse(connections.can_hand_over(church.id("CHR-02")))
			self.assertEqual([row["church"] for row in connections.get_churches()], [church.id("CHR-01")])
			self.assertEqual(connections.get_church_title(church.id("CHR-02")), "Grace North")

			frappe.db.set_value(connections.SITE, church.host, "status", "Stopped by the church")
			self.assertFalse(connections.can_hand_over(church.id("CHR-01")))
			self.assertEqual(connections.get_churches(), [])
			self.assertEqual(connections.get_church_title(church.id("CHR-01")), "Grace Church")

	def test_a_reply_goes_with_the_church_id_of_the_church_website(self):
		with FakeChurchSite(churches=TWO_CHURCHES) as church:
			contact = make_contact(church.id("CHR-02"))
			record = connections.receive_contact(contact)
			self.assertEqual(record, {"doctype": CARD, "name": church.record("CONN-00001")})
			self.assertEqual(connections.receive_contact(contact), record)
			self.assertEqual(list(church.cards), ["CONN-00001"])
			self.assertEqual(church.cards["CONN-00001"]["contact"], {**contact, "church": "CHR-02"})
			self.assertEqual(church.calls, ["ibt_people.receive_contact"] * 2)
			self.assertFalse(connections.send_push(MEMBER_A, "2 replies", "Open the app", "/evangelize"))

	def test_a_refusal_gives_its_code_and_this_sites_own_text(self):
		cases = [
			({"refuse": "SiteStopped"}, connections.ChurchRefused, "SiteStopped"),
			({"accepts": False}, connections.ChurchRefused, "ConnectedSitesOff"),
			({"status": "Waiting"}, connections.ChurchRefused, "SiteWaiting"),
			({"status": "Refused"}, connections.ChurchRefused, "SiteRefused"),
			({"down": True}, connections.ChurchUnreachable, "unreachable"),
			({"refuse": "RateLimitExceededError"}, connections.ChurchUnreachable, "RateLimitExceededError"),
		]
		for state, error_class, code in cases:
			with self.subTest(code=code), FakeChurchSite() as church:
				for key, value in state.items():
					setattr(church, key, value)

				with self.assertRaises(error_class) as context:
					connections.receive_contact(make_contact(church.id("CHR-01")))

				self.assertEqual(context.exception.code, code)
				self.assertIn("Grace Church", str(context.exception))
				for text in (CHURCH_TEXT, *FRIEND_DATA):
					self.assertNotIn(text, str(context.exception))

	def test_the_daily_cap_keeps_the_reply_for_later(self):
		with FakeChurchSite(cards_per_day=1) as church:
			contact = make_contact(church.id("CHR-01"))
			record = connections.receive_contact(contact)
			# A repeat finds its card before the church website counts.
			self.assertEqual(connections.receive_contact(contact), record)
			with self.assertRaises(connections.ChurchUnreachable) as context:
				connections.receive_contact(make_contact(church.id("CHR-01")))

		self.assertEqual(context.exception.code, "DailyCapReached")

	def test_statuses_go_in_one_call_for_each_host_and_100_records(self):
		with (
			FakeChurchSite("grace.example.org") as grace,
			FakeChurchSite("hope.example.org", churches=[("CHR-01", "Hope Church")]) as hope,
		):
			for number in range(1, 151):
				add_card(grace, f"CONN-{number:05d}")

			add_card(hope, "CONN-00001", status="done")
			grace.remove("CONN-00003")
			records = [(CARD, grace.record(name)) for name in grace.cards]
			missing = grace.record("CONN-09999")
			statuses = connections.get_contact_statuses(
				[*records, (CARD, hope.record("CONN-00001")), (CARD, missing)]
			)

			self.assertEqual(grace.calls, ["ibt_people.get_contact_statuses"] * 2)
			self.assertEqual(hope.calls, ["ibt_people.get_contact_statuses"])
			self.assertEqual(len(statuses), 152)
			self.assertEqual(statuses[grace.record("CONN-00001")], "waiting")
			self.assertEqual(statuses[grace.record("CONN-00003")], "gone")
			self.assertEqual(statuses[hope.record("CONN-00001")], "done")
			self.assertEqual(statuses[missing], "gone")

	def test_a_site_problem_leaves_its_records_out_and_is_noted_on_the_site(self):
		with (
			FakeChurchSite("grace.example.org") as grace,
			FakeChurchSite("hope.example.org", churches=[("CHR-01", "Hope Church")]) as hope,
		):
			add_card(grace, "CONN-00001")
			add_card(hope, "CONN-00001")
			grace.down = True
			hope.refuse = "UnknownSite"
			pairs = [(CARD, grace.record("CONN-00001")), (CARD, hope.record("CONN-00001"))]

			self.assertEqual(connections.get_contact_statuses(pairs), {})
			self.assertEqual(frappe.db.get_value(connections.SITE, grace.host, "last_error"), "unreachable")
			self.assertEqual(frappe.db.get_value(connections.SITE, hope.host, "last_error"), "UnknownSite")

	def test_withdrawal_after_unlink_and_with_the_switches_off(self):
		with FakeChurchSite() as church:
			link = church.link(MEMBER_A)
			waiting = connections.receive_contact(make_contact(church.id("CHR-01")))["name"]
			done = connections.receive_contact(make_contact(church.id("CHR-01")))["name"]
			church.process("CONN-00002")
			link.unlink()
			church.accepts = False
			frappe.db.set_single_value("Eit Settings", "connect_people", 0)

			connections.withdraw_contact(CARD, waiting)
			connections.withdraw_contact(CARD, done)
			connections.withdraw_contact(CARD, church.record("CONN-00099"))

			self.assertEqual(church.cards["CONN-00001"]["status"], "gone")
			self.assertTrue(church.cards["CONN-00002"]["withdrawn"])
			self.assertEqual(connections.get_contact_statuses([(CARD, waiting)]), {waiting: "gone"})

	def test_a_registration_that_was_never_approved_takes_no_withdrawal(self):
		with FakeChurchSite() as church:
			church.was_approved = False
			for status, code in {
				"Waiting": "SiteWaiting",
				"Refused": "SiteRefused",
				"Stopped by the app": "SiteStopped",
			}.items():
				church.status = status
				with self.subTest(status=status), self.assertRaises(connections.ChurchRefused) as context:
					connections.withdraw_contact(CARD, church.record("CONN-00001"))

				self.assertEqual(context.exception.code, code)

	def test_a_key_that_this_site_can_no_longer_read_is_a_refusal(self):
		with FakeChurchSite() as church:
			frappe.db.delete("__Auth", {"doctype": connections.SITE, "name": church.host})
			with self.assertRaises(connections.ChurchRefused) as context:
				connections.withdraw_contact(CARD, church.record("CONN-00001"))

			self.assertEqual(context.exception.code, "SignatureRefused")
			self.assertEqual(church.calls, [])

	def test_a_withdrawal_by_reference_after_a_lost_answer_leaves_no_card(self):
		with FakeChurchSite() as church:
			contact = make_contact(church.id("CHR-01"))
			church.lose_answers = True
			with self.assertRaises(connections.ChurchUnreachable):
				connections.receive_contact(contact)

			church.lose_answers = False
			church.status = "Stopped"
			connections.withdraw_contact_by_reference(contact["church"], contact["reference"])
			connections.withdraw_contact_by_reference(contact["church"], make_contact()["reference"])

			self.assertEqual(church.cards["CONN-00001"]["status"], "gone")

	def test_failed_calls_log_no_friend_data(self):
		with FakeChurchSite() as church:
			before = frappe.db.count("Error Log")
			church.refuse = "ContactRefused"
			with self.assertRaises(connections.ChurchRefused):
				connections.receive_contact(make_contact(church.id("CHR-01")))

			church.down = True
			with self.assertRaises(connections.ChurchUnreachable):
				connections.receive_contact(make_contact(church.id("CHR-01")))

		logs = frappe.get_all("Error Log", fields=["method", "error"], order_by="creation desc", limit=2)
		self.assertEqual(frappe.db.count("Error Log"), before + 2)
		for log in logs:
			for text in (*FRIEND_DATA, CHURCH_TEXT):
				self.assertNotIn(text, log.error)

	def test_the_lookups_answer_while_the_church_website_is_down(self):
		lines = {"CHR-02": "Grace North · 555 0102"}
		with FakeChurchSite(churches=TWO_CHURCHES, contact_lines=lines) as church:
			church.link(LEADER_USER, church="CHR-02", age="adult", leader_churches=["CHR-02"])
			church.down = True

			self.assertEqual(connections.get_age_status(LEADER_USER), "adult")
			self.assertEqual(connections.get_member_church(LEADER_USER), church.id("CHR-02"))
			self.assertEqual(connections.get_leader_churches(LEADER_USER), [church.id("CHR-02")])
			self.assertEqual(len(connections.get_churches()), 2)
			self.assertEqual(connections.get_church_title(church.id("CHR-02")), "Grace North")
			self.assertEqual(connections.get_contact_line(church.id("CHR-02")), "Grace North · 555 0102")
			self.assertTrue(connections.can_hand_over(church.id("CHR-02")))
			self.assertEqual(church.calls, [])

	def test_an_unlisted_church_takes_no_reply_and_keeps_its_title_and_line(self):
		lines = {"CHR-02": "Grace North · 555 0102"}
		with FakeChurchSite(churches=TWO_CHURCHES, contact_lines=lines) as church:
			unlist(church, "CHR-02")
			with self.assertRaises(connections.ChurchRefused) as context:
				connections.receive_contact(make_contact(church.id("CHR-02")))

			self.assertEqual(context.exception.code, "not_connected")
			self.assertEqual(church.calls, [])
			self.assertEqual(connections.get_church_title(church.id("CHR-02")), "Grace North")
			self.assertEqual(connections.get_contact_line(church.id("CHR-02")), "Grace North · 555 0102")

	def test_a_stopped_site_takes_no_reply_but_still_takes_withdrawals_and_status_checks(self):
		cases = [
			("Stopped here", "status", "Stopped by the app"),
			("Stopped by the church", "status", "Stopped"),
			("Stopped by the church", "accepts", False),
		]
		for site_status, field, value in cases:
			with self.subTest(site_status=site_status, field=field), FakeChurchSite() as church:
				sent = connections.receive_contact(make_contact(church.id("CHR-01")))["name"]
				lost = make_contact(church.id("CHR-01"))
				church.lose_answers = True
				with self.assertRaises(connections.ChurchUnreachable):
					connections.receive_contact(lost)

				church.lose_answers = False
				setattr(church, field, value)
				frappe.db.set_value(connections.SITE, church.host, "status", site_status)
				church.calls.clear()
				with self.assertRaises(connections.ChurchRefused) as context:
					connections.receive_contact(make_contact(church.id("CHR-01")))

				self.assertEqual(context.exception.code, "not_connected")
				frappe.db.set_single_value("Eit Settings", "connect_people", 0)
				self.assertEqual(connections.get_contact_statuses([(CARD, sent)]), {sent: "waiting"})
				connections.withdraw_contact(CARD, sent)
				connections.withdraw_contact_by_reference(lost["church"], lost["reference"])

				self.assertEqual([card["status"] for card in church.cards.values()], ["gone", "gone"])
				self.assertEqual(
					church.calls,
					[
						"ibt_people.get_contact_statuses",
						"ibt_people.withdraw_contact",
						"ibt_people.withdraw_contact",
					],
				)

	def test_a_host_that_lost_an_answer_is_skipped_for_the_rest_of_the_job(self):
		with FakeChurchSite() as church:
			contact = make_contact(church.id("CHR-01"))
			church.lose_answers = True
			with self.assertRaises(connections.ChurchUnreachable):
				connections.receive_contact(contact)

			self.assertEqual(connections.get_contact_statuses([(CARD, church.record("CONN-00001"))]), {})
			with self.assertRaises(connections.ChurchUnreachable) as context:
				connections.withdraw_contact_by_reference(contact["church"], contact["reference"])

			self.assertEqual(context.exception.code, "unreachable")
			self.assertEqual(church.calls, ["ibt_people.receive_contact"])
			self.assertEqual(frappe.db.get_value(connections.SITE, church.host, "last_error"), "unreachable")

	def test_an_error_answer_with_friend_data_gives_only_a_code_and_this_sites_text(self):
		cases = {
			"SiteStopped": "SiteStopped",
			FRIEND_DATA[2]: "interface",
			f"Contact {FRIEND_TEXT}": "interface",
		}
		for exc_type, code in cases.items():
			with (
				self.subTest(code=code),
				FakeChurchSite() as church,
				patch.object(fake_church_site, "get_error_body", get_error_body_with_friend_data),
			):
				church.refuse = exc_type
				before = frappe.db.count("Error Log")
				with self.assertRaises(connections.ChurchRefused) as context:
					connections.receive_contact(make_contact(church.id("CHR-01")))

				self.assertEqual(context.exception.code, code)
				self.assertEqual(frappe.db.count("Error Log"), before + 1)
				[log] = frappe.get_all(
					"Error Log", fields=["method", "error"], order_by="creation desc", limit=1
				)
				texts = (
					str(context.exception),
					str(context.exception.__cause__),
					frappe.as_json(frappe.local.message_log),
					log.method,
					log.error,
				)
				for text in texts:
					for value in FRIEND_DATA:
						self.assertNotIn(value, text)

	def test_the_messages_of_a_good_answer_are_dropped(self):
		with FakeChurchSite() as church:
			send = web.send

			def send_with_messages(*args):
				status, answer = send(*args)
				return status, {
					**answer,
					"_server_messages": json.dumps([json.dumps({"message": FRIEND_TEXT})]),
				}

			with patch.object(web, "send", send_with_messages):
				record = connections.receive_contact(make_contact(church.id("CHR-01")))

			self.assertEqual(record, {"doctype": CARD, "name": church.record("CONN-00001")})
			for value in FRIEND_DATA:
				self.assertNotIn(value, frappe.as_json(frappe.local.message_log))

	def test_a_record_with_markup_or_another_host_in_its_name_is_refused(self):
		answers = [
			{"doctype": CARD, "name": "<img src=x onerror=alert(1)>"},
			{"doctype": "<b>Card</b>", "name": "CONN-00001"},
			{"doctype": CARD, "name": "other.example.org/CONN-00001"},
			{"doctype": CARD, "name": "C" * 40},
			{"doctype": "", "name": "CONN-00001"},
			["CONN-00001"],
		]
		for answer in answers:
			with self.subTest(answer=answer), FakeChurchSite() as church:
				church.receive_contact = lambda data, answer=answer: answer
				before = frappe.db.count("Error Log")
				with self.assertRaises(connections.ChurchRefused) as context:
					connections.receive_contact(make_contact(church.id("CHR-01")))

				self.assertEqual(context.exception.code, "answer")
				self.assertEqual(frappe.db.count("Error Log"), before + 1)

	def test_a_status_problem_is_noted_on_the_site_and_logged_once(self):
		markup = {"statuses": {"CONN-00001": "<b>done</b>"}}
		cases = {
			"unreachable": ("down", True),
			"SiteStopped": ("refuse", "SiteStopped"),
			"answer": ("get_contact_statuses", lambda data: markup),
		}
		for code, (field, value) in cases.items():
			with self.subTest(code=code), FakeChurchSite() as church:
				add_card(church, "CONN-00001")
				setattr(church, field, value)
				before = frappe.db.count("Error Log")

				self.assertEqual(connections.get_contact_statuses([(CARD, church.record("CONN-00001"))]), {})
				self.assertEqual(frappe.db.get_value(connections.SITE, church.host, "last_error"), code)
				self.assertEqual(frappe.db.count("Error Log"), before + 1)

	def test_statuses_of_records_that_were_not_asked_are_left_out(self):
		with FakeChurchSite() as church:
			church.get_contact_statuses = lambda data: {
				"statuses": {"CONN-00001": "done", "CONN-00002": "done"}
			}
			record = church.record("CONN-00001")
			self.assertEqual(connections.get_contact_statuses([(CARD, record)]), {record: "done"})

	def test_a_reply_with_letters_outside_ascii_goes_as_it_was_signed(self):
		with FakeChurchSite() as church:
			contact = make_contact(church.id("CHR-01"), first_name="Zoë", message="Молитесь → 감사합니다")
			record = connections.receive_contact(contact)

			self.assertEqual(record["name"], church.record("CONN-00001"))
			self.assertEqual(church.cards["CONN-00001"]["contact"]["first_name"], "Zoë")
			self.assertEqual(church.cards["CONN-00001"]["contact"]["message"], "Молитесь → 감사합니다")


class TestContactCheck(ChurchSiteTestCase):
	def test_a_valid_contact_passes(self):
		connections.check_contact(make_contact())
		connections.check_contact(
			make_contact(
				"grace.example.org/CHR-01",
				last_name=None,
				email="",
				phone=None,
				address="1 Test Street",
				wants=[],
				consent_method=None,
				consented_at=None,
				is_adult=1,
			)
		)

	def test_each_refusal_names_the_field_and_never_the_value(self):
		cases = {
			"phone": {"phone": "1" * 21},
			"email": {"email": "theophilus.testwell@example.com, anna.testwell@example.com"},
			"last_name": {"first_name": "Theophilus" * 10, "last_name": "Testwell" * 5},
			"first_name": {"first_name": ""},
			"reference": {"reference": "a-reference-that-is-not-a-uuid"},
			"source_app": {"source_app": None},
			"wants": {"wants": ["money"]},
			"church_news": {"church_news": 1},
			"consent_method": {"consent_method": "By letter"},
			"consented_at": {"consented_at": "monday"},
			"is_adult": {"is_adult": False},
			"nickname": {"nickname": "Theo"},
		}
		for field, values in cases.items():
			with self.subTest(field=field), self.assertRaises(connections.ChurchRefused) as context:
				connections.check_contact(make_contact(**values))

			self.assertEqual(context.exception.code, "contact")
			self.assertTrue(str(context.exception).endswith(f"Check this field: {field}."))
			for value in values.values():
				if isinstance(value, str) and value:
					self.assertNotIn(value, str(context.exception))

	def test_the_time_of_the_consent_is_an_iso_date_and_time(self):
		for value in (
			None,
			"",
			"2026-12-20 10:00:00",
			"2026-12-20T10:00:00.123456",
			"2026-12-20T10:00:00+02:00",
		):
			with self.subTest(value=value):
				connections.check_contact(make_contact(consented_at=value))

		for value in (
			"1",
			"monday",
			"20-12-2026",
			"2026-12-20T10:00:00+25:00",
			"0001-01-01T00:00:00+14:00",
			5,
		):
			with self.subTest(value=value), self.assertRaises(connections.ChurchRefused):
				connections.check_contact(make_contact(consented_at=value))

	def test_the_check_runs_before_any_call_on_both_paths(self):
		frappe.db.set_single_value("Eit Settings", "connect_people", 1)
		with use_fake_provider() as provider, self.assertRaises(connections.ChurchRefused):
			connections.receive_contact(make_contact("TEST-01", phone="1" * 21))

		self.assertEqual(provider.CARDS, {})
		with FakeChurchSite() as church:
			with self.assertRaises(connections.ChurchRefused):
				connections.receive_contact(make_contact(church.id("CHR-01"), is_adult=False))

			self.assertEqual(church.calls, [])

	def test_a_reference_must_be_a_uuid_in_its_usual_form(self):
		reference = str(uuid.uuid4())
		connections.check_contact(make_contact(reference=reference.upper()))

		digits = reference.replace("-", "")
		moved_hyphens = "-".join((digits[:4], digits[4:8], digits[8:12], digits[12:16], digits[16:]))
		for value in (f"urn:{digits}", moved_hyphens):
			with self.subTest(reference=value), self.assertRaises(connections.ChurchRefused) as context:
				connections.check_contact(make_contact(reference=value))

			self.assertTrue(str(context.exception).endswith("Check this field: reference."))

	def test_a_contact_that_is_not_a_dict_is_refused(self):
		for contact in (None, [FRIEND_DATA[2]], FRIEND_DATA[2]):
			with self.subTest(contact=contact), self.assertRaises(connections.ChurchRefused) as context:
				connections.check_contact(contact)

			self.assertEqual(context.exception.code, "contact")
			self.assertNotIn(FRIEND_DATA[2], str(context.exception))


class TestAge(ChurchSiteTestCase):
	"""The age is a safety rule (O8): the provider, else the Linked church website, then the Start answer."""

	def test_the_order_of_the_answers(self):
		member.set_age_answer(MEMBER_A, False)
		with FakeChurchSite() as church:
			link = church.link(MEMBER_A, age="adult")
			self.assertEqual(connections.get_age_status(MEMBER_A), "adult")

			with use_fake_provider(ages={MEMBER_A: "minor"}):
				self.assertEqual(connections.get_age_status(MEMBER_A), "minor")

			frappe.db.set_value(connections.LINK, link.name, "age_status", None)
			self.assertEqual(connections.get_age_status(MEMBER_A), "minor")

			frappe.db.set_value(connections.LINK, link.name, {"age_status": "adult", "status": "Waiting"})
			self.assertEqual(connections.get_age_status(MEMBER_A), "minor")

		member.set_value(MEMBER_A, member.AGE, None)
		self.assertIsNone(connections.get_age_status(MEMBER_A))

	def test_minor_stays_after_the_link_ends(self):
		member.set_age_answer(MEMBER_A, True)
		with FakeChurchSite() as church:
			link = church.link(MEMBER_A, age="minor")
			self.assertEqual(connections.get_age_status(MEMBER_A), "minor")
			link.unlink()

			self.assertEqual(frappe.db.get_value(connections.LINK, link.name, "status"), "Unlinking")
			self.assertEqual(member.get_age_answer(MEMBER_A), "minor")
			self.assertEqual(connections.get_age_status(MEMBER_A), "minor")

	def test_an_adult_link_that_ends_leaves_the_start_answer(self):
		with FakeChurchSite() as church:
			church.link(MEMBER_A, age="adult").unlink()
			self.assertIsNone(member.get_age_answer(MEMBER_A))
			self.assertIsNone(connections.get_age_status(MEMBER_A))

	def test_minor_stays_when_the_church_website_or_the_link_is_deleted(self):
		member.set_age_answer(MEMBER_A, True)
		member.set_age_answer(MEMBER_B, True)
		with FakeChurchSite() as church:
			church.link(MEMBER_A, age="minor")
			frappe.delete_doc(connections.SITE, church.host)

		self.assertEqual(connections.get_age_status(MEMBER_A), "minor")
		with FakeChurchSite() as church:
			link = church.link(MEMBER_B, age="minor")
			frappe.delete_doc(connections.LINK, link.name)
			self.assertEqual(connections.get_age_status(MEMBER_B), "minor")

	def test_a_deleted_user_gets_no_new_age_answer(self):
		user = make_user(DELETED_MEMBER, "Dorothea")
		with FakeChurchSite() as removed, FakeChurchSite("hope.example.org") as hope:
			removed.link(user, age="minor").unlink()
			hope.link(user, age="minor")
			member.set_value(user, member.AGE, None)
			frappe.db.set_value(connections.SITE, removed.host, "status", connections.REMOVED_BY_THE_CHURCH)
			frappe.db.set_value(connections.SITE, hope.host, "status", connections.REMOVED_BY_THE_CHURCH)
			forget_user(frappe.get_doc("User", user))

			self.assertFalse(frappe.db.exists(connections.LINK, {"site": ("in", (removed.host, hope.host))}))
			self.assertIsNone(member.get_age_answer(user))


class TestLeaderChurches(ChurchSiteTestCase):
	def test_a_system_manager_sees_every_church(self):
		with FakeChurchSite(churches=TWO_CHURCHES):
			self.assertIsNone(connections.get_leader_churches(SYSTEM_MANAGER_USER))
			self.assertEqual(len(connections.get_churches(SYSTEM_MANAGER_USER)), 2)

	def test_a_site_with_one_church_shows_it_to_every_leader(self):
		with FakeChurchSite():
			self.assertIsNone(connections.get_leader_churches(LEADER_USER))
			self.assertEqual(len(connections.get_churches(LEADER_USER)), 1)

	def test_with_several_churches_a_leader_sees_the_churches_that_the_church_website_confirmed(self):
		with FakeChurchSite(churches=TWO_CHURCHES) as church:
			self.assertEqual(connections.get_leader_churches(LEADER_USER), [])
			self.assertEqual(connections.get_churches(LEADER_USER), [])

			church.link(LEADER_USER, church="CHR-02", leader_churches=["CHR-02"])
			self.assertEqual(connections.get_leader_churches(LEADER_USER), [church.id("CHR-02")])
			self.assertEqual(
				connections.get_churches(LEADER_USER),
				[{"church": church.id("CHR-02"), "title": "Grace North", "site": church.host}],
			)

	def test_a_stopped_site_still_counts_and_keeps_its_titles(self):
		with (
			FakeChurchSite("grace.example.org") as grace,
			FakeChurchSite("hope.example.org", churches=[("CHR-01", "Hope Church")]) as hope,
		):
			hope.link(LEADER_USER, church="CHR-01", leader_churches=["CHR-01"])
			grace.status = "Stopped"
			church_sites.refresh()

			self.assertEqual(
				frappe.db.get_value(connections.SITE, grace.host, "status"), "Stopped by the church"
			)
			self.assertEqual(connections.get_leader_churches(LEADER_USER), [hope.id("CHR-01")])
			self.assertEqual(connections.get_church_title(grace.id("CHR-01")), "Grace Church")
			self.assertEqual(
				connections.get_churches(),
				[{"church": hope.id("CHR-01"), "title": "Hope Church", "site": hope.host}],
			)


class TestSiteChurch(ChurchSiteTestCase):
	"""A leader sets the church of this site once; only a System Manager changes it (D12)."""

	def test_a_leader_sets_it_once_and_a_system_manager_changes_it(self):
		with FakeChurchSite(churches=TWO_CHURCHES) as church:
			with self.set_user(LEADER_USER):
				save_site_church(church.id("CHR-01"))
				for value in (church.id("CHR-02"), None):
					with self.subTest(value=value), self.assertRaises(frappe.PermissionError):
						save_site_church(value)

			self.assertEqual(connections.get_member_church(None), church.id("CHR-01"))
			with self.set_user(SYSTEM_MANAGER_USER):
				save_site_church(church.id("CHR-02"))
				self.assertEqual(connections.get_member_church(None), church.id("CHR-02"))
				save_site_church(None)

			self.assertIsNone(connections.get_member_church(None))

	def test_only_a_listed_church_of_a_connected_site(self):
		with FakeChurchSite(churches=TWO_CHURCHES) as church:
			unlist(church, "CHR-02")
			for value in ("unknown.example.org/CHR-01", church.id("CHR-09"), church.id("CHR-02"), "CHR-01"):
				with self.subTest(value=value), self.assertRaises(frappe.ValidationError):
					save_site_church(value)

			frappe.db.set_value(connections.SITE, church.host, "status", "Waiting")
			with self.assertRaises(frappe.ValidationError):
				save_site_church(church.id("CHR-01"))

	def test_a_member_cannot_set_it(self):
		with FakeChurchSite() as church, self.set_user(MEMBER_A), self.assertRaises(frappe.PermissionError):
			save_site_church(church.id("CHR-01"))

	def test_a_rest_write_by_a_leader_sets_it_once(self):
		with FakeChurchSite(churches=TWO_CHURCHES) as church:
			with self.set_user(LEADER_USER):
				frappe.client.set_value("Eit Settings", "Eit Settings", "site_church", church.id("CHR-01"))
				for value in (church.id("CHR-02"), ""):
					with self.subTest(value=value), self.assertRaises(frappe.PermissionError):
						frappe.client.set_value("Eit Settings", "Eit Settings", "site_church", value)

			self.assertEqual(connections.get_site_church(), church.id("CHR-01"))

	def test_other_settings_still_save_while_the_site_of_the_site_church_is_stopped(self):
		with FakeChurchSite() as church:
			with self.set_user(LEADER_USER):
				save_site_church(church.id("CHR-01"))

			frappe.db.set_value(connections.SITE, church.host, "status", "Stopped by the church")
			with self.set_user(LEADER_USER):
				settings = frappe.get_doc("Eit Settings")
				settings.contact_line = "Call 555 0100"
				settings.save()

			self.assertEqual(connections.get_site_church(), church.id("CHR-01"))

	def test_members_with_no_link_or_no_church_belong_to_the_site_church(self):
		with FakeChurchSite(churches=TWO_CHURCHES) as church:
			save_site_church(church.id("CHR-01"))
			church.link(MEMBER_A, church=None)
			church.link(MEMBER_B, church="CHR-02")
			self.assertEqual(connections.get_member_church(MEMBER_A), church.id("CHR-01"))
			self.assertEqual(connections.get_member_church(MEMBER_B), church.id("CHR-02"))
			self.assertEqual(connections.get_member_church(LEADER_USER), church.id("CHR-01"))


class TestBootAndSwitch(ChurchSiteTestCase):
	def test_a_member_sees_the_site_church_and_their_own_link(self):
		with FakeChurchSite(churches=TWO_CHURCHES) as church:
			save_site_church(church.id("CHR-01"))
			church.link(MEMBER_A, church="CHR-02")
			with self.set_user(MEMBER_A):
				people = connections.get_connection_states()["people"]

		self.assertFalse(people["available"])
		self.assertFalse(people["connected"])
		self.assertTrue(people["switch_on"])
		self.assertTrue(people["other_sites"])
		self.assertEqual(
			people["site_church"],
			{"church": church.id("CHR-01"), "title": "Grace Church", "host": church.host},
		)
		self.assertEqual(
			people["church_link"],
			{
				"host": church.host,
				"site_title": "Grace Church",
				"church": church.id("CHR-02"),
				"church_title": "Grace North",
				"status": "Linked",
			},
		)
		self.assertEqual(people["sites"], [])

	def test_a_leader_sees_every_church_website_and_the_boot_holds_no_secret(self):
		with FakeChurchSite(churches=TWO_CHURCHES) as church:
			link = church.link(LEADER_USER, church="CHR-02")
			unlist(church, "CHR-02")
			frappe.db.set_value(connections.SITE, church.host, "last_error", "unreachable")
			with self.set_user(LEADER_USER):
				states = connections.get_connection_states()

		[site] = states["people"]["sites"]
		self.assertIsInstance(site.pop("checked_at"), str)
		self.assertEqual(
			site,
			{
				"host": church.host,
				"title": "Grace Church",
				"status": "Connected",
				"churches": [{"church": church.id("CHR-01"), "title": "Grace Church"}],
				"last_error": "unreachable",
			},
		)
		text = frappe.as_json(states)
		for secret in (church.key, church.site_id, link.member_key):
			self.assertNotIn(secret, text)

	def test_a_church_website_makes_the_people_switch_available(self):
		with FakeChurchSite(switch_on=False) as church:
			bootinfo = frappe._dict()
			connections.extend_bootinfo(bootinfo)
			self.assertIs(bootinfo.evangelizeit_connections["people"], True)

			with self.set_user(LEADER_USER):
				states = set_connection("people", True)

			self.assertTrue(states["people"]["switch_on"])
			self.assertFalse(states["people"]["connected"])
			self.assertTrue(connections.can_hand_over(church.id("CHR-01")))


class TestFakes(ChurchSiteTestCase):
	def test_use_fake_provider_restores_the_hooks(self):
		before = frappe.get_hooks("ibt_people_provider")
		with use_fake_provider(ages={MEMBER_A: "minor"}) as provider:
			self.assertEqual(frappe.get_hooks("ibt_people_provider"), [fake_people_provider.__name__])
			self.assertIs(connections.get_people_provider(), provider)
			self.assertIn("--test-palette", connections.get_palette_style())

		self.assertEqual(frappe.get_hooks("ibt_people_provider"), before)
		self.assertIsNone(connections.get_people_provider())
		with self.assertRaises(ZeroDivisionError), use_fake_provider():
			1 / 0

		self.assertEqual(frappe.get_hooks("ibt_people_provider"), before)

	def test_reset_clears_all_state(self):
		with use_fake_provider(refuse="No", churches=[]) as provider:
			provider.PUSHES.append((MEMBER_A, "Title", "Body", "/evangelize"))

		fake_people_provider.reset()
		self.assertIsNone(fake_people_provider.REFUSE)
		self.assertEqual(fake_people_provider.PUSHES, [])
		self.assertEqual(len(fake_people_provider.CHURCHES), 2)

	def test_the_fake_church_site_refuses_a_wrong_signature(self):
		path = "/api/method/ibt_people.get_contact_statuses"
		body = b'{"names":["CONN-00001"]}'
		with FakeChurchSite() as church:
			cases = {
				"wrong key": (sign(church.site_id, "another-key", path, body), body, 401, "SignatureRefused"),
				"old time": (
					sign(church.site_id, church.key, path, body, -301),
					body,
					401,
					"SignatureRefused",
				),
				"other body": (
					sign(church.site_id, church.key, path, body),
					b'{"names":[]}',
					401,
					"SignatureRefused",
				),
				"unknown site": (sign("unknown", church.key, path, body), body, 401, "UnknownSite"),
			}
			for case, (headers, sent_body, status, exc_type) in cases.items():
				with self.subTest(case=case):
					answer = web.send(church.host, "POST", path, sent_body, headers)
					self.assertEqual((answer[0], answer[1]["exc_type"]), (status, exc_type))

			headers = sign(church.site_id, church.key, path, body)
			self.assertEqual(
				web.send(church.host, "POST", path, body, headers),
				(200, {"message": {"statuses": {"CONN-00001": "gone"}}}),
			)
			self.assertEqual(
				web.send(church.host, "POST", path, body, headers)[1]["exc_type"], "SignatureRefused"
			)

			set_encrypted_password(connections.SITE, church.host, "another-key", "site_key")
			with self.assertRaises(connections.ChurchRefused) as context:
				connections.withdraw_contact(CARD, church.record("CONN-00001"))

			self.assertEqual(context.exception.code, "SignatureRefused")

	def test_the_fake_church_site_refuses_each_other_wrong_signature(self):
		path = "/api/method/ibt_people.get_contact_statuses"
		body = b'{"names":["CONN-00001"]}'
		with FakeChurchSite() as church:
			good = sign(church.site_id, church.key, path, body)
			signed_as_get = client.sign(church.site_id, church.key, "GET", path, "", body)
			hex_signature = good["X-Ibt-Signature"].removeprefix("v1=")
			cases = {
				"another path": (
					path,
					sign(church.site_id, church.key, path.replace("statuses", "status"), body),
				),
				"another method": (path, {**good, **signed_as_get}),
				"an added query": (f"{path}?names=CONN-00002", good),
				"a time in the future": (path, sign(church.site_id, church.key, path, body, 301)),
				"a short nonce": (path, {**good, "X-Ibt-Nonce": "short"}),
				"no signature": (
					path,
					{key: value for key, value in good.items() if key != "X-Ibt-Signature"},
				),
				"upper case": (path, {**good, "X-Ibt-Signature": f"v1={hex_signature.upper()}"}),
			}
			for case, (sent_path, headers) in cases.items():
				with self.subTest(case=case):
					status, answer = web.send(church.host, "POST", sent_path, body, headers)
					self.assertEqual((status, answer["exc_type"]), (401, "SignatureRefused"))

			self.assertEqual(web.send(church.host, "POST", path, body, good)[0], 200)

	def test_the_fakes_clean_up_after_an_exception(self):
		send, resolve = web.send, web.resolve
		hooks = frappe.get_hooks("ibt_people_provider")
		with self.assertRaises(ZeroDivisionError), FakeChurchSite() as church, use_fake_provider():
			church.link(MEMBER_A)
			1 / 0

		self.assertEqual((web.send, web.resolve), (send, resolve))
		self.assertEqual(frappe.get_hooks("ibt_people_provider"), hooks)
		self.assertFalse(frappe.db.exists(connections.SITE, church.host))
		self.assertFalse(frappe.db.exists(connections.LINK, {"site": church.host}))
		self.assertFalse(frappe.db.get_single_value("Eit Settings", "connect_people"))

	def test_the_fake_church_site_cleans_up_after_the_block(self):
		send, resolve = web.send, web.resolve
		with FakeChurchSite() as church:
			church.link(MEMBER_A)
			save_site_church(church.id("CHR-01"))
			self.assertTrue(frappe.db.get_single_value("Eit Settings", "connect_people"))
			self.assertEqual(web.resolve(church.host), "203.0.113.7")

		self.assertFalse(frappe.db.exists(connections.SITE, church.host))
		self.assertFalse(frappe.db.exists(connections.LINK, {"site": church.host}))
		self.assertFalse(frappe.db.get_single_value("Eit Settings", "connect_people"))
		self.assertIsNone(connections.get_member_church(None))
		self.assertEqual((web.send, web.resolve), (send, resolve))


class TestAddressCheck(IntegrationTestCase):
	def test_an_ipv4_address_in_a_short_form_is_refused(self):
		for address in ("127.1", "10.1", "0x7f.0.0.1", "0177.0.0.1", "https://127.0.1/"):
			with self.subTest(address=address), self.assertRaises(frappe.ValidationError):
				web.check_address(address)

		self.assertEqual(web.check_address("203.0.113.7.nip.example.org"), "203.0.113.7.nip.example.org")


class TestChurchPaths(IntegrationTestCase):
	"""The example of connections_api.md 7, as it is written there (setUpClass adds the test users)."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_test_users()

	def test_same_site(self):
		with use_fake_provider(ages={MEMBER_A: "minor"}, member_churches={MEMBER_A: "TEST-01"}):
			self.assertEqual(connections.get_age_status(MEMBER_A), "minor")
			self.assertEqual(connections.get_member_church(MEMBER_A), "TEST-01")

	def test_another_site(self):
		self.enterContext(self.patch_hooks(NO_PROVIDER))

		with FakeChurchSite(churches=[("CHR-01", "Grace Church"), ("CHR-02", "Grace North")]) as church:
			church.link(MEMBER_A, church="CHR-02", age="adult", leader_churches=["CHR-02"])
			self.assertEqual(connections.get_member_church(MEMBER_A), church.id("CHR-02"))

			record = connections.receive_contact(make_contact(church.id("CHR-02")))
			self.assertEqual(record, {"doctype": "Cit Connection Card", "name": church.record("CONN-00001")})

			church.process("CONN-00001")
			pairs = [(record["doctype"], record["name"])]
			self.assertEqual(connections.get_contact_statuses(pairs), {record["name"]: "done"})

			church.down = True
			self.assertEqual(connections.get_contact_statuses(pairs), {})

	def test_withdrawal_after_a_lost_answer(self):
		with FakeChurchSite() as church:
			contact = make_contact(church.id("CHR-01"))
			church.lose_answers = True
			with self.assertRaises(connections.ChurchUnreachable):
				connections.receive_contact(contact)

			church.lose_answers = False
			connections.withdraw_contact_by_reference(contact["church"], contact["reference"])
			self.assertEqual(church.cards["CONN-00001"]["status"], "gone")


def save_site_church(church: str | None) -> None:
	"""Save the site church as a REST write does: Frappe applies every field that it gets, read only or not."""
	settings = frappe.get_doc("Eit Settings")
	settings.update({"site_church": church})
	settings.save()


def unlist(church: FakeChurchSite, church_id: str) -> None:
	"""As the hourly job keeps a church that the church website no longer lists."""
	frappe.db.set_value(
		connections.SITE_CHURCH, {"parent": church.host, "church_id": church_id}, "is_listed", 0
	)


def add_card(church: FakeChurchSite, name: str, status: str = "waiting") -> None:
	church.cards[name] = {"contact": {}, "reference": name, "status": status, "withdrawn": False}


def sign(site_id: str, key: str, path: str, body: bytes, seconds: int = 0) -> dict:
	"""The headers of a signed POST, as the client sends them."""
	headers = client.sign(site_id, key, "POST", path, "", body, now=int(time.time()) + seconds)
	return {**headers, "Accept": "application/json", "Content-Type": "application/octet-stream"}


def get_error_body_with_friend_data(exc_type: str) -> dict:
	"""An error answer of a church website whose texts hold the values of a contact."""
	return {
		"exc_type": exc_type,
		"exception": f"frappe.exceptions.ValidationError: {FRIEND_TEXT}",
		"exc": json.dumps([f"Traceback: {FRIEND_TEXT}"]),
		"_server_messages": json.dumps([json.dumps({"message": FRIEND_TEXT})]),
	}
