<div align="center">

<img src="./docs/evangelizeit-logo.svg" alt="EvangelizeIT logo" width="128" height="128" />

# EvangelizeIT

**Follow up every conversation about the gospel.**

Personal evangelism · part of the [IBTools](https://github.com/IBToolsDev) suite of open-source ministry tools · MIT-0

</div>

## What it is for

EvangelizeIT helps the members of a church tell their friends about Jesus Christ and follow up
faithfully. A member prays for a few friends each day, notes what happened, and shares a gospel page.
A friend can reply on that page and ask the church for help. Leaders see the replies that wait for a
first contact, plan visits from door to door, and see the totals of the work, with no names.

**Who it is for:** individual Christians, soul-winning teams and church outreach ministries.

## What it does

Members use the app at `/evangelize` on a phone or a computer. A phone can add it to the home screen,
and it works with no signal. Members and leaders need no desk access.

| Part | Who | What it does |
| --- | --- | --- |
| Today | Member | Up to 5 friends to pray for, in a new order each day, and the next steps that are due. |
| People | Member | A private list of first names. Each friend has how you know them, a next step and a date. |
| Log | Member | One tap to note a prayer, a talk, a tract, an invite, a visit or help that you gave. |
| Share | Member | Gospel pages and a library to show on your phone, send as a link or a QR code, or print. |
| Visits | Member, leader | The streets that a leader planned, with an outcome for each door and a Do not visit list. |
| Follow-up | Leader | Replies that wait for a first contact. Assign them, and close them with an outcome. |
| Numbers | Leader | Totals for 8 weeks, for the church or a team, with no names. |
| Guest page | Friend | A gospel page at `/g/<page>` that opens with no login, with a short reply form. |

When something is due, a member gets one email a day, at the hour that the member sets. Reminders
give counts, never names.

### A library to share

EvangelizeIT ships public-domain tracts, short books and Scripture, for example "All of Grace" by
C. H. Spurgeon and the Gospel of John. Each author died before 1956, and each work was first published
before 1931. The text is a faithful copy of an old printing. Scripture is the King James Version, and
sites in the United Kingdom get the World English Bible. Page editors can add the pages of your
church, and unpublish or delete the starter pages.

### Private by design

The list of a member is private. Church leaders cannot open it, search it, export it or get notices
about it, in the app or in the desk. Nothing about a friend goes to your church until the friend says
yes. When you remove someone, the app keeps no copy. A System Manager of the site and the people who
run the server can still reach every record, and backups keep copies until they expire.

## Alone or with other IBTools apps

EvangelizeIT is complete on a site with only Frappe and EvangelizeIT. Replies stay in EvangelizeIT,
reminders go by email, and the site counts as one church.

When another IBTools app is on the same site, a leader or a System Manager can connect it with one tap:
in the app under You, Connections, or in the desk in **Eit Settings**. Each connection stays off until
someone turns it on.

| App | What you get when you connect it |
| --- | --- |
| [churchit](https://churchit.app) | After the first contact, each friend who replied goes to the follow-up of your church as a Connection Card. Reminders can also come by push, and leaders see the replies of their own church. Members see EvangelizeIT in the churchit member app. |
| [missionsit](https://github.com/IBToolsDev/missionsit) | Your own totals show on the missionsit Outreach page. The guest page can show the churches near a friend. |

## Install

EvangelizeIT is a [Frappe Framework](https://frappe.io/framework) app. It needs Frappe 16.50 or later.
The build makes the member app, so the server needs Node and Yarn, as for every Frappe app with a
front end.

On a [Pilot](https://github.com/frappe/pilot) bench:

```bash
# Replace "church" with your bench name and church.example.org with your site.
pilot -b church get-app https://github.com/IBToolsDev/evangelizeit
pilot -b church frappe --site church.example.org install-app evangelizeit
```

On a plain bench, use `bench get-app https://github.com/IBToolsDev/evangelizeit` and
`bench --site <your-site> install-app evangelizeit`.

After you install it:

1. Give the Evangelism Leader role to your pastor and to the people in charge of outreach. Members
   need no role: each user who can sign in can use the app.
2. In the desk, open **Eit Settings**. Set the name of your ministry, the time for a first contact and
   the consent text that the reply form shows.
3. Tell your members to open `/evangelize` on their phones.

## The IBTools suite

Churchit (church management) · Evangelizeit (personal evangelism) · Campit (camp management) · Missionsit
(missionary tools) · Agencyit (missionary agencies) · Schoolit (school management) · Bibleit (Bible study tools)

## License

[MIT No Attribution (MIT-0)](LICENSE). Freely ye have received, freely give (Matthew 10:8).
