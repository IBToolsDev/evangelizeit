# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The hourly refresh of the church websites and of the links of members."""

from datetime import timedelta
from unittest.mock import patch

import frappe
from frappe.utils import now_datetime

from evangelizeit import connections
from evangelizeit.jobs import church_sites
from evangelizeit.jobs.church_sites import refresh
from evangelizeit.tests.fake_church_site import FakeChurchSite, make_contact, remove_site
from evangelizeit.tests.test_church_sites import (
	FRIEND_DATA,
	TWO_CHURCHES,
	ChurchSiteTestCase,
	send_reply,
)
from evangelizeit.tests.users import LEADER_USER, MEMBER_A, MEMBER_B, make_user

GET_CONNECTION = "ibt_people.get_connection"
GET_MEMBERS = "ibt_people.get_members"


def get_value(church: FakeChurchSite, fieldname: str = "status"):
	return frappe.db.get_value(connections.SITE, church.host, fieldname)


def set_age_of(doctype: str, name: str, fieldname: str, **age) -> None:
	frappe.db.set_value(doctype, name, fieldname, now_datetime() - timedelta(**age), update_modified=False)


class TestSites(ChurchSiteTestCase):
	def test_each_status_of_the_registration(self):
		cases = [
			("Registered", True, "Registered"),
			("Waiting", True, "Waiting"),
			("Approved", True, "Connected"),
			("Approved", False, "Stopped by the church"),
			("Stopped", True, "Stopped by the church"),
			("Stopped by the app", True, "Stopped here"),
			("Refused", True, "Not approved"),
		]
		for status, accepts, expected in cases:
			with self.subTest(status=status, accepts=accepts), FakeChurchSite() as church:
				church.status, church.accepts = status, accepts
				refresh()
				self.assertEqual(get_value(church), expected)
				self.assertTrue(connections.get_church_title(church.id("CHR-01")))

	def test_a_registration_that_is_gone_ends_the_links_without_a_call(self):
		with FakeChurchSite() as church:
			link = church.link(MEMBER_A, age="minor")
			church.refuse = "UnknownSite"
			refresh()

			self.assertEqual(get_value(church), "Removed by the church")
			self.assertEqual(church.calls, [GET_CONNECTION])
			self.assertFalse(frappe.db.exists(connections.LINK, link.name))
			self.assertEqual(connections.get_age_status(MEMBER_A), "minor")

			church.calls.clear()
			refresh()
			self.assertEqual(church.calls, [])

	def test_a_site_that_was_not_approved_gets_no_call(self):
		with FakeChurchSite() as church:
			frappe.db.set_value(connections.SITE, church.host, "status", "Not approved")
			refresh()
			self.assertEqual(church.calls, [])

	def test_only_an_approved_answer_changes_the_churches(self):
		with FakeChurchSite(churches=TWO_CHURCHES) as church:
			church.churches = [("CHR-01", "Grace Church Town"), ("CHR-03", "Grace South")]
			church.contact_lines = {"CHR-03": "Grace South · 555 0103"}
			church.status = "Stopped"
			refresh()
			self.assertEqual(connections.get_church_title(church.id("CHR-01")), "Grace Church")

			church.status = "Approved"
			refresh()
			self.assertEqual(
				[row["title"] for row in connections.get_churches()], ["Grace Church Town", "Grace South"]
			)
			self.assertEqual(connections.get_contact_line(church.id("CHR-03")), "Grace South · 555 0103")
			self.assertEqual(connections.get_church_title(church.id("CHR-02")), "Grace North")
			self.assertFalse(connections.can_hand_over(church.id("CHR-02")))

	def test_a_church_that_is_not_public_any_more(self):
		with FakeChurchSite() as church:
			self.assertEqual(connections.get_public_church_title(church.id("CHR-01")), "Grace Church")
			church.not_public = {"CHR-01"}
			refresh()
			self.assertIsNone(connections.get_public_church_title(church.id("CHR-01")))

	def test_the_adult_age_follows_the_people_settings_of_the_church(self):
		with FakeChurchSite() as church:
			self.assertEqual(connections.get_adult_age(church.id("CHR-01")), 18)
			church.adult_age = 21
			refresh()
			self.assertEqual(connections.get_adult_age(church.id("CHR-01")), 21)

	def test_what_the_church_website_does_not_say_stays(self):
		"""An older or a newer one can leave out a key."""
		with FakeChurchSite(churches=TWO_CHURCHES) as church:
			church.adult_age = 21
			refresh()
			churches = connections.get_churches()
			church.get_connection = lambda data: {"status": "Approved"}
			refresh()
			self.assertEqual((get_value(church), get_value(church, "title")), ("Connected", "Grace Church"))
			self.assertEqual(connections.get_adult_age(church.id("CHR-01")), 21)
			self.assertEqual(connections.get_churches(), churches)
			self.assertIsNone(get_value(church, "last_error"))

	def test_it_never_sets_the_site_church(self):
		with FakeChurchSite():
			refresh()
			self.assertIsNone(connections.get_site_church())

	def test_an_hour_with_no_news_writes_only_the_time(self):
		with FakeChurchSite() as church:
			frappe.db.set_value(
				connections.SITE,
				church.host,
				{"checked_at": "2026-01-01 00:00:00", "last_error": "unreachable"},
				update_modified=False,
			)
			modified = get_value(church, "modified")
			refresh()
			self.assertEqual(get_value(church, "modified"), modified)
			self.assertIsNone(get_value(church, "last_error"))
			self.assertGreater(get_value(church, "checked_at"), modified - timedelta(minutes=1))

	def test_a_stop_that_the_church_website_missed_goes_again(self):
		for status in ("Approved", "Waiting"):
			with self.subTest(status=status), FakeChurchSite() as church:
				church.status = status
				frappe.db.set_value(connections.SITE, church.host, "status", "Stopped here")
				church.down = True
				refresh()
				self.assertEqual(get_value(church), "Stopped here")

				church.down = False
				refresh()
				self.assertEqual((church.status, get_value(church)), ("Stopped by the app", "Stopped here"))
				church.calls.clear()
				refresh()
				self.assertEqual(church.calls, [GET_CONNECTION])

	def test_a_stop_during_the_call_is_not_undone(self):
		with FakeChurchSite() as church:
			get_connection = church.get_connection

			def stop_meanwhile(data):
				frappe.db.set_value(connections.SITE, church.host, "status", "Stopped here")
				return get_connection(data)

			church.get_connection = stop_meanwhile
			church_sites.refresh_site(church.host)
			self.assertEqual(get_value(church), "Stopped here")

	def test_one_site_that_is_down_does_not_stop_the_others(self):
		with (
			FakeChurchSite("grace.example.org") as grace,
			FakeChurchSite("hope.example.org", churches=[("CHR-01", "Hope Church")]) as hope,
		):
			grace.down = True
			hope.title = "Hope Church Hall"
			grace.link(MEMBER_A).db_set("checked_at", None)
			refresh()
			self.assertEqual((get_value(grace), get_value(grace, "last_error")), ("Connected", "unreachable"))
			self.assertEqual(get_value(hope, "title"), "Hope Church Hall")
			self.assertEqual(connections.get_age_status(MEMBER_A), "adult")
			self.assertEqual(grace.calls, [GET_CONNECTION])

	def test_a_wrong_key_is_noted_and_keeps_the_site(self):
		with FakeChurchSite() as church:
			church.key = "another-key"
			refresh()
			self.assertEqual(
				(get_value(church), get_value(church, "last_error")), ("Connected", "SignatureRefused")
			)

	def test_registered_sites_that_nobody_finished_go_after_a_day(self):
		with FakeChurchSite() as church:
			church.status = "Registered"
			set_age_of(connections.SITE, church.host, "creation", hours=30)
			refresh()
			# It has churches: this site was connected before, and replies can use its ids.
			self.assertEqual(get_value(church), "Registered")

			frappe.db.delete(connections.SITE_CHURCH, {"parent": church.host})
			link = church.link(MEMBER_A)
			refresh()
			self.assertTrue(get_value(church))

			link.delete()
			set_age_of(connections.SITE, church.host, "creation", hours=20)
			refresh()
			self.assertTrue(get_value(church))

			set_age_of(connections.SITE, church.host, "creation", hours=30)
			refresh()
			self.assertIsNone(get_value(church))
			self.assertEqual(church.status, "Stopped by the app")


class TestMembers(ChurchSiteTestCase):
	def test_a_waiting_link_gets_its_facts_after_the_approval(self):
		with FakeChurchSite(churches=TWO_CHURCHES) as church:
			link = church.link(MEMBER_A, church="CHR-02", leader_churches=["CHR-02"])
			link.apply_facts(None)
			church.status = "Waiting"
			refresh()
			self.assertEqual(church.calls, [GET_CONNECTION])
			self.assertIsNone(connections.get_member_church(MEMBER_A))

			church.status = "Approved"
			refresh()
			self.assertEqual(connections.get_member_church(MEMBER_A), church.id("CHR-02"))
			self.assertEqual(connections.get_leader_churches(MEMBER_A), [church.id("CHR-02")])

	def test_leaders_hourly_and_other_members_daily(self):
		with FakeChurchSite() as church:
			links = {user: church.link(user) for user in (LEADER_USER, MEMBER_A)}
			for facts in church.members.values():
				facts["age_status"] = "minor"

			def refresh_after(**age) -> list:
				for link in links.values():
					set_age_of(connections.LINK, link.name, "checked_at", **age)

				refresh()
				return [
					frappe.db.get_value(connections.LINK, link.name, "age_status") for link in links.values()
				]

			self.assertEqual(refresh_after(minutes=30), ["adult", "adult"])
			self.assertEqual(refresh_after(minutes=59), ["minor", "adult"])
			self.assertEqual(refresh_after(hours=23, minutes=59), ["minor", "minor"])

	def test_null_ends_the_link_and_then_the_church_website_hears_it(self):
		with FakeChurchSite() as church:
			link = church.link(MEMBER_A, age="minor")
			link.db_set("checked_at", None)
			church.members[link.member_key] = None
			refresh()
			self.assertEqual(frappe.db.get_value(connections.LINK, link.name, "status"), "Unlinking")
			self.assertEqual(connections.get_age_status(MEMBER_A), "minor")

			church.down = True
			refresh()
			self.assertTrue(frappe.db.exists(connections.LINK, link.name))

			church.down = False
			refresh()
			self.assertFalse(frappe.db.exists(connections.LINK, link.name))
			self.assertNotIn(link.member_key, church.members)
			self.assertFalse(
				frappe.db.exists(
					"Deleted Document", {"deleted_doctype": connections.LINK, "deleted_name": link.name}
				)
			)

	def test_a_key_without_an_answer_keeps_its_facts(self):
		with FakeChurchSite() as church:
			link = church.link(MEMBER_A)
			link.db_set("checked_at", None)
			church.get_members = lambda data: {"members": {}}
			refresh()
			self.assertEqual(connections.get_age_status(MEMBER_A), "adult")

	def test_facts_that_cannot_be_right_spoil_no_other(self):
		with FakeChurchSite(churches=TWO_CHURCHES) as church:
			links = [church.link(MEMBER_A, age="minor"), church.link(MEMBER_B, age="minor")]
			for link in links:
				link.db_set("checked_at", None)

			wrong = {"church": "other/CHR-01", "age_status": "17", "leader_churches": None}
			right = {"church": "CHR-02", "age_status": "adult", "leader_churches": []}
			church.members = {links[0].member_key: wrong, links[1].member_key: right}
			refresh()
			self.assertIsNone(connections.get_member_church(MEMBER_A))
			self.assertEqual(connections.get_age_status(MEMBER_A), "minor")
			self.assertEqual(connections.get_member_church(MEMBER_B), church.id("CHR-02"))
			self.assertEqual(connections.get_age_status(MEMBER_B), "adult")
			self.assertIsNone(get_value(church, "last_error"))

	def test_a_link_that_changed_during_the_call_stays(self):
		with FakeChurchSite() as church:
			link = church.link(MEMBER_A)
			church_sites.apply_facts(link.name, "the key before the member signed in again", None)
			self.assertEqual(frappe.db.get_value(connections.LINK, link.name, "status"), "Linked")
			church_sites.apply_facts("deleted meanwhile", link.member_key, None)

	def test_100_members_in_one_call(self):
		with FakeChurchSite() as church:
			links = [church.link(user) for user in (MEMBER_A, MEMBER_B, LEADER_USER)]
			for link in links:
				link.db_set("checked_at", None)

			with patch.object(church_sites, "MEMBER_BATCH", 2):
				refresh()

			self.assertEqual(church.calls, [GET_CONNECTION, GET_MEMBERS, GET_MEMBERS])

	def test_the_links_of_a_deleted_member_and_of_a_stopped_site_end_there(self):
		with FakeChurchSite() as church:
			link = church.link(MEMBER_A)
			frappe.db.set_value(connections.LINK, link.name, {"user": None, "status": "Unlinking"})
			church.status = "Stopped"
			refresh()
			self.assertFalse(frappe.db.exists(connections.LINK, link.name))
			self.assertEqual(church.members, {})

	def test_a_login_that_stays_keeps_its_own_link(self):
		"""Two logins become one. Two links would stop the job, and either could tell the age."""
		for church_id in ("CHR-01", None):
			stays, goes = (make_user(f"eit-joins-{number}@example.com", "Eunice") for number in range(2))
			with self.subTest(church_id=church_id), FakeChurchSite(churches=TWO_CHURCHES) as church:
				if church_id:
					church.link(stays, church=church_id)
				church.link(goes, church="CHR-02", age="minor")
				frappe.rename_doc("User", goes, stays, force=True, merge=True)

				church.link(MEMBER_A)
				frappe.db.set_value(connections.LINK, {"site": church.host}, "checked_at", None)
				refresh()
				kept = frappe.get_all(connections.LINK, {"user": stays}, pluck="church")
				self.assertEqual(kept, [church.id(church_id or "CHR-02")])
				self.assertEqual(connections.get_age_status(stays), "adult" if church_id else "minor")

	def test_the_job_logs_no_friend_data_and_no_secret(self):
		with FakeChurchSite() as church:
			link = church.link(MEMBER_A)
			link.db_set("checked_at", None)
			send_reply(make_contact(church.id("CHR-01")))
			church.refuse = "SignatureRefused"
			refresh()

		self.log.assert_called()
		text = str(self.log.call_args_list)
		for value in (*FRIEND_DATA, church.key, church.site_id, link.member_key):
			self.assertNotIn(value, text)


class TestAlone(ChurchSiteTestCase):
	def test_a_site_with_no_church_website_makes_no_call(self):
		remove_site("church.example.org")
		with patch("evangelizeit.church_sites.web.send") as send:
			refresh()

		send.assert_not_called()
		self.assertIsNone(connections.get_age_status(MEMBER_A))
