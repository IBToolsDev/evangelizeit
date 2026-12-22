import { toast } from "frappe-ui";
import { reactive, ref } from "vue";

import { ApiError } from "@/data/api";
import type { Friend } from "@/data/friends";
import type { SaveState } from "@/data/outbox";
import type { GospelPage, LibraryItem } from "@/data/pages";
import type { Reply } from "@/data/replies";
import { __ } from "@/data/translate";
import type { Door } from "@/data/visits";

const narrow = window.matchMedia("(max-width: 1023.98px)");

/** Phones and tablets get the mobile shell with labelled tabs; a laptop gets the desktop shell. */
export const isMobile = ref(narrow.matches);
narrow.addEventListener("change", (event) => (isMobile.value = event.matches));

export type SheetName = "" | "you" | "log" | "add" | "edit" | "share" | "qr" | "help" | "followup" | "contact" | "door" | "sees" | "review" | "signin" | "papercard" | "churchsite";

/** The open sheet and what it is about. One sheet is open at a time. */
export const sheet = reactive({
	open: "" as SheetName,
	friend: null as Friend | null,
	page: null as GospelPage | LibraryItem | null,
	door: null as Door | null,
	reply: null as Reply | null,
	kind: "",
});

/** Open a sheet about a person, a page, a door or a reply. */
export function openSheet(name: SheetName, about: Partial<Omit<typeof sheet, "open">> = {}): void {
	Object.assign(sheet, { friend: null, page: null, door: null, reply: null, kind: "" }, about, { open: name });
}

export function closeSheet(): void {
	sheet.open = "";
}

/** Tell the member that a change is sent, or kept on this phone until there is a signal. */
export function showSaved(state: SaveState, message = __("Saved"), action?: { label: string; onClick: () => void }): void {
	const text = state === "saved" ? __("Saved on this phone. It sends when you have a signal.") : message;
	toast.success(text, action ? { action } : undefined);
}

/** Show what went wrong, in the server's words when it answered. */
export function showError(error: unknown): void {
	toast.error(error instanceof ApiError ? error.message : __("Something went wrong. Please try again."));
	if (!(error instanceof ApiError)) console.error(error);
}
