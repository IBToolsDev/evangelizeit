import { call } from "./api";

/** A count as a leader sees it: a value from 1 to 4 comes from the server as "fewer than 5". */
export type Count = number | string;

/** What a leader can pick: all that the leader sees (""), a church or a team. */
export interface NumbersScope {
	value: string;
	label: string;
}

/** One total, with a trend for each week when it has one. */
export interface NumberTotal {
	title: string;
	value: Count;
	trend?: Count[];
}

/** A total split into its parts, such as the outcomes at the door. */
export interface NumberGroup {
	title: string;
	summary: string;
	total: Count;
	rows: { label: string; value: Count }[];
}

/** The totals of the last 8 full weeks. No names, and no one is ranked. */
export interface Numbers {
	/** The first day of the 8 weeks. */
	from: string;
	/** The last Sunday of the 8 weeks. */
	to: string;
	scope: string;
	/** Empty for a leader who has no church to count. */
	scopes: NumbersScope[];
	totals: NumberTotal[];
	weeks: { week: string; count: Count }[];
	groups: NumberGroup[];
}

/** The totals of one scope. Numbers need a signal: the phone keeps no copy. */
export function getNumbers(scope: string): Promise<Numbers> {
	return call<Numbers>("evangelizeit.api.numbers.get_numbers", { scope }, "GET");
}

/** A count for a chart, which draws nothing for "fewer than 5". */
export function toChartValue(count: Count): number | null {
	return typeof count === "number" ? count : null;
}
