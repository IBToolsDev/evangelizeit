# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""Site settings that a leader changes in the app."""

import frappe

from evangelizeit import connections
from evangelizeit.connection_states import get_connection_states
from evangelizeit.roles import LEADER, SYSTEM_MANAGER


@frappe.whitelist(methods=["POST"])
def set_connection(name: str, connected: bool) -> dict:
	"""Turn a connection to another IBTools app on or off; returns the boot's connections."""
	frappe.only_for((LEADER, SYSTEM_MANAGER))
	connections.set_connection(name, connected)
	return get_connection_states()
