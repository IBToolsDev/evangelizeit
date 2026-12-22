<template>
	<!-- Find a church website by its address, then leave the app to sign in there. For a leader or for a member. -->
	<FormSheet :open="sheet.open === 'churchsite'" :title="title" size="sm" @close="closeSheet()">
		<form id="church-site" class="grid gap-4" @submit.prevent="submit()">
			<p v-if="isForSite" class="text-p-base text-ink-gray-7">
				{{ __("Send replies to a church that uses Churchit on another website. The church office approves this site once.") }}
			</p>
			<TextInput
				v-model="address"
				size="lg"
				:label="isForSite ? __('Website of the church') : __('Website of your church')"
				placeholder="church.example.org"
				inputmode="url"
				autocapitalize="none"
				autocomplete="off"
				autocorrect="off"
				spellcheck="false"
				:maxlength="200"
				required
				@update:model-value="found = null"
			/>
			<div v-if="found" class="flex items-start gap-3.5 rounded-6 bg-surface-gray-1 p-4" role="status">
				<span class="lucide-church mt-0.5 size-5 shrink-0 text-ink-gray-7" aria-hidden="true" />
				<div class="min-w-0 flex-1">
					<p class="break-words text-lg-semibold text-ink-gray-9">{{ found.title }}</p>
					<p class="break-all text-p-base text-ink-gray-6">{{ found.host }}</p>
					<p class="mt-2 text-p-base text-ink-gray-7">
						{{
							found.accepts
								? __("You sign in on the website of the church. This app does not see your password.")
								: __("{0} does not take connections now.", [found.title])
						}}
					</p>
				</div>
			</div>
			<ErrorMessage :message="error" />
		</form>
		<template #actions>
			<Button
				type="submit"
				form="church-site"
				size="lg"
				variant="solid"
				class="min-h-12 w-full text-lg-medium"
				:label="found ? __('Connect') : __('Find')"
				:loading="isBusy"
				:disabled="found ? !found.accepts : !address.trim()"
			/>
		</template>
	</FormSheet>
</template>

<script setup lang="ts">
import { Button, ErrorMessage, TextInput } from "frappe-ui";
import { computed, ref, watch } from "vue";

import { ApiError } from "@/data/api";
import { type FoundChurchSite, findChurchSite, startConnect } from "@/data/churchSites";
import { __ } from "@/data/translate";
import FormSheet from "@/parts/FormSheet.vue";
import { closeSheet, sheet } from "@/ui";

const address = ref("");
const found = ref<FoundChurchSite | null>(null);
const error = ref("");
const isBusy = ref(false);
/** A leader connects the church of this site; a member only their own account. */
const isForSite = computed(() => sheet.kind === "site");
const title = computed(() => (isForSite.value ? __("Connect a church website") : __("Connect your church")));

watch(
	() => sheet.open,
	(open) => {
		if (open !== "churchsite") return;
		address.value = "";
		found.value = null;
		error.value = "";
	},
);

async function submit(): Promise<void> {
	isBusy.value = true;
	error.value = "";
	try {
		if (found.value) await startConnect(found.value.host, isForSite.value);
		else found.value = await findChurchSite(address.value.trim());
	} catch (failure) {
		error.value = failure instanceof ApiError ? failure.message : __("Something went wrong. Please try again.");
	} finally {
		isBusy.value = false;
	}
}
</script>
