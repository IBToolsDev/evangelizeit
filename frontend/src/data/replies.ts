import { computed, reactive, ref, shallowRef, watch } from "vue";

import { ApiError, call } from "./api";
import { boot } from "./boot";
import type { Friend, Tone } from "./friends";
import { type SaveState, callLater, discard, insert, newUuid, refusedItems, waitingItems } from "./outbox";
import { getShareLink } from "./pages";
import { __ } from "./translate";

/** What a person asked for when they answered. */
export type Want = "trusted" | "question" | "pray" | "visit" | "contact";

/** The words for each answer, as Follow-up shows them. */
export const WANTS: Record<Want, string> = {
	trusted: __("Trusted Christ"),
	question: __("Has a question"),
	pray: __("Asked for prayer"),
	visit: __("Would like a visit"),
	contact: __("Said yes to a call"),
};

/** Where a reply is in Follow-up: waiting for a person, assigned to one, or contacted. */
export type ReplyStatus = "Waiting" | "Assigned" | "Contacted";

/** How the first contact went (Eit Response.outcome). */
export type Outcome = "Reached" | "No reply" | "Wrong contact" | "Not interested";

/** The words for each outcome. */
export const OUTCOMES: Record<Outcome, string> = {
	Reached: __("We talked"),
	"No reply": __("No answer"),
	"Wrong contact": __("Wrong contact"),
	"Not interested": __("Not interested"),
};

/** What the member does after the first contact. */
export type NextAfterContact = "office" | "mine" | "close";

/** Where a reply is on its way to the church (Eit Response.hand_over). */
export type HandOver = "Not needed" | "Waiting" | "Queued" | "Sent" | "Failed";

/** A person who answered a page, a card, a visit or the website (Eit Response), as api/follow_up.py sends it. */
export interface Reply {
	name: string;
	first_name: string;
	last_name: string;
	tone: Tone;
	wants: Want[];
	message: string;
	is_adult: boolean;
	/** The age from which the church of the reply counts someone as an adult. */
	adult_age: number;
	/** Where the answer came from, such as "Your link, The Romans Road". */
	source_label: string;
	creation: string;
	status: ReplyStatus;
	/** The key of the person who makes the first contact, or who made it. */
	assigned_to: string | null;
	/** Their full name, or words for a person without one. */
	assigned_name: string;
	/** A phone number or an email address. */
	contact: string;
	address: string;
	outcome: Outcome | "";
	/** What the person who made the first contact wrote. */
	result_note: string;
	hand_over: HandOver;
	/** Why the hand-over failed, for leaders. */
	hand_over_error: string;
	/** The church processed the reply, so it follows up from here. */
	is_with_church: boolean;
	church_title: string;
	/** The church can take this reply after the first contact. */
	can_hand_over: boolean;
	withdraw_link: string;
}

/** A withdrawal that the app could not tell the church. A leader tells the church by hand. */
export interface Withdrawal {
	name: string;
	text: string;
}

/** A person who can make a first contact: their key and their name. */
export interface TeamMember {
	value: string;
	label: string;
}

interface FollowUp {
	replies: Reply[];
	withdrawals: Withdrawal[];
}

const FOLLOW_UP_API = "evangelizeit.api.follow_up";
const CLOSE = `${FOLLOW_UP_API}.close`;
const TONES: Tone[] = ["amber", "green", "blue", "violet", "red"];

/** Everyone who can take a reply, for leaders. */
const helpers = shallowRef<TeamMember[]>([]);

/** The people who can take a reply, the signed-in member first as "Me". */
export const team = computed<TeamMember[]>(() => [
	{ value: boot.user.key, label: __("Me") },
	...helpers.value.filter((member) => member.value !== boot.user.key),
]);

/** Answers that leaders and the assignee see, newest first. They stay in memory: this phone keeps no friend's contact. */
export const replies = reactive<Reply[]>([]);
/** The withdrawals that this leader has to tell the church. */
export const withdrawals = ref<Withdrawal[]>([]);
/** True until the first answer of the server. */
export const isLoadingReplies = ref(true);
/** Why the replies did not load. */
export const repliesError = ref("");

/** Get the replies that the member may work. */
export async function loadReplies(): Promise<void> {
	try {
		const fresh = await call<FollowUp>(`${FOLLOW_UP_API}.get_follow_up`, {}, "GET");
		// A first contact that waits on this phone counts as done here.
		const closed = waitingItems.value.filter((item) => item.method === CLOSE).map((item) => item.doc.name);
		const rows = fresh.replies.map((reply) => ({
			...reply,
			wants: reply.wants.length ? reply.wants : (["contact"] as Want[]),
			tone: getTone(reply.name),
			status: closed.includes(reply.name) ? "Contacted" : reply.status,
		}));
		replies.splice(0, replies.length, ...rows);
		withdrawals.value = fresh.withdrawals;
		repliesError.value = "";
	} catch (error) {
		if (!(error instanceof ApiError)) throw error;
		repliesError.value = error.message;
	} finally {
		isLoadingReplies.value = false;
	}
}

/** Get the people whom a leader can assign. */
export async function loadTeam(): Promise<void> {
	helpers.value = await call<TeamMember[]>(`${FOLLOW_UP_API}.get_team`, {}, "GET");
}

/** How many answers wait for someone to take them. */
export const waitingCount = computed(() => replies.filter((reply) => reply.status === "Waiting").length);

/** One answer. */
export function getReply(name: string): Reply | undefined {
	return replies.find((reply) => reply.name === name);
}

/** The answers with one status. */
export function getReplies(status: ReplyStatus): Reply[] {
	return replies.filter((reply) => reply.status === status);
}

/** Give an answer to a person, by their key, for the first contact. */
export function assignReply(reply: Reply, user: string): Promise<SaveState> {
	return change("assign", { name: reply.name, user });
}

/** Give an answer back to the team ("I can't this week"), or undo an assignment. */
export function unassignReply(reply: Reply): Promise<SaveState> {
	return change("give_back", { name: reply.name });
}

/** Send an answer to the church again, after the hand-over failed. */
export function retryHandOver(reply: Reply): Promise<SaveState> {
	return change("retry", { name: reply.name });
}

/** End a hand-over that failed: our own team follows up from here. */
export function keepHere(reply: Reply): Promise<SaveState> {
	return change("keep_here", { name: reply.name });
}

/** Note the first contact: how it went, a note for the leaders, and whether the church office gets the friend. */
export async function markContacted(reply: Reply, outcome: Outcome, note: string, next: NextAfterContact, lastName = ""): Promise<SaveState> {
	const id = newUuid();
	const params = { name: reply.name, outcome, note, last_name: lastName, to_church: next === "office" };
	try {
		const { state } = await callLater(CLOSE, "Eit Response", params, __("Contacted {0}", [reply.first_name]), { id });
		if (state === "sent") await loadReplies();
		else Object.assign(getReply(reply.name) ?? {}, { status: "Contacted", outcome, result_note: note });
		return state;
	} catch (error) {
		await discardRefused(id);
		return reloadAfterRefusal(error);
	}
}

/** The person asked to withdraw: the details are deleted here. True when the church is asked to delete them too. */
export async function withdrawReply(reply: Reply): Promise<boolean> {
	const isAtChurch = await call<boolean>(`${FOLLOW_UP_API}.withdraw_reply`, { name: reply.name }).catch(reloadAfterRefusal);
	await loadReplies();
	return isAtChurch;
}

/** The leader told the church about a withdrawal. */
export function finishWithdrawal(withdrawal: Withdrawal): Promise<SaveState> {
	return change("finish_withdrawal", { name: withdrawal.name });
}

/** The link that deletes the answer, for the person at the first contact. */
export function getWithdrawLink(reply: Reply): string {
	return window.location.origin + reply.withdraw_link;
}

/** What a leader types from a paper card. */
export interface PaperCard {
	first_name: string;
	last_name: string;
	contact: string;
	wants: Want[];
	message: string;
	is_minor: boolean;
}

/** A paper card that a friend filled in. It waits for the team like every other answer. */
export async function addPaperCard({ wants, is_minor, ...values }: PaperCard): Promise<SaveState> {
	const doc = {
		...values,
		wants: wants.join("\n"),
		is_adult: Number(!is_minor),
		consent_method: "Told a member",
		consent_wording: "The friend filled in a paper card and agreed that the church may contact them.",
		source: "Paper card",
	};
	const { state } = await insertReply(doc, __("Paper card of {0}", [values.first_name]));
	if (state === "sent") await loadReplies();
	return state;
}

/** Only with a signal: another leader can work the same reply at this moment. */
async function change(method: string, params: Record<string, unknown>): Promise<SaveState> {
	await call(`${FOLLOW_UP_API}.${method}`, params).catch(reloadAfterRefusal);
	await loadReplies();
	return "sent";
}

/** Somebody else can have worked or deleted the reply that the server refuses to change, so show the replies as they are now. */
async function reloadAfterRefusal(error: unknown): Promise<never> {
	if (error instanceof ApiError && !error.isNetworkError) await loadReplies();
	throw error;
}

/** The same color for the same reply every time. */
function getTone(name: string): Tone {
	return TONES[Number.parseInt(name.slice(0, 6), 16) % TONES.length];
}

/** What a friend typed in the reply form on the member's phone. */
export interface PresentedReply {
	page: string;
	language: string;
	first_name: string;
	wants: Want[];
	contact: string;
	address: string;
	message: string;
	is_adult: boolean;
	church_news: boolean;
	consent_wording: string;
}

/** The answer that a friend gave on the member's phone (Present). It goes to the member. */
export async function addReply({ wants, ...values }: PresentedReply): Promise<SaveState> {
	const doc = {
		...values,
		wants: wants.join("\n"),
		is_adult: Number(values.is_adult),
		church_news: Number(values.church_news),
		consent_method: "On the page",
		source: "Personal link",
		shared_by: boot.user.name,
	};
	return (await insertReply(doc, __("Answer from {0}", [values.first_name]))).state;
}

/** Save a reply. The form stays open when the server refuses it, so the phone keeps no second copy. */
export async function insertReply(doc: Record<string, unknown>, label: string): Promise<{ name: string; state: SaveState }> {
	const id = newUuid();
	try {
		return await insert("Eit Response", doc, label, { id });
	} catch (error) {
		await discardRefused(id);
		throw error;
	}
}

async function discardRefused(id: string): Promise<void> {
	const refused = refusedItems.value.find((item) => item.id === id);
	if (refused) await discard(refused);
}

/** "Ask the church to help": the friend said yes to the member in person, so the reply waits for the team. */
export async function askChurchToHelp(friend: Friend, contact: string, note: string): Promise<{ name: string; state: SaveState }> {
	const doc = {
		first_name: friend.first_name,
		contact,
		message: note,
		consent_method: "Told a member",
		consent_wording: "The friend agreed in person that the church may contact them.",
		source: "Told a member",
	};
	return insertReply(doc, __("Ask the church to help {0}", [friend.first_name]));
}

/** The link on which a friend says yes to contact from the church. It names the member, never the friend. */
export function getConsentLink(_friend: Friend): string {
	return getShareLink("yes");
}

// Today and Follow-up show the replies, so they load as soon as the boot names the member.
watch(
	() => boot.user?.name,
	(user) => {
		if (!user) return;
		loadReplies();
		if (boot.is_leader) loadTeam().catch(() => undefined);
	},
	{ immediate: true },
);
document.addEventListener("visibilitychange", () => {
	if (document.visibilityState === "visible" && boot.user) loadReplies();
});
window.addEventListener("online", () => boot.user && loadReplies());
