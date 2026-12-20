import { dayjs } from "frappe-ui";
import { computed, reactive } from "vue";

import { boot } from "./boot";
import { daysFromNow, mockName, mockSave } from "./mock";
import type { SaveState } from "./outbox";
import { __ } from "./translate";

/** The colour of the circle with a person's initials. */
export type Tone = "gray" | "blue" | "green" | "amber" | "red" | "violet";

/** A person on the member's private list (Eit Friend). Mock data until phase P1 reads the server. */
export interface Friend {
	name: string;
	first_name: string;
	how_known: string;
	tone: Tone;
	on_prayer_list: boolean;
	/** The verse the member prays for this person: an index into VERSES. */
	verse: number;
	last_prayed_on: string | null;
	last_touched_on: string;
	next_step: string | null;
	next_on: string | null;
	/** Under 18: kept on this phone only, never sent, shared or handed over. */
	is_minor: boolean;
	/** What the member sees after "Ask the church to help", or null before. */
	help_status: string | null;
}

/** Verses to pray for a person, with their references. A member can pick another one for each person. */
export const VERSES: [string, string][] = [
	[__("Who will have all men to be saved, and to come unto the knowledge of the truth."), __("1 Timothy 2:4")],
	[__("For the Son of man is come to seek and to save that which was lost."), __("Luke 19:10")],
	[__("No man can come to me, except the Father which hath sent me draw him."), __("John 6:44")],
	[__("Walk in wisdom toward them that are without, redeeming the time."), __("Colossians 4:5")],
	[
		__("The Lord is not slack concerning his promise, as some men count slackness; but is longsuffering to us-ward, not willing that any should perish, but that all should come to repentance."),
		__("2 Peter 3:9"),
	],
	[
		__("For God, who commanded the light to shine out of darkness, hath shined in our hearts, to give the light of the knowledge of the glory of God in the face of Jesus Christ."),
		__("2 Corinthians 4:6"),
	],
];

const TONES: Tone[] = ["amber", "green", "blue", "violet", "red"];

/** The member's list, newest first. */
export const friends = reactive<Friend[]>([
	mock("marcus", "Marcus", "My brother", "amber", 0, -4, "Invite him to the Christmas Eve service", 1),
	mock("denise", "Denise", "Next door", "green", 3, -3, "Take soup over", 0),
	mock("tony", "Tony", "Works with me", "blue", 2, -13),
	mock("priya", "Priya", "Night class", "violet", 5, -7, "Bring an answer to her question", 7),
	mock("josh", "Josh", "My nephew", "blue", 1, -18, "Read John 3 together", 3),
	mock("kayla", "Kayla", "Old friend", "red", 4, -96),
	{ ...mock("hector", "Hector", "Across the street", "gray", 3, -40, "Rake his leaves", 2), on_prayer_list: false },
	mock("ellen", "Ellen", "Choir at work", "green", 0, -121),
]);

/** One person on the list. */
export function getFriend(name: string): Friend | undefined {
	return friends.find((friend) => friend.name === name);
}

/** True when the member tapped "I prayed" for the person today. */
export function hasPrayedToday(friend: Friend): boolean {
	return friend.last_prayed_on === dayjs().format("YYYY-MM-DD");
}

/** The people on the daily prayer list. */
export const prayerList = computed(() => friends.filter((friend) => friend.on_prayer_list));
/** The people to pray for today: as many as the member chose (3 or 5). */
export const todaysFriends = computed(() => prayerList.value.slice(0, boot.member.people_per_day));
/** People with no update for as long as the church keeps an untouched person (90 days). */
export const staleFriends = computed(() =>
	friends.filter((friend) => dayjs().diff(dayjs(friend.last_touched_on), "day") >= boot.settings.keep_friend_days),
);

/** Add a person by first name. */
export async function addFriend(firstName: string, howKnown: string, isMinor: boolean): Promise<{ name: string; state: SaveState }> {
	const name = mockName();
	const tone = TONES[friends.length % TONES.length];
	friends.unshift({ ...mock(name, firstName, howKnown || __("A friend"), tone, friends.length % VERSES.length, 0), is_minor: isMinor });
	return { name, state: await mockSave() };
}

/** Change a person's name, how the member knows them, their verse or their place on the prayer list. */
export function updateFriend(friend: Friend, changes: Partial<Pick<Friend, "first_name" | "how_known" | "verse" | "on_prayer_list">>): Promise<SaveState> {
	Object.assign(friend, changes);
	return mockSave();
}

/** Remove a person and everything the member wrote about them. */
export async function removeFriend(friend: Friend): Promise<void> {
	friends.splice(friends.indexOf(friend), 1);
}

/** "I prayed": a prayer counts as a touch, so the person stays on the list. */
export function prayFor(friend: Friend): Promise<SaveState> {
	Object.assign(friend, { last_prayed_on: dayjs().format("YYYY-MM-DD"), last_touched_on: daysFromNow(0) });
	return mockSave();
}

/** Keep a person who had no update for a long time. */
export function keepFriend(friend: Friend): Promise<SaveState> {
	friend.last_touched_on = daysFromNow(0);
	return mockSave();
}

/** Set the next step and its day, or clear it with null. */
export function setNextStep(friend: Friend, step: string | null, on: string | null): Promise<SaveState> {
	Object.assign(friend, { next_step: step, next_on: on, last_touched_on: daysFromNow(0) });
	return mockSave();
}

/** Note that the member asked the church to help, in words for the person page. */
export function setHelpStatus(friend: Friend, status: string): Promise<SaveState> {
	friend.help_status = status;
	return mockSave();
}

function mock(name: string, firstName: string, howKnown: string, tone: Tone, verse: number, touched: number, step?: string, stepIn?: number): Friend {
	return {
		name,
		first_name: firstName,
		how_known: howKnown,
		tone,
		on_prayer_list: true,
		verse,
		last_prayed_on: null,
		last_touched_on: daysFromNow(touched),
		next_step: step ?? null,
		next_on: stepIn === undefined ? null : daysFromNow(stepIn),
		is_minor: false,
		help_status: null,
	};
}
