<template>
	<FormSheet :open="sheet.open === 'door'" :title="door ? `${door.number} ${door.street}` : ''" size="sm" @close="closeSheet()">
		<template v-if="mode === 'list'">
			<div class="space-y-2">
				<button
					v-for="(outcome, key) in OUTCOMES"
					:key="key"
					class="flex min-h-14 w-full items-center gap-4 rounded-6 px-4 text-start text-xl-medium"
					:class="door?.outcome === key ? 'bg-surface-gray-10 text-ink-base' : 'bg-surface-gray-2 text-ink-gray-8'"
					@click="choose(key)"
				>
					<span :class="outcome.icon" class="size-6" aria-hidden="true" />{{ outcome.label }}
				</button>
			</div>
			<p class="mt-4 text-p-base text-ink-gray-6">{{ __("“Do not visit” holds for every team, every time. Only a leader can clear it.") }}</p>
		</template>
		<template v-else-if="mode === 'talked'">
			<p class="text-2xl-semibold text-ink-gray-9">{{ __("Good. What next?") }}</p>
			<ul class="mt-4 grid gap-2">
				<li v-for="option in AFTER" :key="option.key">
					<button
						class="flex min-h-16 w-full items-center gap-4 rounded-6 bg-surface-gray-2 px-4 text-start hover:bg-surface-gray-3"
						@click="after(option.key)"
					>
						<span :class="option.icon" class="size-6 shrink-0 text-ink-gray-8" aria-hidden="true" />
						<span class="min-w-0 flex-1">
							<span class="block text-xl-medium text-ink-gray-9">{{ option.label }}</span>
							<span v-if="option.summary" class="block text-lg text-ink-gray-6 lg:text-base">{{ option.summary }}</span>
						</span>
					</button>
				</li>
			</ul>
		</template>
		<template v-else>
			<p class="text-2xl-semibold text-ink-gray-9">{{ __("When should someone come back?") }}</p>
			<div class="mt-4 flex flex-wrap gap-2">
				<Chip @click="comeBack(inDays(0, '17:00'))">{{ __("Later today") }}</Chip>
				<Chip @click="comeBack(inDays(9, '10:00'))">{{ __("Next visit") }}</Chip>
				<Chip :pressed="isPicking" @click="isPicking = true">{{ __("Pick a day") }}</Chip>
			</div>
			<DatePicker
				v-if="isPicking"
				class="mt-3"
				size="lg"
				:placeholder="__('Pick a day')"
				:min="today"
				@update:model-value="(value: string) => value && comeBack(`${value} 10:00`)"
			/>
		</template>
	</FormSheet>
</template>

<script setup lang="ts">
import { DatePicker, dayjs, dialog } from "frappe-ui";
import { computed, ref, watch } from "vue";

import { boot } from "@/data/boot";
import { lastTract } from "@/data/logs";
import { getPage, gospelPages } from "@/data/pages";
import { __ } from "@/data/translate";
import { type Door, type DoorOutcome, OUTCOMES, setDoorOutcome } from "@/data/visits";
import Chip from "@/parts/Chip.vue";
import FormSheet from "@/parts/FormSheet.vue";
import { closeSheet, openSheet, sheet, showError, showSaved } from "@/ui";

const AFTER = [
	{ key: "page", label: __("Show a page"), summary: __("They answer on their own phone. It goes to Follow-up."), icon: "lucide-qr-code" },
	{ key: "list", label: __("Add to my list"), summary: __("First name only, private to you"), icon: "lucide-user-round-plus" },
	{ key: "done", label: __("Done"), summary: "", icon: "lucide-check" },
];

const mode = ref<"list" | "talked" | "back">("list");
const isPicking = ref(false);
const door = computed(() => sheet.door);
const today = dayjs().format("YYYY-MM-DD");
const inDays = (days: number, time: string) => dayjs().add(days, "day").format(`YYYY-MM-DD ${time}`);

watch(
	() => sheet.open,
	(open) => {
		if (open !== "door") return;
		isPicking.value = false;
		mode.value = sheet.kind === "talked" ? "talked" : "list";
		if (sheet.kind === "talked" && sheet.door) save(sheet.door, "Talked");
	},
);

async function save(target: Door, outcome: DoorOutcome, details: { come_back_on?: string; page?: string } = {}): Promise<void> {
	try {
		const { state, undo } = await setDoorOutcome(target, outcome, details);
		const message = outcome === "Do not visit" ? __("{0} is marked do not visit for every team", [target.number]) : __("Saved");
		showSaved(state, message, { label: __("Undo"), onClick: undo });
	} catch (error) {
		showError(error);
	}
}

function choose(outcome: DoorOutcome): void {
	const target = door.value;
	if (!target) return;
	if (outcome === "Talked") {
		save(target, outcome);
		mode.value = "talked";
		return;
	}
	if (outcome === "Come back") {
		mode.value = "back";
		return;
	}
	if (outcome === "Do not visit") {
		dialog.danger({
			title: __("Mark {0} as do not visit?", [target.number]),
			message: __("No team will knock here again. Only a leader can clear it."),
			confirmLabel: __("Do not visit"),
			onConfirm: () => {
				save(target, outcome);
				closeSheet();
			},
		});
		return;
	}
	save(target, outcome, { page: outcome === "Left a tract" ? lastTract.value : "" });
	closeSheet();
}

function after(key: string): void {
	const shown = getPage(boot.settings.default_page) ?? gospelPages[0];
	if (key === "page" && shown) return openSheet("qr", { page: shown });
	if (key === "list") return openSheet("add");
	closeSheet();
}

function comeBack(when: string): void {
	if (door.value) save(door.value, "Come back", { come_back_on: when });
	closeSheet();
}
</script>
