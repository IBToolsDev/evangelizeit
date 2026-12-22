import { clear as clearCachedLists } from "idb-keyval";

import { ApiError, call, getSessionUser, sessionExpired } from "./api";
import { boot, forgetBoot, refreshBoot } from "./boot";
import { discardMine, replay } from "./outbox";
import { erase } from "./phone";
import { __ } from "./translate";

/** True while the session has ended: the sign-in sheet shows (api.ts sets it from the server's answer). */
export { sessionExpired };

/** Frappe's answers to a sign-in that made a session: "Logged In" for a desk user, "No App" for a website user. */
const SIGNED_IN_ANSWERS = ["Logged In", "No App"];

/**
 * Sign in again with a password and keep the screen. After a sign-in as the same member, the saved items
 * go. A sign-in as another user reloads the app for that user: the first member's items stay on the phone,
 * and the new user can only discard them.
 */
export async function signIn(user: string, password: string): Promise<void> {
	const answer = await call<string>("login", { usr: user, pwd: password });
	if (!SIGNED_IN_ANSWERS.includes(answer)) {
		// Two-factor sign-in and a password reset need Frappe's own sign-in page. The saved items wait in IndexedDB.
		window.location.assign(getSignInPageUrl());
		return;
	}
	if (getSessionUser() !== boot.user.name) {
		window.location.reload();
		return;
	}
	await refreshBoot();
	sessionExpired.value = false;
	await replay();
}

/** Reload the app when another user signs in on this browser, so no screen shows one user's data to another. */
export function watchSessionUser(): void {
	document.addEventListener("visibilitychange", () => {
		const user = getSessionUser();
		if (document.visibilityState === "visible" && user !== "Guest" && user !== boot.user.name) {
			window.location.reload();
		}
	});
}

/** Frappe's sign-in page with a way back to this screen, also for a sign-in through another service. */
export function getSignInPageUrl(): string {
	return `/login?redirect-to=${encodeURIComponent(window.location.pathname + window.location.search)}`;
}

/** Sign out, and leave nothing of the member on this phone: saved items, the kept boot and cached lists. */
export async function signOut(): Promise<void> {
	await call("logout").catch((error) => {
		if (!sessionExpired.value) throw error;
	});
	await discardMine();
	await erase("copy", "friends", "logs");
	forgetBoot();
	// frappe-ui keeps the lists that it reads in idb-keyval's default store.
	await clearCachedLists();
	window.location.assign("/login");
}

/** The words for a failed sign-in. */
export function getSignInError(error: unknown): string {
	if (error instanceof ApiError && error.status === 401) return __("The email or the password is not correct.");
	return error instanceof ApiError ? error.message : __("Something went wrong. Please try again.");
}
