<template>
	<FormSheet :open="sheet.open === 'door'" :title="door ? `${door.number} ${door.street}` : ''" size="sm" @close="closeSheet()">
		<template v-if="door?.is_refused">
			<p class="text-p-xl text-ink-gray-8">{{ __("They asked us not to visit. Please do not knock here.") }}</p>
			<p v-if="door.is_flagged" class="mt-3 text-p-base text-ink-gray-6">{{ __("Someone visited after they asked.") }}</p>
			<template v-if="boot.is_leader">
				<Select v-model="reason" class="mt-5 w-full" size="lg" :label="__('Why lift it?')" :options="LIFT_REASONS" :placeholder="__('Choose a reason')" />
				<Button size="lg" class="mt-3 min-h-12 w-full" :label="__('Lift Do not visit')" :disabled="!reason" :loading="isLifting" @click="lift()" />
			</template>
			<p v-else class="mt-3 text-p-base text-ink-gray-6">{{ __("Only a leader can clear it.") }}</p>
		</template>
		<template v-else-if="mode === 'list'">
			<p v-if="door?.last" class="mb-3 text-p-base text-ink-gray-6">{{ getLastLine(door) }}</p>
			<div class="space-y-2">
				<button
					v-for="(outcome, key) in OUTCOMES"
					:key="key"
					class="flex min-h-14 w-full items-center gap-4 rounded-6 px-4 text-start text-xl-medium"
					:class="door?.outcome === key ? 'bg-surface-gray-10 text-ink-base' : 'bg-surface-gray-2 text-ink-gray-8'"
					:aria-pressed="door?.outcome === key"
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
				<li v-for="option in after" :key="option.key">
					<button
						class="flex min-h-16 w-full items-center gap-4 rounded-6 bg-surface-gray-2 px-4 py-2 text-start hover:bg-surface-gray-3"
						@click="next(option.key)"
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
		<DoorHelp v-else-if="mode === 'help' && door" :door="door" @done="closeSheet()" />
		<template v-else>
			<p class="text-2xl-semibold text-ink-gray-9">{{ __("When should someone come back?") }}</p>
			<div class="mt-4 flex flex-wrap gap-2">
				<Chip @click="comeBack(today)">{{ __("Later today") }}</Chip>
				<Chip @click="comeBack(nextVisit)">{{ __("Next visit, {0}", [formatDate(nextVisit, "week")]) }}</Chip>
				<Chip :pressed="isPicking" @click="isPicking = true">{{ __("Pick a day") }}</Chip>
			</div>
			<DatePicker
				v-if="isPicking"
				class="mt-3"
				size="lg"
				:placeholder="__('Pick a day')"
				:min="today"
				@update:model-value="(value: string) => value && comeBack(value)"
			/>
		</template>
		<Button
			v-if="door && mode === 'list'"
			size="lg"
			variant="ghost"
			class="mt-3 min-h-11 w-full"
			icon-left="lucide-navigation"
			:label="__('Directions')"
			@click="openDirections(getDoorAddress(door))"
		/>
	</FormSheet>
</template>

<script setup lang="ts">
import { Button, DatePicker, Select, dayjs, dialog, toast } from "frappe-ui";
import { computed, ref, watch } from "vue";

import { boot } from "@/data/boot";
import { isMinorMember, today } from "@/data/friends";
import { lastTract } from "@/data/logs";
import { getPage, gospelPages, tracts } from "@/data/pages";
import { __ } from "@/data/translate";
import {
	type Door,
	type DoorOutcome,
	LIFT_REASONS,
	OUTCOMES,
	getDoorAddress,
	getDoors,
	liftRefusal,
	openDirections,
	packs,
	setDoorOutcome,
	showDoorSaved,
} from "@/data/visits";
import { formatDate } from "@/dates";
import Chip from "@/parts/Chip.vue";
import DoorHelp from "@/parts/DoorHelp.vue";
import FormSheet from "@/parts/FormSheet.vue";
import { closeSheet, openSheet, sheet, showError } from "@/ui";

const mode = ref<"list" | "talked" | "back" | "help">("list");
const isPicking = ref(false);
const reason = ref("");
const isLifting = ref(false);
/** The door as it is now: the one that opened the sheet, with what happened since. */
const door = computed(() => sheet.door && (getDoors(sheet.door.area).find((item) => item.name === sheet.door!.name) ?? sheet.door));
/** The next assigned day of this area, else a week from now. */
const nextVisit = computed(() => {
	const days = packs.value.filter((pack) => pack.name === door.value?.area).map((pack) => pack.assignment?.on ?? "");
	return days.find((day) => day > today.value) ?? dayjs(today.value).add(7, "day").format("YYYY-MM-DD");
});

const after = computed(() => [
	{ key: "page", label: __("Show a page"), summary: __("They answer on their own phone. It goes to Follow-up."), icon: "lucide-qr-code" },
	{ key: "list", label: __("Add to my list"), summary: __("First name only, private to you"), icon: "lucide-user-round-plus" },
	// A member under the adult age gives the church no details of a friend.
	...(isMinorMember.value ? [] : [{ key: "help", label: __("Ask the church to help"), summary: __("With their yes, someone follows up"), icon: "lucide-hand-heart" }]),
	{ key: "done", label: __("Done"), summary: "", icon: "lucide-check" },
]);

watch(
	() => sheet.open,
	(open) => {
		if (open !== "door") return;
		isPicking.value = false;
		reason.value = "";
		mode.value = sheet.kind === "talked" ? "talked" : "list";
		if (sheet.kind === "talked" && sheet.door) save(sheet.door, "Talked");
	},
);

function getLastLine(target: Door): string {
	const last = target.last!;
	return __("Last time: {0}, {1}", [OUTCOMES[last.outcome].label, formatDate(last.on, "dayMonth")]);
}

async function save(target: Door, outcome: DoorOutcome, details: { come_back_on?: string; page?: string } = {}): Promise<void> {
	try {
		showDoorSaved(target, outcome, await setDoorOutcome(target, outcome, details));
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
	save(target, outcome, { page: outcome === "Left a tract" ? lastTract.value || tracts[0]?.page : undefined });
	closeSheet();
}

function next(key: string): void {
	const shown = getPage(boot.settings.default_page) ?? gospelPages[0];
	if (key === "page" && shown) return openSheet("qr", { page: shown });
	if (key === "list") return openSheet("add");
	if (key === "help") {
		mode.value = "help";
		return;
	}
	closeSheet();
}

function comeBack(day: string): void {
	if (door.value) save(door.value, "Come back", { come_back_on: day });
	closeSheet();
}

async function lift(): Promise<void> {
	const target = door.value;
	if (!target) return;
	isLifting.value = true;
	try {
		await liftRefusal(target, reason.value);
		closeSheet();
		toast.success(__("{0} can be visited again", [target.number]));
	} catch (error) {
		showError(error);
	} finally {
		isLifting.value = false;
	}
}
</script>
