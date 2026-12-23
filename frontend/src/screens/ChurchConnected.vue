<template>
	<!-- The way back from the sign-in on a church website. -->
	<div class="fixed inset-0 flex flex-col overflow-y-auto bg-surface-base">
		<main
			class="mx-auto flex w-full max-w-[30rem] flex-1 flex-col px-6 pb-[max(1.5rem,env(safe-area-inset-bottom))] pt-[max(2.5rem,env(safe-area-inset-top))]"
		>
			<DoneCheck v-if="step === 'done'" />
			<Mark v-else class="size-14" :class="{ breathing: step === 'working' }" />
			<div class="mt-7" role="status">
				<h1 class="text-balance break-words text-[2.1rem] font-semibold leading-[1.1] tracking-tight text-ink-gray-9">{{ view.title }}</h1>
				<p v-if="view.text" class="mt-3 text-p-xl text-ink-gray-6">{{ view.text }}</p>
				<p v-if="view.more" class="mt-3 text-p-lg text-ink-gray-6">{{ view.more }}</p>
			</div>
			<div v-if="step !== 'working'" class="mt-auto grid gap-2 pt-8">
				<Button v-if="step === 'offline'" size="lg" variant="solid" class="min-h-[52px] w-full text-xl-medium" :label="__('Try again')" @click="finish()" />
				<Button
					size="lg"
					:variant="step === 'offline' ? 'ghost' : 'solid'"
					class="min-h-[52px] w-full text-xl-medium"
					:label="__('Continue')"
					@click="leave()"
				/>
			</div>
		</main>
	</div>
</template>

<script setup lang="ts">
import { Button } from "frappe-ui";
import { computed, ref } from "vue";
import { useRoute, useRouter } from "vue-router";

import { ApiError } from "@/data/api";
import { boot } from "@/data/boot";
import { finishConnect } from "@/data/churchSites";
import { __ } from "@/data/translate";
import DoneCheck from "@/parts/DoneCheck.vue";
import Mark from "@/parts/Mark.vue";

type Step = "working" | "done" | "denied" | "failed" | "offline";

const route = useRoute();
const router = useRouter();
const { code, state, error } = route.query;
const step = ref<Step>("working");
const problem = ref("");
const isForSite = ref(false);

const view = computed(() => {
	if (step.value === "working") return { title: __("Connecting…") };
	if (step.value === "denied") return { title: __("Not connected"), text: __("You did not allow the connection. Nothing changed.") };
	if (step.value !== "done") return { title: __("Not connected"), text: problem.value };
	return getDoneView();
});

// The code and the state leave the address bar and the history before anything else happens.
router.replace({ path: route.path });
if (typeof code === "string" && typeof state === "string") finish();
else if (error) step.value = "denied";
else router.replace("/");

async function finish(): Promise<void> {
	step.value = "working";
	try {
		isForSite.value = await finishConnect(String(code), String(state));
		step.value = "done";
	} catch (failure) {
		problem.value = failure instanceof ApiError ? failure.message : __("Something went wrong. Please try again.");
		step.value = failure instanceof ApiError && failure.isNetworkError ? "offline" : "failed";
	}
}

function getDoneView(): { title: string; text?: string; more?: string } {
	const people = boot.connections.people;
	const link = people.church_link;
	const title = link?.site_title ?? "";
	if (link?.status !== "Linked") {
		return {
			title: __("Thank you"),
			text: __("You are connected when the church office of {0} approves this site.", [title]),
			more: isForSite.value ? __("They have a notice in Churchit. You can look for the answer in Church connections, under your name.") : "",
		};
	}
	const text = isForSite.value ? __("Replies now go to the church after the first contact.") : "";
	const more = isForSite.value && !people.site_church ? __("One more step: choose the church of this site in Church connections, under your name.") : "";
	return { title: __("You are connected to {0}", [title]), text, more };
}

/** Start the app again: the church may have told a new age, and the lists depend on it. */
function leave(): void {
	window.location.assign("/evangelize");
}
</script>
