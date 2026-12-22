import { useColorScheme } from "frappe-ui";
import { createApp } from "vue";

import App from "./App.vue";
import { loadFriends } from "./data/friends";
import { startOutbox } from "./data/outbox";
import { watchSessionUser } from "./data/session";
import { translation } from "./data/translate";
import router from "./router";

/** Start the app after the boot is in place (main.ts). */
export function mountApp(): void {
	useColorScheme();
	createApp(App).use(router).use(translation).mount("#app");
	startOutbox();
	loadFriends();
	watchSessionUser();
}
