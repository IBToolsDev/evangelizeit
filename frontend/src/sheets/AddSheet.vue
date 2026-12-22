<template>
	<FormSheet :open="sheet.open === 'add'" :title="__('Add someone')" size="sm" @close="closeSheet()">
		<TextInput v-model="name" size="lg" :label="__('First name')" :placeholder="__('A first name is enough')" :maxlength="40" autofocus />
		<p v-if="hint" class="mt-2 text-p-base text-ink-red-7" role="alert">{{ hint }}</p>
		<p class="mt-5 text-lg-medium text-ink-gray-7">{{ __("How do you know them?") }}</p>
		<div class="mt-2 flex flex-wrap gap-2">
			<Chip v-for="relation in RELATIONS" :key="relation.key" :pressed="howKnown === relation.key" @click="howKnown = relation.key">{{ relation.label }}</Chip>
		</div>
		<template v-if="askFriendAge">
			<p class="mt-5 text-lg-medium text-ink-gray-7">{{ __("Is your friend under 18?") }}</p>
			<div class="mt-2 flex flex-wrap gap-2">
				<Chip :pressed="isMinor === true" @click="isMinor = true">{{ __("Under 18") }}</Chip>
				<Chip :pressed="isMinor === false" @click="isMinor = false">{{ __("18 or older") }}</Chip>
			</div>
			<Alert
				v-if="isMinor"
				class="mt-3"
				theme="gray"
				icon="lucide-smartphone"
				:title="__('Kept on this phone only')"
				:description="__('You can pray and keep notes. Share links and church help are off for anyone under 18.')"
			/>
		</template>
		<p class="mt-5 flex items-start gap-2.5 text-p-base text-ink-gray-6">
			<span :class="isMinorMember ? 'lucide-smartphone' : 'lucide-lock'" class="mt-0.5 size-4 shrink-0" aria-hidden="true" />{{
				isMinorMember ? __("Under 18, your list stays on this phone only.") : __("Your list is private. You can remove anyone at any time.")
			}}
		</p>
		<template #actions>
			<Button size="lg" variant="solid" class="min-h-12 w-full text-lg-medium" :label="__('Add to my list')" :disabled="!canAdd" @click="add()" />
		</template>
	</FormSheet>
</template>

<script setup lang="ts">
import { Alert, Button, TextInput } from "frappe-ui";
import { computed, ref, watch } from "vue";
import { useRouter } from "vue-router";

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
const router = useRouter();
const name = ref("");
const howKnown = ref("");
const isMinor = ref<boolean | null>(null);
/** Family and school friends may be children. A member under 18 keeps everyone on the phone anyway. */
const askFriendAge = computed(() => !isMinorMember.value && ["Family", "School"].includes(howKnown.value));
const hint = computed(() => (NOT_A_FIRST_NAME.test(name.value) ? __("Write only a first name, with no email address or number.") : ""));
const canAdd = computed(() => name.value.trim() && !hint.value && (!askFriendAge.value || isMinor.value !== null));

watch(
	() => sheet.open,
	(open) => {
		if (open !== "add") return;
		// The age decides where the list is kept, so the Start screen asks it first.
		if (boot.member.age === null) {
			closeSheet();
			router.push("/start");
			return;
		}
		name.value = sheet.friend?.first_name ?? "";
		howKnown.value = "";
		isMinor.value = null;
	},
);

async function add(): Promise<void> {
	const firstName = name.value.trim();
	const isUnder18 = askFriendAge.value && isMinor.value === true;
	const label = RELATIONS.find((relation) => relation.key === howKnown.value)?.label ?? "";
	closeSheet();
	try {
		const { state } = await addFriend(firstName, label, isUnder18);
		showSaved(state, isUnder18 ? __("{0} is on this phone only", [firstName]) : __("{0} is on your private list.", [firstName]));
	} catch (error) {
		showError(error);
	}
}
</script>
