<template>
	<PageTop :title="title" back="/visits" />
	<div v-if="streets.length" :class="single ? 'lg:grid lg:h-full lg:min-h-0 lg:grid-cols-[minmax(22rem,28rem)_minmax(0,1fr)]' : ''">
		<div
			v-if="single"
			class="relative h-[30vh] min-h-52 overflow-x-auto overflow-y-hidden bg-surface-gray-2 lg:order-1 lg:h-full lg:overflow-x-hidden"
			tabindex="0"
			:aria-label="__('Street plan')"
			role="region"
		>
			<StreetPlan :doors="allDoors" :street="title" />
		</div>
		<div class="mx-auto w-full max-w-[40rem] px-5 pb-12 pt-5" :class="single ? 'lg:mx-0 lg:max-w-none lg:overflow-y-auto lg:border-e lg:border-outline-gray-1' : ''">
			<div class="flex items-start justify-between gap-4">
				<div class="min-w-0">
					<h1 class="break-words text-3xl-semibold text-ink-gray-9">{{ title }}</h1>
					<p class="mt-1 text-lg text-ink-gray-6 lg:text-base">{{ summary }}</p>
				</div>
				<p class="shrink-0 text-end text-lg text-ink-gray-6 lg:text-base">
					<span class="text-3xl-semibold tabular-nums text-ink-gray-9">{{ done }}</span> {{ __("of {0}", [allDoors.length]) }}
				</p>
			</div>
			<Progress
				class="mt-4"
				size="md"
				:value="allDoors.length ? (done / allDoors.length) * 100 : 0"
				:aria-label="__('{0} of {1} doors done', [done, allDoors.length])"
			/>
			<Button
				v-if="address"
				size="lg"
				class="mt-4 min-h-11"
				icon-left="lucide-navigation"
				:label="__('Open in Maps')"
				@click="openDirections(address)"
			/>

			<section v-for="group in groups" :key="group.key" class="mt-7" :aria-label="group.title">
				<h2 class="text-lg-medium text-ink-gray-7 lg:text-base-medium">{{ group.title }}</h2>
				<ul class="mt-1 divide-y divide-outline-gray-1">
					<li v-for="door in group.doors" :key="door.name" class="flex min-h-[68px] items-center gap-1 sm:gap-2">
						<button class="flex min-w-0 flex-1 items-center gap-2 self-stretch text-start sm:gap-3" :aria-label="getDoorLabel(door)" @click="openDoor(door)">
							<span class="flex min-w-12 max-w-full flex-col">
								<span
									class="text-2xl-semibold tabular-nums"
									:class="door.is_refused ? 'text-ink-gray-6 line-through' : 'text-ink-gray-9'"
									>{{ door.number }}</span
								>
								<span v-if="door.last" class="break-words text-sm text-ink-gray-6">{{ getLastShort(door) }}</span>
							</span>
							<Badge v-if="door.outcome" size="lg" :theme="OUTCOMES[door.outcome].tone" :label="getOutcomeLabel(door)" />
						</button>
						<template v-if="!door.outcome">
							<button
								v-for="outcome in QUICK"
								:key="outcome"
								class="flex h-[60px] w-[4.25rem] shrink-0 flex-col items-center justify-center gap-1 rounded-5 text-center text-sm-medium leading-tight active:scale-95"
								:class="outcome === 'Talked' ? 'bg-surface-gray-10 text-ink-base' : 'bg-surface-gray-2 text-ink-gray-8'"
								:aria-label="__('{0}: {1}', [door.number, OUTCOMES[outcome].label])"
								@click="quick(door, outcome)"
							>
								<span :class="OUTCOMES[outcome].icon" class="size-5" aria-hidden="true" />{{ OUTCOMES[outcome].short }}
							</button>
						</template>
						<button
							v-else
							class="flex size-11 shrink-0 items-center justify-center text-ink-gray-6"
							:aria-label="__('Change {0}', [door.number])"
							@click="openDoor(door)"
						>
							<span class="lucide-chevron-right size-5 rtl:-scale-x-100" aria-hidden="true" />
						</button>
					</li>
				</ul>
			</section>
		</div>
	</div>
	<div v-else class="mx-auto max-w-[32rem] px-5 py-16">
		<div v-if="isLoading" class="grid gap-3" :aria-label="__('Loading the doors')">
			<Skeleton class="h-16 rounded-6" />
			<Skeleton class="h-16 rounded-6" />
		</div>
		<Empty v-else icon="lucide-map-pin" :title="__('This street is not in your visits')" :text="error || __('Your visit leader plans the streets for each visit date.')" />
	</div>
</template>

<script setup lang="ts">
import { Badge, Button, Progress, Skeleton } from "frappe-ui";
import { computed, ref, watch } from "vue";
import { useRoute } from "vue-router";

import { ApiError } from "@/data/api";
import { lastTract } from "@/data/logs";
import { tracts } from "@/data/pages";
import { __ } from "@/data/translate";
import {
	type Door,
	type DoorOutcome,
	OUTCOMES,
	SIDES,
	type Side,
	getDoors,
	getNumbers,
	getStreets,
	isLoadingVisits,
	loadArea,
	openDirections,
	setDoorOutcome,
	showDoorSaved,
} from "@/data/visits";
import { formatDate, getComeBackLabel } from "@/dates";
import Empty from "@/parts/Empty.vue";
import PageTop from "@/parts/PageTop.vue";
import StreetPlan from "@/parts/StreetPlan.vue";
import { openSheet, showError } from "@/ui";

const QUICK: DoorOutcome[] = ["No answer", "Left a tract", "Talked"];

const route = useRoute();
const name = computed(() => String(route.params.area ?? ""));
const streets = computed(() => getStreets(name.value));
/** One street shows its plan; a whole area shows its streets one after the other. */
const single = computed(() => streets.value.length === 1);
const title = computed(() => {
	const first = streets.value[0];
	if (!first) return __("Street");
	return single.value ? first.street.street : first.pack.area_name;
});
const summary = computed(() => {
	const first = streets.value[0];
	if (!first) return "";
	return single.value ? getNumbers(first.street) : first.pack.town;
});
const address = computed(() => {
	const first = streets.value[0];
	return first ? [single.value ? first.street.street : "", first.pack.town].filter(Boolean).join(", ") : "";
});
const allDoors = computed(() => getDoors(name.value));
const done = computed(() => allDoors.value.filter((door) => door.outcome).length);
/** The doors in walk order, by side of the street (and by street for a whole area). */
const groups = computed(() =>
	streets.value.flatMap(({ street }) => {
		const doors = getDoors(street.name);
		return (["odd", "even"] as Side[])
			.map((side) => ({
				key: `${street.name}:${side}`,
				title: single.value ? SIDES[side] : __("{0}, {1}", [street.street, SIDES[side]]),
				doors: doors.filter((door) => door.side === side),
			}))
			.filter((group) => group.doors.length);
	}),
);

const isLoading = ref(false);
const error = ref("");

// An area that is not assigned to the member comes from the server each time: the phone keeps no copy.
watch(
	[name, isLoadingVisits],
	async () => {
		error.value = "";
		const pack = streets.value[0]?.pack;
		if (!name.value || pack?.assignment || isLoadingVisits.value) return;
		isLoading.value = true;
		try {
			await loadArea(pack?.name ?? name.value);
		} catch (failure) {
			if (!(failure instanceof ApiError)) throw failure;
			error.value = failure.message;
		} finally {
			isLoading.value = false;
		}
	},
	{ immediate: true },
);

function getOutcomeLabel(door: Door): string {
	if (door.outcome === "Come back" && door.come_back_on) return getComeBackLabel(door.come_back_on);
	return door.outcome ? OUTCOMES[door.outcome].label : "";
}

function getLastShort(door: Door): string {
	const last = door.last!;
	if (last.outcome === "Come back" && last.come_back_on) return getComeBackLabel(last.come_back_on);
	return __("{0}, {1}", [OUTCOMES[last.outcome].short, formatDate(last.on, "week")]);
}

function getDoorLabel(door: Door): string {
	const label = `${door.number} ${door.street}`;
	if (door.outcome) return __("{0}: {1}", [label, getOutcomeLabel(door)]);
	return door.last ? __("{0}, last time: {1}", [label, getLastShort(door)]) : label;
}

function openDoor(door: Door): void {
	openSheet("door", { door });
}

async function quick(door: Door, outcome: DoorOutcome): Promise<void> {
	if (outcome === "Talked") {
		openSheet("door", { door, kind: "talked" });
		return;
	}
	try {
		const page = outcome === "Left a tract" ? lastTract.value || tracts[0]?.page : undefined;
		showDoorSaved(door, outcome, await setDoorOutcome(door, outcome, { page }));
	} catch (failure) {
		showError(failure);
	}
}
</script>
