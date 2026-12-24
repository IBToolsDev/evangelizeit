# This source code is freely given for the sake of the gospel (Matthew 10:8)
# and is licensed under MIT No Attribution (MIT-0).

app_name = "evangelizeit"
app_title = "Evangelizeit"
app_publisher = "IBTools"
app_description = "Personal evangelism: pray for people, share the gospel, follow up and visit."
app_email = "church@meichthys.com"
app_license = "mit"

# Pages
# -----

# Each user gets one of the two. The desk reads only the first entry. The first has no name, because Frappe
# opens the entry with the app's name for everybody when Evangelizeit is the default app of the site.
add_to_apps_screen = [
	{
		"logo": "/assets/evangelizeit/images/logo.svg",
		"title": "Evangelizeit",
		"route": "/desk/evangelizeit",
		"has_permission": "evangelizeit.roles.is_page_editor",
	},
	{
		"name": "evangelizeit",
		"logo": "/assets/evangelizeit/images/logo.svg",
		"title": "Evangelizeit",
		"route": "/evangelize",
		"has_permission": "evangelizeit.roles.has_app_permission",
	},
]

website_route_rules = [
	# The member app (frontend/) at /evangelize and every path under it.
	{"from_route": "/evangelize/<path:app_path>", "to_route": "evangelize"},
	# Guest pages: a page, one chapter of a book, and the withdraw link of a reply.
	{"from_route": "/g/withdraw/<token>", "to_route": "g_withdraw"},
	{"from_route": "/g/<slug>/<int:part>", "to_route": "g"},
	{"from_route": "/g/<slug>", "to_route": "g"},
]

# Portal Settings removes an item whose reference_doctype is not a doctype.
standard_portal_menu_items = [
	{"title": "Evangelizeit", "route": "/evangelize", "reference_doctype": "Eit Friend"},
]

# Install
# -------

after_install = [
	"evangelizeit.roles.make_leader_role",
	"evangelizeit.evangelizeit.doctype.eit_settings.eit_settings.save_defaults",
	"evangelizeit.evangelizeit.doctype.eit_page.eit_page.insert_starter_pages",
]

after_migrate = [
	"evangelizeit.roles.make_leader_role",
	"evangelizeit.evangelizeit.doctype.eit_settings.eit_settings.save_defaults",
]

after_uninstall = "evangelizeit.setup.uninstall.remove_leftovers"

extend_bootinfo = ["evangelizeit.roles.show_app_icon"]

# When the church app that took replies leaves the site. The first one also when this app leaves.
before_app_uninstall = "evangelizeit.jobs.hand_over.send_withdrawals"
after_app_uninstall = "evangelizeit.jobs.hand_over.close_connection"

# Permissions
# -----------
# Private records (Eit Friend, Eit Log): the owner only. Each of the others has a rule of its own.

has_permission = {
	"Eit Friend": "evangelizeit.private.has_permission",
	"Eit Log": "evangelizeit.private.has_permission",
	"Eit Page": "evangelizeit.evangelizeit.doctype.eit_page.eit_page.has_permission",
	"Eit Response": "evangelizeit.evangelizeit.doctype.eit_response.eit_response.has_permission",
	"Eit Area": "evangelizeit.evangelizeit.doctype.eit_area.eit_area.has_permission",
	"Eit Door Visit": "evangelizeit.evangelizeit.doctype.eit_door_visit.eit_door_visit.has_permission",
	"Eit Do Not Visit": "evangelizeit.evangelizeit.doctype.eit_do_not_visit.eit_do_not_visit.has_permission",
}

permission_query_conditions = {
	"Eit Friend": "evangelizeit.private.get_permission_query_conditions",
	"Eit Log": "evangelizeit.private.get_permission_query_conditions",
	"Eit Page": "evangelizeit.evangelizeit.doctype.eit_page.eit_page.get_permission_query_conditions",
	"Eit Response": "evangelizeit.evangelizeit.doctype.eit_response.eit_response.get_permission_query_conditions",
	"Eit Area": "evangelizeit.evangelizeit.doctype.eit_area.eit_area.get_permission_query_conditions",
	"Eit Door Visit": "evangelizeit.evangelizeit.doctype.eit_door_visit.eit_door_visit.get_permission_query_conditions",
	"Eit Do Not Visit": "evangelizeit.evangelizeit.doctype.eit_do_not_visit.eit_do_not_visit.get_permission_query_conditions",
}

# Records that point to a doctype refuse the private doctypes (private.REFERENCE_FIELDS).
doc_events = {
	"Assignment Rule": {"validate": "evangelizeit.private.refuse_private_reference"},
	"Automation Flow": {"validate": "evangelizeit.private.refuse_private_reference"},
	"Comment": {"validate": "evangelizeit.private.refuse_private_reference"},
	"Communication": {"validate": "evangelizeit.private.refuse_private_reference"},
	"Custom Field": {"validate": "evangelizeit.private.refuse_private_reference"},
	"DuckDB Sync": {"validate": "evangelizeit.private.refuse_private_reference"},
	"File": {"validate": "evangelizeit.private.refuse_private_reference"},
	"Flow Knowledge Source": {"validate": "evangelizeit.private.refuse_private_reference"},
	"Milestone Tracker": {"validate": "evangelizeit.private.refuse_private_reference"},
	"Notification": {"validate": "evangelizeit.private.refuse_private_reference"},
	"Property Setter": {"validate": "evangelizeit.private.refuse_private_reference"},
	"Report": {"validate": "evangelizeit.private.refuse_private_reference"},
	"Tag Link": {"validate": "evangelizeit.private.refuse_private_reference"},
	"ToDo": {"validate": "evangelizeit.private.refuse_private_reference"},
	"Webhook": {"validate": "evangelizeit.private.refuse_private_reference"},
	"User": {
		"on_trash": [
			"evangelizeit.private.delete_user_records",
			"evangelizeit.member.forget_member",
			"evangelizeit.evangelizeit.doctype.eit_response.eit_response.forget_sharer",
			"evangelizeit.evangelizeit.doctype.eit_church_link.eit_church_link.forget_user",
			"evangelizeit.connections.forget_login",
		],
		"before_rename": "evangelizeit.evangelizeit.doctype.eit_church_link.eit_church_link.keep_one_link",
		"after_rename": ["evangelizeit.member.move_settings", "evangelizeit.connections.move_login"],
	},
	# By the end of a deletion, the login and the address have the name of this request.
	"Personal Data Deletion Request": {
		"on_change": [
			"evangelizeit.evangelizeit.doctype.eit_response.eit_response.withdraw_own",
			"evangelizeit.evangelizeit.doctype.eit_response.eit_response.forget_sharer",
			"evangelizeit.member.forget_member",
			"evangelizeit.evangelizeit.doctype.eit_church_link.eit_church_link.forget_user",
			"evangelizeit.connections.forget_login",
		],
	},
}

# A log keeps its owner, kind, date and page when its friend goes.
ignore_links_on_delete = ["Eit Log"]

# Download My Data gives a member the list and the replies with their own address. A data deletion request
# blanks the text of the list, and takes these replies back (doc_events). The owner of a reply says nothing
# here, because a member also saves replies for friends.
user_data_fields = [
	{"doctype": "Eit Friend", "redact_fields": ["first_name", "how_known", "next_step", "response_id"]},
	{"doctype": "Eit Log", "redact_fields": ["note"]},
	{"doctype": "Eit Response", "filter_by": "email", "redact_fields": ["email"]},
]

# Days that Log Settings keeps a row, through each controller's clear_old_logs.
default_log_clearing_doctypes = {
	"Eit Response": 730,
	"Eit Door Visit": 730,
}

# Scheduled jobs
# --------------

scheduler_events = {
	"cron": {
		"*/5 * * * *": ["evangelizeit.jobs.hand_over.run"],
	},
	"hourly": [
		"evangelizeit.jobs.reminders.send_member_digests",
		"evangelizeit.jobs.follow_up.send_follow_up_reminders",
	],
	"daily": [
		"evangelizeit.jobs.purge.remove_expired_friends",
		"evangelizeit.jobs.follow_up.blank_closed_replies",
	],
	"hourly_long": ["evangelizeit.jobs.church_sites.refresh"],
	"daily_long": ["evangelizeit.jobs.hand_over.run_daily"],
}

# IBTools connections (AGENTS.md, "Connections")
# ----------------------------------------------

# missionsit's Outreach page shows the member's own totals from this function.
ibt_outreach_totals = "evangelizeit.connections.get_my_totals"
