import { toast } from "frappe-ui";

import { __ } from "@/data/translate";

/** Send a link with the phone's own share sheet, else copy it. "failed" when the browser allows neither. */
export async function sendLink(title: string, url: string): Promise<"sent" | "cancelled" | "failed"> {
	if (navigator.share) {
		try {
			await navigator.share({ title, url });
			return "sent";
		} catch (error) {
			if (error instanceof DOMException && error.name === "AbortError") return "cancelled";
		}
	}
	return (await copyLink(url)) ? "sent" : "failed";
}

/** Copy a link, and say so. False when the browser has no clipboard, as on a site with no HTTPS. */
export async function copyLink(url: string): Promise<boolean> {
	try {
		await navigator.clipboard.writeText(url);
	} catch {
		return false;
	}
	toast.success(__("The link is copied"));
	return true;
}

/** One plain email address or a phone number, by the rules of the server (is_contact in eit_response.py). */
export function isContact(text: string): boolean {
	return /^[^\s@,]+@[^\s@,]+\.[^\s@,]+$/.test(text) || /^[0-9 +_\-,.*#()]{1,20}$/.test(text);
}
