import { reactive } from "vue";

import { daysFromNow, mockSave } from "./mock";
import type { SaveState } from "./outbox";
import { __ } from "./translate";

/** What happened at a door (the outcome of Eit Door Visit). */
export type DoorOutcome = "No answer" | "Left a tract" | "Talked" | "Come back" | "Do not visit";

/** The words, icon and badge colour of each outcome. */
export const OUTCOMES: Record<DoorOutcome, { label: string; short: string; icon: string; tone: "gray" | "blue" | "green" | "amber" | "red" }> = {
	"No answer": { label: __("No answer"), short: __("No answer"), icon: "lucide-door-closed", tone: "gray" },
	"Left a tract": { label: __("Left a tract"), short: __("Tract"), icon: "lucide-file-text", tone: "blue" },
	Talked: { label: __("Talked"), short: __("Talked"), icon: "lucide-message-circle", tone: "green" },
	"Come back": { label: __("Come back"), short: __("Come back"), icon: "lucide-calendar-clock", tone: "amber" },
	"Do not visit": { label: __("Do not visit"), short: __("Do not visit"), icon: "lucide-ban", tone: "red" },
};

/** The next visit date that a leader planned for the member. Mock data until phase P4 reads the server. */
export interface VisitDay {
	on: string;
	area: string;
	note: string;
	planned_by: string;
}

/** One stop of the walk: a person who asked for a visit, or a street of the area. */
export interface Stop {
	name: string;
	kind: "visit" | "street";
	title: string;
	/** "Asked for a visit", or the house numbers of the street. */
	summary: string;
	address: string;
	is_done: boolean;
	/** The reply that asked for the visit. */
	reply: string | null;
}

/** A side of a street, by house number. */
export type Side = "odd" | "even";

/** One door of a street, in walk order: the odd side out, the even side back. */
export interface Door {
	name: string;
	number: string;
	street: string;
	side: Side;
	outcome: DoorOutcome | null;
	come_back_on: string | null;
	/** The tract left at the door. */
	page: string;
}

/** The heading of each side of a street. */
export const SIDES: Record<Side, string> = { odd: __("Odd side"), even: __("Even side") };

/** The team's next visit day. Mock data. */
export const visitDay = reactive<VisitDay>({ on: daysFromNow(2, "10:00"), area: "North End area", note: "Meet at the church car park", planned_by: "Ruth Miller" });

/** The stops of the next visit date, in walk order. */
export const stops = reactive<Stop[]>([
	{ name: "robert", kind: "visit", title: "Robert", summary: __("Asked for a visit"), address: "14 Oak Street", is_done: false, reply: "robert" },
	{ name: "maple", kind: "street", title: "Maple Street", summary: "101 to 117 odd, 102 to 118 even", address: "Maple Street", is_done: false, reply: null },
	{ name: "elm", kind: "street", title: "Elm Court", summary: "1 to 23, both sides", address: "Elm Court", is_done: false, reply: null },
	{ name: "birch", kind: "street", title: "Birch Lane", summary: "2 to 30, even side", address: "Birch Lane", is_done: false, reply: null },
]);

const doors = reactive<Record<string, Door[]>>({
	maple: [
		...makeDoors("Maple Street", "odd", 101, 117, ["Talked", "No answer", "Left a tract", "Do not visit", "Come back"]),
		...makeDoors("Maple Street", "even", 118, 102, ["No answer", "Talked", "Left a tract"]),
	],
	elm: [...makeDoors("Elm Court", "odd", 1, 23), ...makeDoors("Elm Court", "even", 22, 2)],
	birch: makeDoors("Birch Lane", "even", 2, 30),
});

/** One stop. */
export function getStop(name: string): Stop | undefined {
	return stops.find((stop) => stop.name === name);
}

/** The doors of a street stop, in walk order. */
export function getDoors(stop: string): Door[] {
	return doors[stop] ?? [];
}

/** How many doors of a street have an outcome. */
export function getDoorsDone(stop: string): number {
	return getDoors(stop).filter((door) => door.outcome).length;
}

/** Tick a stop as done, or not done. */
export function setStopDone(stop: Stop, isDone: boolean): void {
	stop.is_done = isDone;
}

/** Save what happened at a door. The answer has an undo for the toast. Do not visit holds for every team. */
export async function setDoorOutcome(
	door: Door,
	outcome: DoorOutcome,
	details: { come_back_on?: string; page?: string } = {},
): Promise<{ state: SaveState; undo: () => void }> {
	const before = { outcome: door.outcome, come_back_on: door.come_back_on, page: door.page };
	Object.assign(door, { outcome, come_back_on: details.come_back_on ?? null, page: details.page ?? "" });
	return { state: await mockSave(), undo: () => Object.assign(door, before) };
}

function makeDoors(street: string, side: Side, first: number, last: number, outcomes: DoorOutcome[] = []): Door[] {
	const step = first <= last ? 2 : -2;
	const list: Door[] = [];
	for (let number = first; step > 0 ? number <= last : number >= last; number += step) {
		const outcome = outcomes[list.length] ?? null;
		const comeBackOn = outcome === "Come back" ? daysFromNow(2) : null;
		list.push({ name: `${street}-${number}`, number: String(number), street, side, outcome, come_back_on: comeBackOn, page: "" });
	}
	return list;
}
