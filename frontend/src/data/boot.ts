import { reactive } from "vue";

import { ApiError, call } from "./api";
import { setTranslations } from "./translate";

/** The other IBTools apps that Evangelizeit can connect to on this site (connections.py on the server). */
export type ConnectionName = "people" | "outreach" | "church_finder";

/** Another IBTools app on the site, found through its ibt_* hook. */
export interface Connection {
	available: boolean;
	connected: boolean;
	title: string;
	learn_more: string;
}

/** A church on another website: its id is opaque text. */
export interface Church {
	church: string;
	title: string;
}

export type ChurchSiteStatus =
	| "Registered"
	| "Waiting"
	| "Connected"
	| "Stopped by the church"
	| "Stopped here"
	| "Not approved"
	| "Removed by the church";

/** A church website that this site connected, for leaders. */
export interface ChurchSite {
	host: string;
	title: string;
	status: ChurchSiteStatus;
	churches: Church[];
	/** The code of the last problem, or "". */
	last_error: string;
	checked_at: string | null;
}

/** The app on this site that gives people, and the church websites. No key and no token is ever in here. */
export interface PeopleConnection extends Connection {
	/** Why the app on this site cannot answer now, in one sentence for those who can connect it, or "". */
	problem: string;
	/** The switch of the church websites, a yes of its own ("church_sites" in setConnection). */
	switch_on: boolean;
	/** The church websites answer for this site. They never do while an app on this site is connected. */
	other_sites: boolean;
	site_church: (Church & { host: string }) | null;
	/** The member's own link to a church website. */
	church_link: {
		host: string;
		site_title: string;
		church: string | null;
		church_title: string | null;
		status: "Waiting" | "Linked";
	} | null;
	/** Empty for a member who is not a leader. */
	sites: ChurchSite[];
}

/** The member's own settings, and what their church said last about ages. */
export interface MemberSettings {
	people_per_day: number;
	reminder_hour: number;
	reminders_on: boolean;
	safe_mode: boolean;
	name_on_links: boolean;
	share_key: string;
	/** The member has been on the Start screen. */
	has_started: boolean;
	/** What the member's church said. The app never asks: null counts as an adult. */
	age: "adult" | "minor" | null;
	/** The age from which the member's church counts someone as an adult, or 18 when no church gave one. */
	adult_age: number;
	/** The connect card on Follow-up stays hidden until this date (YYYY-MM-DD). */
	connect_hidden_until: string | null;
}

/** What evangelizeit.api.boot.get_boot answers. It holds no private data, so the phone keeps a copy. */
export interface Boot {
	/**
	 * name is the member's own login. An answer that names people holds a key for each, and key is the member's
	 * own. first_name is what a friend reads, "" when there is none.
	 */
	user: { name: string; key: string; first_name: string; full_name: string; image: string | null };
	csrf_token: string;
	is_leader: boolean;
	is_page_editor: boolean;
	is_system_manager: boolean;
	settings: {
		ministry_name: string;
		first_contact_hours: number;
		keep_friend_days: number;
		safe_mode_for_everyone: boolean;
		default_page: string;
		document_sharing: boolean;
	};
	member: MemberSettings;
	connections: Record<ConnectionName, Connection> & { people: PeopleConnection };
	/** A <style> element with the website palette, from an ibt_palette_style hook, or "". */
	palette_style: string;
	lang: string;
	rtl: boolean;
	translations: Record<string, string>;
	verse_translation: "KJV" | "WEB";
	date_format: string;
	time_format: string;
	first_day_of_the_week: string;
	time_zone: string;
	site_name: string;
}

const KEPT = "evangelizeit-boot";

/** The boot of the signed-in member. Reactive, so a changed setting shows on every screen. */
export const boot = reactive({}) as Boot;

/**
 * Load the boot, or the copy kept on this phone when there is no signal. A guest goes to the sign-in page,
 * and the answer is false. With no signal and no kept copy, it fails with an ApiError.
 */
export async function loadBoot(): Promise<boolean> {
	let loaded: Boot | null;
	try {
		loaded = await fetchBoot();
	} catch (error) {
		const kept = localStorage.getItem(KEPT);
		if (!(error instanceof ApiError && error.isNetworkError && kept)) throw error;
		loaded = JSON.parse(kept) as Boot;
	}
	if (!loaded) {
		const here = window.location.pathname + window.location.search;
		window.location.replace(`/login?redirect-to=${encodeURIComponent(here)}`);
		return false;
	}
	applyBoot(loaded);
	return true;
}

/** Get a fresh boot, for a new CSRF token after a sign-in or when the signal comes back. */
export async function refreshBoot(): Promise<void> {
	const fresh = await fetchBoot();
	if (fresh) applyBoot(fresh);
}

/** Change the member's settings in the boot and in the kept copy, after the server took them. */
export function updateMember(values: Partial<MemberSettings>): void {
	Object.assign(boot.member, values);
	keepBoot();
}

/** Forget the kept copy, when the member signs out. */
export function forgetBoot(): void {
	localStorage.removeItem(KEPT);
}

async function fetchBoot(): Promise<Boot | null> {
	const fresh = await call<Boot | { user: null }>("evangelizeit.api.boot.get_boot", {}, "GET");
	if (!fresh.user) {
		forgetBoot();
		return null;
	}
	return fresh as Boot;
}

function applyBoot(loaded: Boot): void {
	Object.assign(boot, loaded);
	if (loaded.csrf_token) window.csrf_token = loaded.csrf_token;
	setTranslations(loaded.translations);
	document.documentElement.lang = loaded.lang;
	document.documentElement.dir = loaded.rtl ? "rtl" : "ltr";
	for (const old of document.head.querySelectorAll("style[data-palette]")) old.remove();
	const palette = document.createElement("div");
	palette.innerHTML = loaded.palette_style || "";
	for (const style of palette.querySelectorAll("style")) {
		style.dataset.palette = "";
		document.head.append(style);
	}
	keepBoot();
}

/** Keep a copy for a start with no signal. The CSRF token stays out: it belongs to one session. */
export function keepBoot(): void {
	try {
		localStorage.setItem(KEPT, JSON.stringify({ ...boot, csrf_token: "" }));
	} catch (error) {
		if (!(error instanceof DOMException && error.name === "QuotaExceededError")) throw error;
		// Full storage keeps no copy, so an older copy (perhaps of another user) cannot open with no signal.
		localStorage.removeItem(KEPT);
	}
}
