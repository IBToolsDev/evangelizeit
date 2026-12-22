<template>
	<FormSheet :open="sheet.open === 'contact'" :title="reply ? __('You contacted {0}', [reply.first_name]) : ''" size="sm" @close="closeSheet()">
		<fieldset>
			<legend class="text-lg-medium text-ink-gray-7">{{ __("How did it go?") }}</legend>
			<div class="mt-2 flex flex-wrap gap-2">
				<Chip v-for="(label, key) in OUTCOMES" :key="key" :pressed="outcome === key" @click="choose(key)">{{ label }}</Chip>
			</div>
		</fieldset>
		<Textarea
			v-model="note"
			class="mt-5"
			size="lg"
			:rows="2"
			:maxlength="280"
			:label="__('What happened (optional)')"
			:placeholder="__('For example: coming to the Tuesday study')"
			:description="__('Your leaders see this.')"
		/>
		<template v-if="options.length">
			<p id="next-title" class="mt-5 text-lg-medium text-ink-gray-7">{{ __("What next?") }}</p>
			<div class="mt-2 grid gap-2" role="radiogroup" aria-labelledby="next-title">
				<button
					v-for="option in options"
					:key="option.key"
					role="radio"
					:aria-checked="next === option.key"
					class="flex min-h-14 w-full items-center gap-3.5 rounded-6 px-4 py-2 text-start"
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
		</template>
		<TextInput
			v-if="next === 'office'"
			v-model="lastName"
			class="mt-4"
			size="lg"
			:maxlength="100"
			:label="__('Last name, if you know it')"
			:description="__('It helps the church office find or add the person.')"
		/>
		<template #actions>
			<Button size="lg" variant="solid" class="min-h-12 w-full text-lg-medium" :label="__('Save')" :disabled="!next" :loading="isSaving" @click="save()" />
		</template>
	</FormSheet>
</template>

<script setup lang="ts">
import { Button, TextInput, Textarea } from "frappe-ui";
import { computed, ref, watch } from "vue";

import { addFriend } from "@/data/friends";
import { type NextAfterContact, OUTCOMES, type Outcome, markContacted } from "@/data/replies";
import { __ } from "@/data/translate";
import Chip from "@/parts/Chip.vue";
import FormSheet from "@/parts/FormSheet.vue";
import { closeSheet, sheet, showError, showSaved } from "@/ui";

interface Option {
	key: NextAfterContact;
	label: string;
	summary: string;
	icon: string;
}

const OFFICE: Option = {
	key: "office",
	label: __("Send to the church office"),
	summary: __("They add the person to the church records and plan the next steps"),
	icon: "lucide-church",
};
const MINE: Option = { key: "mine", label: __("Add to my list"), summary: __("First name only, private to you"), icon: "lucide-user-round-plus" };
const CLOSE: Option = { key: "close", label: __("Close"), summary: __("Nothing more for now"), icon: "lucide-circle-check" };

const reply = computed(() => sheet.reply);
const outcome = ref<Outcome | "">("");
const note = ref("");
const next = ref<NextAfterContact | "">("");
const lastName = ref("");
const isSaving = ref(false);

/** The church takes a friend after a talk, or after no answer. A reply that is on its way already goes no second time. */
const canSend = computed(() => Boolean(reply.value?.can_hand_over) && !["Queued", "Sent"].includes(reply.value!.hand_over));
const options = computed<Option[]>(() => {
	if (outcome.value !== "Reached" && outcome.value !== "No reply") return [];
	return [...(canSend.value ? [OFFICE] : []), MINE, CLOSE];
});

watch(
	() => sheet.open,
	(open) => {
		if (open !== "contact") return;
		outcome.value = "";
		note.value = "";
		next.value = "";
		lastName.value = reply.value?.last_name ?? "";
	},
);

function choose(chosen: Outcome): void {
	outcome.value = chosen;
	if (!options.value.length) next.value = "close";
	else next.value = canSend.value ? "office" : "";
}

async function save(): Promise<void> {
	const item = reply.value;
	if (!item || !outcome.value || !next.value) return;
	isSaving.value = true;
	try {
		const state = await markContacted(item, outcome.value, note.value.trim(), next.value, lastName.value.trim());
		closeSheet();
		if (next.value === "mine") await addFriend(item.first_name, __("Answered a page"), !item.is_adult);
		const message = next.value === "office" ? __("Saved. {0} is on the way to the church office.", [item.first_name]) : __("Saved. Thank you.");
		showSaved(state, message);
	} catch (error) {
		showError(error);
	} finally {
		isSaving.value = false;
	}
}
</script>
