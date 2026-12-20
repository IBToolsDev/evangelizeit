// The service worker of the app at /evangelize. The build (vite.config.js) writes it to
// www/evangelize-sw.js with this build's files in ASSETS. The app registers it with the scope
// /evangelize, so it controls only the app's pages and leaves the rest of the site to other workers.
//
// It keeps the shell page and the built files, so the app opens with no signal. It never keeps an
// answer from /api/: data that a phone keeps lives in the app's own IndexedDB stores.
const VERSION = "dev";
const ASSETS = [];

const CACHE = `evangelizeit-${VERSION}`;
const SHELL = "/evangelize";
const FRONTEND = "/assets/evangelizeit/frontend/";
const ICON = "/assets/evangelizeit/images/icon-192.png";
// The status bar icon on Android, which draws only the shape of a picture.
const BADGE = "/assets/evangelizeit/images/badge-96.png";

self.addEventListener("install", (event) => {
	event.waitUntil(
		caches
			.open(CACHE)
			.then((cache) => Promise.all([cache.addAll(ASSETS), keepShell(cache)]))
			.then(() => self.skipWaiting()),
	);
});

// Remove the caches of older builds. Other apps on the site keep caches of their own.
self.addEventListener("activate", (event) => {
	event.waitUntil(
		caches
			.keys()
			.then((keys) => keys.filter((key) => key.startsWith("evangelizeit-") && key !== CACHE))
			.then((old) => Promise.all(old.map((key) => caches.delete(key))))
			.then(() => self.clients.claim()),
	);
});

self.addEventListener("fetch", (event) => {
	const request = event.request;
	const url = new URL(request.url);
	if (request.method !== "GET" || url.origin !== self.location.origin || url.pathname.startsWith("/api/")) {
		return;
	}
	if (request.mode === "navigate") {
		if (url.pathname === SHELL || url.pathname.startsWith(`${SHELL}/`)) {
			event.respondWith(openShell(request));
		}
		return;
	}
	if (url.pathname.startsWith(FRONTEND)) {
		event.respondWith(getBuiltFile(request));
	}
});

// Every path of the app gets the same shell page. A new one replaces the kept copy each time the
// network answers, and the kept copy answers when it does not.
async function openShell(request) {
	try {
		const response = await fetch(request);
		if (isShellPage(response)) {
			const cache = await caches.open(CACHE);
			await cache.put(SHELL, response.clone());
		}
		return response;
	} catch (error) {
		return (await caches.match(SHELL)) || Response.error();
	}
}

// A guest gets a redirect to the sign-in page, which must never be kept as the shell.
async function keepShell(cache) {
	const response = await fetch(SHELL, { redirect: "manual" }).catch(() => null);
	if (isShellPage(response)) await cache.put(SHELL, response);
}

function isShellPage(response) {
	return Boolean(response && response.ok && response.type === "basic" && !response.redirected);
}

// Built files have a content hash in their names, so a kept copy is always right. A file that is
// missing from the cache (another app's worker can clear caches) is kept again when it loads.
async function getBuiltFile(request) {
	const kept = await caches.match(request, { ignoreSearch: true });
	if (kept) return kept;
	const response = await fetch(request);
	if (response.ok && ASSETS.includes(new URL(request.url).pathname)) {
		const cache = await caches.open(CACHE);
		await cache.put(request, response.clone());
	}
	return response;
}

// A push carries counts only, never a name: {"title": ..., "body": ..., "url": ...}.
self.addEventListener("push", (event) => {
	let message = {};
	try {
		message = event.data ? event.data.json() : {};
	} catch (error) {
		// A push that is not JSON still shows, with the default words.
	}
	event.waitUntil(
		self.registration.showNotification(message.title || "EvangelizeIT", {
			body: message.body || "",
			icon: ICON,
			badge: BADGE,
			data: { url: message.url || SHELL },
		}),
	);
});

// A tap opens the notification's page, and only a page of this site. An open app window is reused.
self.addEventListener("notificationclick", (event) => {
	event.notification.close();
	const url = new URL(event.notification.data.url, self.location.origin);
	if (url.origin !== self.location.origin) return;
	event.waitUntil(
		self.clients.matchAll({ type: "window" }).then((windows) => {
			const open = windows[0];
			if (!open) return self.clients.openWindow(url.href);
			return open.focus().then(() => open.navigate(url.href));
		}),
	);
});
