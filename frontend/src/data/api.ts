import { ref } from "vue";

import { __ } from "./translate";

declare global {
	interface Window {
		csrf_token?: string;
	}
}

type Params = Record<string, unknown>;

interface FrappeBody {
	message?: unknown;
	data?: unknown;
	exc_type?: string;
	exception?: string;
	_server_messages?: string;
	_error_message?: string;
	session_expired?: number;
}

/** A failed request: the HTTP status (0 when no answer came), Frappe's exception type and a message to show. */
export class ApiError extends Error {
	constructor(
		message: string,
		readonly status: number,
		readonly type: string,
	) {
		super(message);
		this.name = "ApiError";
	}

	/** True when no answer came, so the same request can go again later. */
	get isNetworkError(): boolean {
		return this.status === 0;
	}
}

/** True from the answer that says the session ended until the member signs in again (session.ts). */
export const sessionExpired = ref(false);

/** True while the browser has no network connection. */
export const isOffline = ref(!navigator.onLine);
window.addEventListener("online", () => (isOffline.value = false));
window.addEventListener("offline", () => (isOffline.value = true));

type Method = "GET" | "POST";

const TRIES = 3;

/** How many reads have failed. A load keeps its own error, so refresh.ts compares this to know that one did. */
export let failedReads = 0;

/**
 * Call the server: a whitelisted method by its dotted path, or a path under /api/. A GET sends *params* in
 * the query string, a POST as JSON with the CSRF token. Resolves with `message`, or `data` for /api/resource.
 */
export async function call<T>(path: string, params: Params = {}, method: Method = "POST"): Promise<T> {
	for (let attempt = 1; ; attempt++) {
		try {
			return await send<T>(path, params, method);
		} catch (error) {
			// Two members did the same thing at the same moment. The database saved nothing of this one, so it goes again.
			const isDeadlock = error instanceof ApiError && error.type === "QueryDeadlockError";
			if (!isDeadlock || attempt === TRIES) {
				if (method === "GET") failedReads += 1;
				throw error;
			}
			await new Promise((resolve) => setTimeout(resolve, 100 + Math.random() * 300));
		}
	}
}

async function send<T>(path: string, params: Params, method: Method): Promise<T> {
	const url = new URL(path.startsWith("/") ? path : `/api/method/${path}`, window.location.origin);
	const headers: Record<string, string> = { Accept: "application/json" };
	const init: RequestInit = { method, headers };
	if (method === "GET") {
		for (const [key, value] of Object.entries(params)) {
			url.searchParams.set(key, typeof value === "string" ? value : JSON.stringify(value));
		}
	} else {
		headers["Content-Type"] = "application/json";
		headers["X-Frappe-CSRF-Token"] = window.csrf_token || "";
		init.body = JSON.stringify(params);
	}

	let response: Response;
	try {
		response = await fetch(url, init);
	} catch {
		throw new ApiError(__("No signal. Try again when you have a signal."), 0, "NetworkError");
	}
	const body: FrappeBody = await response.json().catch(() => ({}));
	if (body.session_expired || ([401, 403].includes(response.status) && getSessionUser() === "Guest")) {
		sessionExpired.value = true;
	}
	if (!response.ok) {
		throw new ApiError(getErrorMessage(body, response), response.status, body.exc_type || "");
	}
	return (body.message ?? body.data) as T;
}

/** The user of the browser's current session, from Frappe's user_id cookie: "Guest" when signed out. */
export function getSessionUser(): string {
	const cookie = document.cookie.split("; ").find((row) => row.startsWith("user_id="));
	return (cookie && decodeURIComponent(cookie.slice("user_id=".length))) || "Guest";
}

/** The first server message, else the exception text, without markup. */
function getErrorMessage(body: FrappeBody, response: Response): string {
	let message = body._error_message || body.exception?.replace(/^[\w.]+: /, "") || "";
	try {
		const first = JSON.parse(body._server_messages || "[]")[0];
		if (first) message = JSON.parse(first).message || message;
	} catch {
		// A message that is not JSON leaves the exception text.
	}
	const text = new DOMParser().parseFromString(message, "text/html").body.textContent?.trim();
	return text || response.statusText || __("Something went wrong. Please try again.");
}
