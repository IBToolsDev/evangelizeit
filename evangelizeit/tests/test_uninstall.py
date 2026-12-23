# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Uninstall leaves no leader role, dock, scheduled job, member setting or portal menu item behind, and the
replies cope when the church app leaves the site or this app does."""

import io
import json
from contextlib import redirect_stdout
from unittest.mock import patch

import frappe
from frappe import installer
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, now_datetime

from evangelizeit import connections, member
from evangelizeit.api import follow_up
from evangelizeit.evangelizeit.doctype.eit_response.eit_response import withdraw
from evangelizeit.evangelizeit.doctype.eit_response.test_eit_response import BY_EMAIL, make_reply
from evangelizeit.roles import LEADER
from evangelizeit.setup.uninstall import remove_leftovers
from evangelizeit.tests import fake_people
from evangelizeit.tests.fake_church_site import FakeChurchSite
from evangelizeit.tests.fake_people import APP
from evangelizeit.tests.test_hand_over import HandOverTestCase, use_church_app

SAVEPOINT = "eit_uninstall_test"


def remove_app(app: str, dry_run: bool = False) -> None:
	"""Frappe's own uninstall, with its hooks. It prints what it does."""
	with redirect_stdout(io.StringIO()):
		installer.remove_app(app, dry_run=dry_run, yes=True, no_backup=True)


class TestUninstall(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		self.enterContext(patch.object(frappe.db, "commit"))
		self.enterContext(patch.object(installer, "_sync_installed_apps_to_site_config"))
		frappe.db.savepoint(SAVEPOINT)

	def tearDown(self):
		frappe.db.rollback(save_point=SAVEPOINT)
		frappe.local.doc_events_hooks = None
		frappe.clear_cache()
		super().tearDown()

	def test_it_removes_what_frappe_keeps(self):
		frappe.get_single("Portal Settings").sync_menu()
		member.set_value("Administrator", member.SAFE_MODE, "1")
		connections.keep_last("Administrator", "adult")
		frappe.defaults.set_user_default("eitherway", "stays", "Administrator")

		jobs = {"method": ("like", "evangelizeit.%")}
		self.assertTrue(frappe.db.exists("Dock", {"app": "evangelizeit"}))
		self.assertTrue(frappe.db.exists("Scheduled Job Type", jobs))

		installer.remove_from_installed_apps("evangelizeit")
		frappe.clear_cache()
		remove_leftovers()

		self.assertFalse(frappe.db.exists("Role", LEADER))
		self.assertFalse(frappe.db.exists("Has Role", {"role": LEADER}))
		self.assertFalse(frappe.db.exists("Dock", {"app": "evangelizeit"}))
		self.assertFalse(frappe.db.exists("Scheduled Job Type", jobs))
		self.assertTrue(frappe.db.count("Scheduled Job Type"))
		self.assertFalse(frappe.db.exists("DefaultValue", {"defkey": member.SAFE_MODE}))
		self.assertFalse(frappe.db.exists("DefaultValue", {"parent": connections.CHURCH_AGES}))
		self.assertTrue(frappe.db.exists("DefaultValue", {"defkey": "eitherway"}))
		routes = [item.route for item in frappe.get_single("Portal Settings").get_all_menu_items()]
		self.assertNotIn("/evangelize", routes)

	def test_a_dry_run_removes_nothing(self):
		member.set_value("Administrator", member.SAFE_MODE, "1")

		remove_app("evangelizeit", dry_run=True)

		self.assertTrue(frappe.db.exists("Role", LEADER))
		self.assertTrue(frappe.db.exists("Scheduled Job Type", {"method": ("like", "evangelizeit.%")}))
		self.assertTrue(frappe.db.exists("DefaultValue", {"defkey": member.SAFE_MODE}))


class TestWithReplies(HandOverTestCase):
	def setUp(self):
		super().setUp()
		self.enterContext(patch.object(installer, "_sync_installed_apps_to_site_config"))
		self.addCleanup(frappe.clear_cache)

	def make_sent(self, **values):
		return self.run_job(self.make_queued(**values))

	def get_replies(self) -> dict:
		fields = ["name", "status", "hand_over", "record_app", "hand_over_error", "closed_at", "modified"]
		return {row.name: row for row in frappe.get_all("Eit Response", fields=fields)}

	def test_what_the_church_app_had_not_processed_comes_back(self):
		frappe.db.set_global("installed_apps", json.dumps([*frappe.get_installed_apps(), APP]))
		with use_church_app():
			sent, processed, failed, queued = (self.make_sent() for _number in range(4))
			fake_people.process(processed.name)
			self.run_job(processed)
			failed.db_set(
				{"hand_over": "Failed", "hand_over_error": "Test Church has not answered for a day."}
			)
			queued.db_set({"hand_over": "Queued", "status": "Assigned"})
			frappe.db.set_value("Eit Response", {}, "closed_at", add_days(now_datetime(), -20))
			never_went = make_reply(**BY_EMAIL)
			withdrawn = self.make_sent()
			before = self.get_replies()

			remove_app(APP, dry_run=True)
			self.assertEqual(self.get_replies(), before)
			self.assertEqual(connections.get_connected_app(connections.PEOPLE), APP)

			withdraw(withdrawn.name)
			remove_app(APP)
			frappe.db.rollback()  # Nothing commits after the hooks.
			self.assertEqual(fake_people.RECORDS[withdrawn.name]["status"], "gone")
			switch = ["connect_people", "people_app"]
			self.assertFalse(any(frappe.db.get_value("Eit Settings", None, switch)))
			time_limit = frappe.db.sql("select @@session.max_statement_time")[0][0]
			self.assertEqual(time_limit, 0, "The hooks of other apps come next.")

		after = self.get_replies()
		self.assertEqual({row.record_app for row in after.values()}, {None})
		for reply, state in (
			(sent, ("Contacted", "Not needed")),
			(processed, ("Closed", "Sent")),
			(failed, ("Contacted", "Not needed")),
			(queued, ("Assigned", "Not needed")),
			(never_went, ("Assigned", "Waiting")),
			(withdrawn, ("Closed", "Withdrawn")),
		):
			self.assertEqual((after[reply.name].status, after[reply.name].hand_over), state)

		self.assertFalse(after[failed.name].hand_over_error)
		# Our own people have it from now on, and so its 30 days begin now.
		self.assertGreater(after[sent.name].closed_at, add_days(now_datetime(), -1))

	def test_a_withdrawal_that_the_church_app_did_not_take_goes_on_waiting(self):
		"""The app can come back with its records."""
		frappe.db.set_global("installed_apps", json.dumps([*frappe.get_installed_apps(), APP]))
		with use_church_app(withdraw_contact=None):
			reply = self.make_sent()
			withdraw(reply.name)
			remove_app(APP)

		reply.reload()
		self.assertEqual((reply.hand_over, reply.record_app), ("Withdrawing", APP))

	def test_this_app_stays_until_every_church_knows_of_each_withdrawal(self):
		"""With dry runs only, because a real one would drop the tables of this site."""
		with FakeChurchSite() as church:
			reply = make_reply(**BY_EMAIL)
			reply.db_set({"hand_over": "Queued", "church": church.id("CHR-01")})
			self.run_job(reply)
			withdraw(reply.name)
			church.down = True
			with self.assertRaisesRegex(frappe.ValidationError, "I told them"):
				remove_app("evangelizeit", dry_run=True)

			# After a week the leaders get a ToDo, and one of them tells the church by hand.
			reply.db_set("withdraw_asked_at", add_days(now_datetime(), -8))
			self.run_job(reply)
			with self.assertRaisesRegex(frappe.ValidationError, "I told them"):
				remove_app("evangelizeit", dry_run=True)

			follow_up.finish_withdrawal(reply.name)
			remove_app("evangelizeit", dry_run=True)
			self.assertEqual(reply.reload().hand_over, "Withdrawing")

			church.down = False
			remove_app("evangelizeit", dry_run=True)
			self.assertEqual(reply.reload().hand_over, "Withdrawn")
			self.assertEqual(church.cards[reply.name]["status"], "gone")
