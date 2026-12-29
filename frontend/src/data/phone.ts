import { createStore, del, get, keys, set } from "idb-keyval";
import { shallowRef } from "vue";

import { boot } from "./boot";

/**
 * What this phone keeps of the member's list, in IndexedDB: a copy of the friends on the server, and the
 * records that never leave the phone (an earlier version of the app kept the list of some members so).
 * Safe mode keeps none of it. Every key holds the user, so one member never reads another's.
 */
const store = createStore("evangelizeit-list", "records");

export type Part = "copy" | "friends" | "logs";

/** A row of a friend, as the server sends it (api/friends.py) and as the phone keeps it. */
export interface FriendRow {
	name: string;
	first_name: string;
	how_known: string;
	on_prayer_list: number;
	verse: number;
	next_step: string;
	next_on: string | null;
	last_prayed_on: string | null;
	last_touched_on: string;
	keep_until: string;
	response_id: string | null;
	link_sent_on: string | null;
	creation: string;
}

/** A log that stays on the phone. */
export interface LogRow {
	name: string;
	kind: string;
	friend: string | null;
	page_title: string;
	note: string;
	occurred_at: string;
}

/** The friends that never leave this phone. */
export const phoneFriends = shallowRef<FriendRow[]>([]);
/** The logs that never leave this phone. */
export const phoneLogs = shallowRef<LogRow[]>([]);

/** Read one part for the signed-in member. */
export function read<T>(part: Part): Promise<T | undefined> {
	return get<T>(`${part}:${boot.user.name}`, store);
}

/** Keep one part for the signed-in member, as plain JSON: IndexedDB cannot keep Vue's proxies. */
export function write(part: Part, value: unknown): Promise<void> {
	return set(`${part}:${boot.user.name}`, JSON.parse(JSON.stringify(value)), store);
}

/** Delete parts of the signed-in member's list from this phone. */
export async function erase(...parts: Part[]): Promise<void> {
	await Promise.all(parts.map((part) => del(`${part}:${boot.user.name}`, store)));
}

/** Delete the server copies of other users who used this browser. Their phone-only records stay theirs. */
export async function eraseOtherCopies(): Promise<void> {
	const others = (await keys<string>(store)).filter((key) => key.startsWith("copy:") && key !== `copy:${boot.user.name}`);
	await Promise.all(others.map((key) => del(key, store)));
}

/** Load the records that stay on this phone. */
export async function loadPhoneRecords(): Promise<void> {
	phoneFriends.value = (await read<FriendRow[]>("friends")) ?? [];
	phoneLogs.value = (await read<LogRow[]>("logs")) ?? [];
}

export async function savePhoneFriends(rows: FriendRow[]): Promise<void> {
	phoneFriends.value = rows;
	await write("friends", rows);
}

export async function savePhoneLogs(rows: LogRow[]): Promise<void> {
	phoneLogs.value = rows;
	await write("logs", rows);
}
