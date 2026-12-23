<template>
	<FormSheet :open="sheet.open === 'followup'" :title="reply?.first_name" @close="closeSheet()">
		<template v-if="reply">
			<Alert
				v-if="!reply.is_adult"
				class="mb-4"
				theme="gray"
				:title="__('{0} is under {1}', [reply.first_name, reply.adult_age])"
				:description="__('It\'s a good idea to talk with a parent or guardian first.')"
			/>
			<p class="text-2xl-semibold text-ink-gray-9">{{ reply.wants.map((want) => WANTS[want]).join(". ") }}</p>
			<blockquote
				v-if="reply.message"
				class="mt-2 whitespace-pre-line border-s-2 border-outline-gray-3 ps-3 text-p-lg text-ink-gray-8 [overflow-wrap:anywhere]"
			>
				{{ reply.message }}
			</blockquote>
			<Alert
				v-if="reply.hand_over === 'Failed' && boot.is_leader"
				class="mt-4"
				theme="red"
				:title="__('Something went wrong on the way to the church')"
				:description="reply.hand_over_error"
			/>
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
				<template v-if="churchLine">
					<dt class="text-ink-gray-6">{{ __("Church") }}</dt>
					<dd class="text-ink-gray-8">{{ churchLine }}</dd>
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
		<template v-if="reply && (reply.status !== 'Contacted' || isStuck)" #actions>
			<div v-if="isStuck" class="button-pair">
				<Button
					v-if="reply.can_hand_over"
					size="lg"
					variant="solid"
					class="min-h-12 text-lg-medium"
					icon-left="lucide-refresh-cw"
					:label="__('Send it again')"
					:loading="isSaving"
					@click="save(() => retryHandOver(reply!), __('It goes to the church in a few minutes.'))"
				/>
				<Button size="lg" variant="subtle" class="min-h-12 text-lg-medium" :label="__('Keep it here')" @click="keep()" />
			</div>
			<Button
				v-else-if="isChoosing"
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
	keepHere,
	retryHandOver,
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
/** The hand-over failed after the first contact, so it waits until a leader sends it again or keeps it here. */
const isStuck = computed(() => boot.is_leader && reply.value?.status === "Contacted" && reply.value.hand_over === "Failed");
const contactLink = computed(() => {
	const contact = reply.value?.contact ?? "";
	return contact.includes("@") ? `mailto:${contact}` : `tel:${contact.replace(/[^\d+*#]/g, "")}`;
});
const result = computed(() => {
	const outcome = reply.value?.outcome;
	return [outcome && OUTCOMES[outcome], reply.value?.result_note].filter(Boolean).join(". ");
});
/** Where the reply is on its way to the church. */
const churchLine = computed(() => {
	if (!reply.value || reply.value.hand_over === "Not needed" || reply.value.hand_over === "Failed") return "";
	const church = reply.value.church_title || __("the church");
	if (reply.value.is_with_church) return __("With {0}", [church]);
	if (reply.value.hand_over === "Waiting") return __("Goes to {0} after the first contact", [church]);
	return reply.value.hand_over === "Queued" ? __("On its way to {0}", [church]) : __("Sent to {0}", [church]);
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

/** The app cannot tell whether the church has the reply all the same, so the words name both cases. */
function keep(): void {
	const item = reply.value!;
	dialog.confirm({
		title: __("Keep this reply here?"),
		message: __("Your team follows up, and the app does not send it again. If the church has it already, it stays there too."),
		confirmLabel: __("Keep it here"),
		onConfirm: () => save(() => keepHere(item), __("It stays with your team.")),
	});
}

function withdraw(): void {
	const item = reply.value!;
	dialog.danger({
		title: __("Withdraw the answer of {0}?", [item.first_name]),
		message: __("Their details are deleted here, and nobody can bring them back."),
		confirmLabel: __("Withdraw it"),
		onConfirm: async () => {
			try {
				const isAtChurch = await withdrawReply(item);
				closeSheet();
				toast.success(isAtChurch ? __("Deleted here, and the church is asked to delete it too.") : __("Withdrawn. The details are deleted."));
			} catch (error) {
				showError(error);
			}
		},
	});
}
</script>
