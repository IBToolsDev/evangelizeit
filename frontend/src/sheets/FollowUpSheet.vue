<template>
	<FormSheet :open="sheet.open === 'followup'" :title="reply?.first_name" @close="closeSheet()">
		<template v-if="reply">
			<Alert
				v-if="!reply.is_adult"
				class="mb-4"
				theme="gray"
				:title="__('{0} is under {1}', [reply.first_name, boot.adult_age])"
				:description="__('It\'s a good idea to talk with a parent or guardian first.')"
			/>
			<p class="text-2xl-semibold text-ink-gray-9">{{ reply.wants.map((want) => WANTS[want]).join(". ") }}</p>
			<blockquote
				v-if="reply.message"
				class="mt-2 whitespace-pre-line border-s-2 border-outline-gray-3 ps-3 text-p-lg text-ink-gray-8 [overflow-wrap:anywhere]"
			>
				{{ reply.message }}
			</blockquote>
			<dl class="mt-4 grid grid-cols-[auto_minmax(0,1fr)] gap-x-5 gap-y-2 text-lg">
				<dt class="text-ink-gray-6">{{ __("From") }}</dt>
				<dd class="text-ink-gray-8 [overflow-wrap:anywhere]">{{ reply.source_label }}</dd>
				<dt class="text-ink-gray-6">{{ __("Answered") }}</dt>
				<dd class="text-ink-gray-8">{{ getAgoLabel(reply.creation) }}</dd>
				<template v-if="reply.contact">
					<dt class="flex min-h-11 items-center text-ink-gray-6">{{ __("Reach") }}</dt>
					<dd class="min-w-0">
						<a :href="contactLink" class="inline-flex min-h-11 items-center break-all text-accent-ink underline underline-offset-4">{{ reply.contact }}</a>
					</dd>
				</template>
				<template v-if="reply.address">
					<dt class="text-ink-gray-6">{{ __("Address") }}</dt>
					<dd class="text-ink-gray-8 [overflow-wrap:anywhere]">{{ reply.address }}</dd>
				</template>
				<template v-if="reply.assigned_to">
					<dt class="text-ink-gray-6">{{ reply.status === "Contacted" ? __("Contacted by") : __("Assigned to") }}</dt>
					<dd class="text-ink-gray-8">{{ isMine ? __("You") : reply.assigned_name }}</dd>
				</template>
				<template v-if="result">
					<dt class="text-ink-gray-6">{{ __("Result") }}</dt>
					<dd class="text-ink-gray-8 [overflow-wrap:anywhere]">{{ result }}</dd>
				</template>
				<template v-if="reply.status !== 'Contacted'">
					<dt class="text-ink-gray-6">{{ __("Delete link") }}</dt>
					<dd class="text-ink-gray-8">
						<span class="block">{{ __("Give it to {0} at the first contact.", [reply.first_name]) }}</span>
						<span v-if="isLinkShown" class="mt-1 block select-all break-all text-base text-ink-gray-7">{{ getWithdrawLink(reply) }}</span>
						<Button
							v-else
							size="md"
							variant="subtle"
							class="mt-1.5 min-h-11 min-w-11 text-base-medium"
							icon-left="lucide-copy"
							:label="__('Copy the link')"
							@click="copyWithdrawLink()"
						/>
					</dd>
				</template>
			</dl>
			<button class="mt-4 inline-flex min-h-11 items-center gap-2 text-start text-lg text-ink-gray-7 hover:text-ink-gray-9" @click="withdraw()">
				<span class="lucide-undo-2 size-4 shrink-0" aria-hidden="true" />{{ __("{0} asked to withdraw", [reply.first_name]) }}
			</button>
			<div v-if="isChoosing" class="mt-6">
				<Combobox
					v-model="helper"
					size="lg"
					:options="team"
					:label="__('Who will make the first contact?')"
					:placeholder="__('Choose a person')"
					open-on-focus
				/>
				<p v-if="!boot.settings.document_sharing" class="mt-2 text-p-base text-ink-gray-6">
					{{ __("Only leaders can be assigned while document sharing is off.") }}
				</p>
			</div>
		</template>
		<template v-if="reply && reply.status !== 'Contacted'" #actions>
			<Button
				v-if="isChoosing"
				size="lg"
				variant="solid"
				class="min-h-12 w-full text-lg-medium"
				:label="__('Assign')"
				:disabled="!helper"
				:loading="isSaving"
				@click="assign()"
			/>
			<div v-else class="button-pair">
				<Button
					size="lg"
					variant="solid"
					class="min-h-12 text-lg-medium"
					icon-left="lucide-check"
					:label="__('I made contact')"
					@click="openSheet('contact', { reply })"
				/>
				<Button
					v-if="isMine"
					size="lg"
					variant="subtle"
					class="min-h-12 text-lg-medium"
					:label="__('I can\'t this week')"
					:loading="isSaving"
					@click="save(() => unassignReply(reply!), __('Back with the team. Someone else will take it.'))"
				/>
				<Button v-else size="lg" variant="subtle" class="min-h-12 text-lg-medium" :label="__('Give it to someone else')" @click="isReassigning = true" />
			</div>
		</template>
	</FormSheet>
</template>

<script setup lang="ts">
import { Alert, Button, Combobox, dialog, toast } from "frappe-ui";
import { computed, ref, watch } from "vue";

import { boot } from "@/data/boot";
import type { SaveState } from "@/data/outbox";
import {
	OUTCOMES,
	WANTS,
	assignReply,
	getReply,
	getWithdrawLink,
	team,
	unassignReply,
	withdrawReply,
} from "@/data/replies";
import { __ } from "@/data/translate";
import { getAgoLabel } from "@/dates";
import FormSheet from "@/parts/FormSheet.vue";
import { copyLink } from "@/share";
import { closeSheet, openSheet, sheet, showError, showSaved } from "@/ui";

/** The reply as it is now: the one that opened the sheet, with what happened since. */
const reply = computed(() => sheet.reply && (getReply(sheet.reply.name) ?? sheet.reply));
const helper = ref("");
const isReassigning = ref(false);
const isLinkShown = ref(false);
const isSaving = ref(false);

const isMine = computed(() => reply.value?.assigned_to === boot.user.key);
const isChoosing = computed(() => reply.value?.status === "Waiting" || isReassigning.value);
const contactLink = computed(() => {
	const contact = reply.value?.contact ?? "";
	return contact.includes("@") ? `mailto:${contact}` : `tel:${contact.replace(/[^\d+*#]/g, "")}`;
});
const result = computed(() => {
	const outcome = reply.value?.outcome;
	return [outcome && OUTCOMES[outcome], reply.value?.result_note].filter(Boolean).join(". ");
});
watch(
	() => sheet.open,
	(open) => {
		if (open !== "followup") return;
		helper.value = "";
		isReassigning.value = false;
		isLinkShown.value = false;
	},
);

/** Run a change and close the sheet. When the server refuses it, the sheet stays open. */
async function save(task: () => Promise<SaveState>, message: string, undo?: () => Promise<SaveState>): Promise<void> {
	isSaving.value = true;
	try {
		const state = await task();
		closeSheet();
		showSaved(state, message, undo && { label: __("Undo"), onClick: () => void undo().catch(showError) });
	} catch (error) {
		showError(error);
	} finally {
		isSaving.value = false;
	}
}

function assign(): Promise<void> {
	const item = reply.value!;
	const user = helper.value;
	const name = team.value.find((member) => member.value === user)!.label;
	const message = user === boot.user.key ? __("It is yours. It shows under Next.") : __("{0} gets an email about it within the hour", [name]);
	const before = item.assigned_to;
	const undo = () => (before ? assignReply(item, before) : unassignReply(item));
	return save(() => assignReply(item, user), message, undo);
}

async function copyWithdrawLink(): Promise<void> {
	isLinkShown.value = !(await copyLink(getWithdrawLink(reply.value!)));
}

function withdraw(): void {
	const item = reply.value!;
	dialog.danger({
		title: __("Withdraw the answer of {0}?", [item.first_name]),
		message: __("Their details are deleted, and nobody can bring them back."),
		confirmLabel: __("Withdraw it"),
		onConfirm: async () => {
			try {
				await withdrawReply(item);
				closeSheet();
				toast.success(__("Withdrawn. The details are deleted."));
			} catch (error) {
				showError(error);
			}
		},
	});
}
</script>
