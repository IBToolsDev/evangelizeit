import { dayjs, toast } from "frappe-ui";
import { get, set } from "idb-keyval";
import { computed, reactive, ref, shallowRef, watch } from "vue";

import { ApiError, call, isOffline } from "./api";
import { boot } from "./boot";
import { callLater, newUuid, onSent, type SaveState, waitingItems } from "./outbox";
import { insertReply } from "./replies";
import { __ } from "./translate";

/** What happened at a door (the outcome of Eit Door Visit). */
export type DoorOutcome = "No answer" | "Left a tract" | "Talked" | "Come back" | "Do not visit";

/** The words, icon and badge color of each outcome. */
export const OUTCOMES: Record<DoorOutcome, { label: string; short: string; icon: string; tone: "gray" | "blue" | "green" | "amber" | "red" }> = {
	"No answer": { label: __("No answer"), short: __("No answer"), icon: "lucide-door-closed", tone: "gray" },
	"Left a tract": { label: __("Left a tract"), short: __("Tract"), icon: "lucide-file-text", tone: "blue" },
	Talked: { label: __("Talked"), short: __("Talked"), icon: "lucide-message-circle", tone: "green" },
	"Come back": { label: __("Come back"), short: __("Come back"), icon: "lucide-calendar-clock", tone: "amber" },
	"Do not visit": { label: __("Do not visit"), short: __("Do not visit"), icon: "lucide-ban", tone: "red" },
};

/** Why a leader lifts a Do not visit (Eit Do Not Visit). */
export const LIFT_REASONS = [
	{ value: "Resident asked", label: __("The resident asked us to") },
	{ value: "Mistake", label: __("It was marked by mistake") },
	{ value: "Moved away", label: __("They moved away") },
];

/** The next visit date that a leader planned for the member. */
export interface VisitDay {
	/** YYYY-MM-DD, or "" when nothing is planned. */
	on: string;
	area: string;
	note: string;
	planned_by: string;
}

/** One stop of the walk: a person who asked for a visit, or a street of an area. */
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
	key: string;
	area: string;
	number: string;
	street: string;
	town: string;
	side: Side;
	/** What happened on this walk, or null when the door waits. */
	outcome: DoorOutcome | null;
	come_back_on: string | null;
	/** The tract left at the door. */
	page: string;
	/** The newest visit before this walk. */
	last: { outcome: DoorOutcome; on: string; come_back_on: string | null } | null;
	/** An active Do not visit: nobody knocks. */
	is_refused: boolean;
	/** Someone visited after the Do not visit. Only leaders get this. */
	is_flagged: boolean;
}

/** The heading of each side of a street. */
export const SIDES: Record<Side, string> = { odd: __("Odd side"), even: __("Even side") };

/** A street of an area, as the server sends it (api/visits.py). */
export interface Street {
	name: string;
	street: string;
	side: "Both sides" | "Odd numbers" | "Even numbers";
	first_number: number;
	last_number: number;
	extra_numbers: string;
	doors: PackDoor[];
}

interface PackDoor {
	key: string;
	number: string;
	side: Side;
	outcome: DoorOutcome | null;
	occurred_at: string | null;
	come_back_on: string | null;
	page: string | null;
	is_refused: boolean;
	is_flagged: boolean;
}

/** An area with its doors, as the phone keeps it for a walk with no signal. */
export interface AreaPack {
	name: string;
	area_name: string;
	town: string;
	church_title: string | null;
	/** Visits from this time count as done on this walk. */
	since: string;
	assignment: { on: string; note: string; planned_by: string } | null;
	streets: Street[];
}

interface VisitReply {
	name: string;
	first_name: string;
	address: string;
	due_on: string;
}

interface MyVisits {
	areas: AreaPack[];
	replies: VisitReply[];
}

/** One door tap. It waits a few seconds on the phone, so that the member can undo it, then goes to the outbox. */
interface Tap {
	name: string;
	area: string;
	door_key: string;
	outcome: DoorOutcome;
	occurred_at: string;
	come_back_on?: string;
	page?: string;
}

interface HeldTap {
	tap: Tap;
	label: string;
	at: number;
}

const API = "evangelizeit.api.visits";
const HOLD_MS = 10_000;
const DOOR_DOCTYPE = "Eit Door Visit";

const getKey = (name: string) => `evangelizeit:${boot.user.name}:${name}`;

/** The areas assigned to the member. The phone keeps them. */
export const packs = shallowRef<AreaPack[]>([]);
/** Areas opened from the editor or a link, which are not assigned to the member. */
const opened = shallowRef<Record<string, AreaPack>>({});
/** Visit replies hold a friend's address, so the phone does not keep them. */
const replies = shallowRef<VisitReply[]>([]);
/** True until the areas are here, from this phone or from the server. */
export const isLoadingVisits = ref(true);
export const visitsError = ref("");

const held = shallowRef<HeldTap[]>([]);
/** Taps that the server took after the areas were loaded. */
const sent = shallowRef<{ tap: Tap; at: number }[]>([]);
const doneStops = ref<string[]>([]);

/** The team's next visit day. */
export const visitDay = reactive<VisitDay>({ on: "", area: "", note: "", planned_by: "" });

/** The stops of the next visit date, in walk order. */
export const stops = reactive<Stop[]>([]);

/** The day of the next visit: the first assigned day from today on, else the last one. */
export const nextDay = computed(() => {
	const days = packs.value.map((pack) => pack.assignment?.on ?? "").filter(Boolean).sort();
	return days.find((day) => day >= dayjs().format("YYYY-MM-DD")) ?? days[days.length - 1] ?? "";
});

/** The day that the stops are for. */
const walkDay = computed(() => nextDay.value || (replies.value[0]?.due_on ?? ""));

/** Taps that the server does not know about yet, or that it took since the last load. */
const pendingTaps = computed<Tap[]>(() => {
	const waiting = waitingItems.value.filter((item) => item.doctype === DOOR_DOCTYPE).map((item) => item.doc as unknown as Tap);
	return [...held.value.map((item) => item.tap), ...waiting, ...sent.value.map((item) => item.tap)];
});

const tapsByDoor = computed(() => {
	const byDoor = new Map<string, Tap[]>();
	for (const tap of pendingTaps.value) byDoor.set(tap.door_key, [...(byDoor.get(tap.door_key) ?? []), tap]);
	return byDoor;
});

/** Get the assigned areas, and again the areas that are open. With no signal, the copy on this phone shows. */
export async function loadVisits(): Promise<void> {
	visitsError.value = "";
	if (!packs.value.length) packs.value = (await get<AreaPack[]>(getKey("areas")).catch(() => undefined)) ?? [];
	const started = Date.now();
	try {
		const fresh = await call<MyVisits>(`${API}.get_my_visits`, {}, "GET");
		packs.value = fresh.areas;
		replies.value = fresh.replies;
		forgetSent(fresh.areas, started);
		await set(getKey("areas"), fresh.areas).catch(() => undefined);
	} catch (error) {
		if (!(error instanceof ApiError)) throw error;
		if (!packs.value.length) visitsError.value = error.message;
	} finally {
		isLoadingVisits.value = false;
	}
	await Promise.all(Object.keys(opened.value).map(refreshOpened));
}

async function refreshOpened(name: string): Promise<void> {
	try {
		await loadArea(name);
	} catch (error) {
		if (!(error instanceof ApiError)) throw error;
		// The area is gone, or the member left its team.
		if ([403, 404].includes(error.status)) opened.value = Object.fromEntries(Object.entries(opened.value).filter(([other]) => other !== name));
	}
}

/** The areas hold the taps that the server took before they were loaded. */
function forgetSent(loaded: AreaPack[], started: number): void {
	sent.value = sent.value.filter((item) => item.at >= started || !loaded.some((pack) => pack.name === item.tap.area));
}

/** Get one area that is not assigned to the member, for its team or a leader. It needs a signal. */
export async function loadArea(name: string): Promise<void> {
	const started = Date.now();
	const pack = await call<AreaPack>(`${API}.get_area`, { area: name }, "GET");
	opened.value = { ...opened.value, [name]: pack };
	forgetSent([pack], started);
}

function allPacks(): AreaPack[] {
	const assigned = packs.value;
	return [...assigned, ...Object.values(opened.value).filter((pack) => !assigned.some((other) => other.name === pack.name))];
}

/** The streets that a stop (a street) or an area shows. */
export function getStreets(name: string): { pack: AreaPack; street: Street }[] {
	for (const pack of allPacks()) {
		const street = pack.streets.find((item) => item.name === name);
		if (street) return [{ pack, street }];
		if (pack.name === name) return pack.streets.map((item) => ({ pack, street: item }));
	}
	return [];
}

/** One stop. */
export function getStop(name: string): Stop | undefined {
	return stops.find((stop) => stop.name === name);
}

/** The doors of a street, or of every street of an area, in walk order. */
export function getDoors(name: string): Door[] {
	return getStreets(name).flatMap(({ pack, street }) => street.doors.map((door) => makeDoor(pack, street, door)));
}

/** How many doors of a street have an outcome. */
export function getDoorsDone(name: string): number {
	return getDoors(name).filter((door) => door.outcome).length;
}

/** The house numbers of a street, such as "101 to 161, both sides". */
export function getNumbers(street: Street): string {
	const range = street.first_number
		? {
				"Both sides": __("{0} to {1}, both sides", [street.first_number, street.last_number]),
				"Odd numbers": __("{0} to {1}, odd side", [street.first_number, street.last_number]),
				"Even numbers": __("{0} to {1}, even side", [street.first_number, street.last_number]),
			}[street.side]
		: "";
	if (!street.extra_numbers) return range;
	return range ? __("{0}, and {1}", [range, street.extra_numbers]) : street.extra_numbers;
}

function makeDoor(pack: AreaPack, street: Street, door: PackDoor): Door {
	const taps = tapsByDoor.value.get(door.key) ?? [];
	const newest = taps.reduce<Pick<PackDoor, "outcome" | "occurred_at" | "come_back_on" | "page">>(
		(best, tap) =>
			!best.occurred_at || Date.parse(tap.occurred_at) > Date.parse(best.occurred_at)
				? { outcome: tap.outcome, occurred_at: tap.occurred_at, come_back_on: tap.come_back_on ?? null, page: tap.page ?? null }
				: best,
		door,
	);
	const isRefused = door.is_refused || taps.some((tap) => tap.outcome === "Do not visit");
	const isThisWalk = !!newest.occurred_at && Date.parse(newest.occurred_at) >= Date.parse(pack.since);
	// A lifted Do not visit leaves the door waiting again.
	const outcome = newest.outcome === "Do not visit" ? null : newest.outcome;
	return {
		name: `${street.name}:${door.key}`,
		key: door.key,
		area: pack.name,
		number: door.number,
		street: street.street,
		town: pack.town,
		side: door.side,
		outcome: isRefused ? "Do not visit" : isThisWalk ? outcome : null,
		come_back_on: newest.come_back_on,
		page: newest.page ?? "",
		last: !isRefused && !isThisWalk && outcome && newest.occurred_at ? { outcome, on: newest.occurred_at, come_back_on: newest.come_back_on } : null,
		is_refused: isRefused,
		is_flagged: door.is_flagged,
	};
}

/** Tick a stop as done, or not done. The tick stays on this phone. */
export async function setStopDone(stop: Stop, isDone: boolean): Promise<void> {
	const key = `${stop.name}:${walkDay.value}`;
	doneStops.value = isDone ? [...doneStops.value, key] : doneStops.value.filter((item) => item !== key);
	await set(getKey("done-stops"), [...doneStops.value]).catch(() => undefined);
}

/**
 * Save what happened at a door: on this phone at once, and to the server a few seconds later, so that the
 * answer's undo can still take it back. Do not visit holds for every team.
 */
export async function setDoorOutcome(
	door: Door,
	outcome: DoorOutcome,
	details: { come_back_on?: string; page?: string } = {},
): Promise<{ state: SaveState; undo: () => void }> {
	const tap: Tap = { name: newUuid(), area: door.area, door_key: door.key, outcome, occurred_at: new Date().toISOString(), ...details };
	const label = __("{0} {1}: {2}", [door.number, door.street, OUTCOMES[outcome].label]);
	const item = { tap, label, at: Date.now() };
	held.value = [...held.value, item];
	await keepHeld();
	setTimeout(() => sendHeld(tap.name), HOLD_MS);
	return { state: isOffline.value ? "saved" : "sent", undo: () => undoTap(tap.name) };
}

/** The answer to a tap, with its undo, for as long as the tap waits. A new tap replaces the last answer. */
export function showDoorSaved(door: Door, outcome: DoorOutcome, saved: { state: SaveState; undo: () => void }): void {
	const isRefusal = outcome === "Do not visit";
	let message = isRefusal ? __("{0} is marked do not visit for every team", [door.number]) : __("{0}: saved", [door.number]);
	if (saved.state === "saved") message = __("{0}: saved on this phone. It sends when you have a signal.", [door.number]);
	// A refusal keeps its own undo while the walk goes on.
	const id = isRefusal ? "eit-refusal" : "eit-door";
	toast.success(message, { id, duration: HOLD_MS, action: { label: __("Undo"), onClick: saved.undo } });
}

/** Lift a Do not visit (leaders). It needs a signal. */
export async function liftRefusal(door: Door, reason: string): Promise<void> {
	await call(`${API}.lift_refusal`, { door_key: door.key, reason });
	sent.value = sent.value.filter((item) => item.tap.door_key !== door.key);
	await loadVisits();
}

/** The friend's answer at a door, given to the member in person (an Eit Response for the follow-up team). */
export async function askForDoorHelp(
	door: Door,
	answer: { first_name: string; wants: string[]; contact: string; is_adult: boolean },
): Promise<SaveState> {
	const doc = {
		first_name: answer.first_name,
		wants: answer.wants.join("\n"),
		contact: answer.is_adult ? answer.contact : "",
		address: answer.is_adult ? getDoorAddress(door) : "",
		is_adult: Number(answer.is_adult),
		consent_method: "Told a member",
		consent_wording: "They agreed at the door that the church may contact them.",
		source: "Door",
		source_label: __("Door, {0}", [`${door.number} ${door.street}`]),
	};
	return (await insertReply(doc, __("Ask the church to help {0}", [answer.first_name]))).state;
}

/** The address of a door, such as "101 Maple Street, Springfield". */
export function getDoorAddress(door: Door): string {
	return [`${door.number} ${door.street}`, door.town].filter(Boolean).join(", ");
}

/** Open the phone's map app with directions to an address. */
export function openDirections(address: string): void {
	const query = encodeURIComponent(address);
	if (/Android/.test(navigator.userAgent)) {
		window.location.assign(`geo:0,0?q=${query}`);
		return;
	}
	const url = /iPhone|iPad|Macintosh/.test(navigator.userAgent)
		? `https://maps.apple.com/?daddr=${query}`
		: `https://www.openstreetmap.org/search?query=${query}`;
	window.open(url, "_blank", "noopener");
}

function undoTap(name: string): void {
	if (!held.value.some((item) => item.tap.name === name) || sending.has(name)) {
		toast.info(__("Too late to undo. It is saved."));
		return;
	}
	held.value = held.value.filter((item) => item.tap.name !== name);
	keepHeld();
}

const keepHeld = () => set(getKey("door-taps"), [...held.value]).catch(() => undefined);

const sending = new Set<string>();
/** One after the other, so that the outbox keeps the order of the taps. */
let queue: Promise<void> = Promise.resolve();

function sendHeld(name: string): void {
	const item = held.value.find((other) => other.tap.name === name);
	if (!item || sending.has(name)) return;
	sending.add(name);
	queue = queue.then(async () => {
		let isRefused = false;
		try {
			await callLater(`${API}.add_visit`, DOOR_DOCTYPE, { ...item.tap }, item.label, { id: name });
		} catch (error) {
			// The server refused it: the outbox keeps it in the list of refused entries.
			if (!(error instanceof ApiError)) throw error;
			isRefused = true;
			toast.error(`${item.label}. ${error.message}`);
		} finally {
			sending.delete(name);
		}
		held.value = held.value.filter((other) => other.tap.name !== name);
		await keepHeld();
		// Another phone may have marked the door Do not visit: show it now.
		if (isRefused) loadVisits();
	});
}

/** Send every tap now, and end its undo: the member hides the app or signs out. */
export async function sendHeldTaps(): Promise<void> {
	held.value.forEach((item) => sendHeld(item.tap.name));
	await queue;
}

/** Taps that waited when the app closed go now. */
async function restore(): Promise<void> {
	doneStops.value = (await get<string[]>(getKey("done-stops")).catch(() => undefined)) ?? [];
	const kept = (await get<HeldTap[]>(getKey("door-taps")).catch(() => undefined)) ?? [];
	held.value = [...kept, ...held.value];
	for (const item of kept) setTimeout(() => sendHeld(item.tap.name), Math.max(0, item.at + HOLD_MS - Date.now()));
}

function getStreetStops(pack: AreaPack): Stop[] {
	return pack.streets.map((street) => {
		const doors = getDoors(street.name);
		const isWalked = doors.length > 0 && doors.every((door) => door.outcome);
		return {
			name: street.name,
			kind: "street" as const,
			title: street.street,
			summary: getNumbers(street),
			address: [street.street, pack.town].filter(Boolean).join(", "),
			is_done: isWalked || doneStops.value.includes(`${street.name}:${walkDay.value}`),
			reply: null,
		};
	});
}

/** The person stops first, then the streets of the next visit day. */
const nextStops = computed<Stop[]>(() => {
	const asked: Stop[] = replies.value.map((reply) => ({
		name: reply.name,
		kind: "visit",
		title: reply.first_name,
		summary: __("Asked for a visit"),
		address: reply.address,
		is_done: doneStops.value.includes(`${reply.name}:${walkDay.value}`),
		reply: reply.name,
	}));
	return [...asked, ...packs.value.filter((pack) => pack.assignment?.on === nextDay.value).flatMap(getStreetStops)];
});

watch(
	nextStops,
	(list) => {
		stops.splice(0, stops.length, ...list);
		const walked = packs.value.filter((pack) => pack.assignment?.on === nextDay.value);
		const notes = walked.map((pack) => pack.assignment?.note).filter(Boolean);
		Object.assign(visitDay, {
			on: walkDay.value,
			area: walked.map((pack) => pack.area_name).join(", ") || (list.length ? __("Someone asked for a visit") : ""),
			note: [...new Set(notes)].join(". "),
			planned_by: walked[0]?.assignment?.planned_by ?? "",
		});
	},
	{ immediate: true },
);

onSent((item) => {
	if (item.doctype === DOOR_DOCTYPE) sent.value = [...sent.value, { tap: item.doc as unknown as Tap, at: Date.now() }];
});
document.addEventListener("visibilitychange", () => {
	if (document.visibilityState === "hidden") sendHeldTaps();
	else loadVisits();
});
window.addEventListener("online", () => loadVisits());
restore().then(loadVisits);
