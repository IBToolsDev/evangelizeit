<template>
	<FormSheet :open="sheet.open === 'add'" :title="__('Add someone')" size="sm" @close="closeSheet()">
		<TextInput v-model="name" size="lg" :label="__('First name')" :placeholder="__('A first name is enough')" :maxlength="40" autofocus />
		<p v-if="hint" class="mt-2 text-p-base text-ink-red-7" role="alert">{{ hint }}</p>
		<p class="mt-5 text-lg-medium text-ink-gray-7">{{ __("How do you know them?") }}</p>
		<div class="mt-2 flex flex-wrap gap-2">
			<Chip v-for="relation in RELATIONS" :key="relation.key" :pressed="howKnown === relation.key" @click="howKnown = relation.key">{{ relation.label }}</Chip>
		</div>
		<p class="mt-5 flex items-start gap-2.5 text-p-base text-ink-gray-6">
			<span :class="isMinorMember ? 'lucide-smartphone' : 'lucide-lock'" class="mt-0.5 size-4 shrink-0" aria-hidden="true" />{{
				isMinorMember
					? __("Under {0}, your list stays on this phone only.", [boot.member.adult_age])
					: __("Your list is private. You can remove anyone at any time.")
			}}
		</p>
		<template #actions>
			<Button size="lg" variant="solid" class="min-h-12 w-full text-lg-medium" :label="__('Add to my list')" :disabled="!canAdd" @click="add()" />
		</template>
	</FormSheet>
</template>

<script setup lang="ts">
import { Button, TextInput } from "frappe-ui";
import { computed, ref, watch } from "vue";

import { boot } from "@/data/boot";
import { NOT_A_FIRST_NAME, addFriend, isMinorMember } from "@/data/friends";
import { __ } from "@/data/translate";
import Chip from "@/parts/Chip.vue";
import FormSheet from "@/parts/FormSheet.vue";
import { closeSheet, sheet, showError, showSaved } from "@/ui";

const RELATIONS = [
	{ key: "Family", label: __("Family") },
	{ key: "Friend", label: __("Friend") },
	{ key: "Neighbor", label: __("Neighbor") },
	{ key: "Work", label: __("Work") },
	{ key: "School", label: __("School") },
];
const name = ref("");
const howKnown = ref("");
const hint = computed(() => (NOT_A_FIRST_NAME.test(name.value) ? __("Write only a first name, with no email address or number.") : ""));
const canAdd = computed(() => name.value.trim() && !hint.value);

watch(
	() => sheet.open,
	(open) => {
		if (open !== "add") return;
		name.value = sheet.friend?.first_name ?? "";
		howKnown.value = "";
	},
);

async function add(): Promise<void> {
	const firstName = name.value.trim();
	const label = RELATIONS.find((relation) => relation.key === howKnown.value)?.label ?? "";
	closeSheet();
	try {
		const { state } = await addFriend(firstName, label);
		showSaved(state, __("{0} is on your private list.", [firstName]));
	} catch (error) {
		showError(error);
	}
}
</script>
