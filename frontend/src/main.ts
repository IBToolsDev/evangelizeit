import "./style.css";

import { loadBoot } from "./data/boot";
import { __ } from "./data/translate";

if (import.meta.env.PROD && "serviceWorker" in navigator) {
	navigator.serviceWorker.register("/evangelize-sw.js", { scope: "/evangelize" }).catch(() => {});
}
// A new build removes the files of the old one: a screen that loads after an update reloads the app,
// once a minute at most, so a file that is missing for another reason cannot reload it for ever.
window.addEventListener("vite:preloadError", () => {
	const last = Number(sessionStorage.getItem("evangelizeit-reloaded") || 0);
	if (Date.now() - last < 60_000) return;
	sessionStorage.setItem("evangelizeit-reloaded", String(Date.now()));
	window.location.reload();
});

start();

/** Load the boot before any screen: the screens translate their words when their modules load. */
async function start(): Promise<void> {
	try {
		if (!(await loadBoot())) return;
	} catch (error) {
		showStartError();
		console.error(error);
		return;
	}
	const { mountApp } = await import("./app");
	mountApp();
}

/** With no signal and no copy kept on this phone, the app cannot start. The mark of the opening screen stays. */
function showStartError(): void {
	const mark = document.querySelector("#app svg")!;
	mark.classList.remove("breathing");
	const box = document.createElement("main");
	box.className = "flex h-full flex-col items-center justify-center gap-4 px-8 text-center";
	const message = document.createElement("p");
	message.className = "max-w-[24rem] text-p-xl text-ink-gray-7";
	message.textContent = __("Evangelizeit could not open. Check your signal, then try again.");
	const button = document.createElement("button");
	button.className = "min-h-12 rounded-6 bg-surface-gray-2 px-6 text-lg-medium text-ink-gray-9";
	button.textContent = __("Try again");
	button.addEventListener("click", () => window.location.reload());
	box.append(mark, message, button);
	document.getElementById("app")?.replaceChildren(box);
}
