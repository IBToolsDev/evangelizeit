<template>
	<div v-if="line" class="border-b border-outline-gray-1 px-4 py-2 lg:px-8" role="status">
		<Alert v-bind="line" />
	</div>
</template>

<script setup lang="ts">
import { Alert } from "frappe-ui";
import { computed } from "vue";

import { isOffline } from "@/data/api";
import { boot } from "@/data/boot";
import { isSending, refusedItems, replay, retry, unsentCount } from "@/data/outbox";
import { sessionExpired } from "@/data/session";
import { __ } from "@/data/translate";
import { openSheet } from "@/ui";

/** One line about the items saved on this phone: the most urgent first. */
const line = computed(() => {
	const count = unsentCount.value;
	if (sessionExpired.value && count) {
		return {
			theme: "amber" as const,
			icon: "lucide-log-in",
			title: count === 1 ? __("Sign in to send 1 saved item") : __("Sign in to send {0} saved items", [count]),
			description: __("Your sign-in ended. Nothing is lost: the items wait on this phone until {0} signs in again.", [boot.user.first_name]),
			primaryAction: { label: __("Sign in"), onClick: () => openSheet("signin") },
		};
	}
	const refused = refusedItems.value.length;
	if (refused) {
		return {
			theme: "red" as const,
			title: refused === 1 ? __("Could not send 1 entry") : __("Could not send {0} entries", [refused]),
			description: __("The server refused it. It stays on this phone until it is sent."),
			primaryAction: { label: __("Try again"), onClick: () => retryAll() },
			secondaryAction: { label: __("See why"), onClick: () => openSheet("you") },
		};
	}
	if (isOffline.value) {
		const title = !count
			? __("No signal. You can keep working.")
			: count === 1
				? __("No signal. 1 entry saved on this phone.")
				: __("No signal. {0} entries saved on this phone.", [count]);
		return { theme: "gray" as const, icon: "lucide-cloud-off", title };
	}
	if (count) {
		const title = isSending.value
			? count === 1
				? __("Sending 1 saved entry")
				: __("Sending {0} saved entries", [count])
			: count === 1
				? __("1 saved entry waits to send")
				: __("{0} saved entries wait to send", [count]);
		const primaryAction = isSending.value ? undefined : { label: __("Send now"), onClick: () => void replay() };
		return { theme: "gray" as const, icon: "lucide-cloud-upload", title, primaryAction };
	}
	return null;
});

async function retryAll(): Promise<void> {
	for (const item of refusedItems.value) await retry(item);
}
</script>
