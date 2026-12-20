import { toast } from "frappe-ui";
import { createStore, del, set, values } from "idb-keyval";
import { computed, ref, shallowRef } from "vue";

import { ApiError, call, getSessionUser, sessionExpired } from "./api";
import { boot, refreshBoot } from "./boot";
import { isSafeMode } from "./member";
import { __ } from "./translate";

/** One new record that waits on this phone until the server takes it. */
export interface OutboxItem {
	/** The UUID made on this phone: the item's key, and the name of the record on the server. */
	id: string;
	/** The user who saved it. Only that user can send it; anyone else can only discard it. */
	user: string;
	doctype: string;
	doc: Record<string, unknown>;
	/** What the list of saved items shows, such as "Talked: Marcus". */
	label: string;
	created: number;
	/** Why the server refused it. Empty while it waits to be sent. */
	refused: string;
}

/** "sent" when the server has the record, "saved" when it waits on this phone. */
export type SaveState = "sent" | "saved";

/** Safe mode never keeps these on the phone. */
const PRIVATE_DOCTYPES = ["Eit Friend", "Eit Log"];

const store = createStore("evangelizeit-outbox", "items");
/** Plain objects, replaced and never changed in place: IndexedDB cannot keep Vue's reactive proxies. */
const items = shallowRef<OutboxItem[]>([]);
const mine = computed(() => items.value.filter((item) => item.user === boot.user.name));

/** The member's items that wait to be sent. */
export const unsentCount = computed(() => mine.value.filter((item) => !item.refused).length);
/** The member's items that the server refused. The member can try again or discard them. */
export const refusedItems = computed(() => mine.value.filter((item) => item.refused));
/** Items that another user saved on this phone. They can only be discarded. */
export const otherUsersItems = computed(() => items.value.filter((item) => item.user !== boot.user.name));
/** True while items are on their way. */
export const isSending = ref(false);

let running: Promise<number> | null = null;
let next: Promise<number> | null = null;

/**
 * Save a new record: on this phone first, then on the server when there is a signal. A record that the
 * server refuses stays in the refused list and fails with the server's message. Safe mode keeps no Eit
 * Friend or Eit Log on the phone: it sends the record at once and fails when there is no signal.
 */
export async function insert(doctype: string, doc: Record<string, unknown>, label: string): Promise<{ name: string; state: SaveState }> {
	const plainDoc = JSON.parse(JSON.stringify(doc)) as Record<string, unknown>;
	const item: OutboxItem = { id: newUuid(), user: boot.user.name, doctype, doc: plainDoc, label, created: Date.now(), refused: "" };
	if (isSafeMode.value && PRIVATE_DOCTYPES.includes(doctype)) {
		await send(item).catch((error) => {
			if (error instanceof ApiError && error.isNetworkError) {
				throw new ApiError(__("No signal. With Keep nothing on this phone on, this saves only with a signal."), 0, error.type);
			}
			throw error;
		});
		return { name: item.id, state: "sent" };
	}
	await set(item.id, item, store);
	items.value = [...items.value, item];
	await replay();
	const kept = items.value.find((other) => other.id === item.id);
	if (kept?.refused) throw new ApiError(kept.refused, 417, "ValidationError");
	return { name: item.id, state: kept ? "saved" : "sent" };
}

/**
 * Send the member's waiting items, oldest first, and resolve with how many the server took. One run at a
 * time in this tab, and one in all tabs where the browser has Web Locks; a call during a run starts one
 * more run after it. A run stops at the first item that cannot go yet (no signal, a server error, or an
 * ended session) and the items wait for the next trigger.
 */
export function replay(): Promise<number> {
	if (!running) {
		running = withLock(sendWaiting).finally(() => (running = null));
		return running;
	}
	next ??= running
		.catch(() => 0)
		.then(() => {
			next = null;
			return replay();
		});
	return next;
}

/** Send the items whenever the app opens, the signal comes back or the app comes back into view. */
export function startOutbox(): void {
	const sendInBackground = () =>
		replay().then((sent) => {
			if (sent) toast.success(sent === 1 ? __("1 saved entry sent") : __("{0} saved entries sent", [sent]));
		});
	window.addEventListener("online", sendInBackground);
	document.addEventListener("visibilitychange", () => document.visibilityState === "visible" && sendInBackground());
	sendInBackground();
}

/** Put a refused item back in the queue and send it again. */
export async function retry(item: OutboxItem): Promise<void> {
	await keep({ ...item, refused: "" });
	await replay();
}

/** Delete an item from this phone without sending it. */
export async function discard(item: OutboxItem): Promise<void> {
	await del(item.id, store);
	items.value = items.value.filter((kept) => kept.id !== item.id);
}

/** Delete every item of the member, when the member signs out. */
export async function discardMine(): Promise<void> {
	await Promise.all(mine.value.map((item) => discard(item)));
}

/** Load the items kept on this phone, for the counts on every screen. */
export async function loadItems(): Promise<void> {
	items.value = (await values<OutboxItem>(store)).sort((a, b) => a.created - b.created);
}

async function sendWaiting(): Promise<number> {
	await loadItems();
	const waiting = mine.value.filter((item) => !item.refused);
	if (!waiting.length) return 0;
	if (getSessionUser() === "Guest") {
		// The session ended with no request to say so: ask the member to sign in.
		sessionExpired.value = true;
		return 0;
	}
	// Another user signed in on this browser: the items wait (session.ts reloads the app for that user).
	if (getSessionUser() !== boot.user.name) return 0;

	let sent = 0;
	isSending.value = true;
	try {
		for (const item of waiting) {
			const result = sessionExpired.value ? "wait" : await sendOne(item);
			if (result === "wait") break;
			if (result === "sent") sent += 1;
		}
	} finally {
		isSending.value = false;
	}
	return sent;
}

/** Send one item: "sent" (also when an earlier run sent it), "refused" by the server, or "wait" for later. */
async function sendOne(item: OutboxItem): Promise<"sent" | "refused" | "wait"> {
	try {
		await send(item).catch(async (error) => {
			// The CSRF token belongs to an older session, or the app opened with no signal and has none yet.
			if (!(error instanceof ApiError && error.type === "CSRFTokenError")) throw error;
			await refreshBoot();
			await send(item);
		});
	} catch (error) {
		if (!(error instanceof ApiError)) throw error;
		if (mustWait(error)) return "wait";
		// 409: the record exists, so an earlier run (or another tab) sent it.
		if (error.status !== 409) {
			await keep({ ...item, refused: error.message });
			return "refused";
		}
	}
	await discard(item);
	return "sent";
}

function send(item: OutboxItem): Promise<unknown> {
	return call(`/api/resource/${encodeURIComponent(item.doctype)}`, { ...item.doc, name: item.id });
}

/** No answer, an ended session, too many requests or a server fault: the same request can go again later. */
function mustWait(error: ApiError): boolean {
	return error.isNetworkError || sessionExpired.value || [401, 408, 429].includes(error.status) || error.status >= 500;
}

async function keep(item: OutboxItem): Promise<void> {
	await set(item.id, item, store);
	items.value = items.value.map((kept) => (kept.id === item.id ? item : kept));
}

/** One run at a time, also across tabs of the app. */
async function withLock(task: () => Promise<number>): Promise<number> {
	return navigator.locks ? await navigator.locks.request("evangelizeit-outbox", task) : task();
}

/** A random UUID. crypto.randomUUID needs a secure context, so a site on plain HTTP builds one itself. */
function newUuid(): string {
	if (typeof crypto.randomUUID === "function") return crypto.randomUUID();
	const bytes = crypto.getRandomValues(new Uint8Array(16));
	bytes[6] = (bytes[6] & 0x0f) | 0x40;
	bytes[8] = (bytes[8] & 0x3f) | 0x80;
	const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
	return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}
