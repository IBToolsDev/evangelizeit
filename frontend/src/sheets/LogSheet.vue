<template>
	<!-- Log: what happened, maybe with whom, maybe what next. Save is on as soon as "what" is chosen. -->
	<FormSheet :open="sheet.open === 'log'" :title="__('What happened?')" @close="closeSheet()">
		<div class="grid grid-cols-3 gap-2">
			<button
				v-for="kind in KINDS"
				:key="kind"
				class="flex min-h-[84px] flex-col items-center gap-2 rounded-6 px-1 pt-3.5 text-center text-lg-medium leading-tight"
				:class="what === kind ? 'bg-surface-gray-10 text-ink-base' : 'bg-surface-gray-2 text-ink-gray-8'"
				:aria-pressed="what === kind"
				@click="what = kind"
			>
				<span :class="LOG_KINDS[kind].icon" class="size-6" aria-hidden="true" />{{ LOG_KINDS[kind].label }}
			</button>
		</div>

		<div v-if="what === 'Gave a tract'" class="mt-5">
			<h3 class="text-lg-medium text-ink-gray-7">{{ __("Which tract?") }}</h3>
			<div class="snap-row -mx-5 mt-2 flex gap-2.5 px-5 lg:mx-0 lg:px-0" style="scroll-padding-inline: 1.25rem">
				<button
					v-for="item in tracts"
					:key="item.name"
					class="flex w-[7.5rem] shrink-0 flex-col gap-1.5 rounded-5 p-1.5 text-start"
					:class="tract === item.name ? 'bg-surface-gray-2 ring-2 ring-outline-gray-5' : ''"
					:aria-pressed="tract === item.name"
					@click="tract = item.name"
				>
					<span class="block h-20 overflow-hidden rounded-3"><Cover :kind="item.cover" /></span>
					<span class="text-base-medium leading-snug text-ink-gray-8">{{ item.title }}</span>
				</button>
			</div>
		</div>

		<h3 class="mt-6 text-lg-medium text-ink-gray-7">
			{{ __("With") }} <span class="font-normal text-ink-gray-6">{{ __("(optional)") }}</span>
		</h3>
		<div class="mt-2 flex flex-wrap gap-2">
			<Chip v-for="friend in recent" :key="friend.name" :pressed="who === friend.name" class="ps-1.5" @click="who = who === friend.name ? '' : friend.name">
				<Face :name="friend.first_name" :tone="friend.tone" :size="32" />{{ friend.first_name }}
			</Chip>
			<Chip :pressed="isSearching" @click="toggleSearch()">
				<span class="lucide-search size-5" aria-hidden="true" />{{ __("Someone else") }}
			</Chip>
		</div>
		<div v-if="isSearching" ref="search" class="mt-3">
			<Combobox
				v-model="who"
				v-model:query="query"
				class="w-full"
				size="lg"
				:options="options"
				:placeholder="__('Type a first name')"
				open-on-focus
				:aria-label="__('Find or add a person')"
				@update:model-value="(value) => pickOther(String(value ?? ''))"
			/>
		</div>

		<Textarea
			v-model="note"
			class="mt-5"
			size="lg"
			:rows="2"
			:maxlength="140"
			:placeholder="__('What you did or plan to do (optional)')"
			:aria-label="__('Note')"
		/>

		<h3 class="mt-5 text-lg-medium text-ink-gray-7">
			{{ __("Next") }} <span class="font-normal text-ink-gray-6">{{ __("(optional)") }}</span>
		</h3>
		<p v-if="!who" class="mt-1 text-lg text-ink-gray-6">{{ __("Choose a person to set a next step.") }}</p>
		<div v-else class="mt-2 flex flex-wrap gap-2">
			<Chip v-for="step in steps" :key="step.key" :pressed="next === step.key" @click="next = next === step.key ? '' : step.key">
				{{ step.label }}<span v-if="step.on" :class="next === step.key ? 'text-ink-gray-3' : 'text-ink-gray-6'">{{ formatDate(step.on, "short") }}</span>
			</Chip>
		</div>
		<div v-if="next === 'pick'" class="mt-3 grid gap-3 sm:grid-cols-2">
			<TextInput v-model="nextText" size="lg" :placeholder="__('What next')" :aria-label="__('What next')" />
			<DatePicker v-model="pickedDay" size="lg" :placeholder="__('Pick a day')" :min="today" />
		</div>
		<template #actions>
			<Button size="lg" variant="solid" class="min-h-12 w-full text-lg-medium" :label="__('Save')" :disabled="!what" @click="save()" />
		</template>
	</FormSheet>
</template>

<script setup lang="ts">
import { Button, Combobox, DatePicker, TextInput, Textarea, dayjs } from "frappe-ui";
import { computed, nextTick, ref, watch } from "vue";

import { boot } from "@/data/boot";
import { NOT_A_FIRST_NAME, addFriend, friends, getFriend, setNextStep, today } from "@/data/friends";
import { LOG_KINDS, type LogKind, addLog, lastTract, setLastTract } from "@/data/logs";
import type { SaveState } from "@/data/outbox";
import { tracts } from "@/data/pages";
import { __ } from "@/data/translate";
import { formatDate, getRemindLabel } from "@/dates";
import Chip from "@/parts/Chip.vue";
import Cover from "@/parts/Cover.vue";
import Face from "@/parts/Face.vue";
import FormSheet from "@/parts/FormSheet.vue";
import { closeSheet, sheet, showError, showSaved } from "@/ui";

const KINDS: LogKind[] = ["Talked", "Shared the gospel", "Gave a tract", "Invited", "Visited", "Helped"];
const ADD = "__add__";
const inDays = (days: number) => dayjs(today.value).add(days, "day").format("YYYY-MM-DD");
const steps = computed(() => [
	{ key: "pray", label: __("Pray"), on: inDays(1), text: (name: string) => __("Pray with {0}", [name]) },
	{ key: "care", label: __("Care"), on: inDays(3), text: (name: string) => __("Do something kind for {0}", [name]) },
	{ key: "share", label: __("Share"), on: inDays(7), text: (name: string) => __("Share the gospel with {0}", [name]) },
	{ key: "pick", label: __("Pick a day"), on: "", text: () => "" },
]);

const search = ref<HTMLElement | null>(null);
const what = ref<LogKind | "">("");
const who = ref("");
const note = ref("");
const next = ref("");
const tract = ref("");
const isSearching = ref(false);
const query = ref("");
const nextText = ref("");
const pickedDay = ref("");

const recent = computed(() => [...friends].sort((a, b) => dayjs(b.last_touched_on).valueOf() - dayjs(a.last_touched_on).valueOf()).slice(0, 4));
const options = computed(() => {
	const list = friends.map((friend) => ({ label: friend.first_name, value: friend.name }));
	const typed = query.value.trim();
	// A new name waits for the age answer on the Start screen, which decides where the list is kept.
	const isNew =
		typed && boot.member.age !== null && !NOT_A_FIRST_NAME.test(typed) && !friends.some((friend) => friend.first_name.toLowerCase() === typed.toLowerCase());
	return isNew ? [...list, { label: __("Add “{0}” to my list", [typed]), value: ADD }] : list;
});

watch(
	() => sheet.open,
	(open) => {
		if (open !== "log") return;
		what.value = "";
		note.value = "";
		next.value = "";
		isSearching.value = false;
		query.value = "";
		nextText.value = "";
		pickedDay.value = "";
		who.value = sheet.friend?.name ?? "";
		tract.value = (tracts.find((item) => item.name === lastTract.value) ?? tracts[0])?.name ?? "";
	},
);

/** "Someone else" opens the whole list at once, so picking a person takes one tap. */
async function toggleSearch(): Promise<void> {
	isSearching.value = !isSearching.value;
	if (!isSearching.value) return;
	await nextTick();
	search.value?.querySelector<HTMLElement>("input, button")?.focus();
}

async function pickOther(value: string): Promise<void> {
	if (value !== ADD) return;
	who.value = "";
	try {
		const { name } = await addFriend(query.value.trim(), "", false);
		who.value = name;
		isSearching.value = false;
	} catch (error) {
		showError(error);
	}
}

/** The next step that the chips describe, or null for none. */
function getPlan(firstName: string): { step: string; on: string } | null {
	const chosen = steps.value.find((step) => step.key === next.value);
	if (!chosen) return null;
	if (chosen.key !== "pick") return { step: chosen.text(firstName), on: chosen.on };
	return pickedDay.value ? { step: nextText.value.trim() || __("Get in touch with {0}", [firstName]), on: pickedDay.value } : null;
}

async function save(): Promise<void> {
	if (!what.value) return;
	const friend = who.value ? getFriend(who.value) : undefined;
	const plan = friend ? getPlan(friend.first_name) : null;
	const given = what.value === "Gave a tract" ? tracts.find((item) => item.name === tract.value) : undefined;
	if (given) setLastTract(given.name);
	closeSheet();
	try {
		const states: SaveState[] = [await addLog(what.value, friend?.name ?? null, note.value.trim(), given?.title, given?.page)];
		if (friend && plan) states.push(await setNextStep(friend, plan.step, plan.on));
		showSaved(states.includes("saved") ? "saved" : "sent", plan ? getRemindLabel(plan.on) : __("Saved"));
	} catch (error) {
		showError(error);
	}
}
</script>
