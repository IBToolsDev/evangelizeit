# AGENTS.md

Notes for anyone (person or agent) who changes EvangelizeIT. `README.md` tells what the app does and
how to install it. This file gives the rules that a diff does not show. When you break one of these
rules, nothing fails at once: a private list leaks, or a site without churchit stops working.

Read this file before you add a doctype, a field, a hook, an endpoint, a job or a guest page.

## Where things are

| Path | What it holds |
| --- | --- |
| `evangelizeit/evangelizeit/doctype/` | The doctypes of the module EvangelizeIT. Each name starts with "Eit ". |
| `evangelizeit/private.py` | The private-record rules: the base class, the permission hooks and the refusals. |
| `evangelizeit/connections.py` | The `ibt_*` hooks of other IBTools apps and the connection switches. |
| `evangelizeit/member.py` | The settings of a member, kept as user defaults. All key names are here. |
| `evangelizeit/roles.py` | The Evangelism Leader role and the role checks. |
| `evangelizeit/api/` | Whitelisted endpoints. `boot.py` is the GET that starts the member app. |
| `evangelizeit/jobs/` | Scheduled jobs. `hooks.py` names each job. |
| `evangelizeit/library/` | The public-domain starter pages, one JSON file for each page. |
| `evangelizeit/www/` | `/evangelize` (the shell of the member app) and the guest pages under `/g/`. |
| `frontend/` | The member app (Vue and frappe-ui). The build writes `evangelizeit/public/frontend/` and `evangelizeit/www/evangelize.html`. Git ignores both. |
| `evangelizeit/tests/` | Tests that cover more than one doctype. The privacy suite is `test_privacy.py`. |

## Private records

Eit Friend and Eit Log hold the list of a member. Only the member who made a row, and Administrator,
can read it. No other member, no leader and no System Manager can open, list, search, export, share,
assign, comment on or tag a row, in the app or in the desk. A System Manager can still run SQL in the
System Console and download backups, and the app says so.

A private doctype:

- extends `PrivateDocument` (`evangelizeit/private.py`) and is in `PRIVATE_DOCTYPES`.
- has UUID naming and one permission row: All, if owner. The row has no share, export, print, email,
  report or import right.
- has no title field and no field in global search. It does not set `track_changes`, `track_seen`,
  `track_views`, import, rename, auto repeat or web view.
- links only to Eit doctypes.
- has an entry in `has_permission`, `permission_query_conditions` and `user_data_fields` in
  `hooks.py`.

`PrivateDocument` sends no realtime event, writes no feed entry and refuses a share. After a delete,
it blanks every field, so the Deleted Document holds no text. The deletes of the app itself use
`delete_permanently=True`, so they write no Deleted Document.

`refuse_private_reference` refuses each record that points to a private doctype: a Comment, a ToDo, a
File, a Tag Link, a Notification, a Webhook, an Assignment Rule, a Communication, a Flow Knowledge
Source, a Report, an Automation Flow, a Milestone Tracker or a DuckDB Sync. A saved Report is refused
because an Auto Email Report runs it with the permissions of any user that it names. When you find
another doctype that can point to, show, copy or send records, add it to `REFERENCE_FIELDS` and to
`doc_events` in `hooks.py`.

Other rules:

- A log never changes: Eit Log has no write right.
- When a friend is deleted, the logs of that friend keep the owner, the kind, the date and the page.
  The friend and the note are blanked. The page stays, so the totals by title do not change.
- A digest, a reminder, a push, an error log and a total hold counts only, never the name of a friend.
- When a user is deleted, the rows of that user are deleted (`delete_user_records`).
- `evangelizeit/tests/test_privacy.py` checks these rules. Run it after each change to a private
  doctype, a permission, a hook or `private.py`.

## Roles

| Who | How the code knows | What they do |
| --- | --- | --- |
| Member | Any user who can sign in | Their own list, the pages, their visits |
| Leader | Evangelism Leader or System Manager (`roles.is_leader`) | Follow-up, Numbers, areas, connections |
| Page editor | A System Manager, or a desk user who also has Evangelism Leader (`roles.is_page_editor`) | Pages and settings in the desk |

Evangelism Leader has no desk access. `roles.make_leader_role` runs in `after_install` and
`after_migrate`. It makes the role when it is missing and sets only `desk_access` to 0. The role is not
a fixture: Frappe imports a Role fixture with force on each migrate, and that resets each field that an
admin changed (churchit lost the two-factor setting of its roles in this way).

No Eit permission row names a role of another app. On a site without that app, Frappe would make the
role as a desk role.

## Connections to other IBTools apps

EvangelizeIT is complete on a site with only Frappe and EvangelizeIT. Each feature has a path that
needs no other app: replies stay in EvangelizeIT, the age comes from the Start question, reminders go
by email, and the site counts as one church.

- Find another app only through an `ibt_*` hook, in `connections.py`. The last value of a hook wins.
  Never check an app name, never import a module of another app, and never write a field name of
  another app.
- Each connection has a switch in Eit Settings. The switch is off by default. While it is off, send
  nothing to that app, and call it for nothing that moves data.
- The age of a member (a safety rule) and the palette apply when the hook exists, connected or not.
- A new connection gets an entry in `CONNECTIONS` and a Check field in Eit Settings. The field has a
  `depends_on` that reads `frappe.boot.evangelizeit_connections`, so the desk shows it only when the
  app is on the site.

| Hook | Declared by | Use |
| --- | --- | --- |
| `ibt_people_provider` | churchit | Hand-over of replies, age, church of a member, push, contact line |
| `ibt_palette_style` | churchit | The colours of the church website |
| `ibt_church_finder` | missionsit | Nearby churches on the guest page |
| `ibt_outreach_page` | missionsit | Shows the Outreach switch |
| `ibt_outreach_totals` | EvangelizeIT | The totals of a member on the missionsit Outreach page |

A people provider module sets `INTERFACE = 1`. A provider with another value counts as no provider.

## Settings of a member

The settings of a member (people a day, reminder hour, safe mode, share key, age answer and the
others) are user defaults. Read and write them only through `evangelizeit/member.py`, which holds all
key names. Do not use User Settings: Frappe keeps them in Redis, and a cache clear loses them.

## Endpoints and the boot

- Keep an endpoint small. Put the rules in a controller or a module, and call them from the endpoint.
- Give each whitelisted function typed parameters, and no `**kwargs`: Frappe checks typed parameters,
  and `/api/method` adds `cmd` to the arguments.
- A read is a GET and a write is a POST. Frappe rolls back a GET, so a GET that must write sets
  `frappe.local.flags.commit = True`.
- `api/boot.py` is a contract with `frontend/src/data/boot.ts`. Add keys only. Do not rename or
  remove a key. The phone keeps a copy of the boot, so it holds nothing private.

## Guest pages

- The guest pages are `/g/<slug>`, `/g/<slug>/<n>` and `/g/withdraw/<token>`. A page cannot have the
  slug `withdraw` (`eit_page.RESERVED_SLUGS`).
- Each response stays under 100 KB. A Book or Scripture page shows one chapter for each request.
- A library page is public domain: the author died before 1956, and the work was first published
  before 1931. The text is a faithful copy of an old printing. Scripture is the KJV, with the WEB for
  sites in the United Kingdom.

## Words

- Every string that a user sees goes through `_()` in Python and Jinja, and `__()` in the frontend.
- Write naturally, the way you would explain it to a colleague: plain words, sentences that flow, and no
  more detail than the reader needs. Text that a user sees stays short. Never write an em dash or an en
  dash.
- The app never says prospect, lead, funnel, conversion, pipeline or seeker. It says friend, Talked,
  Invited, Come back and Hand over.

## Doctype JSON

- When you change a doctype JSON by hand, set `modified` to a later time, or migrate skips the file.
  Do not set a time in the future.
- Each doctype has a one-line `description`, and each field that is not obvious has one too.
- A Link to User stops the delete of that user. Blank the link in a User `on_trash` hook, as
  `eit_response.forget_sharer` does for `shared_by`.

## Code and tests

- Each Python file starts with the IBTools header:
  `# This source code is freely given for the sake of the gospel (Matthew 10:8)` and
  `# and is licensed under MIT No Attribution (MIT-0).`
- Use native Frappe parts first: doctypes, hooks, permissions, ToDo, User Group, user defaults and
  Log Settings. Add a new mechanism only for a gap in Frappe or for security, and give the reason in
  its docstring.
- Tests use `from frappe.tests import IntegrationTestCase`, invented names and `example.com`
  addresses.
- Before a commit, run:

```bash
ruff check .
ruff format <changed files>
bench --site <test site> run-tests --app evangelizeit
```

`.pre-commit-config.yaml` pins ruff 0.8.1.
