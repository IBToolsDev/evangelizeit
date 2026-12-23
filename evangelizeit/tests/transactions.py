# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""For tests of code that commits and rolls back by itself."""

from contextlib import contextmanager
from unittest.mock import patch

import frappe

LAST_COMMIT = "eit_last_commit"


@contextmanager
def use_savepoints():
	"""A commit sets a savepoint and a rollback goes back to it, so everything rolls back with the test."""
	rollback = frappe.db.rollback

	def commit():
		frappe.db.savepoint(LAST_COMMIT)

	def go_back(save_point=LAST_COMMIT):
		rollback(save_point=save_point)

	commit()
	with patch.multiple(frappe.db, commit=commit, rollback=go_back, close=lambda: None):
		yield
