<template>
	<FormSheet :open="sheet.open === 'edit'" :title="friend ? __('Change {0}', [friend.first_name]) : ''" size="sm" @close="closeSheet()">
		<div v-if="friend" class="grid gap-4">
			<TextInput v-model="firstName" size="lg" :label="__('Name')" :maxlength="40" />
			<p v-if="hint" class="-mt-2 text-p-base text-ink-red-7" role="alert">{{ hint }}</p>
			<TextInput v-model="howKnown" size="lg" :label="__('How you know them')" :maxlength="140" />
			<TextInput v-model="nextStep" size="lg" :label="__('Next step')" :placeholder="__('In your own words (optional)')" :maxlength="140" />
			<DatePicker v-if="nextStep.trim()" v-model="nextOn" size="lg" :label="__('On')" :min="today" />
			<Select v-model="verse" size="lg" :label="__('Verse to pray')" :options="verseOptions" />
			<Switch v-model="onPrayerList" class="min-h-11 justify-center" size="md" padded icon="lucide-heart" :label="__('On my daily prayer list')" />
		</div>
		<template #actions>
			<Button size="lg" variant="solid" class="min-h-12 w-full text-lg-medium" :label="__('Save')" :disabled="!firstName.trim() || Boolean(hint)" @click="save()" />
		</template>
	</FormSheet>
</template>

<script setup lang="ts">
import { Button, DatePicker, Select, Switch, TextInput } from "frappe-ui";
import { computed, ref, watch } from "vue";

import { NOT_A_FIRST_NAME, today, updateFriend } from "@/data/friends";
import { __ } from "@/data/translate";
import { VERSES } from "@/data/verses";
import FormSheet from "@/parts/FormSheet.vue";
import { closeSheet, sheet, showError, showSaved } from "@/ui";

const friend = computed(() => sheet.friend);
const firstName = ref("");
const howKnown = ref("");
const nextStep = ref("");
const nextOn = ref("");
const verse = ref(0);
const onPrayerList = ref(true);
const verseOptions = [{ label: __("Verse of the day"), value: 0 }, ...VERSES.map(([, reference], index) => ({ label: reference, value: index + 1 }))];
const hint = computed(() => (NOT_A_FIRST_NAME.test(firstName.value) ? __("Write only a first name, with no email address or number.") : ""));

watch(
	() => sheet.open,
	(open) => {
		if (open !== "edit" || !friend.value) return;
		firstName.value = friend.value.first_name;
		howKnown.value = friend.value.how_known;
		nextStep.value = friend.value.next_step ?? "";
		nextOn.value = friend.value.next_on ?? today.value;
		verse.value = friend.value.verse;
		onPrayerList.value = friend.value.on_prayer_list;
	},
);

async function save(): Promise<void> {
	const changing = friend.value;
	closeSheet();
	if (!changing) return;
	const step = nextStep.value.trim();
	try {
		const state = await updateFriend(changing, {
			first_name: firstName.value.trim(),
			how_known: howKnown.value.trim(),
			next_step: step || null,
			next_on: step ? nextOn.value || today.value : null,
			verse: Number(verse.value),
			on_prayer_list: onPrayerList.value,
		});
		showSaved(state);
	} catch (error) {
		showError(error);
	}
}
</script>
