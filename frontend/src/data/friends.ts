import { dayjs } from "frappe-ui";
import { computed, reactive, ref, watch } from "vue";

import { formatDate } from "@/dates";

import { ApiError, call, isOffline } from "./api";
import { boot, updateMember } from "./boot";
import { isSafeMode, setSettings } from "./member";
import {
	LIST_DOCTYPES,
	type OutboxItem,
	type SaveState,
	callLater,
	discard,
	discardPrivate,
	insert,
	keep,
	loadItems,
	newUuid,
	onSent,
	refusedItems,
	replay,
	waitingItems,
} from "./outbox";
import {
	type FriendRow,
	type LogRow,
	erase,
	eraseOtherCopies,
	loadPhoneRecords,
	phoneFriends,
	phoneLogs,
	read,
	savePhoneFriends,
	savePhoneLogs,
	write,
} from "./phone";
import { __ } from "./translate";

/** The color of the circle with a person's initials. */
export type Tone = "gray" | "blue" | "green" | "amber" | "red" | "violet";

/** A person on the member's private list (Eit Friend). */
export interface Friend {
	name: string;
	first_name: string;
	how_known: string;
	tone: Tone;
	on_prayer_list: boolean;
	/** The verse the member prays for this person: a number in VERSES from 1, or 0 for the verse of the day. */
	verse: number;
	last_prayed_on: string | null;
	last_touched_on: string;
	/** The person leaves the list after this day, unless the member keeps them. */
	keep_until: string;
	next_step: string | null;
	next_on: string | null;
	/** Under 18, or the member is: kept on this phone only, never sent, shared or handed over. */
	is_minor: boolean;
	/** What the member sees after "Ask the church to help", or null before. */
	help_status: string | null;
	/** True when the church has a reply with the person's name, and not only a link that was sent. */
	is_with_team: boolean;
}

export { VERSES } from "./verses";

/** The member sees the Keep prompt this many days before a person leaves the list. */
export const KEEP_PROMPT_DAYS = 7;
/** What a first name never holds (the server refuses it too). */
export const NOT_A_FIRST_NAME = /[@\d]/;

const TONES: Tone[] = ["amber", "green", "blue", "violet", "red"];
const FRIEND_API = "evangelizeit.api.friends";
const SET_SETTINGS = "evangelizeit.api.member.set_settings";

/** The copy of the server's list. */
const serverRows = ref<FriendRow[]>([]);
/** Counts the changes to the copy, so that an older answer of the server never replaces a newer one. */
let changes = 0;

/** True until the list is read from this phone or the server. */
export const isLoading = ref(true);
/** True when the list is empty only because it loads with a signal (safe mode, or a new phone). */
export const isListAway = ref(false);
/** The day that the screens show, as YYYY-MM-DD. It moves on when the app comes back the next day. */
export const today = ref(dayjs().format("YYYY-MM-DD"));

/** A member under 18 keeps the whole list on this phone. */
export const isMinorMember = computed(() => boot.member?.age === "minor");

/** The member's list, newest first: the server's copy with the changes that wait, and the phone's own. */
export const friends = reactive<Friend[]>([]);

const rows = computed(() => {
	const fromServer = isMinorMember.value ? [] : waitingItems.value.reduce(applyItem, serverRows.value);
	return [...phoneFriends.value, ...fromServer].sort((a, b) => b.creation.localeCompare(a.creation));
});

watch(
	rows,
	() => friends.splice(0, friends.length, ...rows.value.map(toFriend)),
	{ immediate: true, deep: true },
);

/** One person on the list. */
export function getFriend(name: string): Friend | undefined {
	return friends.find((friend) => friend.name === name);
}

/** True when the member tapped "I prayed" for the person today. */
export function hasPrayedToday(friend: Friend): boolean {
	return friend.last_prayed_on === today.value;
}

/** The people on the daily prayer list, in the order of today. */
export const prayerList = computed(() => sortForDay(friends.filter((friend) => friend.on_prayer_list), today.value));

/**
 * The people to pray for today, as many as the member chose (3 or 5). Who is prayed for today stays among
 * them; the others fill the places in the order of today, which is the same all day and new each day.
 */
export const todaysFriends = computed(() => {
	const list = prayerList.value;
	const prayed = list.filter(hasPrayedToday);
	const chosen = [...prayed, ...list.filter((friend) => !hasPrayedToday(friend))].slice(0, boot.member.people_per_day);
	return list.filter((friend) => chosen.includes(friend));
});

/** The people whom the member prays for tomorrow. */
export const tomorrowsFriends = computed(() => {
	const tomorrow = dayjs(today.value).add(1, "day").format("YYYY-MM-DD");
	const left = prayerList.value.filter((friend) => !hasPrayedToday(friend));
	const list = sortForDay(left.length >= boot.member.people_per_day ? left : prayerList.value, tomorrow);
	return list.slice(0, boot.member.people_per_day);
});

/** People who leave the list in the next 7 days, the first to leave first. */
export const staleFriends = computed(() => {
	const soon = dayjs(today.value).add(KEEP_PROMPT_DAYS, "day").format("YYYY-MM-DD");
	return friends.filter((friend) => friend.keep_until <= soon).sort((a, b) => a.keep_until.localeCompare(b.keep_until));
});

/** Add a person by first name. A person under 18 stays on this phone. */
export async function addFriend(firstName: string, howKnown: string, isMinor: boolean): Promise<{ name: string; state: SaveState }> {
	const first_name = firstName.trim();
	if (NOT_A_FIRST_NAME.test(first_name)) {
		throw new ApiError(__("Write only a first name, with no email address or number."), 0, "ValidationError");
	}
	const how_known = howKnown || __("A friend");
	if (!isMinor && !isMinorMember.value) {
		return insert("Eit Friend", { first_name, how_known, on_prayer_list: 1 }, __("Add {0}", [first_name]));
	}

	refusePhoneOnlyInSafeMode();
	const row = { ...emptyRow(newUuid(), today.value), first_name, how_known };
	await savePhoneFriends([...phoneFriends.value, row]);
	return { name: row.name, state: "sent" };
}

/** Change a person's name, how the member knows them, their verse or their place on the prayer list. */
export function updateFriend(
	friend: Friend,
	values: Partial<Pick<Friend, "first_name" | "how_known" | "verse" | "on_prayer_list" | "next_step" | "next_on">>,
): Promise<SaveState> {
	const changed: Record<string, unknown> = { ...values };
	if (values.on_prayer_list !== undefined) changed.on_prayer_list = values.on_prayer_list ? 1 : 0;
	if (values.next_step !== undefined) changed.next_step = values.next_step ?? "";
	if (values.next_on !== undefined) changed.next_on = values.next_step === null ? null : (values.next_on?.slice(0, 10) ?? null);
	return changeFriend(friend, "update_friend", { changes: changed }, __("Change {0}", [friend.first_name]));
}

/** Remove a person and everything the member wrote about them. */
export async function removeFriend(friend: Friend): Promise<void> {
	const name = friend.name;
	if (isPhoneOnly(name)) {
		await savePhoneFriends(phoneFriends.value.filter((row) => row.name !== name));
		await savePhoneLogs(phoneLogs.value.map((log) => (log.friend === name ? { ...log, friend: null, note: "" } : log)));
		return;
	}

	// What waits about this person leaves the phone now; a log keeps only its kind and day, as on the server.
	const mine = () => [...waitingItems.value, ...refusedItems.value];
	for (const item of mine().filter((other) => other.doc.friend === name)) {
		await keep({ ...item, after: undefined, label: __("A note"), doc: { ...item.doc, friend: null, note: "" } });
	}
	for (const item of mine().filter((other) => other.id === name || (other.doctype === "Eit Friend" && other.doc.name === name))) {
		await discard(item);
	}
	await setServerRows(serverRows.value.filter((row) => row.name !== name));
	await callLater(`${FRIEND_API}.remove_friend`, "Eit Friend", { name }, __("Remove from your list"));
}

/** "I prayed": a prayer counts as a touch, so the person stays on the list. */
export function prayFor(friend: Friend): Promise<SaveState> {
	return saveLog({ kind: "Prayed", friend: friend.name, note: "" }, __("Prayed for {0}", [friend.first_name]));
}

/** Keep a person who had no update for a long time. */
export function keepFriend(friend: Friend): Promise<SaveState> {
	return changeFriend(friend, "keep_friend", {}, __("Keep {0}", [friend.first_name]));
}

/** Set the next step and its day, or clear it with null. */
export function setNextStep(friend: Friend, step: string | null, on: string | null): Promise<SaveState> {
	return updateFriend(friend, { next_step: step, next_on: on });
}

/** Note how the member asked the church to help: the day they sent a link, or the reply that has the name. */
export function noteHelp(friend: Friend, changes: Partial<Pick<FriendRow, "link_sent_on" | "response_id">>): Promise<SaveState> {
	return changeFriend(friend, "update_friend", { changes }, __("Change {0}", [friend.first_name]));
}

/** True for a record that never leaves this phone. */
export function isPhoneOnly(friend: string | null): boolean {
	return isMinorMember.value || phoneFriends.value.some((row) => row.name === friend);
}

/** A log as the member writes it. */
export interface NewLog {
	kind: string;
	friend: string | null;
	note: string;
	page?: string;
	page_title?: string;
}

/** Save a log, on the server or on this phone only; a log is a touch of the friend (logs.ts). */
export async function saveLog(log: NewLog, label: string): Promise<SaveState> {
	const name = newUuid();
	const occurred_at = dayjs().format("YYYY-MM-DD HH:mm:ss");
	if (isPhoneOnly(log.friend)) {
		refusePhoneOnlyInSafeMode();
		const day = occurred_at.slice(0, 10);
		const touched = phoneFriends.value.map((row) => (row.name === log.friend ? touch(row, day, log.kind === "Prayed") : row));
		await savePhoneFriends(touched);
		const row: LogRow = { name, kind: log.kind, friend: log.friend, note: log.note, page_title: log.page_title ?? "", occurred_at };
		await savePhoneLogs([row, ...phoneLogs.value]);
		return "sent";
	}

	const params = { name, occurred_at, ...log, friend: log.friend || null };
	const { state } = await callLater("evangelizeit.api.logs.add_log", "Eit Log", params, label, { id: name, after: getPendingInsert(log.friend) });
	return state;
}

/**
 * Read the list: from this phone first, then from the server when there is a signal. Safe mode reads only
 * the server.
 */
export async function loadFriends(): Promise<void> {
	await loadItems();
	applyWaitingSettings();
	await eraseOtherCopies();
	if (isSafeMode.value) await forgetPrivateRecords();
	await loadPhoneRecords();
	await removeExpiredPhoneFriends();
	if (!isSafeMode.value) serverRows.value = (await read<FriendRow[]>("copy")) ?? [];
	const hasCopy = serverRows.value.length > 0;
	if (hasCopy || isMinorMember.value) isLoading.value = false;
	await refreshFriends();
	isLoading.value = false;
}

/** A setting that waits for a signal holds already: safe mode turned on with no signal. */
function applyWaitingSettings(): void {
	if (waitingItems.value.some((item) => item.method === SET_SETTINGS && item.doc.safe_mode === true)) updateMember({ safe_mode: true });
}

/** Ask the server for the list again. With no signal, the copy stays. */
export async function refreshFriends(): Promise<void> {
	if (isMinorMember.value) return;
	try {
		for (let attempt = 0; attempt < 3; attempt++) {
			const before = changes;
			const fresh = await call<FriendRow[]>(`${FRIEND_API}.get_friends`, {}, "GET");
			if (before === changes) {
				isListAway.value = false;
				await setServerRows(fresh);
				return;
			}
		}
	} catch (error) {
		if (!(error instanceof ApiError)) throw error;
		isListAway.value = !serverRows.value.length && !isMinorMember.value;
	}
}

/** Safe mode: send what waits, then keep nothing private on this phone. */
export async function forgetPrivateRecords(): Promise<void> {
	await replay();
	await discardPrivate();
	phoneFriends.value = [];
	phoneLogs.value = [];
	await erase("copy", "friends", "logs");
}

/** Turn safe mode on, also with no signal: the setting then waits, and the phone forgets the list now. */
export async function turnOnSafeMode(): Promise<void> {
	try {
		await setSettings({ safe_mode: true });
	} catch (error) {
		if (!(error instanceof ApiError && error.isNetworkError)) throw error;
		updateMember({ safe_mode: true });
		await callLater(SET_SETTINGS, "", { safe_mode: true }, __("Keep nothing on this phone"));
	}
}

/** How many entries turning safe mode on deletes from this phone, with nowhere else to keep them. */
export function countLostBySafeMode(): number {
	const unsent = isOffline.value ? waitingItems.value.filter((item) => item.doctype).length : 0;
	return unsent + phoneFriends.value.length;
}

/** Delete the whole list, on the server and on this phone. */
export async function deleteList(): Promise<void> {
	if (hasServerList()) await call(`${FRIEND_API}.delete_my_list`);
	await discardPrivate(LIST_DOCTYPES);
	phoneFriends.value = [];
	phoneLogs.value = [];
	serverRows.value = [];
	changes += 1;
	await erase("copy", "friends", "logs");
}

/** The whole list as a spreadsheet (CSV): the friends, what happened and the notes. */
export async function getListFile(): Promise<Blob> {
	const server = hasServerList()
		? await call<{ friends: FriendRow[]; logs: LogRow[] }>(`${FRIEND_API}.get_my_list`, {}, "GET")
		: { friends: [] as FriendRow[], logs: [] as LogRow[] };
	const people = [...phoneFriends.value, ...server.friends];
	const logs: LogRow[] = [...phoneLogs.value, ...server.logs];
	const names = new Map(people.map((row) => [row.name, row]));
	const header = [__("First name"), __("How you know them"), __("Next step"), __("Next step on"), __("What happened"), __("When"), __("Note")];
	const lines = logs.map((log) => {
		const row = names.get(log.friend ?? "");
		return [row?.first_name, row?.how_known, row?.next_step, row?.next_on, __(log.kind), log.occurred_at.slice(0, 10), log.note];
	});
	const logged = new Set(logs.map((log) => log.friend));
	lines.push(...people.filter((row) => !logged.has(row.name)).map((row) => [row.first_name, row.how_known, row.next_step, row.next_on, "", "", ""]));
	const text = [header, ...lines].map((line) => line.map(toCell).join(",")).join("\r\n");
	// The byte order mark makes spreadsheet apps read the accents.
	return new Blob(["\ufeff", text], { type: "text/csv;charset=utf-8" });
}

/**
 * A member under 18 can still have friends on the server from before the church knew the age, so ask for
 * them with a signal. With none, the phone's own list is all that there is to act on.
 */
function hasServerList(): boolean {
	return !isMinorMember.value || !isOffline.value;
}

/** A CSV cell. A leading =, +, - or @ would run as a formula in a spreadsheet. */
function toCell(value: string | null | undefined): string {
	const text = String(value ?? "");
	const cell = /^[=+\-@\t\r]/.test(text) ? "'" + text : text;
	return `"${cell.replaceAll('"', '""')}"`;
}

/** A change of one person, on the phone or through the outbox. */
async function changeFriend(friend: Friend, method: string, params: Record<string, unknown>, label: string): Promise<SaveState> {
	if (isPhoneOnly(friend.name)) {
		const values = (params.changes ?? {}) as Partial<FriendRow>;
		const changed = phoneFriends.value.map((row) => (row.name === friend.name ? touch({ ...row, ...values }, today.value) : row));
		await savePhoneFriends(changed);
		return "sent";
	}

	const { state } = await callLater(`${FRIEND_API}.${method}`, "Eit Friend", { name: friend.name, ...params }, label, {
		after: getPendingInsert(friend.name),
	});
	return state;
}

/** The id of the waiting insert of a new friend, which goes before every change of that friend. */
function getPendingInsert(friend: string | null): string | undefined {
	return waitingItems.value.find((item) => item.id === friend && item.doctype === "Eit Friend")?.id;
}

/** The list after one change of the outbox: the same rules as the server. */
function applyItem(list: FriendRow[], item: OutboxItem): FriendRow[] {
	const day = dayjs(item.created).format("YYYY-MM-DD");
	const change = (name: unknown, update: (row: FriendRow) => FriendRow) => list.map((row) => (row.name === name ? update(row) : row));

	if (item.doctype === "Eit Friend" && !item.method) {
		if (list.some((row) => row.name === item.id)) return list;
		return [...list, { ...emptyRow(item.id, day), ...(item.doc as Partial<FriendRow>), creation: dayjs(item.created).format("YYYY-MM-DD HH:mm:ss") }];
	}
	if (item.method === `${FRIEND_API}.update_friend`) return change(item.doc.name, (row) => touch({ ...row, ...(item.doc.changes as Partial<FriendRow>) }, day));
	if (item.method === `${FRIEND_API}.keep_friend`) return change(item.doc.name, (row) => touch(row, day));
	if (item.method === `${FRIEND_API}.remove_friend`) return list.filter((row) => row.name !== item.doc.name);
	if (item.doctype === "Eit Log" && item.doc.friend) {
		const occurred = String(item.doc.occurred_at).slice(0, 10);
		return change(item.doc.friend, (row) => touch(row, occurred, item.doc.kind === "Prayed"));
	}
	return list;
}

/** A prayer, a log or a change: the dates move on, never back. */
function touch(row: FriendRow, day: string, isPrayer = false): FriendRow {
	const keepUntil = dayjs(day).add(boot.settings.keep_friend_days, "day").format("YYYY-MM-DD");
	const latest = (a: string | null, b: string) => (a && a > b ? a : b);
	return {
		...row,
		last_touched_on: latest(row.last_touched_on, day),
		keep_until: latest(row.keep_until, keepUntil),
		last_prayed_on: isPrayer ? latest(row.last_prayed_on, day) : row.last_prayed_on,
	};
}

function emptyRow(name: string, day: string): FriendRow {
	const row: FriendRow = {
		name,
		first_name: "",
		how_known: "",
		on_prayer_list: 1,
		verse: 0,
		next_step: "",
		next_on: null,
		last_prayed_on: null,
		last_touched_on: "",
		keep_until: "",
		response_id: null,
		link_sent_on: null,
		creation: dayjs().format("YYYY-MM-DD HH:mm:ss"),
	};
	return touch(row, day);
}

function toFriend(row: FriendRow): Friend {
	const hash = getHash(row.name);
	return {
		name: row.name,
		first_name: row.first_name,
		how_known: row.how_known || "",
		tone: TONES[hash % TONES.length],
		on_prayer_list: Boolean(row.on_prayer_list),
		verse: row.verse || 0,
		last_prayed_on: row.last_prayed_on,
		last_touched_on: row.last_touched_on,
		keep_until: row.keep_until,
		next_step: row.next_step || null,
		next_on: row.next_on,
		is_minor: isPhoneOnly(row.name),
		help_status: getHelpStatus(row),
		is_with_team: Boolean(row.response_id),
	};
}

function getHelpStatus(row: FriendRow): string | null {
	if (row.response_id) return __("The follow-up team has their name.");
	if (!row.link_sent_on) return null;
	const day = formatDate(row.link_sent_on, "dayMonth");
	return __("You sent {0} the link on {1}. The church sees a name only after {0} says yes.", [row.first_name, day]);
}

/** A stable shuffle: the same order all day for this member, and a new one the next day. */
function sortForDay(list: Friend[], day: string): Friend[] {
	const rank = new Map(list.map((friend) => [friend.name, getHash(`${day}|${boot.user.name}|${friend.name}`)]));
	return [...list].sort((a, b) => rank.get(a.name)! - rank.get(b.name)!);
}

function getHash(text: string): number {
	let hash = 2166136261;
	for (const character of text) hash = Math.imul(hash ^ character.codePointAt(0)!, 16777619);
	return hash >>> 0;
}

async function setServerRows(list: FriendRow[]): Promise<void> {
	serverRows.value = list;
	changes += 1;
	if (!isSafeMode.value && !isMinorMember.value) await write("copy", list);
}

/** Refuse a record that would stay only on this phone while safe mode keeps nothing on it. */
function refusePhoneOnlyInSafeMode(): void {
	if (!isSafeMode.value) return;
	throw new ApiError(
		__("This would be kept on this phone only, and Keep nothing on this phone is on, so it cannot be saved."),
		0,
		"ValidationError",
	);
}

async function removeExpiredPhoneFriends(): Promise<void> {
	const gone = new Set(phoneFriends.value.filter((row) => row.keep_until < today.value).map((row) => row.name));
	if (!gone.size) return;
	await savePhoneFriends(phoneFriends.value.filter((row) => !gone.has(row.name)));
	await savePhoneLogs(phoneLogs.value.map((log) => (gone.has(log.friend ?? "") ? { ...log, friend: null, note: "" } : log)));
}

onSent((item) => {
	if (item.doctype) setServerRows(applyItem(serverRows.value, item));
});

watch(isSafeMode, (safe) => {
	if (safe) forgetPrivateRecords();
});

document.addEventListener("visibilitychange", () => {
	if (document.visibilityState !== "visible") return;
	today.value = dayjs().format("YYYY-MM-DD");
	refreshFriends();
});
window.addEventListener("online", () => replay().then(refreshFriends));
