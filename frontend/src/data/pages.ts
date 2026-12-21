import { computed, reactive } from "vue";

import { boot } from "./boot";
import { __ } from "./translate";

/** The picture on a page's cover. */
export type CoverKind = "road" | "door" | "story" | "star" | "church";

/** A gospel page that a member presents or sends (Eit Page). Mock data until phase P2 reads the server. */
export interface GospelPage {
	name: string;
	title: string;
	summary: string;
	cover: CoverKind;
	/** True when the member has sent a link to it. */
	is_shared: boolean;
	reply_count: number;
}

/** A printed card or tract. Its QR code opens a page. */
export interface Tract {
	name: string;
	title: string;
	summary: string;
	cover: CoverKind;
	page: string;
}

/** A public-domain tract, book or Scripture to share (Eit Page of the library). */
export interface LibraryItem {
	name: string;
	title: string;
	kind: "Tract" | "Book" | "Scripture";
	audience: "For a friend" | "For members";
	author: string;
	first_published: string;
	reading_minutes: number;
	/** The Bible translation of Scripture: the WEB shows where the boot asks for it (UK sites). */
	translation: "" | "KJV" | "WEB";
}

/** One card of a presentation (Eit Page Step): a heading, or a verse with its reference, and a short text. */
export interface Step {
	heading: string;
	reference: string;
	verse_text: string;
	body: string;
}

/** A page in one language: its title shows above the first card. */
export interface Presentation {
	title: string;
	steps: Step[];
}

/** The words around a presentation, in the language that the friend reads. */
export interface PresentWords {
	nowTitle: string;
	nowText: string;
	ask: string;
	hint: string;
	options: Record<"trusted" | "question" | "pray" | "visit", string>;
	name: string;
	contact: string;
	contactHint: string;
	address: string;
	addressHint: string;
	adult: string;
	news: string;
	promise: string;
	send: string;
	thanks: string;
	after: string;
	read: string;
	keepShown: string;
	by: string;
	next: string;
}

/** The church that a page names, and its public details. Mock: phase P2 reads them from the church record. */
export const church = {
	get name(): string {
		return boot.settings.ministry_name || "Grace Baptist Church";
	},
	address: "210 Church Street, Springfield",
	services: ["Sundays 10:30 and 18:00", "Wednesday Bible study 19:00"],
	website: "gracebaptist.org",
};

/** The church's gospel pages. Mock data until the pages API arrives. */
export const gospelPages = reactive<GospelPage[]>([
	{ name: "romans-road", title: "The Romans Road", summary: "Five verses, two minutes", cover: "road", is_shared: true, reply_count: 3 },
	{ name: "is-there-hope", title: "Is there hope for me?", summary: "For someone who is hurting", cover: "door", is_shared: true, reply_count: 1 },
	{ name: "first-steps", title: "First steps", summary: "For a friend who just trusted Christ", cover: "story", is_shared: false, reply_count: 0 },
	{ name: "come-with-me", title: "Come with me on Sunday", summary: "Time, place and what to expect", cover: "church", is_shared: true, reply_count: 2 },
]);

/** Printed tracts, each with a QR code that opens a gospel page. Mock data. */
export const tracts: Tract[] = [
	{ name: "romans-card", title: "Romans Road card", summary: "Pocket card with a QR code", cover: "road", page: "romans-road" },
	{ name: "know-for-sure", title: "Do you know for sure?", summary: "Folded tract for doors", cover: "door", page: "is-there-hope" },
	{ name: "christmas-eve", title: "Christmas Eve invite", summary: "Thursday 24 December, 18:00", cover: "star", page: "come-with-me" },
];

const LIBRARY: LibraryItem[] = [
	libraryItem("the-way-of-salvation", "The Way of Salvation", "Tract", "D. L. Moody", "1876", 26),
	libraryItem("the-new-birth", "The New Birth", "Tract", "D. L. Moody", "1876", 22),
	libraryItem("the-dying-thief", "The Dying Thief", "Tract", "D. L. Moody", "1876", 17),
	libraryItem("reality", "Reality", "Tract", "J. C. Ryle", "1878", 25),
	libraryItem("the-best-friend", "The Best Friend", "Tract", "J. C. Ryle", "1878", 27),
	libraryItem("all-of-grace", "All of Grace", "Book", "C. H. Spurgeon", "1886", 172),
	libraryItem("around-the-wicket-gate", "Around the Wicket Gate", "Book", "C. H. Spurgeon", "1890", 97),
	libraryItem("the-way-to-god", "The Way to God and How to Find It", "Book", "D. L. Moody", "1884", 208),
	{ ...libraryItem("how-to-bring-men-to-christ", "How to Bring Men to Christ", "Book", "R. A. Torrey", "1893", 108), audience: "For members" },
	{ ...libraryItem("gospel-of-john", "The Gospel of John (KJV)", "Scripture", "John the apostle", "", 101), translation: "KJV" },
	{ ...libraryItem("gospel-of-john-web", "The Gospel of John (WEB)", "Scripture", "John the apostle", "", 99), translation: "WEB" },
];

/** The library: tracts, then books, then Scripture in the site's Bible translation. */
export const library = computed(() =>
	LIBRARY.filter((item) => !item.translation || item.translation === boot.verse_translation),
);

/** Questions that open a conversation about the gospel. */
export const goodQuestions = [
	__("What do you think happens after we die?"),
	__("Has anyone ever shown you from the Bible how to be sure of heaven?"),
	__("How can I pray for you this week?"),
	__("What was church like when you were growing up?"),
];

/** The languages a presentation can show in. */
export const PRESENT_LANGUAGES = [
	{ label: "English", value: "en" },
	{ label: "Español", value: "es" },
];

/** A reply on one of my personal links, as its sharer sees it: the page and a status word, never the friend. */
export interface LinkAnswer {
	name: string;
	page_title: string;
	status: "Waiting" | "Contacted" | "With the church" | "Closed";
	creation: string;
}

/** The answers to my links, newest first. Phase P2 fills it from the sharer's status endpoint. */
export const linkAnswers = reactive<LinkAnswer[]>([]);

/** The link that opens a page for a friend, with the member's share key so that replies come to the member. */
export function getShareLink(page: string): string {
	const link = new URL(`/g/${encodeURIComponent(page)}`, window.location.origin);
	if (boot.member.share_key) link.searchParams.set("k", boot.member.share_key);
	return link.toString();
}

/** A page that a member can present or share. */
export function getPage(name: string): GospelPage | undefined {
	return gospelPages.find((page) => page.name === name);
}

/** A page in *language*. Mock: every page shows the Romans Road. */
export function getPresentation(_page: string, language: string): Presentation {
	return language === "es" ? ROMANS_ES : ROMANS;
}

/** The words around a presentation in *language*, with the member's first name and the church. */
export function getPresentWords(language: string, firstName: string): PresentWords {
	return language === "es" ? spanishWords(firstName) : englishWords(firstName);
}

const ROMANS: Presentation = {
	title: "The Romans Road",
	steps: [
		heading("Can a person be sure of heaven?", "The Bible answers in five short verses. Swipe when you are ready."),
		verse("Romans 3:23", "For all have sinned, and come short of the glory of God;", "Every one of us has done wrong. No one is good enough on their own."),
		verse("Romans 6:23", "For the wages of sin is death; but the gift of God is eternal life through Jesus Christ our Lord.", "Sin has a price. But God offers a gift."),
		verse("Romans 5:8", "But God commendeth his love toward us, in that, while we were yet sinners, Christ died for us.", "Jesus paid the price in our place."),
		verse("Romans 10:9", "That if thou shalt confess with thy mouth the Lord Jesus, and shalt believe in thine heart that God hath raised him from the dead, thou shalt be saved.", "The gift is received by believing."),
		verse("Romans 10:13", "For whosoever shall call upon the name of the Lord shall be saved.", "Whosoever means you."),
	],
};

const ROMANS_ES: Presentation = {
	title: "El camino de Romanos",
	steps: [
		heading("¿Puede una persona estar segura del cielo?", "La Biblia responde en cinco versículos cortos. Desliza cuando quieras."),
		verse("Romanos 3:23", "Por cuanto todos pecaron, y están destituídos de la gloria de Dios;", "Todos hemos hecho lo malo. Nadie es lo bastante bueno por sí mismo."),
		verse("Romanos 6:23", "Porque la paga del pecado es muerte: mas la dádiva de Dios es vida eterna en Cristo Jesús Señor nuestro.", "El pecado tiene un precio. Pero Dios ofrece un regalo."),
		verse("Romanos 5:8", "Mas Dios encarece su caridad para con nosotros, porque siendo aún pecadores, Cristo murió por nosotros.", "Jesús pagó el precio en nuestro lugar."),
		verse("Romanos 10:9", "Que si confesares con tu boca al Señor Jesús, y creyeres en tu corazón que Dios le levantó de los muertos, serás salvo.", "El regalo se recibe creyendo."),
		verse("Romanos 10:13", "Porque todo aquel que invocare el nombre del Señor, será salvo.", "Todo aquel: eso te incluye a ti."),
	],
};

function englishWords(firstName: string): PresentWords {
	return {
		nowTitle: "What do I do now?",
		nowText: "Call on the Lord in your own words, and trust Christ alone to save you. You can do it right now, wherever you are. And you can ask us anything.",
		ask: "Would you like to tell us?",
		hint: "Choose any that fit.",
		options: { trusted: "I trusted Christ", question: "I have a question", pray: "Please pray for me", visit: "Please visit me" },
		name: "First name",
		contact: "Phone or email",
		contactHint: "So we can answer you",
		address: "Where can we visit you?",
		addressHint: "Your address, or a place to meet",
		adult: "I am 18 or older",
		news: `Also send me news from ${church.name}`,
		promise: `${firstName} and ${church.name} will see this and may answer you. They will not share it. You get a link that deletes it at any time.`,
		send: "Send",
		thanks: "Thank you",
		after: `Someone from ${church.name} will answer you. While you wait, the Gospel of John is a good place to start reading.`,
		read: "Read John 1",
		keepShown: "The person who answers you gives you a link that deletes your answer.",
		by: `Shared by ${firstName}`,
		next: "Next",
	};
}

function spanishWords(firstName: string): PresentWords {
	return {
		nowTitle: "¿Qué hago ahora?",
		nowText: "Invoca al Señor con tus propias palabras y confía solo en Cristo para salvarte. Puedes hacerlo ahora mismo, dondequiera que estés. Y puedes preguntarnos lo que quieras.",
		ask: "¿Quieres contarnos?",
		hint: "Elige lo que corresponda.",
		options: { trusted: "Confié en Cristo", question: "Tengo una pregunta", pray: "Oren por mí, por favor", visit: "Visítenme, por favor" },
		name: "Nombre",
		contact: "Teléfono o correo",
		contactHint: "Para poder responderte",
		address: "¿Dónde podemos visitarte?",
		addressHint: "Tu dirección, o un lugar para vernos",
		adult: "Tengo 18 años o más",
		news: `Envíenme también noticias de ${church.name}`,
		promise: `${firstName} y ${church.name} verán esto y quizá te respondan. No lo compartirán. Recibes un enlace que lo borra cuando quieras.`,
		send: "Enviar",
		thanks: "Gracias",
		after: `Alguien de ${church.name} te responderá. Mientras tanto, el Evangelio de Juan es un buen lugar para empezar a leer.`,
		read: "Leer Juan 1",
		keepShown: "La persona que te responda te dará un enlace que borra tu respuesta.",
		by: `Compartido por ${firstName}`,
		next: "Seguir",
	};
}

function libraryItem(name: string, title: string, kind: LibraryItem["kind"], author: string, firstPublished: string, minutes: number): LibraryItem {
	return { name, title, kind, audience: "For a friend", author, first_published: firstPublished, reading_minutes: minutes, translation: "" };
}

function heading(text: string, body: string): Step {
	return { heading: text, reference: "", verse_text: "", body };
}

function verse(reference: string, text: string, body: string): Step {
	return { heading: "", reference, verse_text: text, body };
}
