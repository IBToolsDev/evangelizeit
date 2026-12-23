import { onUnmounted } from "vue";

import { refreshFriends } from "./friends";
import { replay } from "./outbox";
import { loadPages } from "./pages";
import { loadReplies } from "./replies";
import { loadVisits } from "./visits";

type Load = () => Promise<unknown>;

const screenLoads = new Set<Load>();

/** While this screen is open, a refresh also calls *load*, for what the screen loads on its own. */
export function onRefresh(load: Load): void {
	screenLoads.add(load);
	onUnmounted(() => screenLoads.delete(load));
}

/** Send what waits on this phone, then ask the server again for everything that the screens show. */
export async function refresh(): Promise<void> {
	await replay();
	await Promise.all([refreshFriends(), loadReplies(), loadVisits(), loadPages(), ...[...screenLoads].map((load) => load())]);
}
