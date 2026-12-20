import { reactive, ref } from "vue";

import { getFriend } from "./friends";
import { daysFromNow, mockName, mockSave } from "./mock";
import type { SaveState } from "./outbox";
import { __ } from "./translate";

/** What happened: the kinds of Eit Log, and Done for a finished next step. */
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

/** One line of what happened (Eit Log). Mock data until phase P1 reads the server. */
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

const entries = reactive<LogEntry[]>([
	mock("marcus", "Talked", "On the phone. Coffee next week.", -4),
	mock("denise", "Talked", "Over the fence. She asked me to pray for her week.", -3),
	mock("tony", "Talked", "Lunch together.", -13),
	mock("priya", "Talked", "After class. She asked me a question. I will bring an answer.", -7),
	mock("marcus", "Sent a page", "", -16, "The Romans Road"),
	mock("josh", "Helped", "Homework.", -18),
	mock("marcus", "Helped", "Moved his sofa.", -25),
]);

/** The tract the member gave last, chosen first the next time. */
export const lastTract = ref("romans-card");

/** What happened with one person, newest first. */
export function getLogs(friend: string): LogEntry[] {
	return entries.filter((entry) => entry.friend === friend);
}

/** Note what happened, with a person on the list or with no one. It counts as a touch of the person. */
export function addLog(kind: LogKind, friend: string | null, note: string, pageTitle = ""): Promise<SaveState> {
	entries.unshift(mock(friend, kind, note, 0, pageTitle));
	const person = friend ? getFriend(friend) : undefined;
	if (person) person.last_touched_on = daysFromNow(0);
	return mockSave();
}

function mock(friend: string | null, kind: LogKind, note: string, days: number, pageTitle = ""): LogEntry {
	return { name: mockName(), kind, friend, page_title: pageTitle, note, occurred_at: daysFromNow(days) };
}
