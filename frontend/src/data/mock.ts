import { dayjs } from "frappe-ui";

import { isOffline } from "./api";
import type { SaveState } from "./outbox";

/** A date and time *days* from now, such as "2026-12-19 09:00". */
export function daysFromNow(days: number, time = "09:00"): string {
	return dayjs().add(days, "day").format(`YYYY-MM-DD ${time}`);
}

/** A time *hours* ago. */
export function hoursAgo(hours: number): string {
	return dayjs().subtract(hours, "hour").format("YYYY-MM-DD HH:mm");
}

/** What a real save would answer: kept on the phone with no signal, else sent. Mock data only: a module that reads the server stops using this file. */
export function mockSave(): Promise<SaveState> {
	return Promise.resolve(isOffline.value ? "saved" : "sent");
}

/** A new id, as the phone makes for a record. */
export function mockName(): string {
	return crypto.getRandomValues(new Uint32Array(2)).join("-");
}
