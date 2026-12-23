import { get, set } from "idb-keyval";
import { computed, reactive, ref, watch } from "vue";

import { ApiError, call } from "./api";
import { boot } from "./boot";
import { onSent } from "./outbox";
import { __ } from "./translate";

/** The picture on a page's cover, when the page has no image of its own. */
export type CoverKind = "road" | "door" | "story" | "star" | "church";

export type PageKind = "Gospel" | "Card" | "Guide" | "Prayer guide" | "Invite" | "Tract" | "Book" | "Scripture";

/** A page that members present and send (Eit Page): one entry for all its languages and Bible texts. */
export interface SharePage {
	name: string;
	title: string;
	summary: string | null;
	kind: PageKind;
	audience: "For a friend" | "For members";
	cover: CoverKind;
	/** The page's own cover image, or "". */
	image: string;
	author: string | null;
	first_published: string | null;
	reading_minutes: number;
	translation: string;
	/** The page of the family that the tab shows: the one to print. */
	variant: string;
	/** Where to buy printed copies, on another website. */
	order_url: string | null;
	/** True when the member sent the page to a friend, or got a reply to a link. */
	is_shared: boolean;
	reply_count: number;
}
export type GospelPage = SharePage;
export type LibraryItem = SharePage;

/** Something printed that a member hands out. */
export interface Tract {
	name: string;
	title: string;
	summary: string;
	cover: CoverKind;
	page: string;
}

/** One step of a page (Eit Page Step). The server makes the body from Markdown, as safe HTML. */
export interface Step {
	heading: string;
	reference: string;
	verse_text: string;
	body: string;
	question: string;
	link_url: string;
	color: string;
}

/** The words around a page and in its reply form, in the language of the page (sharing.py). */
export interface PresentWords {
	ask: string;
	hint: string;
	options: Record<"trusted" | "question" | "pray" | "visit", string>;
	name: string;
	contact: string;
	contact_hint: string;
	check_contact: string;
	address: string;
	address_hint: string;
	message: string;
	/** The quiet option of the form: "Under 18?". */
	minor: string;
	minor_hint: string;
	news: string;
	consent: string;
	/** What the reply keeps of the consent: its text, language and version. */
	consent_wording: string;
	will_contact: string;
	send: string;
	thanks_to: string;
	after: string;
	read_hint: string;
	read: string;
	keep_shown: string;
	by: string;
	next: string;
}

/** A page in one language. */
export interface Presentation {
	language: string;
	label: string;
	title: string;
	asks_for_reply: boolean;
	steps: Step[];
	words: PresentWords;
}

/** A page with its steps in every language, as the phone keeps it. */
export interface PresentedPage {
	name: string;
	/** The language that fits the member best. */
	language: string;
	languages: Presentation[];
}

/** A reply on one of my personal links, as its sharer sees it: the page and a status word, never the friend. */
export interface LinkAnswer {
	name: string;
	page_title: string;
	status: "Waiting" | "Contacted" | "With the church" | "Closed";
	creation: string;
}

interface ShareTab {
	church: { name: string; contact_line: string };
	pages: SharePage[];
	answers: LinkAnswer[];
}

/** The first page to read after the gospel. */
export const FIRST_READING = "gospel-of-john";

const LIBRARY_KINDS: PageKind[] = ["Tract", "Book", "Scripture"];
const BOOK_KINDS: PageKind[] = ["Book", "Scripture"];
const PRINTED_KINDS: PageKind[] = ["Gospel", "Card", "Tract", "Invite"];
const KIND_ORDER: PageKind[] = ["Gospel", "Card", "Guide", "Invite", "Prayer guide", "Tract", "Book", "Scripture"];

const churchDetails = reactive({ name: "", contact_line: "" });

/** The member's church, as a friend reads it. */
export const church = {
	get name(): string {
		return churchDetails.name || boot.settings?.ministry_name || __("the church");
	},
	/** False when nobody has given the church a name yet. */
	get hasName(): boolean {
		return Boolean(churchDetails.name || boot.settings?.ministry_name);
	},
	get contactLine(): string {
		return churchDetails.contact_line;
	},
};

/** Every published page. */
export const pages = reactive<SharePage[]>([]);

/** The pages to present or send to a friend: the church's default page first. */
export const gospelPages = reactive<GospelPage[]>([]);

/** What a member can hand out on paper. */
export const tracts = reactive<Tract[]>([]);

/** The library for a friend: tracts, then books, then Scripture. */
export const library = computed(() => pages.filter((page) => isLibrary(page) && page.audience === "For a friend"));

/** The pages that help a member: guides, prayer guides and books. */
export const memberPages = computed(() => pages.filter((page) => page.audience === "For members"));

/** The answers to my links, newest first. */
export const linkAnswers = reactive<LinkAnswer[]>([]);

/** True until the list of pages is here, from this phone or from the server. */
export const isLoadingPages = ref(true);
/** Why the list could not load, when this phone has no copy either. */
export const pagesError = ref("");

/** Questions that open a conversation about the gospel. */
export const goodQuestions = [
	__("What do you think happens after we die?"),
	__("Has anyone ever shown you from the Bible how to be sure of heaven?"),
	__("How can I pray for you this week?"),
	__("What was church like when you were growing up?"),
];

// The copies hold no private data, and frappe-ui's store is cleared at sign-out (session.ts).
const getKey = (name: string) => `evangelizeit:${boot.user.name}:${name}`;
const TAB = "share-tab";

/** Get the pages, the church and the answers to my links. With no signal, the copy on this phone shows. */
export async function loadPages(): Promise<void> {
	pagesError.value = "";
	if (!pages.length) {
		const kept = await get<ShareTab>(getKey(TAB)).catch(() => undefined);
		if (kept) show(kept);
	}
	try {
		const fresh = await call<ShareTab>("evangelizeit.api.pages.get_share_tab", {}, "GET");
		show(fresh);
		await set(getKey(TAB), fresh).catch(() => undefined);
	} catch (error) {
		if (!(error instanceof ApiError)) throw error;
		if (!pages.length) pagesError.value = error.message;
	} finally {
		isLoadingPages.value = false;
	}
}

function show(tab: ShareTab): void {
	const order = (page: SharePage) => (page.name === boot.settings.default_page ? -1 : KIND_ORDER.indexOf(page.kind));
	const sorted = [...tab.pages].sort((a, b) => order(a) - order(b));
	const friendly = sorted.filter((page) => page.audience === "For a friend");
	Object.assign(churchDetails, tab.church);
	pages.splice(0, pages.length, ...sorted);
	gospelPages.splice(0, gospelPages.length, ...friendly.filter((page) => !isLibrary(page)));
	tracts.splice(
		0,
		tracts.length,
		...friendly
			.filter((page) => PRINTED_KINDS.includes(page.kind))
			.map((page) => ({ name: page.name, title: page.title, summary: page.summary ?? "", cover: page.cover, page: page.name })),
	);
	linkAnswers.splice(0, linkAnswers.length, ...tab.answers);
	isLoadingPages.value = false;
}

/**
 * One page with its steps. A copy on this phone opens at once, and a fresh one replaces it for the next
 * time. With no copy and no signal, it fails with an ApiError.
 */
export async function loadPresentation(name: string): Promise<PresentedPage> {
	const kept = await get<PresentedPage>(getKey(name)).catch(() => undefined);
	const fresh = call<PresentedPage>("evangelizeit.api.pages.get_page", { name }, "GET").then(async (page) => {
		await set(getKey(name), page).catch(() => undefined);
		return page;
	});
	if (!kept) return fresh;
	fresh.catch(() => undefined);
	return kept;
}

/** Keep the short pages on this phone, so that each one opens at a door with no signal. */
export async function keepGospelPages(): Promise<void> {
	for (const page of [...gospelPages]) {
		if (await get(getKey(page.name)).catch(() => true)) continue;
		await loadPresentation(page.name).catch(() => undefined);
	}
}

/** A page that a member can present or share. */
export function getPage(name: string): SharePage | undefined {
	return pages.find((page) => page.name === name);
}

/** A tract, a book or Scripture. */
export function isLibrary(page: SharePage): boolean {
	return LIBRARY_KINDS.includes(page.kind);
}

/** A page with chapters. */
export function isBook(page: SharePage): boolean {
	return BOOK_KINDS.includes(page.kind);
}

/** The link that opens a page for a friend. It brings the replies to the member, or to the team with *isChurchLink*. */
export function getShareLink(page: string, isChurchLink = false): string {
	const link = new URL(`/g/${encodeURIComponent(page)}`, window.location.origin);
	if (boot.member.share_key && !isChurchLink) link.searchParams.set("k", boot.member.share_key);
	return link.toString();
}

/** Frappe's print view of a page: a sheet of eight QR cards, or a folded pamphlet. */
export function getPrintLink(page: string, format: "Eit QR Cards" | "Eit Pamphlet", isChurchLink = false): string {
	const name = getPage(page)?.variant ?? page;
	const params = new URLSearchParams({ doctype: "Eit Page", name, format, no_letterhead: "1", trigger_print: "1" });
	if (isChurchLink) params.set("church_link", "1");
	return `/printview?${params}`;
}

// The lists fill as soon as the boot names the member, because other screens show them too.
watch(
	() => boot.user?.name,
	(user) => user && loadPages(),
	{ immediate: true },
);
document.addEventListener("visibilitychange", () => {
	if (document.visibilityState === "visible" && boot.user) loadPages();
});
// An answer that a friend gave on this phone shows on Today at once.
onSent((item) => {
	if (item.doctype === "Eit Response") loadPages();
});
