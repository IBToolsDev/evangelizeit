<div align="center">

<img src="./docs/evangelizeit-logo.svg" alt="Evangelizeit logo" width="128" height="128" />

# Evangelizeit

**Follow up every conversation about the gospel.**

Personal evangelism · part of the [IBTools](https://github.com/IBToolsDev) suite of open-source ministry tools · MIT-0

</div>

## What it is for

Evangelizeit helps church members tell their friends about Jesus Christ and follow up faithfully. You
pray for a few friends each day, note how a talk went and share a gospel page. A friend can answer on
that page and ask the church for help. Leaders see who still needs a first contact, plan door-to-door
visits, and see how the work is going in totals, never in names.

**Who it's for:** anyone who wants to share their faith, soul-winning teams and church outreach
ministries.

## What it does

Members use the app at `/evangelize`, on a phone or a computer. It can be added to a phone's home
screen, and it keeps working without a signal. Nobody needs access to the desk to use it.

| Part | Who | What it does |
| --- | --- | --- |
| Today | Members | A few friends to pray for, in a new order each day, and the next steps that are due. |
| People | Members | Your own private list of first names, with how you know each one and what comes next. |
| Log | Members | One tap to note a prayer, a talk, a tract, an invitation, a visit or help you gave. |
| Share | Members | Gospel pages and a small library to show on your phone, send as a link or a QR code, or print. |
| Visits | Members, leaders | The streets a leader has planned, a result for each door, and the homes that asked for no more visits. |
| Follow-up | Leaders | Replies that still need a first contact. Assign them, and close them with an outcome. |
| Numbers | Leaders | Totals for the last 8 weeks, for the church or a team, with no names. |
| Guest page | Friends | A gospel page that opens without a login, with a short reply form. |

When something is due, a member gets one email a day at the hour they chose. It gives numbers, never
names. The app comes in English and Spanish.

### A library to share

Evangelizeit comes with public-domain tracts, short books and Scripture, such as "All of Grace" by
C. H. Spurgeon and the Gospel of John. Every author died before 1956 and every work was first published
before 1931, so your church can print and share them freely. Scripture is the King James Version, or the
World English Bible on sites in the United Kingdom, where the Crown still holds the rights to the KJV.
You can add your church's own pages, and unpublish or delete the ones that came with the app.

### Private by design

A member's list is their own. Church leaders can't open it, search it or export it, in the app or in the
desk, and they never get a notice about it. Nothing about a friend reaches the church until that friend
says yes. When you remove someone, the app keeps no copy. A System Manager of the site and the people who
run the server can still reach every record, and backups keep copies until they expire.

## On its own or with other IBTools apps

Evangelizeit is complete on a site with only Frappe and Evangelizeit. Replies stay in Evangelizeit,
reminders go out by email, and the whole site counts as one church.

If your church also uses Churchit or Missionsit, connecting them takes a tap or two, in the app under
your name or in the desk in **Eit Settings**. Each connection has a switch of its own, and stays off until
a leader or a System Manager turns it on.

| App | What you get when you connect it |
| --- | --- |
| [Churchit](https://churchit.app) | After the first contact, a friend who replied can go on to your church office as a Connection Card, so the office can plan the next steps. |
| [Missionsit](https://github.com/IBToolsDev/missionsit) | Your own totals show on the Missionsit Outreach page, and a guest page can show churches near your friend. |

Your church's Churchit can be on this site or on a website of its own. If it's on its own website, enter
its address in the app and sign in there. The church office approves the connection once, and after that
each member can link their own account. When both apps are on one site, Evangelizeit also knows the church of
each member, so leaders see the replies of their own church, and members
find Evangelizeit in the menu of the Churchit member app. Once you connect the apps, reminders can also come
as phone notifications.

## Install

Evangelizeit is a [Frappe Framework](https://frappe.io/framework) app. It needs Frappe 16.50 or later. On
a live site, use 16.55 or later: before that, a page can show a server error when many people sign in at
the same moment, and after an app was uninstalled, some people may not be able to sign in. The build makes
the member app, so the server needs Node and Yarn, as for every Frappe app with a front end.

If the site has Churchit, update Churchit too. Evangelizeit works next to an older Churchit, but the two don't
connect.

On a [Pilot](https://github.com/frappe/pilot) bench:

```bash
# Replace "church" with your bench name and church.example.org with your site.
pilot -b church get-app https://github.com/IBToolsDev/evangelizeit
pilot -b church frappe --site church.example.org install-app evangelizeit
```

On a plain bench, use `bench get-app https://github.com/IBToolsDev/evangelizeit` and
`bench --site <your-site> install-app evangelizeit`.

After you install it:

1. Give the Evangelism Leader role to your pastor and the people in charge of outreach. Members don't
   need a role: anyone who can sign in can use the app.
2. In the desk, open **Eit Settings** and set the name of your ministry, how soon a reply should get a
   first contact, and the consent text for the reply form.
3. Ask your members to open `/evangelize` on their phones.

## Manual

The [manual](manual/README.md) has a part for everyone who uses the app:

- [Getting Started](manual/getting-started/): the first steps, and how to set up your church
- [For Members](manual/members/)
- [For Leaders](manual/leaders/)
- [For Page Editors](manual/page-editors/)
- [Connections](manual/connections/) to Churchit and Missionsit

## Screenshots

The pictures on ibtools.org come from `docs/assets/screenshots/`. After a change to a screen that they show,
take them again with `docs/screenshots.py`. The top of that file says how.

## The IBTools suite

Churchit (church management) · Evangelizeit (personal evangelism) · Campit (camp management) · Missionsit
(missionary tools) · Agencyit (missionary agencies) · Schoolit (school management) · Bibleit (Bible study tools)

## License

[MIT No Attribution (MIT-0)](LICENSE). Freely ye have received, freely give (Matthew 10:8).
