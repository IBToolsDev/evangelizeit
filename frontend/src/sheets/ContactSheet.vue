<template>
	<FormSheet :open="sheet.open === 'contact'" :title="reply ? __('You contacted {0}', [reply.first_name]) : ''" size="sm" @close="closeSheet()">
		<Textarea
			v-model="outcome"
			size="lg"
			:rows="2"
			:maxlength="280"
			:label="__('What happened')"
			:placeholder="__('For example: coming to the Tuesday study')"
		/>
		<p class="mt-5 text-lg-medium text-ink-gray-7">{{ __("What next?") }}</p>
		<div class="mt-2 grid gap-2" role="radiogroup" :aria-label="__('What next')">
			<button
				v-for="option in OPTIONS"
				:key="option.key"
				role="radio"
				:aria-checked="next === option.key"
				class="flex min-h-14 w-full items-center gap-3.5 rounded-6 px-4 text-start"
				:class="next === option.key ? 'bg-accent-wash ring-2 ring-accent' : 'bg-surface-gray-2'"
				@click="next = option.key"
			>
				<span :class="option.icon" class="size-5 shrink-0 text-ink-gray-8" aria-hidden="true" />
				<span class="min-w-0 flex-1">
					<span class="block text-lg-medium text-ink-gray-9">{{ option.label }}</span>
					<span class="block text-base text-ink-gray-6">{{ option.summary }}</span>
				</span>
			</button>
		</div>
		<TextInput
			v-if="next === 'office'"
			v-model="lastName"
			class="mt-4"
			size="lg"
			:label="__('Last name, if you know it')"
			:description="__('The church office needs it to add the person.')"
		/>
		<template #actions>
			<Button size="lg" variant="solid" class="min-h-12 w-full text-lg-medium" :label="__('Save')" :disabled="!next" @click="save()" />
		</template>
	</FormSheet>
</template>

<script setup lang="ts">
import { Button, TextInput, Textarea } from "frappe-ui";
import { computed, ref, watch } from "vue";

import { type NextAfterContact, markContacted } from "@/data/replies";
import { __ } from "@/data/translate";
import FormSheet from "@/parts/FormSheet.vue";
import { closeSheet, sheet, showError, showSaved } from "@/ui";

const OPTIONS: { key: NextAfterContact; label: string; summary: string; icon: string }[] = [
	{
		key: "office",
		label: __("Send to the church office"),
		summary: __("They add the person to the church records and plan the next steps"),
		icon: "lucide-church",
	},
	{ key: "mine", label: __("Add to my list"), summary: __("First name only, private to you"), icon: "lucide-user-round-plus" },
	{ key: "close", label: __("Close"), summary: __("Nothing more for now"), icon: "lucide-circle-check" },
];

const reply = computed(() => sheet.reply);
const outcome = ref("");
const next = ref<NextAfterContact | "">("");
const lastName = ref("");

watch(
	() => sheet.open,
	(open) => {
		if (open !== "contact") return;
		outcome.value = "";
		next.value = "";
		lastName.value = "";
	},
);

async function save(): Promise<void> {
	const item = reply.value;
	const chosen = next.value;
	closeSheet();
	if (!item || !chosen) return;
	try {
		const state = await markContacted(item, outcome.value.trim(), chosen, lastName.value.trim());
		const message =
			chosen === "office" ? __("Marked as contacted. {0} is with the church office.", [item.first_name]) : __("Marked as contacted.");
		showSaved(state, message);
	} catch (error) {
		showError(error);
	}
}
</script>
