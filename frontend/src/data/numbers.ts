import { dayjs } from "frappe-ui";

import { __ } from "./translate";

/** A group whose totals a leader can see. */
export interface NumbersTeam {
	label: string;
	value: string;
}

/** One total, with a trend for each week when it has one. */
export interface NumberTotal {
	title: string;
	value: string | number;
	trend?: number[];
}

/** A total split into its parts, such as the outcomes at the door. */
export interface NumberGroup {
	title: string;
	summary: string;
	total: number;
	rows: { label: string; value: number }[];
}

/** The totals of the last 8 full weeks. No names, and a number from 1 to 4 shows as "fewer than 5". */
export interface Numbers {
	/** The first day of the 8 weeks. */
	from: string;
	/** The last Sunday of the 8 weeks. */
	to: string;
	totals: NumberTotal[];
	weeks: { week: string; count: number }[];
	groups: NumberGroup[];
}

/** The church and the teams with 5 members or more. Mock data until phase P5 reads the server. */
export const TEAMS: NumbersTeam[] = [
	{ label: __("Whole church"), value: "all" },
	{ label: "Maple Street team", value: "maple" },
	{ label: "North End team", value: "north" },
];

const SHARE: Record<string, number> = { all: 1, maple: 0.35, north: 0.5 };
const PRAYERS = [41, 48, 52, 45, 50, 57, 49, 56];
const CONVERSATIONS = [14, 19, 17, 11, 21, 26, 17, 21];
const GOSPEL_SHARED = [5, 8, 6, 4, 7, 9, 6, 9];

/** A count as a leader may see it: 1 to 4 shows as "fewer than 5". */
export function showCount(value: number): string | number {
	return value > 0 && value < 5 ? __("fewer than 5") : value;
}

/** The totals of the whole church or of one team. */
export function getNumbers(team: string): Numbers {
	const part = (value: number) => Math.round(value * (SHARE[team] ?? 1));
	const sum = (list: number[]) => list.reduce((total, value) => total + value, 0);
	const lastSunday = dayjs().subtract(dayjs().day() === 0 ? 7 : dayjs().day(), "day").startOf("day");
	const firstDay = lastSunday.subtract(8, "week").add(1, "day");
	const weekly: [string, number[]][] = [
		[__("Prayers"), PRAYERS],
		[__("Conversations"), CONVERSATIONS],
		[__("Gospel shared"), GOSPEL_SHARED],
	];

	return {
		from: firstDay.format("YYYY-MM-DD"),
		to: lastSunday.format("YYYY-MM-DD"),
		totals: [
			...weekly.map(([title, list]) => ({ title, value: showCount(part(sum(list))), trend: list.map(part) })),
			{ title: __("Invited to church"), value: showCount(part(23)) },
			{ title: __("Replies to pages"), value: showCount(part(13)) },
			{ title: __("Answered in 2 days"), value: part(13) >= 5 ? __("{0} of {1}", [part(11), part(13)]) : showCount(part(11)) },
		],
		weeks: CONVERSATIONS.map((count, index) => ({ week: firstDay.add(index, "week").format("YYYY-MM-DD"), count: part(count) })),
		groups: [
			{
				title: __("At the door"),
				summary: __("{0} doors knocked", [part(236)]),
				total: part(236),
				rows: toRows(part, [
					[__("No answer"), 122],
					[__("Left a tract"), 54],
					[__("Talked"), 48],
					[__("Come back"), 12],
					[__("Do not visit added"), 6],
				]),
			},
			{
				title: __("Tracts given"),
				summary: __("By title, at doors and in person"),
				total: part(110),
				rows: toRows(part, [
					["Romans Road card", 62],
					["Do you know for sure?", 24],
					["Christmas Eve invite", 18],
					["John 3:16 card", 6],
				]),
			},
		],
	};
}

function toRows(part: (value: number) => number, rows: [string, number][]): NumberGroup["rows"] {
	return rows.map(([label, value]) => ({ label, value: part(value) }));
}
