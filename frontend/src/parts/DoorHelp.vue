<template>
	<form class="grid gap-4" @submit.prevent="send()">
		<p class="text-2xl-semibold text-ink-gray-9">{{ __("Ask the church to help") }}</p>
		<TextInput v-model="firstName" size="lg" :label="__('First name')" :maxlength="40" />
		<div role="group" :aria-label="__('Are they 18 or older?')">
			<p class="text-base-medium text-ink-gray-8">{{ __("Are they 18 or older?") }}</p>
			<div class="mt-2 flex flex-wrap gap-2">
				<Chip :pressed="isAdult === true" @click="isAdult = true">{{ __("Yes") }}</Chip>
				<Chip :pressed="isAdult === false" @click="isAdult = false">{{ __("No") }}</Chip>
			</div>
		</div>
		<template v-if="isAdult">
			<div role="group" :aria-label="__('What would they like?')">
				<p class="text-base-medium text-ink-gray-8">{{ __("What would they like?") }}</p>
				<div class="mt-2 flex flex-wrap gap-2">
					<Chip v-for="want in WANTS" :key="want.key" :pressed="wants.includes(want.key)" @click="toggle(want.key)">{{ want.label }}</Chip>
				</div>
			</div>
			<TextInput v-model="contact" size="lg" :label="__('Phone or email')" :description="needsContact ? '' : __('Optional for prayer')" />
			<p v-if="isWrongContact" class="-mt-2 text-p-base text-ink-red-7" role="alert">{{ __("Please check the phone number or the email address.") }}</p>
			<p class="text-p-base text-ink-gray-6">{{ __("The follow-up team also gets this address: {0}", [getDoorAddress(door)]) }}</p>
		</template>
		<p v-else-if="isAdult === false" class="text-p-base text-ink-gray-6">
			{{ __("We keep only their first name and pray for them. Invite them with a parent.") }}
		</p>
		<Checkbox v-model="agreed" size="md" :label="__('They agreed that {0} may follow up', [church.name])" />
		<Button type="submit" size="lg" variant="solid" class="min-h-12 w-full text-lg-medium" :label="__('Send to the follow-up team')" :disabled="!isReady" :loading="isSending" />
	</form>
</template>

<script setup lang="ts">
import { Button, Checkbox, TextInput } from "frappe-ui";
import { computed, ref, watch } from "vue";

import { church } from "@/data/pages";
import { __ } from "@/data/translate";
import { type Door, askForDoorHelp, getDoorAddress } from "@/data/visits";
import { isContact } from "@/share";
import { showError, showSaved } from "@/ui";

import Chip from "./Chip.vue";

const props = defineProps<{ door: Door }>();
const emit = defineEmits<{ done: [] }>();

const WANTS = [
	{ key: "pray", label: __("Please pray for me") },
	{ key: "visit", label: __("Please visit me") },
	{ key: "question", label: __("I have a question") },
];

const firstName = ref("");
const isAdult = ref<boolean | null>(null);
const wants = ref<string[]>(["pray"]);
const contact = ref("");
const agreed = ref(false);
const isSending = ref(false);
/** True after Send with a contact that is no phone number and no email address, until the member changes it. */
const isWrongContact = ref(false);

const needsContact = computed(() => wants.value.some((want) => want !== "pray"));
const isReady = computed(() => {
	if (!firstName.value.trim() || isAdult.value === null || !agreed.value) return false;
	return !isAdult.value || (wants.value.length > 0 && (!needsContact.value || !!contact.value.trim()));
});

watch(contact, () => (isWrongContact.value = false));

function toggle(want: string): void {
	wants.value = wants.value.includes(want) ? wants.value.filter((item) => item !== want) : [...wants.value, want];
}

async function send(): Promise<void> {
	const reach = isAdult.value ? contact.value.trim() : "";
	isWrongContact.value = !!reach && !isContact(reach);
	if (!isReady.value || isWrongContact.value || isSending.value) return;
	const name = firstName.value.trim();
	isSending.value = true;
	try {
		const state = await askForDoorHelp(props.door, {
			first_name: name,
			is_adult: !!isAdult.value,
			wants: isAdult.value ? wants.value : ["pray"],
			contact: reach,
		});
		emit("done");
		showSaved(state, __("{0} is with the follow-up team", [name]));
	} catch (error) {
		showError(error);
	} finally {
		isSending.value = false;
	}
}
</script>
