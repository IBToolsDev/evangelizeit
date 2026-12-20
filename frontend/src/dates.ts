import { dayjs } from "frappe-ui";

import { boot } from "@/data/boot";
import { __ } from "@/data/translate";

const FORMATS = {
	weekday: { weekday: "long" },
	dayMonth: { day: "numeric", month: "long" },
	full: { weekday: "long", day: "numeric", month: "long" },
	short: { weekday: "short", day: "numeric", month: "short" },
	week: { day: "numeric", month: "short" },
	time: { hour: "2-digit", minute: "2-digit" },
} satisfies Record<string, Intl.DateTimeFormatOptions>;

/** A date in the member's language, such as "Saturday 19 December" for "full". */
export function formatDate(date: string, format: keyof typeof FORMATS): string {
	const options: Intl.DateTimeFormatOptions = { ...FORMATS[format] };
	if (format === "time") options.hourCycle = boot.time_format?.startsWith("HH") ? "h23" : "h12";
	return new Intl.DateTimeFormat(getLocale(), options).format(dayjs(date).toDate());
}

/** Whole days from today to *date*: 0 today, 1 tomorrow, -1 yesterday. */
export function getDaysFromToday(date: string): number {
	return dayjs(date).startOf("day").diff(dayjs().startOf("day"), "day");
}

/** "Today", "Tomorrow", "Yesterday", the weekday in the next 7 days, else a short date. */
export function getDayLabel(date: string): string {
	const days = getDaysFromToday(date);
	if (days === 0) return __("Today");
	if (days === 1) return __("Tomorrow");
	if (days === -1) return __("Yesterday");
	return days > 1 && days < 7 ? formatDate(date, "weekday") : formatDate(date, "short");
}

/** How long ago: "Just now", "3 h ago", "Yesterday" or "4 days ago". */
export function getAgoLabel(time: string): string {
	const hours = dayjs().diff(dayjs(time), "hour");
	if (hours < 1) return __("Just now");
	if (hours < 24) return __("{0} h ago", [hours]);
	return hours < 48 ? __("Yesterday") : __("{0} days ago", [Math.floor(hours / 24)]);
}

/** The same as getAgoLabel, as one sentence: "Answered 3 h ago". */
export function getAnsweredLabel(time: string): string {
	const hours = dayjs().diff(dayjs(time), "hour");
	if (hours < 1) return __("Answered just now");
	if (hours < 24) return __("Answered {0} h ago", [hours]);
	return hours < 48 ? __("Answered yesterday") : __("Answered {0} days ago", [Math.floor(hours / 24)]);
}

/** "Come back today", "Come back tomorrow" or "Come back Monday". */
export function getComeBackLabel(date: string): string {
	const days = getDaysFromToday(date);
	if (days === 0) return __("Come back today");
	if (days === 1) return __("Come back tomorrow");
	return __("Come back {0}", [days > 1 && days < 7 ? formatDate(date, "weekday") : formatDate(date, "short")]);
}

/** The message after a next step is saved: "Saved. We will remind you on Monday." */
export function getRemindLabel(date: string): string {
	const days = getDaysFromToday(date);
	if (days <= 0) return __("Saved. We will remind you today.");
	return __("Saved. We will remind you on {0}.", [days < 7 ? formatDate(date, "weekday") : formatDate(date, "short")]);
}

/** The locale for dates and lists: in English, American only for a site with month-first dates. */
export function getLocale(): string {
	if (boot.lang === "en") return boot.date_format?.startsWith("mm") ? "en-US" : "en-GB";
	return boot.lang || "en";
}
