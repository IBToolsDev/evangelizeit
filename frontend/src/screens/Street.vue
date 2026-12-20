<template>
	<PageTop :title="stop?.title || __('Street')" back="/visits" />
	<div v-if="stop" class="lg:grid lg:h-full lg:min-h-0 lg:grid-cols-[minmax(22rem,28rem)_minmax(0,1fr)]">
		<div class="relative h-[30vh] min-h-52 overflow-hidden bg-surface-gray-2 lg:order-1 lg:h-full">
			<StreetPlan :doors="doors" :street="stop.title" />
		</div>
		<div class="mx-auto max-w-[40rem] px-5 pb-12 pt-5 lg:mx-0 lg:max-w-none lg:overflow-y-auto lg:border-e lg:border-outline-gray-1">
			<div class="flex items-start justify-between gap-4">
				<div class="min-w-0">
					<h1 class="text-3xl-semibold text-ink-gray-9">{{ stop.title }}</h1>
					<p class="mt-1 text-lg text-ink-gray-6 lg:text-base">{{ stop.summary }}</p>
				</div>
				<p class="shrink-0 text-end text-lg text-ink-gray-6 lg:text-base">
					<span class="text-3xl-semibold tabular-nums text-ink-gray-9">{{ done }}</span> {{ __("of {0}", [doors.length]) }}
				</p>
			</div>
			<Progress
				class="mt-4"
				size="md"
				:value="doors.length ? (done / doors.length) * 100 : 0"
				:aria-label="__('{0} of {1} doors done', [done, doors.length])"
			/>

			<section v-for="side in sides" :key="side" class="mt-7" :aria-label="SIDES[side]">
				<h2 class="text-lg-medium text-ink-gray-7 lg:text-base-medium">{{ SIDES[side] }}</h2>
				<ul class="mt-1 divide-y divide-outline-gray-1">
					<li v-for="door in doors.filter((item) => item.side === side)" :key="door.name" class="flex min-h-[68px] items-center gap-2">
						<button class="flex min-w-0 flex-1 items-center gap-3 self-stretch text-start" :aria-label="getDoorLabel(door)" @click="openSheet('door', { door })">
							<span
								class="w-12 text-2xl-semibold tabular-nums"
								:class="door.outcome === 'Do not visit' ? 'text-ink-gray-6 line-through' : 'text-ink-gray-9'"
								>{{ door.number }}</span
							>
							<Badge v-if="door.outcome" size="lg" :theme="OUTCOMES[door.outcome].tone" :label="getOutcomeLabel(door)" />
						</button>
						<template v-if="!door.outcome">
							<button
								v-for="outcome in QUICK"
								:key="outcome"
								class="flex h-[60px] w-16 shrink-0 flex-col items-center justify-center gap-1 rounded-5 text-sm-medium active:scale-95"
								:class="outcome === 'Talked' ? 'bg-surface-gray-10 text-ink-base' : 'bg-surface-gray-2 text-ink-gray-8'"
								@click="quick(door, outcome)"
							>
								<span :class="OUTCOMES[outcome].icon" class="size-5" aria-hidden="true" />{{ OUTCOMES[outcome].short }}
							</button>
						</template>
						<button
							v-else
							class="flex size-11 items-center justify-center text-ink-gray-6"
							:aria-label="__('Change {0}', [door.number])"
							@click="openSheet('door', { door })"
						>
							<span class="lucide-chevron-right size-5 rtl:-scale-x-100" aria-hidden="true" />
						</button>
					</li>
				</ul>
			</section>
		</div>
	</div>
	<div v-else class="mx-auto max-w-[32rem] px-5 py-16">
		<Empty icon="lucide-map-pin" :title="__('This street is not in your visits')" :text="__('Your visit leader plans the streets for each visit date.')" />
	</div>
</template>

<script setup lang="ts">
import { Badge, Progress } from "frappe-ui";
import { computed } from "vue";
import { useRoute } from "vue-router";

import { lastTract } from "@/data/logs";
import { __ } from "@/data/translate";
import { type Door, type DoorOutcome, OUTCOMES, SIDES, type Side, getDoors, getStop, setDoorOutcome } from "@/data/visits";
import { getComeBackLabel } from "@/dates";
import Empty from "@/parts/Empty.vue";
import PageTop from "@/parts/PageTop.vue";
import StreetPlan from "@/parts/StreetPlan.vue";
import { openSheet, showError, showSaved } from "@/ui";

const QUICK: DoorOutcome[] = ["No answer", "Left a tract", "Talked"];

const route = useRoute();
const stop = computed(() => {
	const found = getStop(String(route.params.area));
	return found?.kind === "street" ? found : undefined;
});
const doors = computed(() => (stop.value ? getDoors(stop.value.name) : []));
const done = computed(() => doors.value.filter((door) => door.outcome).length);
const sides = computed(() => (["odd", "even"] as Side[]).filter((side) => doors.value.some((door) => door.side === side)));

function getOutcomeLabel(door: Door): string {
	if (door.outcome === "Come back" && door.come_back_on) return getComeBackLabel(door.come_back_on);
	return door.outcome ? OUTCOMES[door.outcome].label : "";
}

function getDoorLabel(door: Door): string {
	const name = `${door.number} ${door.street}`;
	return door.outcome ? __("{0}: {1}", [name, getOutcomeLabel(door)]) : name;
}

async function quick(door: Door, outcome: DoorOutcome): Promise<void> {
	if (outcome === "Talked") {
		openSheet("door", { door, kind: "talked" });
		return;
	}
	try {
		const { state, undo } = await setDoorOutcome(door, outcome, { page: outcome === "Left a tract" ? lastTract.value : "" });
		showSaved(state, __("Saved"), { label: __("Undo"), onClick: undo });
	} catch (error) {
		showError(error);
	}
}
</script>
