import { createRouter, createWebHistory } from "vue-router";

import { boot } from "./data/boot";
import ChurchConnected from "./screens/ChurchConnected.vue";
import FollowUp from "./screens/FollowUp.vue";
import People from "./screens/People.vue";
import Present from "./screens/Present.vue";
import Share from "./screens/Share.vue";
import Start from "./screens/Start.vue";
import Street from "./screens/Street.vue";
import Today from "./screens/Today.vue";
import Visits from "./screens/Visits.vue";

declare module "vue-router" {
	interface RouteMeta {
		/** The tab or sidebar item that shows as current. */
		tab?: "today" | "people" | "share" | "visits" | "follow-up" | "numbers";
		/** A full-screen page with no shell. */
		bare?: boolean;
		/** For leaders only. */
		leader?: boolean;
	}
}

const router = createRouter({
	history: createWebHistory("/evangelize"),
	routes: [
		{ path: "/", component: Today, meta: { tab: "today" } },
		{ path: "/people/:name?", component: People, meta: { tab: "people" } },
		{ path: "/share", component: Share, meta: { tab: "share" } },
		{ path: "/share/:slug", component: Present, meta: { bare: true } },
		{ path: "/visits", component: Visits, meta: { tab: "visits" } },
		{ path: "/visits/:area", component: Street, meta: { tab: "visits" } },
		// The area editor loads only when a leader opens it.
		{ path: "/areas", component: () => import("./screens/Areas.vue"), meta: { tab: "visits", leader: true } },
		{ path: "/areas/:area", component: () => import("./screens/AreaEditor.vue"), meta: { tab: "visits", leader: true } },
		{ path: "/follow-up", component: FollowUp, meta: { tab: "follow-up", leader: true } },
		// Numbers loads its charts only when a leader opens it.
		{ path: "/numbers", component: () => import("./screens/Numbers.vue"), meta: { tab: "numbers", leader: true } },
		{ path: "/start", component: Start, meta: { bare: true } },
		{ path: "/church-connected", component: ChurchConnected, meta: { bare: true } },
		{ path: "/:rest(.*)*", redirect: "/" },
	],
	scrollBehavior: () => ({ top: 0 }),
});

router.beforeEach((to) => {
	if (to.meta.leader && !boot.is_leader) return "/";
	// Until the age is known, the list starts with the Start screen: under 18 it stays on the phone.
	if (boot.member.age === null && (to.path === "/" || to.path.startsWith("/people"))) return "/start";
});

export default router;
