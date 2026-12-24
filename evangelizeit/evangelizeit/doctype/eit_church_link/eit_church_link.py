# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime

from evangelizeit import connections

ACTIVE = (connections.WAITING, connections.LINKED)


class EitChurchLink(Document):
	"""The link of a member to their account on a church website."""

	def validate(self):
		self.check_one_active_link()

	def on_update(self):
		"""What the church website said last of the member's age counts, also after it cannot tell any more or
		the link ended. So a member under the adult age does not turn into an adult by disconnecting."""
		if self.user and self.age_status and self.has_value_changed("age_status"):
			connections.keep_last(self.user, self.age_status)

	def check_one_active_link(self) -> None:
		"""One Waiting or Linked link for each user."""
		if not self.user or self.status not in ACTIVE:
			return

		filters = {"user": self.user, "status": ("in", ACTIVE), "name": ("!=", self.name or "")}
		if frappe.db.exists(connections.LINK, filters):
			frappe.throw(_("This member is already connected to a church website."))

	def unlink(self) -> None:
		"""End the link. The hourly job tells the church website, then deletes the row."""
		self.status = connections.UNLINKING
		self.save(ignore_permissions=True)

	def apply_facts(self, facts: dict | None) -> None:
		"""Take over what the church website says of the member. None: the church office must approve first."""
		self.status = connections.LINKED if facts else connections.WAITING
		self.checked_at = now_datetime()
		facts = facts or {}
		self.church = self.get_full_id(facts["church"]) if facts.get("church") else None
		self.age_status = facts.get("age_status") or ""
		self.leader_churches = frappe.as_json(
			[self.get_full_id(church) for church in facts.get("leader_churches") or []], indent=None
		)
		self.save(ignore_permissions=True)

	def get_full_id(self, church: str) -> str:
		return f"{self.site}/{church}"


def link_member(user: str, host: str, member_key: str, facts: dict | None) -> None:
	"""Save the link of a member who just signed in on a church website. It replaces their link to another one."""
	name = get_active_link(user)
	link = frappe.get_doc(connections.LINK, name) if name else None
	if link and link.site != host:
		link.unlink()
		link = None

	if not link:
		link = frappe.new_doc(connections.LINK, user=user, site=host)

	link.member_key = member_key
	link.apply_facts(facts)


def get_active_link(user: str) -> str | None:
	return frappe.db.get_value(connections.LINK, {"user": user, "status": ("in", ACTIVE)})


def keep_one_link(user, method, old_name, new_name, merge=False) -> None:
	"""User before_rename: when two logins become one, the one that stays keeps its link and the other link
	ends. Two links of one user would stop the hourly job."""
	if merge and get_active_link(new_name) and (link := get_active_link(old_name)):
		frappe.get_doc(connections.LINK, link).unlink()


def forget_user(user, method=None) -> None:
	"""User on_trash, and the end of a data deletion request: no link or site keeps the user, so nothing stops
	the delete.

	Each link loses the user and waits as Unlinking, so the hourly job tells the church website. A link of
	a site that the church removed has no one to tell, so it goes at once.
	"""
	removed = frappe.get_all(connections.SITE, {"status": connections.REMOVED_BY_THE_CHURCH}, pluck="name")
	for link in frappe.get_all(connections.LINK, filters={"user": user.name}, fields=["name", "site"]):
		frappe.db.set_value(connections.LINK, link.name, {"user": None, "status": connections.UNLINKING})
		if link.site in removed:
			frappe.delete_doc(connections.LINK, link.name, ignore_permissions=True, delete_permanently=True)

	site = frappe.qb.DocType(connections.SITE)
	frappe.qb.update(site).set(site.requested_by, None).where(site.requested_by == user.name).run()
