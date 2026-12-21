# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

"""The hourly refresh of the church websites (cross_site.md 4.7)."""


def refresh() -> None:
	"""Hourly, on the long queue, with no arguments (E4 stub).

	1. For each site with a key and a status other than Not approved and Removed by the church: get_connection.
	   Apply the status and the title. Only an Approved answer replaces the churches: each listed church gets
	   is_listed 1, and a church that the site no longer lists gets is_listed 0. Send disconnect again when
	   this site says Stopped here and the church website still says Approved.
	2. Send unlink_member for each Unlinking link, and delete the row when the church website answers.
	3. For Connected sites: get_members for Waiting links, for leaders' links older than 1 hour and for
	   other links older than 24 hours, 100 keys a call. A null ends the link.
	4. Delete Registered sites older than 1 day that have no link.

	It never sets the church of this site.
	"""
