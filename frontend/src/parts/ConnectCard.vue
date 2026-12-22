<template>
	<!-- The quiet offer to connect another IBTools app on the site. Leaders only, never in a friend's view. -->
	<section class="rounded-7 border border-outline-gray-2 p-4 lg:p-5" aria-labelledby="connect-title">
		<div class="flex items-start gap-3.5">
			<span class="flex size-10 shrink-0 items-center justify-center rounded-full bg-surface-gray-2 text-ink-gray-7">
				<span class="lucide-link size-5" aria-hidden="true" />
			</span>
			<div class="min-w-0 flex-1">
				<h2 id="connect-title" class="text-lg-semibold text-ink-gray-9">{{ __("{0} is on this site", [connection.title]) }}</h2>
				<p class="mt-1 text-p-base text-ink-gray-7">{{ CONNECTION_BENEFITS.people }}</p>
				<div class="mt-3 flex flex-wrap gap-2">
					<Button size="lg" variant="solid" class="min-h-11 px-5" :label="__('Connect')" :loading="isSaving" @click="connect()" />
					<Button size="lg" variant="ghost" class="min-h-11 px-4" :label="__('Not now')" :disabled="isSaving" @click="notNow()" />
				</div>
			</div>
		</div>
	</section>
</template>

<script setup lang="ts">
import { Button, toast } from "frappe-ui";
import { computed, ref } from "vue";

import { boot } from "@/data/boot";
import { CONNECTION_BENEFITS, hideConnectCard, setConnection } from "@/data/member";
import { loadReplies } from "@/data/replies";
import { __ } from "@/data/translate";
import { showError } from "@/ui";

const connection = computed(() => boot.connections.people);
const isSaving = ref(false);

async function connect(): Promise<void> {
	isSaving.value = true;
	try {
		await setConnection("people", true);
		toast.success(__("Connected to {0}", [connection.value.title]));
		// Each open reply can go to the church now.
		await loadReplies();
	} catch (error) {
		showError(error);
	} finally {
		isSaving.value = false;
	}
}

async function notNow(): Promise<void> {
	try {
		await hideConnectCard();
	} catch (error) {
		showError(error);
	}
}
</script>
