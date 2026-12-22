import { reactive, ref } from "vue";

import { ApiError, call } from "./api";
import { getFriend, isPhoneOnly, saveLog } from "./friends";
import { onSent, type OutboxItem, type SaveState, waitingItems } from "./outbox";
import { phoneLogs } from "./phone";
import { __ } from "./translate";

/** What happened: the kinds of Eit Log. */
export type LogKind = "Prayed" | "Talked" | "Shared the gospel" | "Gave a tract" | "Invited" | "Visited" | "Helped" | "Sent a page" | "Done";

/** The words and icon of each kind. */
export const LOG_KINDS: Record<LogKind, { label: string; icon: string }> = {
	Prayed: { label: __("Prayed"), icon: "lucide-heart" },
	Talked: { label: __("Talked"), icon: "lucide-message-circle" },
	"Shared the gospel": { label: __("Shared the gospel"), icon: "lucide-book-open" },
	"Gave a tract": { label: __("Gave a tract"), icon: "lucide-file-text" },
	Invited: { label: __("Invited"), icon: "lucide-church" },
	Visited: { label: __("Visited"), icon: "lucide-house" },
	Helped: { label: __("Helped"), icon: "lucide-hand-heart" },
	"Sent a page": { label: __("Sent a page"), icon: "lucide-send" },
	Done: { label: __("Done"), icon: "lucide-circle-check" },
};

/** One line of what happened (Eit Log). */
export interface LogEntry {
	name: string;
	kind: LogKind;
	/** The person on the list, or null for a log with no one. */
	friend: string | null;
	/** The page or tract that was given or sent. */
	page_title: string;
	note: string;
	occurred_at: string;
}

const LOGS_API = "evangelizeit.api.logs";

/** The server's timeline of each friend that a screen opened. The phone does not keep it. */
const timelines = reactive<Record<string, LogEntry[]>>({});

/** The tract the member gave last, chosen first the next time. */
export const lastTract = ref(localStorage.getItem("evangelizeit-last-tract") || "");

/** Remember the tract that the member gave. */
export function setLastTract(name: string): void {
	lastTract.value = name;
	localStorage.setItem("evangelizeit-last-tract", name);
}

/** Ask the server what happened with a person. False when there is no signal to ask with. */
export async function loadLogs(friend: string): Promise<boolean> {
	if (isPhoneOnly(friend) || waitingItems.value.some((item) => item.id === friend)) return true;
	try {
		timelines[friend] = await call<LogEntry[]>(`${LOGS_API}.get_timeline`, { friend }, "GET");
		return true;
	} catch (error) {
		if (!(error instanceof ApiError)) throw error;
		return false;
	}
}

/** What happened with one person, newest first. Prayers are left out: no screen counts them. */
export function getLogs(friend: string): LogEntry[] {
	const waiting = waitingItems.value.filter(isLogOf(friend)).map(toEntry);
	const onPhone = (phoneLogs.value as LogEntry[]).filter((log) => log.friend === friend);
	const fromServer = (timelines[friend] ?? []).filter((log) => !waiting.some((entry) => entry.name === log.name));
	return [...waiting, ...onPhone, ...fromServer]
		.filter((log) => log.kind !== "Prayed")
		.sort((a, b) => b.occurred_at.localeCompare(a.occurred_at));
}

/**
 * Note what happened, with a person on the list or with no one. It counts as a touch of the person. *page*
 * is the Eit Page that was given or sent, and *pageTitle* its title.
 */
export function addLog(kind: LogKind, friend: string | null, note: string, pageTitle = "", page = ""): Promise<SaveState> {
	const person = friend ? getFriend(friend) : undefined;
	const label = person ? __("{0}: {1}", [LOG_KINDS[kind].label, person.first_name]) : LOG_KINDS[kind].label;
	return saveLog({ kind, friend, note, page: page || undefined, page_title: pageTitle }, label);
}

function isLogOf(friend: string): (item: OutboxItem) => boolean {
	return (item) => item.doctype === "Eit Log" && item.doc.friend === friend;
}

function toEntry(item: OutboxItem): LogEntry {
	const doc = item.doc as unknown as LogEntry;
	return { ...doc, name: item.id, page_title: doc.page_title ?? "", note: doc.note ?? "" };
}

// A sent log stays on screen: it moves from the outbox to the timeline.
onSent((item) => {
	const friend = item.doctype === "Eit Log" ? String(item.doc.friend ?? "") : "";
	if (!friend) return;
	const entry = toEntry(item);
	timelines[friend] = [entry, ...(timelines[friend] ?? []).filter((log) => log.name !== entry.name)];
});
