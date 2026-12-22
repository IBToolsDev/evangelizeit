import { computed, reactive } from "vue";

import { boot } from "./boot";
import type { Friend, Tone } from "./friends";
import { hoursAgo, mockSave } from "./mock";
import { type SaveState, insert } from "./outbox";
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

/** What the member does after the first contact. */
export type NextAfterContact = "office" | "mine" | "close";

/** A person who answered a page, a card, a visit or the website (Eit Response). Mock data until phase P3 reads the server. */
export interface Reply {
	name: string;
	first_name: string;
	tone: Tone;
	wants: Want[];
	message: string;
	/** Where the answer came from, such as "Door, 14 Oak Street". */
	source_label: string;
	creation: string;
	status: ReplyStatus;
	/** The user who makes the first contact. */
	assigned_to: string | null;
	/** How to reach the person, such as "Phone 555-0110". */
	contact: string;
	outcome: string;
}

/** A person who can make a first contact. */
export interface TeamMember {
	value: string;
	label: string;
}

const OTHERS: TeamMember[] = [
	{ value: "ruth.miller@example.com", label: "Ruth Miller" },
	{ value: "pastor.cole@example.com", label: "Pastor Cole" },
	{ value: "ben.ortiz@example.com", label: "Ben Ortiz" },
	{ value: "grace.lee@example.com", label: "Grace Lee" },
];

/** The people who can take a reply, the signed-in member first as "Me". */
export const team = computed<TeamMember[]>(() => [{ value: boot.user.name, label: __("Me") }, ...OTHERS]);

/** Answers that leaders and the assignee see, newest first. */
export const replies = reactive<Reply[]>([
	mock("maria", "Maria", "violet", ["question"], "I never heard it put that way. Can I ask you something?", "Your link, The Romans Road", 2, "Assigned", "Text 555-0148"),
	mock("robert", "Robert", "green", ["visit"], "Home most evenings after six.", "Door, 14 Oak Street", 20, "Assigned", "Phone 555-0110"),
	mock("lena", "Lena", "amber", ["trusted", "question"], "I prayed while I read it. What happens now?", "QR card, town fair", 5, "Waiting", "Email lena.m@example.com"),
	mock("dale", "Dale", "gray", ["pray"], "I lost my job in November.", "Church website", 7, "Waiting", "Text 555-0175"),
	mock("keisha", "Keisha", "blue", ["question"], "What time is the service?", "Ben’s link, Come with me on Sunday", 27, "Waiting", "Phone 555-0199"),
	{
		...mock("sam", "Sam", "red", ["question"], "", "Door, Maple Street", 80, "Contacted", ""),
		assigned_to: "ruth.miller@example.com",
		outcome: "Coming to the Tuesday study.",
	},
]);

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

/** The full name of a user who can take a reply. */
export function getFullName(user: string): string {
	return [...OTHERS, { value: boot.user.name, label: boot.user.full_name }].find((member) => member.value === user)?.label ?? user;
}

/** Give an answer to a person for the first contact. */
export function assignReply(reply: Reply, user: string): Promise<SaveState> {
	Object.assign(reply, { status: "Assigned", assigned_to: user });
	return mockSave();
}

/** Give an answer back to the team ("I can't this week"), or undo an assignment. */
export function unassignReply(reply: Reply): Promise<SaveState> {
	Object.assign(reply, { status: "Waiting", assigned_to: null });
	return mockSave();
}

/** Note the first contact, what happened and what comes next. *lastName* goes to the church office only. */
export function markContacted(reply: Reply, outcome: string, _next: NextAfterContact, _lastName = ""): Promise<SaveState> {
	Object.assign(reply, { status: "Contacted", assigned_to: reply.assigned_to || boot.user.name, outcome: outcome || __("Contacted.") });
	return mockSave();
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
	/** The consent text that the friend saw. */
	consent: string;
}

/** The answer that a friend gave on the member's phone (Present). It goes to the member. */
export async function addReply({ consent, wants, ...values }: PresentedReply): Promise<SaveState> {
	const doc = {
		...values,
		wants: wants.join("\n"),
		is_adult: Number(values.is_adult),
		church_news: Number(values.church_news),
		consent_method: "On the page",
		consent_wording: `${consent} [${values.language}]`,
		source: "Personal link",
	};
	return (await insert("Eit Response", doc, __("Answer from {0}", [values.first_name]))).state;
}

/** "Ask the church to help": the friend said yes to the member in person, so the reply waits for the team. */
export async function askChurchToHelp(friend: Friend, contact: string, note: string): Promise<{ name: string; state: SaveState }> {
	const doc = {
		first_name: friend.first_name,
		contact,
		message: note,
		is_adult: 1,
		consent_method: "Told a member",
		consent_wording: "The friend agreed in person that the church may contact them.",
		source: "Told a member",
	};
	return insert("Eit Response", doc, __("Ask the church to help {0}", [friend.first_name]));
}

/** The link on which a friend says yes to contact from the church. It names the member, never the friend. */
export function getConsentLink(_friend: Friend): string {
	return getShareLink("yes");
}

/** The person asked to withdraw: the details are blanked, or the church notes that they withdrew. */
export async function withdrawReply(reply: Reply): Promise<void> {
	replies.splice(replies.indexOf(reply), 1);
}

/** The link that deletes the answer, for the person at the first contact. */
export function getWithdrawLink(reply: Reply): string {
	return `${window.location.origin}/g/withdraw/${reply.name}`;
}

function mock(
	name: string,
	firstName: string,
	tone: Tone,
	wants: Want[],
	message: string,
	source: string,
	hours: number,
	status: ReplyStatus,
	contact: string,
): Reply {
	const assignedTo = status === "Assigned" ? boot.user.name : null;
	return { name, first_name: firstName, tone, wants, message, source_label: source, creation: hoursAgo(hours), status, assigned_to: assignedTo, contact, outcome: "" };
}
