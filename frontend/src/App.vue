<template>
	<FrappeUIProvider>
		<RouterView v-if="route.meta.bare" />
		<MobileShell v-else-if="isMobile" @vue:mounted="letKeysScroll">
			<PullToRefresh />
			<RouterView />
			<template #nav>
				<MobileNav>
					<MobileNavItem v-for="item in TABS.slice(0, 2)" :key="item.key" :label="item.label" :route="item.to" :active="tab === item.key">
						<template #default="{ active }">
							<span :class="[item.icon, active ? 'text-accent' : 'text-ink-gray-6']" class="size-6" aria-hidden="true" />
						</template>
					</MobileNavItem>
					<MobileNavItem :label="__('Log')" @click="openSheet('log')">
						<span class="relative size-6">
							<span class="absolute -left-3 -top-[26px] flex size-12 items-center justify-center rounded-full bg-accent text-white shadow-md">
								<span class="lucide-plus size-6" aria-hidden="true" />
							</span>
						</span>
					</MobileNavItem>
					<MobileNavItem v-for="item in TABS.slice(2)" :key="item.key" :label="item.label" :route="item.to" :active="tab === item.key">
						<template #default="{ active }">
							<span :class="[item.icon, active ? 'text-accent' : 'text-ink-gray-6']" class="size-6" aria-hidden="true" />
						</template>
					</MobileNavItem>
				</MobileNav>
			</template>
		</MobileShell>
		<DesktopShell v-else :scroll="!SPLIT.some((path) => route.path.startsWith(path))" class="h-full">
			<template #sidebar>
				<Sidebar :collapsible="false" class="border-e border-outline-gray-1">
					<SidebarHeader title="Evangelizeit" :subtitle="church.hasName ? church.name : ''">
						<template #prefix><Mark class="size-8" /></template>
					</SidebarHeader>
					<div class="flex-1 overflow-y-auto px-2 pt-1">
						<SidebarItem
							v-for="item in TABS"
							:key="item.key"
							:label="item.label"
							:icon="item.icon"
							:active="tab === item.key"
							@click="router.push(item.to)"
						/>
						<template v-if="boot.is_leader">
							<SidebarLabel class="mt-4">{{ __("For leaders") }}</SidebarLabel>
							<SidebarItem
								:label="__('Follow-up')"
								icon="lucide-message-circle-reply"
								:active="tab === 'follow-up'"
								@click="router.push('/follow-up')"
							>
								<template v-if="waitingCount" #suffix>
									<span class="pe-2 text-sm-medium tabular-nums text-accent-ink">{{ waitingCount }}</span>
								</template>
							</SidebarItem>
							<SidebarItem
								:label="__('Numbers')"
								icon="lucide-chart-no-axes-column"
								:active="tab === 'numbers'"
								@click="router.push('/numbers')"
							/>
						</template>
					</div>
					<div class="p-2">
						<SidebarItem :label="boot.user.full_name" @click="openSheet('you')">
							<template #prefix><Face :name="boot.user.full_name" :size="22" /></template>
						</SidebarItem>
					</div>
				</Sidebar>
			</template>
			<RouterView />
		</DesktopShell>
		<Sheets />
	</FrappeUIProvider>
</template>

<script setup lang="ts">
import {
	DesktopShell,
	FrappeUIProvider,
	MobileNav,
	MobileNavItem,
	MobileShell,
	Sidebar,
	SidebarHeader,
	SidebarItem,
	SidebarLabel,
} from "frappe-ui";
import { type VNode, computed, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import { boot } from "@/data/boot";
import { unsentCount } from "@/data/outbox";
import { church } from "@/data/pages";
import { waitingCount } from "@/data/replies";
import { sessionExpired } from "@/data/session";
import { __ } from "@/data/translate";
import Face from "@/parts/Face.vue";
import Mark from "@/parts/Mark.vue";
import PullToRefresh from "@/parts/PullToRefresh.vue";
import Sheets from "@/sheets/Sheets.vue";
import { isMobile, openSheet } from "@/ui";

const route = useRoute();
const router = useRouter();
const tab = computed(() => route.meta.tab);
/** Screens with a list beside a detail scroll each part on their own. */
const SPLIT = ["/people", "/visits/"];
const TABS = [
	{ key: "today", to: "/", label: __("Today"), icon: "lucide-sun" },
	{ key: "people", to: "/people", label: __("People"), icon: "lucide-users-round" },
	{ key: "share", to: "/share", label: __("Share"), icon: "lucide-qr-code" },
	{ key: "visits", to: "/visits", label: __("Visits"), icon: "lucide-map-pin" },
];

/** A screen with only text has nothing to focus, and Safari then cannot scroll it with the keyboard. */
function letKeysScroll(shell: VNode): void {
	(shell.el as HTMLElement).querySelector("main")?.setAttribute("tabindex", "0");
}

// When the sign-in ends with items saved on this phone, ask for the password at once.
watch(sessionExpired, (expired) => expired && unsentCount.value && openSheet("signin"));
</script>
