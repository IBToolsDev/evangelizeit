<template>
	<FormSheet :open="sheet.open === 'edit'" :title="friend ? __('Change {0}', [friend.first_name]) : ''" size="sm" @close="closeSheet()">
		<div v-if="friend" class="grid gap-4">
			<TextInput v-model="firstName" size="lg" :label="__('Name')" :maxlength="40" />
			<TextInput v-model="howKnown" size="lg" :label="__('How you know them')" />
			<Select v-model="verse" size="lg" :label="__('Verse to pray')" :options="verseOptions" />
			<Switch v-model="onPrayerList" class="min-h-11 justify-center" size="md" padded icon="lucide-heart" :label="__('On my daily prayer list')" />
		</div>
		<template #actions>
			<Button size="lg" variant="solid" class="min-h-12 w-full text-lg-medium" :label="__('Save')" :disabled="!firstName.trim()" @click="save()" />
		</template>
	</FormSheet>
</template>

<script setup lang="ts">
import { Button, Select, Switch, TextInput } from "frappe-ui";
import { computed, ref, watch } from "vue";

import { VERSES, updateFriend } from "@/data/friends";
import { __ } from "@/data/translate";
import FormSheet from "@/parts/FormSheet.vue";
import { closeSheet, sheet, showError, showSaved } from "@/ui";

const friend = computed(() => sheet.friend);
const firstName = ref("");
const howKnown = ref("");
const verse = ref(0);
const onPrayerList = ref(true);
const verseOptions = VERSES.map(([, reference], index) => ({ label: reference, value: index }));

watch(
	() => sheet.open,
	(open) => {
		if (open !== "edit" || !friend.value) return;
		firstName.value = friend.value.first_name;
		howKnown.value = friend.value.how_known;
		verse.value = friend.value.verse;
		onPrayerList.value = friend.value.on_prayer_list;
	},
);

async function save(): Promise<void> {
	const changing = friend.value;
	closeSheet();
	if (!changing) return;
	try {
		const state = await updateFriend(changing, {
			first_name: firstName.value.trim(),
			how_known: howKnown.value.trim(),
			verse: Number(verse.value),
			on_prayer_list: onPrayerList.value,
		});
		showSaved(state);
	} catch (error) {
		showError(error);
	}
}
</script>
