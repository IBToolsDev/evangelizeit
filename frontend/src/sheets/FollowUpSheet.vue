<template>
	<FormSheet :open="sheet.open === 'followup'" :title="reply?.first_name" @close="closeSheet()">
		<template v-if="reply">
			<p class="text-2xl-semibold text-ink-gray-9">{{ reply.wants.map((want) => WANTS[want]).join(". ") }}</p>
			<blockquote v-if="reply.message" class="mt-2 border-s-2 border-outline-gray-3 ps-3 text-p-lg text-ink-gray-8">{{ reply.message }}</blockquote>
			<dl class="mt-4 grid grid-cols-[auto_1fr] gap-x-5 gap-y-2 text-lg">
				<dt class="text-ink-gray-6">{{ __("From") }}</dt>
				<dd class="text-ink-gray-8">{{ reply.source_label }}</dd>
				<dt class="text-ink-gray-6">{{ __("Answered") }}</dt>
				<dd class="text-ink-gray-8">{{ getAgoLabel(reply.creation) }}</dd>
				<template v-if="reply.contact">
					<dt class="text-ink-gray-6">{{ __("Reach") }}</dt>
					<dd class="break-all text-ink-gray-8">{{ reply.contact }}</dd>
				</template>
				<template v-if="reply.assigned_to">
					<dt class="text-ink-gray-6">{{ __("Assigned to") }}</dt>
					<dd class="text-ink-gray-8">{{ reply.assigned_to === boot.user.name ? __("You") : getFullName(reply.assigned_to) }}</dd>
				</template>
				<template v-if="reply.outcome">
					<dt class="text-ink-gray-6">{{ __("Result") }}</dt>
					<dd class="text-ink-gray-8">{{ reply.outcome }}</dd>
				</template>
				<template v-if="reply.status !== 'Contacted'">
					<dt class="text-ink-gray-6">{{ __("Delete link") }}</dt>
					<dd class="text-ink-gray-8">
						<span class="block">{{ __("Give it to {0} at the first contact.", [reply.first_name]) }}</span>
						<Button
							size="md"
							variant="subtle"
							class="mt-1.5 min-h-11 min-w-11 text-base-medium"
							icon-left="lucide-copy"
							:label="__('Copy the link')"
							@click="copyLink()"
						/>
					</dd>
				</template>
			</dl>
			<button class="mt-4 inline-flex min-h-11 items-center gap-2 text-lg text-ink-gray-7 hover:text-ink-gray-9" @click="withdraw()">
				<span class="lucide-undo-2 size-4" aria-hidden="true" />{{ __("{0} asked to withdraw", [reply.first_name]) }}
			</button>
			<div v-if="reply.status === 'Waiting'" class="mt-6">
				<Combobox
					v-model="helper"
					size="lg"
					:options="team"
					:label="__('Who will make the first contact?')"
					:placeholder="__('Choose a person')"
					open-on-focus
				/>
			</div>
		</template>
		<template v-if="reply && reply.status !== 'Contacted'" #actions>
			<Button
				v-if="reply.status === 'Waiting'"
				size="lg"
				variant="solid"
				class="min-h-12 w-full text-lg-medium"
				:label="__('Assign')"
				:disabled="!helper"
				@click="assign()"
			/>
			<div v-else class="grid gap-2 sm:grid-cols-2">
				<Button
					size="lg"
					variant="solid"
					class="min-h-12 w-full text-lg-medium"
					icon-left="lucide-check"
					:label="__('I made contact')"
					@click="openSheet('contact', { reply })"
				/>
				<Button size="lg" variant="subtle" class="min-h-12 w-full text-lg-medium" :label="__('I can\'t this week')" @click="giveBack()" />
			</div>
		</template>
	</FormSheet>
</template>

<script setup lang="ts">
import { Button, Combobox, toast } from "frappe-ui";
import { computed, ref, watch } from "vue";

import { boot } from "@/data/boot";
import { WANTS, assignReply, getFullName, getWithdrawLink, team, unassignReply, withdrawReply } from "@/data/replies";
import { __ } from "@/data/translate";
import { getAgoLabel } from "@/dates";
import FormSheet from "@/parts/FormSheet.vue";
import { closeSheet, openSheet, sheet, showError, showSaved } from "@/ui";

const reply = computed(() => sheet.reply);
const helper = ref("");

watch(
	() => sheet.open,
	(open) => open === "followup" && (helper.value = ""),
);

async function assign(): Promise<void> {
	const item = reply.value;
	const user = helper.value;
	closeSheet();
	if (!item) return;
	try {
		const state = await assignReply(item, user);
		const message = user === boot.user.name ? __("It is yours. It shows under Next.") : __("{0} has been told", [getFullName(user)]);
		showSaved(state, message, { label: __("Undo"), onClick: () => void unassignReply(item) });
	} catch (error) {
		showError(error);
	}
}

async function copyLink(): Promise<void> {
	if (!reply.value) return;
	try {
		await navigator.clipboard.writeText(getWithdrawLink(reply.value));
		toast.success(__("The delete link for {0} is copied", [reply.value.first_name]));
	} catch (error) {
		showError(error);
	}
}

async function withdraw(): Promise<void> {
	const item = reply.value;
	closeSheet();
	if (!item) return;
	try {
		await withdrawReply(item);
		toast.success(
			item.status === "Contacted"
				? __("Withdrawn. The church records that {0} withdrew.", [item.first_name])
				: __("Withdrawn. The details of {0} are blanked.", [item.first_name]),
		);
	} catch (error) {
		showError(error);
	}
}

async function giveBack(): Promise<void> {
	const item = reply.value;
	closeSheet();
	if (!item) return;
	try {
		showSaved(await unassignReply(item), __("Back with the team. Someone else will take it."));
	} catch (error) {
		showError(error);
	}
}
</script>
