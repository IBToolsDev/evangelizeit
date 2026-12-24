<template>
	<ChurchConnections />

	<!-- Other IBTools apps: connect one that is on the site, or learn about one that is not. Never in a friend's view. -->
	<section v-if="rows.length" class="mt-5" :aria-label="__('Connections')">
		<p class="text-base-medium text-ink-gray-6">{{ __("Connections") }}</p>
		<ul class="mt-1 divide-y divide-outline-gray-1">
			<li v-for="row in rows" :key="row.key" class="flex items-start gap-4 px-2 py-3">
				<span :class="row.icon" class="mt-0.5 size-5 shrink-0 text-ink-gray-6" aria-hidden="true" />
				<span class="min-w-0 flex-1">
					<span class="block text-lg text-ink-gray-8">{{ row.title }}</span>
					<span v-if="row.line" class="mt-0.5 block text-p-base text-ink-gray-6">{{ row.line }}</span>
					<a
						v-if="row.learnMore"
						:href="row.learnMore"
						target="_blank"
						rel="noopener noreferrer"
						class="inline-flex min-h-11 items-center text-base-medium text-ink-gray-7 underline decoration-outline-gray-3 underline-offset-4"
						>{{ __("Learn more about {0}", [row.app]) }}</a
					>
				</span>
				<Button
					v-if="row.action === 'connect'"
					size="lg"
					variant="subtle"
					class="min-h-11"
					:label="__('Connect')"
					@click="connect(row.key, true)"
				/>
				<Button
					v-else-if="row.action === 'disconnect'"
					size="lg"
					variant="ghost"
					class="min-h-11"
					:label="__('Disconnect')"
					@click="confirmDisconnect(row.key, row.app)"
				/>
			</li>
		</ul>
	</section>
</template>

<script setup lang="ts">
import { Button, dialog, toast } from "frappe-ui";
import { computed } from "vue";

import { type ConnectionName, boot } from "@/data/boot";
import { hasChurchWebsite } from "@/data/churchSites";
import { CONNECTION_BENEFITS, canConnect, setConnection } from "@/data/member";
import { loadReplies } from "@/data/replies";
import { __ } from "@/data/translate";
import ChurchConnections from "@/parts/ChurchConnections.vue";
import { showError } from "@/ui";

interface Row {
	key: ConnectionName;
	app: string;
	icon: string;
	title: string;
	line: string;
	learnMore: string;
	action: "connect" | "disconnect" | null;
}

const NAMES: ConnectionName[] = ["people", "outreach", "church_finder"];
/** For an app that is not on the site: what it would give, keyed by its first connection. */
const APP_BENEFITS: Partial<Record<ConnectionName, string>> = {
	people: __("Each friend you reach can go to your church's follow-up as a Connection Card."),
	outreach: __("Your outreach totals can go to your missions team, and a friend far away can find a church near them."),
};

/** For a connected app: what it gives now. */
const CONNECTED_BENEFITS: Record<ConnectionName, string> = {
	people: __("Each friend you reach goes to your church's follow-up as a Connection Card."),
	outreach: __("Your own outreach totals show on your missions page."),
	church_finder: __("A friend who lives far away can find a church near them."),
};
/** What ends when a leader disconnects an app that gets nothing to keep. */
const DISCONNECT_MESSAGES: Partial<Record<ConnectionName, string>> = {
	outreach: __("Members will no longer see their outreach totals on the missions page."),
	church_finder: __("Your pages will no longer help a friend find a church near them."),
};

const rows = computed<Row[]>(() => [...getSiteRows(), ...getMissingRows()]);

/** Connected apps for everyone; apps on the site that are not connected, for those who may connect them. */
function getSiteRows(): Row[] {
	const rows: Row[] = [];
	for (const key of NAMES) {
		const connection = boot.connections[key];
		const app = connection.title;
		const problem = key === "people" && canConnect.value ? boot.connections.people.problem : "";
		if (connection.connected) {
			const action = canConnect.value ? "disconnect" : null;
			const line = problem || CONNECTED_BENEFITS[key];
			rows.push({ key, app, icon: "lucide-link", title: __("Connected to {0}", [app]), line, learnMore: "", action });
		} else if (connection.available && canConnect.value) {
			const title = __("{0} is on this site", [app]);
			rows.push({ key, app, icon: "lucide-link-2", title, line: problem || CONNECTION_BENEFITS[key], learnMore: "", action: "connect" });
		}
	}
	return rows;
}

/**
 * Each app that is not on the site, once, with one line and a Learn more link. An app with any hook is on the
 * site, and one that is gone while it is connected has its row above.
 */
function getMissingRows(): Row[] {
	const isShown = (key: ConnectionName) => boot.connections[key].available || boot.connections[key].connected;
	const skip = new Set(NAMES.filter(isShown).map((key) => boot.connections[key].title));
	if (hasChurchWebsite.value) skip.add(boot.connections.people.title);
	const rows: Row[] = [];
	for (const key of NAMES) {
		const connection = boot.connections[key];
		if (skip.has(connection.title)) continue;
		skip.add(connection.title);
		const line = APP_BENEFITS[key] ?? "";
		rows.push({ key, app: connection.title, icon: "lucide-blocks", title: connection.title, line, learnMore: connection.learn_more, action: null });
	}
	return rows;
}

async function connect(key: ConnectionName, connected: boolean): Promise<void> {
	try {
		await setConnection(key, connected);
		const app = boot.connections[key].title;
		toast.success(connected ? __("Connected to {0}", [app]) : __("Disconnected from {0}", [app]));
		// It says which replies can go to the church, and Follow-up can be open behind this sheet.
		await loadReplies();
	} catch (error) {
		showError(error);
	}
}

function confirmDisconnect(key: ConnectionName, app: string): void {
	const sent = __("Evangelizeit stops sending anything to {0}. What it sent before stays there.", [app]);
	dialog.danger({
		title: __("Disconnect {0}?", [app]),
		message: DISCONNECT_MESSAGES[key] ?? `${sent} ${__("Withdrawals still go to the church.")}`,
		confirmLabel: __("Disconnect"),
		onConfirm: () => connect(key, false),
	});
}
</script>
