<template>
	<FormSheet :open="sheet.open === 'help'" :title="__('Ask the church to help')" @close="closeSheet()">
		<template v-if="friend">
			<div class="grid gap-2" role="radiogroup" :aria-label="__('How')">
				<button
					v-for="option in options"
					:key="option.key"
					role="radio"
					:aria-checked="way === option.key"
					class="flex w-full items-start gap-3.5 rounded-7 p-4 text-start"
					:class="way === option.key ? 'bg-accent-wash ring-2 ring-accent' : 'bg-surface-gray-2'"
					@click="way = option.key"
				>
					<span
						class="mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full border-2"
						:class="way === option.key ? 'border-accent' : 'border-outline-gray-4'"
					>
						<span v-if="way === option.key" class="size-2.5 rounded-full bg-accent" />
					</span>
					<span class="min-w-0 flex-1">
						<span class="flex flex-wrap items-center gap-2">
							<span class="text-xl-medium text-ink-gray-9">{{ option.label }}</span>
							<Badge v-if="option.isBest" theme="green" size="md" :label="__('Best')" />
						</span>
						<span class="mt-1 block text-p-lg text-ink-gray-7">{{ option.text }}</span>
					</span>
				</button>
			</div>

			<template v-if="way === 'told'">
				<div class="mt-5 grid gap-4">
					<TextInput v-model="reach" size="lg" :label="__('How can they reach {0}?', [friend.first_name])" :placeholder="__('Phone or email')" />
					<p v-if="isWrongContact" class="-mt-2 text-p-base text-ink-red-7" role="alert">{{ __("Please check the phone number or the email address.") }}</p>
					<div>
						<p class="text-base-medium text-ink-gray-8">{{ __("Is {0} 18 or older?", [friend.first_name]) }}</p>
						<div class="mt-2 flex flex-wrap gap-2">
							<Chip v-for="answer in AGES" :key="answer.key" :pressed="age === answer.key" @click="age = answer.key">{{ answer.label }}</Chip>
						</div>
					</div>
					<Alert
						v-if="age && age !== 'yes'"
						theme="amber"
						:title="__('The church cannot take this')"
						:description="
							__('{0} does not take contact details for anyone under 18 from this app. Invite {1} to church with a parent.', [church.name, friend.first_name])
						"
					/>
					<Textarea
						v-model="note"
						size="lg"
						:rows="2"
						:maxlength="280"
						:label="__('Note for the team (optional)')"
						:placeholder="__('For example: best after six')"
					/>
					<Checkbox v-model="agreed" size="md" :label="__('{0} agreed that {1} may contact them', [friend.first_name, church.name])" />
				</div>
				<div class="mt-5 rounded-6 border border-outline-gray-2 px-4 py-3">
					<p class="text-base-medium text-ink-gray-7">{{ __("What the follow-up team gets") }}</p>
					<dl class="mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-lg">
						<dt class="text-ink-gray-6">{{ __("First name") }}</dt>
						<dd class="text-ink-gray-9">
							{{ friend.first_name }} <span class="text-ink-gray-6">{{ __("(always sent)") }}</span>
						</dd>
						<dt class="text-ink-gray-6">{{ __("Reach") }}</dt>
						<dd class="break-all text-ink-gray-9">{{ reach || __("Not given yet") }}</dd>
						<dt class="text-ink-gray-6">{{ __("Note") }}</dt>
						<dd class="text-ink-gray-9">{{ note || __("None") }}</dd>
						<dt class="text-ink-gray-6">{{ __("Consent") }}</dt>
						<dd class="text-ink-gray-9">{{ __("Told you in person, {0}", [formatDate(today, "dayMonth")]) }}</dd>
					</dl>
					<p class="mt-2 text-base text-ink-gray-6">{{ __("Your list and your notes stay with you.") }}</p>
				</div>
			</template>
		</template>
		<template #actions>
			<div v-if="way === 'link'" class="grid gap-2 sm:grid-cols-2">
				<Button size="lg" variant="solid" class="min-h-12 w-full text-lg-medium" icon-left="lucide-send" :label="__('Send with my phone')" @click="sendConsentLink()" />
				<Button
					size="lg"
					variant="outline"
					class="min-h-12 w-full text-lg-medium"
					icon-left="lucide-qr-code"
					:label="__('Show QR code')"
					@click="openSheet('qr', { friend, kind: 'yes' })"
				/>
			</div>
			<Button
				v-else
				size="lg"
				variant="solid"
				class="min-h-12 w-full text-lg-medium"
				:label="__('Send to the follow-up team')"
				:disabled="!reach.trim() || age !== 'yes' || !agreed"
				:loading="isSending"
				@click="sendTold()"
			/>
		</template>
	</FormSheet>
</template>

<script setup lang="ts">
import { Alert, Badge, Button, Checkbox, TextInput, Textarea } from "frappe-ui";
import { computed, ref, watch } from "vue";

import { setHelpStatus, today } from "@/data/friends";
import { church } from "@/data/pages";
import { askChurchToHelp, getConsentLink } from "@/data/replies";
import { __ } from "@/data/translate";
import { formatDate } from "@/dates";
import Chip from "@/parts/Chip.vue";
import FormSheet from "@/parts/FormSheet.vue";
import { isContact, sendLink } from "@/share";
import { closeSheet, openSheet, sheet, showError, showSaved } from "@/ui";

const AGES = [
	{ key: "yes", label: __("Yes") },
	{ key: "no", label: __("No") },
	{ key: "not-sure", label: __("Not sure") },
];
const friend = computed(() => sheet.friend);
const way = ref<"link" | "told">("link");
const reach = ref("");
const age = ref("");
const note = ref("");
const agreed = ref(false);
const isSending = ref(false);
/** True after Send with a contact that is no phone number and no email address, until the member changes it. */
const isWrongContact = ref(false);

const options = computed(() => {
	const firstName = friend.value?.first_name ?? "";
	return [
		{
			key: "link" as const,
			isBest: true,
			label: __("Send {0} a link to say yes", [firstName]),
			text: __("{0} opens a short page from {1}, chooses how they may get in touch, and says yes. Until then the church sees nothing.", [
				firstName,
				church.name,
			]),
		},
		{
			key: "told" as const,
			isBest: false,
			label: __("{0} said yes to me in person", [firstName]),
			text: __("You type how to reach them. The church records that they told you."),
		},
	];
});

watch(reach, () => (isWrongContact.value = false));
watch(
	() => sheet.open,
	(open) => {
		if (open !== "help") return;
		way.value = "link";
		reach.value = "";
		age.value = "";
		note.value = "";
		agreed.value = false;
	},
);

async function sendConsentLink(): Promise<void> {
	const asking = friend.value;
	closeSheet();
	if (!asking) return;
	const result = await sendLink(church.name, getConsentLink(asking));
	if (result === "cancelled") return;
	if (result === "failed") return openSheet("qr", { friend: asking, kind: "yes" });
	const day = formatDate(today.value, "dayMonth");
	try {
		await setHelpStatus(asking, __("You sent {0} the link on {1}. The church sees a name only after {0} says yes.", [asking.first_name, day]));
	} catch (error) {
		showError(error);
	}
}

async function sendTold(): Promise<void> {
	const asking = friend.value;
	isWrongContact.value = !isContact(reach.value.trim());
	if (!asking || isWrongContact.value || isSending.value) return;
	const day = formatDate(today.value, "dayMonth");
	const status = __("Sent on {0}. Someone from the follow-up team will contact {1}.", [day, asking.first_name]);
	isSending.value = true;
	try {
		const reply = await askChurchToHelp(asking, reach.value.trim(), note.value.trim());
		closeSheet();
		await setHelpStatus(asking, status, reply.name);
		showSaved(reply.state, __("{0} is with the follow-up team", [asking.first_name]));
	} catch (error) {
		showError(error);
	} finally {
		isSending.value = false;
	}
}
</script>
