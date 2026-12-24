# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Connecting a church website: the sign-in with PKCE and the endpoints of the app."""

from contextlib import suppress
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import frappe
from frappe.utils import add_to_date, now_datetime, set_request

from evangelizeit import connections
from evangelizeit.api import church_sites as api
from evangelizeit.church_sites import client, errors, sign_in, web
from evangelizeit.tests.fake_church_site import CHURCH_TEXT, FakeChurchSite, remove_site
from evangelizeit.tests.fake_people import use_fake_people
from evangelizeit.tests.test_church_sites import TWO_CHURCHES, ChurchSiteTestCase
from evangelizeit.tests.users import LEADER_USER, MEMBER_A, MEMBER_B, SYSTEM_MANAGER_USER
from evangelizeit.www import evangelize

EXPIRED = "This sign-in has expired. Please try again."


def get_site(church: FakeChurchSite):
	return frappe.get_doc(connections.SITE, church.host)


def get_link(user: str):
	name = frappe.db.get_value(connections.LINK, {"user": user, "status": ("in", ("Waiting", "Linked"))})
	return frappe.get_doc(connections.LINK, name) if name else None


class SignInTestCase(ChurchSiteTestCase):
	def enter_new_church(self, **values) -> FakeChurchSite:
		"""A church website that this site does not know yet, with the switch off."""
		church = self.enterContext(FakeChurchSite(switch_on=False, **values))
		remove_site(church.host)
		return church

	def turn_on(self) -> None:
		frappe.db.set_single_value("Eit Settings", "connect_church_sites", 1)

	def sign_in(self, church: FakeChurchSite, user: str, for_site: bool = False, **values) -> dict:
		"""The whole way through the endpoints, with Allow on the church website."""
		with self.set_user(user):
			url = api.start_connect(church.host, for_site)["url"]
			return api.finish_connect(**church.allow(url, **values))

	def assert_refused(self, text: str, action, *args) -> None:
		with self.assertRaises(frappe.ValidationError) as context:
			action(*args)

		self.assertEqual(str(context.exception), text)


class TestStart(SignInTestCase):
	def test_it_registers_once_and_asks_with_pkce(self):
		church = self.enter_new_church()
		with self.set_user(LEADER_USER):
			url = api.start_connect(church.host, True)["url"]

		site = get_site(church)
		self.assertEqual((site.status, site.title), ("Registered", "Grace Church"))
		self.assertEqual((site.url, site.requested_by), (f"https://{church.host}", LEADER_USER))
		self.assertEqual((site.site_id, site.get_password("site_key")), (church.site_id, church.key))

		parts = urlsplit(url)
		query = {key: values[0] for key, values in parse_qs(parts.query).items()}
		state = frappe.cache.get_value(sign_in.STATE_KEY.format(query["state"]), expires=True)
		self.assertEqual(parts.netloc, church.host)
		self.assertEqual(query["scope"], "ibt.member ibt.church")
		self.assertTrue(query["redirect_uri"].endswith("/evangelize/church-connected"))
		self.assertEqual(query["code_challenge"], sign_in.get_challenge(state["verifier"]))
		self.assertEqual((state["user"], state["host"]), (LEADER_USER, church.host))
		self.assertLessEqual(
			frappe.cache.ttl(frappe.cache.make_key(sign_in.STATE_KEY.format(query["state"]))), 600
		)
		for secret in (state["verifier"], state["member_key"], church.key):
			self.assertNotIn(secret, url)

		with self.set_user(LEADER_USER):
			api.start_connect(church.host, True)

		self.assertEqual(church.calls, ["ibt_people.register_site"])

	def test_the_challenge_of_rfc_7636(self):
		self.assertEqual(
			sign_in.get_challenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"),
			"E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM",
		)

	def test_who_can_start(self):
		church = self.enterContext(FakeChurchSite(switch_on=False))
		with self.set_user(MEMBER_A):
			self.assertRaises(frappe.PermissionError, api.start_connect, church.host, True)
			self.assertRaises(frappe.PermissionError, api.start_connect, church.host)
			self.turn_on()
			self.assertIn("scope=ibt.member&", api.start_connect(church.host)["url"])

	def test_a_member_connects_only_to_a_website_that_a_leader_connected(self):
		"""The replies of the member's link go there, so nobody can name a website of their own."""
		church = self.enter_new_church()
		self.turn_on()
		with self.set_user(MEMBER_A):
			for action in (api.find_church_site, api.start_connect):
				with self.assertRaises(frappe.PermissionError) as context:
					action(church.host)

				text = f"A leader has to connect {church.host} to this site first."
				self.assertEqual(str(context.exception), text)

		self.assertEqual(church.calls, [])
		self.assertFalse(frappe.db.exists(connections.SITE, church.host))

		# The leader began, and never came back.
		with self.set_user(LEADER_USER):
			api.start_connect(church.host, True)

		with self.set_user(MEMBER_A):
			self.assertRaises(frappe.PermissionError, api.start_connect, church.host)

		self.sign_in(church, LEADER_USER, True)
		self.assertEqual(get_site(church).status, "Waiting")
		self.assertEqual(self.sign_in(church, MEMBER_A)["people"]["church_link"]["status"], "Waiting")

	def test_with_a_site_church_a_member_connects_only_there(self):
		church = self.enterContext(FakeChurchSite())
		frappe.db.set_single_value("Eit Settings", "site_church", church.id("CHR-01"))
		with self.set_user(MEMBER_A):
			self.assertRaises(frappe.PermissionError, api.find_church_site, "other.example.org")
			self.assertRaises(frappe.PermissionError, api.start_connect, "other.example.org")
			self.assertIn(church.host, api.start_connect(church.host)["url"])

	def test_no_church_website_while_an_app_on_this_site_is_connected(self):
		church = self.enterContext(FakeChurchSite())
		with use_fake_people(connect=True), self.set_user(LEADER_USER):
			for action in (api.find_church_site, api.start_connect):
				self.assert_refused(
					"This site is connected to Fake Church App already, so it needs no church website.",
					action,
					church.host,
				)

		self.assertEqual(church.calls, [])

	def test_an_app_on_this_site_with_no_yes_stops_no_church_website(self):
		"""The sign-in is a yes to church websites, and not to that app."""
		church = self.enter_new_church()
		with use_fake_people():
			people = self.sign_in(church, LEADER_USER, True, is_approver=True)["people"]
			self.assertEqual((people["available"], people["connected"]), (True, False))
			self.assertEqual((people["switch_on"], people["other_sites"]), (True, True))
			self.assertEqual(connections.get_recipient(church.id("CHR-01")), church.host)

	def test_a_site_that_refused_or_was_stopped_here(self):
		church = self.enterContext(FakeChurchSite())
		site = get_site(church)
		site.db_set("status", "Not approved")
		with self.set_user(LEADER_USER):
			self.assert_refused(
				"Grace Church did not approve this site.", api.start_connect, church.host, True
			)

		site.db_set("status", "Stopped here")
		with self.set_user(MEMBER_A):
			self.assert_refused(
				"This site stopped the connection to Grace Church. Ask a leader.",
				api.start_connect,
				church.host,
			)

		with self.set_user(LEADER_USER):
			self.assertTrue(api.start_connect(church.host, True)["url"])

		self.assertEqual(church.calls, [])

	def test_it_registers_again_when_the_old_registration_is_lost(self):
		church = self.enterContext(FakeChurchSite())
		old_id = church.site_id
		get_site(church).note_error("SignatureRefused")
		with self.set_user(MEMBER_A):
			api.start_connect(church.host)

		self.assertEqual(church.site_id, old_id)
		with self.set_user(LEADER_USER):
			api.start_connect(church.host, True)

		self.assertNotEqual(church.site_id, old_id)
		site = get_site(church)
		self.assertEqual((site.status, site.site_id, site.last_error), ("Registered", church.site_id, None))
		self.assertEqual(connections.get_church_title(church.id("CHR-01")), "Grace Church")

		site.note_error("UnknownSite")
		self.assertEqual(get_site(church).status, "Removed by the church")
		with self.set_user(MEMBER_A):
			self.assertRaises(frappe.PermissionError, api.start_connect, church.host)

		with self.set_user(LEADER_USER):
			api.start_connect(church.host, True)

		self.assertEqual(church.calls, ["ibt_people.register_site"] * 2)

	def test_at_most_20_new_church_websites_a_day(self):
		church = self.enter_new_church()
		for number in range(20):
			frappe.get_doc(
				{"doctype": connections.SITE, "host": f"church-{number}.example.org", "title": "Test"}
			).insert(ignore_permissions=True)

		with self.set_user(LEADER_USER):
			self.assert_refused(
				"This site connected many new churches today. Please try again tomorrow.",
				api.start_connect,
				church.host,
				True,
			)
			frappe.db.set_value(
				connections.SITE, "church-0.example.org", "creation", add_to_date(now_datetime(), hours=-25)
			)
			self.assertTrue(api.start_connect(church.host, True)["url"])

	def test_a_church_website_that_cannot_register_this_site(self):
		church = self.enter_new_church()
		with self.set_user(LEADER_USER):
			church.accepts = False
			self.assert_refused(
				f"{church.host} does not take connections now.", api.start_connect, church.host, True
			)
			church.accepts, church.down = True, True
			self.assert_refused(
				f"We cannot reach {church.host} now. Please try again later.",
				api.start_connect,
				church.host,
				True,
			)

		self.assertFalse(frappe.db.exists(connections.SITE, church.host))


class TestFind(SignInTestCase):
	def test_a_leader_finds_a_church_website(self):
		church = self.enter_new_church()
		with self.set_user(LEADER_USER):
			self.assertEqual(
				api.find_church_site(f" https://{church.host.upper()}/ "),
				{"host": church.host, "title": "Grace Church", "accepts": True, "status": None},
			)

	def test_an_address_that_is_no_church_website(self):
		church = self.enter_new_church()
		with self.set_user(LEADER_USER):
			self.assert_refused(
				"We cannot find a church website at this address. Check the address and try again.",
				api.find_church_site,
				"http://10.0.0.5/",
			)
			church.refuse = "DoesNotExistError"
			self.assert_refused(errors.CANNOT_CONNECT, api.find_church_site, church.host)

	def test_a_member_only_with_the_switch_on(self):
		church = self.enterContext(FakeChurchSite(switch_on=False))
		with self.set_user(MEMBER_A):
			self.assertRaises(frappe.PermissionError, api.find_church_site, church.host)
			self.assertEqual(church.calls, [])
			self.turn_on()
			self.assertEqual(api.find_church_site(church.host)["title"], "Grace Church")


class TestFinish(SignInTestCase):
	def test_an_approver_connects_the_church_of_this_site(self):
		church = self.enter_new_church()
		facts = {"church": "CHR-01", "age_status": "adult", "leader_churches": ["CHR-01"]}
		answer = self.sign_in(church, LEADER_USER, True, facts=facts, is_approver=True)

		self.assertTrue(answer["for_site"])
		people = answer["people"]
		self.assertTrue(people["switch_on"])
		self.assertEqual(people["site_church"]["church"], church.id("CHR-01"))
		self.assertEqual(people["church_link"]["status"], "Linked")
		self.assertEqual(people["sites"][0]["status"], "Connected")
		self.assertTrue(connections.can_hand_over(church.id("CHR-01")))
		link = get_link(LEADER_USER)
		self.assertEqual((link.church, link.age_status), (church.id("CHR-01"), "adult"))
		self.assertEqual(frappe.parse_json(link.leader_churches), [church.id("CHR-01")])
		self.assertEqual(list(church.members), [link.member_key])

	def test_with_two_churches_the_leader_still_has_to_choose(self):
		church = self.enter_new_church(churches=TWO_CHURCHES)
		people = self.sign_in(church, LEADER_USER, True, is_approver=True)["people"]
		self.assertIsNone(people["site_church"])
		self.assertEqual(len(people["sites"][0]["churches"]), 2)

	def test_without_an_approver_the_site_waits(self):
		church = self.enter_new_church()
		people = self.sign_in(church, LEADER_USER, True)["people"]
		self.assertTrue(people["switch_on"])
		self.assertIsNone(people["site_church"])
		self.assertEqual(people["church_link"]["status"], "Waiting")
		self.assertEqual(people["sites"][0]["status"], "Waiting")
		self.assertIsNone(connections.get_age_status(LEADER_USER))

	def test_a_member_sets_no_site_church_and_no_switch(self):
		church = self.enterContext(FakeChurchSite())
		answer = self.sign_in(church, MEMBER_A, is_approver=True)
		self.assertFalse(answer["for_site"])
		self.assertEqual(answer["people"]["church_link"]["church_title"], "Grace Church")
		self.assertEqual(answer["people"]["sites"], [])
		self.assertIsNone(connections.get_site_church())

		# The leader turns the switch off while the member signs in.
		with self.set_user(MEMBER_B):
			url = api.start_connect(church.host)["url"]
			frappe.db.set_single_value("Eit Settings", "connect_church_sites", 0)
			api.finish_connect(**church.allow(url))

		self.assertFalse(frappe.db.get_single_value("Eit Settings", "connect_church_sites"))

	def test_someone_who_stopped_leading_during_the_sign_in_changes_no_setting(self):
		church = self.enter_new_church()
		with self.set_user(LEADER_USER):
			url = api.start_connect(church.host, True)["url"]

		with patch.object(sign_in, "is_leader", return_value=False), self.set_user(LEADER_USER):
			api.finish_connect(**church.allow(url, is_approver=True))

		self.assertFalse(frappe.db.get_single_value("Eit Settings", "connect_church_sites"))
		self.assertIsNone(connections.get_site_church())

	def test_a_member_who_comes_back_after_a_stop_does_not_open_the_site_again(self):
		church = self.enterContext(FakeChurchSite())
		with self.set_user(MEMBER_A):
			values = church.allow(api.start_connect(church.host)["url"])

		# The church website is down, so it still has this site as approved.
		church.down = True
		get_site(church).stop()
		church.down = False
		text = "This site stopped the connection to Grace Church. Ask a leader."
		with self.set_user(MEMBER_A):
			self.assert_refused(text, api.finish_connect, *values.values())

		self.assertEqual(get_site(church).status, "Stopped here")
		self.assertIsNone(get_link(MEMBER_A))

	def test_a_stop_during_the_sign_in_of_a_member_holds(self):
		church = self.enterContext(FakeChurchSite())
		connect = client.connect

		def stop_first(site, *args):
			answer = connect(site, *args)
			frappe.db.set_value(connections.SITE, church.host, "status", "Stopped here")
			return answer

		with self.set_user(MEMBER_A), patch.object(client, "connect", stop_first):
			values = church.allow(api.start_connect(church.host)["url"])
			self.assertRaises(frappe.ValidationError, api.finish_connect, **values)

		self.assertEqual(get_site(church).status, "Stopped here")

	def test_a_wider_scope_is_dropped_and_changes_nothing(self):
		church = self.enterContext(FakeChurchSite())
		with self.set_user(MEMBER_A):
			url = api.start_connect(church.host)["url"]
			values = church.allow(url, is_approver=True, scope="ibt.member ibt.church")
			token = next(iter(church.tokens))
			self.assert_refused(errors.CANNOT_CONNECT, api.finish_connect, *values.values())

		self.assertEqual(church.revoked, [token])
		self.assertNotIn("ibt_people.connect", church.calls)
		self.assertIsNone(get_link(MEMBER_A))
		self.assertIsNone(connections.get_site_church())

	def test_a_state_works_once_for_its_own_user_for_ten_minutes(self):
		church = self.enterContext(FakeChurchSite())
		with self.set_user(MEMBER_A):
			url = api.start_connect(church.host)["url"]
			self.assert_refused(EXPIRED, api.finish_connect, "code", "unknown")

		values = church.allow(url)
		with self.set_user(MEMBER_B):
			self.assert_refused(EXPIRED, api.finish_connect, *values.values())

		with self.set_user(MEMBER_A):
			self.assert_refused(EXPIRED, api.finish_connect, *values.values())

			values = church.allow(api.start_connect(church.host)["url"])
			api.finish_connect(**values)
			self.assert_refused(EXPIRED, api.finish_connect, *values.values())

			values = church.allow(api.start_connect(church.host)["url"])
			frappe.cache.expire(frappe.cache.make_key(sign_in.STATE_KEY.format(values["state"])), 0)
			frappe.local.cache.clear()
			self.assert_refused(EXPIRED, api.finish_connect, *values.values())

	def test_the_church_website_refuses_the_person(self):
		church = self.enterContext(FakeChurchSite())
		texts = {
			"NotInChurch": "Your account on Grace Church cannot connect. Ask your church office.",
			"TooManyWaiting": "Grace Church has too many requests from apps now. Please try again later.",
			"ConnectedSitesOff": "Grace Church does not take connections now.",
			"SiteStopped": "Grace Church stopped the connection.",
			"InvalidCall": errors.CANNOT_CONNECT,
		}
		with self.set_user(MEMBER_A):
			for code, text in texts.items():
				church.refuse = None
				values = church.allow(api.start_connect(church.host)["url"])
				church.refuse = code
				with self.subTest(code=code):
					self.assert_refused(text, api.finish_connect, *values.values())
					self.assertNotIn(CHURCH_TEXT, frappe.as_json(frappe.message_log))

			church.refuse = None
			values = church.allow(api.start_connect(church.host)["url"])
			self.assert_refused(errors.CANNOT_CONNECT, api.finish_connect, "wrong", values["state"])

		self.assertIsNone(get_link(MEMBER_A))

	def test_nothing_keeps_a_token_or_a_code(self):
		church = self.enter_new_church()
		bodies = []
		send = web.send

		def watch(host, method, path, body=b"", headers=None):
			bodies.append(body.decode() + frappe.as_json(headers or {}))
			return send(host, method, path, body, headers)

		counts = {doctype: frappe.db.count(doctype) for doctype in ("Token Cache", "Connected App")}
		with self.set_user(LEADER_USER):
			values = church.allow(api.start_connect(church.host, True)["url"], is_approver=True)
			token = next(iter(church.tokens))
			set_request(method="POST", path="/api/method/evangelizeit.api.church_sites.finish_connect")
			self.addCleanup(setattr, frappe.local, "request", None)
			frappe.local.form_dict = frappe._dict(values)
			with patch.object(web, "send", watch):
				api.finish_connect(**values)

			form_dict, frappe.local.form_dict = frappe.local.form_dict, frappe._dict()

		self.assertEqual(form_dict, {})
		self.assertFalse(any("refresh-" in body for body in bodies))
		self.assertEqual(sum(token in body for body in bodies), 1)
		self.assertEqual(counts, {doctype: frappe.db.count(doctype) for doctype in counts})
		site, link = get_site(church), get_link(LEADER_USER)
		stored = frappe.as_json([site.as_dict(), link.as_dict(), api.get_people()])
		for secret in (token, values["code"], values["state"]):
			self.assertNotIn(secret, stored)

	def test_a_new_link_replaces_the_one_to_another_church_website(self):
		church = self.enterContext(FakeChurchSite())
		other = self.enterContext(FakeChurchSite("hope.example.org", churches=[("CHR-01", "Hope Church")]))
		old = other.link(MEMBER_A, age="minor")
		self.sign_in(church, MEMBER_A)

		self.assertEqual(frappe.db.get_value(connections.LINK, old.name, "status"), "Unlinking")
		self.assertEqual(connections.get_age_status(MEMBER_A), "adult")
		first = get_link(MEMBER_A)
		self.assertEqual(first.site, church.host)

		self.sign_in(church, MEMBER_A)
		again = get_link(MEMBER_A)
		self.assertEqual(again.name, first.name)
		self.assertNotEqual(again.member_key, first.member_key)

	def test_the_site_id_goes_back_exactly_as_it_came(self):
		church = self.enter_new_church()
		with self.set_user(LEADER_USER):
			api.start_connect(church.host, True)

		church.site_id = "AbC1dEf2gH"
		get_site(church).db_set("site_id", church.site_id)
		self.assertEqual(client.get_connection(get_site(church))["status"], "Registered")
		frappe.db.set_value(connections.SITE, church.host, "site_id", church.site_id.lower())
		self.assertRaises(errors.ChurchRefused, client.get_connection, get_site(church))


class TestWayBack(SignInTestCase):
	def test_a_guest_signs_in_and_comes_back_with_the_code_and_the_state(self):
		set_request(method="GET", path="/evangelize/church-connected", query_string="code=a%2Bb&state=c")
		self.addCleanup(setattr, frappe.local, "request", None)
		with self.set_user("Guest"), self.assertRaises(frappe.Redirect):
			evangelize.get_context(frappe._dict())

		location = urlsplit(frappe.local.flags.redirect_location)
		self.assertEqual(location.path, "/login")
		self.assertEqual(
			parse_qs(location.query), {"redirect-to": ["/evangelize/church-connected?code=a%2Bb&state=c"]}
		)

		set_request(method="GET", path="/evangelize/people")
		with self.set_user("Guest"), self.assertRaises(frappe.Redirect):
			evangelize.get_context(frappe._dict())

		self.assertEqual(frappe.local.flags.redirect_location, "/login?redirect-to=/evangelize/people")


class TestEndpoints(SignInTestCase):
	def test_unlink(self):
		church = self.enterContext(FakeChurchSite())
		link = church.link(MEMBER_A, age="minor")
		with self.set_user(MEMBER_B):
			self.assert_refused("You are not connected to a church website.", api.unlink)

		with self.set_user(MEMBER_A):
			self.assertIsNone(api.unlink()["people"]["church_link"])

		self.assertEqual(frappe.db.get_value(connections.LINK, link.name, "status"), "Unlinking")
		self.assertEqual(connections.get_age_status(MEMBER_A), "minor")

	def test_only_leaders_change_the_site(self):
		church = self.enterContext(FakeChurchSite())
		with self.set_user(MEMBER_A):
			for action in (api.set_site_church, api.check_church_site, api.stop_church_site):
				with self.subTest(action=action.__name__):
					self.assertRaises(frappe.PermissionError, action, church.host)

		self.assertEqual(church.calls, [])

	def test_the_site_church_is_set_once_by_a_leader(self):
		church = self.enterContext(FakeChurchSite(churches=TWO_CHURCHES))
		with self.set_user(LEADER_USER):
			people = api.set_site_church(church.id("CHR-02"))["people"]
			self.assertEqual(people["site_church"]["title"], "Grace North")
			self.assertRaises(frappe.PermissionError, api.set_site_church, church.id("CHR-01"))
			self.assertRaises(frappe.PermissionError, api.set_site_church)

		with self.set_user(SYSTEM_MANAGER_USER):
			self.assertRaises(frappe.ValidationError, api.set_site_church, church.id("CHR-99"))
			self.assertIsNone(api.set_site_church()["people"]["site_church"])

	def test_check_now_sees_the_approval_and_gives_the_leader_their_church(self):
		church = self.enter_new_church()
		self.sign_in(church, LEADER_USER, True)
		church.status = "Approved"
		with self.set_user(LEADER_USER):
			people = api.check_church_site(church.host)["people"]
			self.assertEqual(people["sites"][0]["status"], "Connected")
			self.assertEqual(people["church_link"]["status"], "Linked")
			self.assertIsNone(people["site_church"])
			church.down = True
			site = api.check_church_site(church.host)["people"]["sites"][0]
			self.assertEqual((site["status"], site["last_error"]), ("Connected", "unreachable"))
			self.assertRaises(frappe.ValidationError, api.check_church_site, "unknown.example.org")

	def test_check_now_sees_that_the_church_office_changed_its_mind(self):
		church = self.enterContext(FakeChurchSite())
		get_site(church).db_set("status", "Not approved")
		with self.set_user(LEADER_USER):
			people = api.check_church_site(church.host)["people"]

		self.assertEqual(people["sites"][0]["status"], "Connected")

	def test_only_a_leader_of_its_church_or_a_system_manager_stops_a_site(self):
		grace = self.enterContext(FakeChurchSite("grace.example.org"))
		hope = self.enterContext(FakeChurchSite("hope.example.org", churches=[("CHR-01", "Hope Church")]))
		hope.link(LEADER_USER, leader_churches=["CHR-01"])
		with self.set_user(LEADER_USER):
			self.assertRaises(frappe.PermissionError, api.stop_church_site, grace.host)
			api.stop_church_site(hope.host)

		self.assertEqual((get_site(grace).status, get_site(hope).status), ("Connected", "Stopped here"))
		self.assertEqual((grace.status, hope.status), ("Approved", "Stopped by the app"))
		self.assertFalse(connections.can_hand_over(hope.id("CHR-01")))
		with self.set_user(SYSTEM_MANAGER_USER):
			api.stop_church_site(grace.host)

		self.assertEqual(grace.status, "Stopped by the app")

	def test_a_leader_connects_a_stopped_site_again(self):
		church = self.enterContext(FakeChurchSite())
		with self.set_user(LEADER_USER):
			api.stop_church_site(church.host)

		self.sign_in(church, LEADER_USER, True)
		self.assertEqual((get_site(church).status, church.status), ("Waiting", "Waiting"))
		self.sign_in(church, LEADER_USER, True, is_approver=True)
		self.assertEqual(get_site(church).status, "Connected")

	def test_a_stop_counts_at_once_when_the_church_website_is_down(self):
		church = self.enterContext(FakeChurchSite())
		church.down = True
		with self.set_user(LEADER_USER):
			site = api.stop_church_site(church.host)["people"]["sites"][0]

		self.assertEqual((site["status"], site["last_error"]), ("Stopped here", "unreachable"))
		self.assertEqual(church.status, "Approved")

	def test_guests_are_refused_and_every_endpoint_is_a_post(self):
		for name in (
			"find_church_site",
			"start_connect",
			"finish_connect",
			"unlink",
			"set_site_church",
			"check_church_site",
			"stop_church_site",
		):
			with self.subTest(name=name):
				function = getattr(api, name)
				self.assertIn(function, frappe.whitelisted)
				self.assertNotIn(function, frappe.guest_methods)
				self.assertEqual(frappe.allowed_http_methods_for_whitelisted_func[function], ["POST"])

	def test_the_rate_limits(self):
		church = self.enterContext(FakeChurchSite())
		set_request(method="POST", path="/api/method/evangelizeit.api.church_sites")
		self.addCleanup(setattr, frappe.local, "request", None)
		limits = {
			"find_church_site": (20, lambda: api.find_church_site(church.host)),
			"start_connect": (10, lambda: api.start_connect(church.host)),
			"finish_connect": (10, lambda: api.finish_connect("code", "state")),
			"check_church_site": (10, lambda: api.check_church_site(church.host)),
		}
		for name, (limit, action) in limits.items():
			key = frappe.cache.make_key(f"rl:evangelizeit.api.church_sites.{name}:{LEADER_USER}:3600")
			frappe.cache.delete(key)
			self.addCleanup(frappe.cache.delete, key)
			with self.subTest(name=name), self.set_user(LEADER_USER):
				for _attempt in range(limit):
					with suppress(frappe.ValidationError):  # An unknown state counts too.
						action()

				self.assertRaises(frappe.RateLimitExceededError, action)
