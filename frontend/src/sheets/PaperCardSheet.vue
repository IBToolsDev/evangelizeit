<template>
	<FormSheet :open="sheet.open === 'papercard'" :title="__('Add a paper card')" @close="closeSheet()">
		<div class="grid gap-4">
			<p class="text-p-lg text-ink-gray-6">{{ __("Type what the friend wrote. The card then waits for a first contact like every other answer.") }}</p>
			<div class="grid gap-4 sm:grid-cols-2">
				<TextInput v-model="card.first_name" size="lg" :maxlength="40" :label="__('First name')" />
				<TextInput v-model="card.last_name" size="lg" :maxlength="100" :label="__('Last name (optional)')" />
			</div>
			<UnderAge v-model="card.is_minor" class="-my-3" />
			<Alert
				v-if="card.is_minor"
				theme="amber"
				:title="__('Talk with a parent or guardian first')"
				:description="__('The church can help at any age. It sees a notice that this person is under {0}.', [boot.member.adult_age])"
			/>
			<TextInput v-model="card.contact" size="lg" :maxlength="140" :label="__('Phone or email')" />
			<p v-if="isWrongContact" class="-mt-2 text-p-base text-ink-red-7" role="alert">{{ __("Please check the phone number or the email address.") }}</p>
			<fieldset>
				<legend class="text-base-medium text-ink-gray-8">{{ __("What did they ask for?") }}</legend>
				<div class="mt-2 flex flex-wrap gap-2">
					<Chip v-for="want in CHOICES" :key="want" :pressed="card.wants.includes(want)" @click="toggle(want)">{{ WANTS[want] }}</Chip>
				</div>
			</fieldset>
			<Textarea v-model="card.message" size="lg" :rows="2" :maxlength="500" :label="__('What they wrote (optional)')" />
			<Checkbox v-model="agreed" size="md" :label="__('The card says that the church may contact them')" />
		</div>
		<template #actions>
			<Button size="lg" variant="solid" class="min-h-12 w-full text-lg-medium" :label="__('Add')" :disabled="!canSave" :loading="isSaving" @click="save()" />
		</template>
	</FormSheet>
</template>

<script setup lang="ts">
import { Alert, Button, Checkbox, TextInput, Textarea } from "frappe-ui";
import { computed, reactive, ref, watch } from "vue";

import { boot } from "@/data/boot";
import { type PaperCard, WANTS, type Want, addPaperCard } from "@/data/replies";
import { __ } from "@/data/translate";
import Chip from "@/parts/Chip.vue";
import FormSheet from "@/parts/FormSheet.vue";
import UnderAge from "@/parts/UnderAge.vue";
import { isContact } from "@/share";
import { closeSheet, sheet, showError, showSaved } from "@/ui";

const CHOICES: Want[] = ["trusted", "question", "pray", "visit"];

const getEmpty = (): PaperCard => ({ first_name: "", last_name: "", contact: "", wants: [], message: "", is_minor: false });
const card = reactive<PaperCard>(getEmpty());
const agreed = ref(false);
const isSaving = ref(false);
const isWrongContact = computed(() => Boolean(card.contact.trim()) && !isContact(card.contact.trim()));
const canSave = computed(() => Boolean(card.first_name.trim()) && agreed.value && !isWrongContact.value);

watch(
	() => sheet.open,
	(open) => {
		if (open !== "papercard") return;
		Object.assign(card, getEmpty());
		agreed.value = false;
	},
);

function toggle(want: Want): void {
	card.wants = card.wants.includes(want) ? card.wants.filter((other) => other !== want) : [...card.wants, want];
}

async function save(): Promise<void> {
	isSaving.value = true;
	try {
		const state = await addPaperCard({ ...card, first_name: card.first_name.trim(), contact: card.contact.trim() });
		closeSheet();
		showSaved(state, __("Added to Follow-up"));
	} catch (error) {
		showError(error);
	} finally {
		isSaving.value = false;
	}
}
</script>
