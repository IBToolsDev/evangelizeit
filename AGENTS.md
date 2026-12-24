# AGENTS.md

Notes for anyone, person or agent, who changes Evangelizeit. `README.md` says what the app does and how
to install it. This file holds the rules you can't see in a diff. When you break one, nothing fails right
away: a private list leaks, or a site without churchit stops working. So read it before you add a doctype,
a field, a hook, an endpoint, a job or a guest page.

## Where things are

| Path | What it holds |
| --- | --- |
| `evangelizeit/evangelizeit/doctype/` | The doctypes. Every name starts with "Eit ". |
| `evangelizeit/private.py` | The rules for private records: the base class, the permission hooks and the refusals. |
| `evangelizeit/connections.py`, `connection_states.py` | The one way to ask another IBTools app or a church, and what the member app shows about each connection. |
| `evangelizeit/contact.py` | The rules that a reply passes before it goes to a church. |
| `evangelizeit/church_sites/` | The connection to a churchit site on another server. |
| `evangelizeit/member.py` | A member's settings, kept as user defaults, and the key that stands for a member in an answer. |
| `evangelizeit/roles.py` | The Evangelism Leader role and the role checks. |
| `evangelizeit/sharing.py` | The words around a guest page and in its reply form. The guest page and Present both read them. |
| `evangelizeit/api/` | Whitelisted endpoints. `boot.py` is the GET that starts the member app. |
| `evangelizeit/jobs/` | Scheduled jobs. `hooks.py` says when each one runs. `hand_over.py` also acts when an app is uninstalled. |
| `evangelizeit/library/`, `evangelizeit/setup/pages/` | The pages that come with the app, one JSON file each. |
| `evangelizeit/setup/` | `sample_data.py` makes invented sample data and removes it again. `uninstall.py` removes what Frappe's uninstall leaves behind. |
| `evangelizeit/www/` | `/evangelize` (the shell of the member app) and the guest pages under `/g/`. |
| `frontend/` | The member app (Vue and frappe-ui). The build writes `evangelizeit/public/frontend/` and `evangelizeit/www/evangelize.html`, and git ignores both. |
| `frontend/src/data/phone.ts`, `outbox.ts` | What a member's phone keeps, and what waits there to be sent. |
| `docs/screenshots.py` | Takes the pictures of the manual into `evangelizeit/public/manual/`, and those that ibtools.org loads from `docs/assets/screenshots/` on develop. Keep their names. |
| `evangelizeit/tests/` | Tests that cover more than one doctype. `test_privacy.py` checks the rules below. |
| `manual/` | The user manual, in the format that Frappe Wiki syncs from a repository. |

## Private records

Eit Friend and Eit Log hold a member's list. Only the member who made a row, and Administrator, can read
it. Nobody else, not a leader and not a System Manager, can open, list, search, export, share, assign,
comment on or tag a row, in the app or in the desk. A System Manager can still run SQL in the System
Console and download backups, and the app tells members so.

A private doctype:

- extends `PrivateDocument` and is listed in `PRIVATE_DOCTYPES`, both in `private.py`
- has UUID naming and one permission row: All, if owner, with no share, export, print, email, report or
  import right
- has no title field and nothing in global search, and leaves `track_changes`, `track_seen`,
  `track_views`, import, rename, auto repeat and web view off
- links only to other Eit doctypes
- has an entry in `has_permission`, `permission_query_conditions` and `user_data_fields` in `hooks.py`

`PrivateDocument` sends no realtime event, writes no feed entry and refuses a share. After a delete it
blanks every field, so the Deleted Document holds no text. The app's own deletes use
`delete_permanently=True` and leave no Deleted Document at all.

`refuse_private_reference` stops any record that points to a private doctype, such as a Comment, a ToDo,
a File, a Notification or a Report. A saved Report counts because an Auto Email Report runs it with the
rights of whichever user it names. If you find another doctype that can point to, show, copy or send
records, add it to `REFERENCE_FIELDS` and to `doc_events` in `hooks.py`.

Other rules:

- A log never changes, so Eit Log has no write right.
- When a friend is deleted, their logs keep the owner, kind, date and page, and lose the friend and the
  note. That way the totals stay the same.
- A digest, reminder, push, error log or total holds counts only, never a friend's name.
- When a request fails, Frappe writes its form into the Error Log. So a save of these doctypes and of Eit
  Response forgets the form first. An endpoint that takes a friend's words begins with
  `frappe.local.form_dict.clear()`, and gives each argument a default, so that every call gets that far.
- When a user is deleted, their rows go too (`delete_user_records`).

## Roles

| Who | How the code knows | What they do |
| --- | --- | --- |
| Member | Any user who can sign in | Their own list, the pages, their visits |
| Leader | Evangelism Leader or System Manager (`roles.is_leader`) | Follow-up, Numbers, areas, connections |
| Page editor | A System Manager, or a desk user who also has Evangelism Leader (`roles.is_page_editor`) | Pages and settings in the desk |

The app's icon opens the desk pages for a page editor and `/evangelize` for everybody else (two entries in
`add_to_apps_screen`, and `roles.show_app_icon` for desk users who aren't page editors).

Evangelism Leader has no desk access. `roles.make_leader_role` makes the role on install and after each
migrate if it's missing, and otherwise only sets `desk_access` to 0. The role isn't a fixture, because
Frappe imports a Role fixture again on every migrate and undoes whatever an admin changed.

Never name another app's role in an Eit permission row. On a site without that app, Frappe would make it,
with desk access.

## Connections to other IBTools apps

Evangelizeit is complete on a site with only Frappe and Evangelizeit. Every feature works without another
app: replies stay in Evangelizeit, every member counts as an adult, reminders go out by email, and the site
counts as one church.

Connections follow `contracts/README.md` in the IBTools repository `ibit` (IBToolsDev/ibit). Only
`connections.py` asks another app. This app gives: outreach totals. It asks for: people, palette, church
finder. The page What Goes to the Church in the manual says what moves.

- The first part of `connections.py` and all of `tests/people_contract.py` are copies, so change them in
  `ibit` first. Before a release, update your clone of `ibit` and run
  `python3 ibit/contracts/check_copies.py <folder of this app>` (part 8 of the contract). It says "changed
  by hand" when a copy is wrong.
- Never check an app name, never import a module of another app, and never write a field name of another
  app. No answer never means no: `ask` is for something to show, and `call` for data that moves.
- Each connection has a switch in Eit Settings, off by default. While it is off, send nothing new there. The
  app on this site that gives people (`connect_people`, for the one app in `people_app`) and churchit on
  another website (`connect_church_sites`) are two connections, and while the first is on, the church
  websites rest. A withdrawal always goes out, because the friend asked for it. Part 6 of the contract names
  what else needs no switch.
- The adult age comes only from `connections.get_adult_age(church)`: the last number that the church gave,
  or 18 until one does. Never write 18 into a rule or a text.
- A new connection needs an entry in `CONNECTIONS` and a Check field in Eit Settings. Give the field a
  `depends_on` that reads `doc.__onload.switches`, so the form shows it only when the other app is there.
- A change that an older app can't follow gets a new function name beside the old one.

### Church websites

A church can run churchit on its own website. Its row is an Eit Church Site, and each member's sign-in
there is an Eit Church Link. A church on another website is written as `host/id`.

- Only `connections.py`, `api/church_sites.py`, `jobs/church_sites.py` and the Eit Church Site controller
  call a church website, and only through `church_sites/`. Its `web.py` refuses private addresses and
  redirects, so never use `requests` or `frappe.integrations`, and never set `eit_allow_local_church_sites`
  on a real site.
- Only a leader's sign-in adds a church website. A member connects only to one that a leader connected,
  because the replies of the member's own link go there (`sign_in.check_member_can_connect`).
- The site key and the member key never go to the app. Neither they nor anything about a friend goes into a
  log or a job argument. Log only the host, the call and the error code, with `connections.log_fault`.
- A signed POST goes out as `application/octet-stream`, so that Frappe at the church keeps the body out of
  `form_dict` and out of the metadata of an Error Log.

Another app copies this when its connection on one site works (part 9 of the contract). It takes
`church_sites/`, `api/church_sites.py`, `jobs/church_sites.py`, what `connections.py`, `jobs/hand_over.py`
and Eit Settings do for church websites, the doctypes Eit Church Site, Eit Church Site Church and Eit Church
Link with their hooks, and `tests/fake_church_site.py` with its tests. There it changes each name and text
with `eit` in it, `APP` in `client.py`, which the church office reads, and `CALLBACK` in `sign_in.py`, the
screen that ends a sign-in. churchit can approve an app only after somebody signed in from it.

## Follow-up

- `Eit Response.helper` is the person who makes the first contact, and it decides who can open a reply.
  Never trust `_assign`, because any member can make a ToDo on a reply. The field isn't called
  `assigned_to`, because Frappe's own assignment fills a field of that name without a check.
- Change a reply only through `api/follow_up.py`, `api/guest.py` or a job (`hand_over.work_on`), which lock
  its row. `refuse_app_fields` refuses a change to the fields that the app sets, from the desk or over REST.
- The app never asks a member about age. A member counts as an adult unless churchit says otherwise. Only a
  card has the gray "Under 18?": the reply form of a page (`parts/ReplyForm.vue`, and `is_minor` on the
  guest page) and a paper card. Keep it that quiet, and never make it a question that somebody has to answer.
- Someone under the adult age can answer like anyone else. `EitResponse.is_for_sharer` makes the reply
  wait for the leaders, they see a notice, and the church gets it with `is_adult` false. The notice
  recommends talking with a parent or guardian first. It never requires that, so keep it gray.
- Leaders work the replies of their own churches (`eit_response.can_lead`). While church websites answer, a
  reply that names no church is for every leader, such as one from before the connection. An app on this site
  gives it to its main church.
- Sent and Contacted means that the church has the record. Sent and Closed means that the church has also
  processed it. Failed waits for a leader (`retry` or `keep_here`), or ends by itself when the church
  processes the reply after all. `record_app` names the app or the church website that has the reply, or may
  have it, and gets the withdrawal.
- `EitResponse.blank` empties a reply and deletes for good what people and Frappe added to it. For a new
  field, or a doctype that can name a reply, `tests/test_taking_back.py` fails until you decide what happens
  to it (`KEPT_FIELDS`, `ADDED_DOCTYPES`, `LOG_DOCTYPES`).

## Visits

- A door is named by its key, `town|street|number` (`eit_area.get_door_key`), and not by its area. That's
  how a Do not visit holds for every team and every church, and stays when the area is deleted.
- Leaders work the areas of their own churches, the same way as replies (`eit_area.can_lead_area`). An
  area with no church is for every leader.
- An area is assigned with a ToDo, and any member can make a ToDo. So the ToDo only decides what shows on
  the Visits tab. The team of the area, a User Group, decides who can open it.
- A door visit has no name and no free text, and it never changes. A phone can send one late or twice, so
  it comes with the UUID and the time that the phone gave it.

## A member's settings

A member's settings (people a day, reminder hour, safe mode, share key and the rest) are user defaults. Read
and write them only through `evangelizeit/member.py`, which holds every key name. Don't use User Settings:
Frappe keeps those in Redis, and a cache clear loses them.

## Endpoints and the boot

- Keep endpoints small. Put the rules in a controller or a module, and call them from the endpoint.
- No answer holds the login of somebody else, because it is an email address. A person has a key and a name
  there: `member.get_person_key`, `member.get_names`, and `member.get_users_by_key` for the way back.
- Type every parameter of a whitelisted function, because Frappe checks the types. Don't take `**kwargs`:
  `/api/method` adds `cmd` to the arguments.
- A read is a GET and a write is a POST. Frappe rolls a GET back, so a GET that has to write sets
  `frappe.local.flags.commit = True`.
- `api/boot.py` is a contract with `frontend/src/data/boot.ts`. Add keys, but never rename or remove one.
  The phone keeps a copy of the boot, so it holds nothing private.

## Guest pages

- The guest pages are `/g/<slug>`, `/g/<slug>/<n>`, `/g/yes` and `/g/withdraw/<token>`. No page can have
  the slug `yes` or `withdraw` (`eit_page.RESERVED_SLUGS`).
- Keep every response under 100 KB. A Book or Scripture page shows one chapter at a time.
- A library page is public domain: the author died before 1956, and the work was first published before
  1931. Its text is a faithful copy of an old printing. Scripture is the KJV, or the WEB on sites in the
  United Kingdom.
- `insert_starter_pages` runs on install and never changes a page that exists, so a church's edits are
  safe. A page you add later reaches existing sites only through a patch.

## Drawings and motion

A drawing helps a screen say one thing. Keep them few: at most one on a screen, gray lines with one part in
`var(--accent)`, and hidden from screen readers.

- `parts/Empty.vue` shows one from `parts/Art.vue` where a screen has nothing to show yet.
- `parts/Sprout.vue` stands for what God makes grow: after the prayers of the day, in Numbers and in the
  pull to refresh. `parts/DoneCheck.vue` says that something worked.
- A motion plays once and is over in about a second. Only while something loads may one repeat. For a
  member who asks for less motion, `style.css` turns them off.
- A pull at the top of a phone screen loads the lists again. A screen that loads data of its own hands its
  load to `onRefresh()` in `data/refresh.ts`.
- `frontend/index.html` holds the opening screen. Its mark is the drawing of `parts/Mark.vue`.

## Words

- Every string a user sees goes through `_()` in Python and Jinja, and `__()` in the frontend.
- Write naturally, the way you would explain it to a colleague: plain words, sentences that flow, and no
  more detail than the reader needs. Text that a user sees stays short. Use US spelling, and never an em
  dash or an en dash. Scripture and the old books keep the spelling and dashes of their printing.
- The app never says prospect, lead, funnel, conversion, pipeline or seeker. It says friend, Talked,
  Invited, Come back and Hand over.
- After you change a string, run `bench generate-pot-file --app evangelizeit` and
  `bench update-po-files --app evangelizeit`, then write the Spanish in `evangelizeit/locale/es.po`. In the
  frontend, don't put a template string inside another one: Frappe then misses every later string in that
  file, and it stays English.

## The manual

Change the manual together with whatever a user sees. It has the format of churchit's manual, so that Frappe
Wiki's GitHub Sync can show both (its Docs folder is `manual`). `tests/test_manual.py` checks the format.

- Each folder is one part, and each file in it is a page with `title`, `emoji` and `sidebar_position` in its
  front matter. The file name becomes the address, so keep it. `manual/.wiki.json` is the sidebar.
- The wiki never shows the `README.md` of a folder: the address of the folder opens its first page. So keep
  that file to a line or two, put every fact on a page, and link to the page.
- Write for a church member or a leader, not for a developer. Say what to tap and what happens, with the
  words on the screen in bold. Leave out class names, hooks and file paths.
- Start a page with what the thing is and why someone uses it, then a picture, then a `##` heading for each
  task. Number the steps. Put rules that fit nowhere else under **Good to know**.
- Keep a paragraph on one line, and under about 80 words. The wiki makes a line break of every line end.
- Link the first mention of another feature with a relative path, such as `[Log](log.md)`. The wiki is a
  site of its own, so an address of the app, such as `/evangelize`, goes in backticks.
- Use few callouts, each with a title: `:::note[Example]`, `:::tip`, `:::caution` and, for what is lost for
  good, `:::danger`.
- A picture shows only the part of the screen that the text is about, in a light and a dark version. Add a
  `ManualShot` to `docs/screenshots.py`, run it on a site with only the sample data, and copy the `<picture>`
  of another page. Take the picture again when its screen changes.

## Doctype JSON

- When you edit a doctype JSON by hand, set `modified` to a later time, or migrate skips the file. Never
  set it in the future.
- Give each doctype a one-line `description`, and each field that isn't obvious one too.
- A Link to User stops that user from being deleted. Blank the link in a User `on_trash` hook, as
  `eit_response.forget_sharer` does for `shared_by`.

## Code and tests

- Start each Python file with the IBTools header:
  `# This source code is freely given for the sake of the gospel (Matthew 10:8)` and
  `# and is licensed under MIT No Attribution (MIT-0).`
- Use what Frappe already has: doctypes, hooks, permissions, ToDo, User Group, user defaults and Log
  Settings. Add a mechanism of your own only for a gap in Frappe or for security, and say why in its
  docstring.
- Tests use `from frappe.tests import IntegrationTestCase`, made-up names and `example.com` addresses.
- A test of code that commits enters `use_savepoints()` (`tests/transactions.py`), or its rows stay.
- Before a commit, run (`.pre-commit-config.yaml` pins ruff 0.8.1):

```bash
ruff check .
ruff format <changed files>
bench --site <test site> run-tests --app evangelizeit
```
