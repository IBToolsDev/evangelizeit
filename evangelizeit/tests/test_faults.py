# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The words of a friend stay out of the Error Log."""

import re
from pathlib import Path
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from evangelizeit import faults

FIRST_NAME = "Theophilus"


class TestLogFault(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		self.log = self.enterContext(patch("frappe.deferred_insert.deferred_insert"))
		self.forget_faults()
		self.addCleanup(self.forget_faults)

	def forget_faults(self) -> None:
		frappe.cache.delete_keys("eit_fault:")

	def fail(self) -> None:
		def break_down(first_name):
			raise KeyError(first_name)

		try:
			break_down(FIRST_NAME)
		except KeyError as error:
			faults.log_fault("A reply", error)

	def test_it_says_where_and_never_what(self):
		self.fail()
		error = self.log.call_args.kwargs["records"]
		self.assertIn("break_down", error["error"])
		self.assertIn("A reply: KeyError", error["method"])
		self.assertNotIn(FIRST_NAME, str(error))

	def test_the_same_fault_is_logged_once_an_hour(self):
		"""A guest can open a page as often as they like."""
		for count in (1, 2):
			self.fail()
			self.fail()
			self.assertEqual(self.log.call_count, count)
			(key,) = frappe.cache.get_keys("eit_fault:")
			self.assertIn(frappe.cache.ttl(key), range(3500, 3601))
			self.forget_faults()

	def test_nothing_writes_a_form_into_the_error_log(self):
		"""frappe.log_error would add the form that a guest sent."""
		package = Path(faults.__file__).parent
		files = {str(path.relative_to(package)) for path in package.rglob("*.py") if logs(path.read_text())}
		self.assertEqual({name for name in files if not re.search(r"(^|/)(tests/|test_)", name)}, set())


def logs(code: str) -> bool:
	return "log_error(" in code
