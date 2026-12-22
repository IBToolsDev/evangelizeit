<template>
	<PageTop :title="__('Numbers')" :back="isMobile ? '/' : ''" />
	<div class="mx-auto w-full max-w-[40rem] px-5 pb-12 pt-4 lg:max-w-[64rem] lg:px-8 lg:pt-7">
		<div class="flex items-center justify-between gap-4 rounded-8 bg-surface-gray-2 p-5 lg:p-7">
			<figure>
				<blockquote class="text-p-2xl text-ink-gray-8">{{ __("I have planted, Apollos watered; but God gave the increase.") }}</blockquote>
				<figcaption class="mt-2 text-lg text-ink-gray-6">{{ __("1 Corinthians 3:6") }}</figcaption>
			</figure>
			<Sprout class="w-20 shrink-0" :is-loading="!numbers && !error" />
		</div>

		<Empty v-if="error" class="mt-6" art="cloud" :title="__('Numbers did not load')" :text="error">
			<Button class="mt-4 min-h-11" size="lg" variant="solid" :label="__('Try again')" @click="load" />
		</Empty>
		<p v-else-if="!numbers" role="status" class="mt-6 text-lg text-ink-gray-6">{{ __("Counting...") }}</p>
		<Empty
			v-else-if="!numbers.scopes.length"
			class="mt-6"
			art="chart"
			:title="__('No totals yet')"
			:text="__('You do not lead a church here yet, so there is nothing to count.')"
		/>
		<template v-else>
			<div class="mt-6 grid gap-3 lg:flex lg:items-start lg:justify-between lg:gap-8">
				<p class="flex items-start gap-2 text-lg text-ink-gray-6 lg:text-base">
					<span class="lucide-shield-check mt-1 size-4 shrink-0" aria-hidden="true" />{{
						__("The last 8 full weeks, {0} to {1}. No names, and no one is ranked. A number from 1 to 4 shows as “fewer than 5”.", [
							formatDate(numbers.from, "dayMonth"),
							formatDate(numbers.to, "dayMonth"),
						])
					}}
				</p>
				<div class="grid gap-1 lg:w-60 lg:shrink-0">
					<Select v-model="scope" size="md" :options="options" :aria-label="__('Whose totals')" />
					<p class="text-base text-ink-gray-6">{{ __("Teams under 5 members have no totals of their own.") }}</p>
				</div>
			</div>
			<div class="mt-5 grid grid-cols-1 gap-3 min-[360px]:grid-cols-2 lg:grid-cols-3 lg:gap-4 [&_[data-slot=chart-header]_span]:whitespace-normal">
				<NumberCard v-for="total in numbers.totals" :key="total.title" :title="total.title" :value="total.value" :sparkline="getSparkline(total)" />
			</div>
			<div class="mt-6 grid gap-6 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
				<div class="min-w-0">
					<!-- The chart fills its parent, so the parent sets the height. -->
					<div class="h-80">
						<BarChart
							:title="__('Conversations each week')"
							:data="weeks"
							x="week"
							y="count"
							:series-config="{ count: { label: __('Conversations'), color: GRAY } }"
							:x-axis="{ type: 'category' }"
							:y-axis="{ min: 0, integer: true }"
						/>
					</div>
					<p class="mt-2 text-base text-ink-gray-6">{{ __("A week with fewer than 5 has no bar.") }}</p>
				</div>
				<div class="grid content-start gap-6">
					<section v-for="group in numbers.groups" :key="group.title" class="rounded-7 border border-outline-gray-2 p-5" :aria-label="group.title">
						<h2 class="text-lg-semibold text-ink-gray-9">{{ group.title }}</h2>
						<p class="mt-0.5 text-base text-ink-gray-6">{{ group.summary }}</p>
						<ul class="mt-4 space-y-3.5">
							<li v-for="row in group.rows" :key="row.label">
								<div class="flex items-baseline justify-between gap-3 text-lg lg:text-base">
									<span class="min-w-0 break-words text-ink-gray-8">{{ row.label }}</span>
									<span class="shrink-0 tabular-nums text-ink-gray-9">{{ row.value }}</span>
								</div>
								<Progress class="mt-1.5" size="sm" :value="getShare(row.value, group.total)" :aria-label="row.label" />
							</li>
						</ul>
					</section>
				</div>
			</div>
			<p class="mt-6 text-p-base text-ink-gray-6">
				{{
					__(
						"Counted from members' own records when you open this page. Leaders never open a member's list. Decisions are not counted: each person who wrote to us is in Follow-up.",
					)
				}}
			</p>
		</template>
	</div>
</template>

<script setup lang="ts">
import { Button, Progress, Select } from "frappe-ui";
import { BarChart, NumberCard } from "frappe-ui/charts";
import { computed, ref, watch } from "vue";

import { type Count, type NumberTotal, type Numbers, getNumbers, toChartValue } from "@/data/numbers";
import { onRefresh } from "@/data/refresh";
import { __ } from "@/data/translate";
import { formatDate } from "@/dates";
import Empty from "@/parts/Empty.vue";
import PageTop from "@/parts/PageTop.vue";
import Sprout from "@/parts/Sprout.vue";
import { isMobile } from "@/ui";

const GRAY = "#9a9a9a";
// Select takes no empty value, so "all" stands for the server's "".
const ALL = "all";

const scope = ref(ALL);
const numbers = ref<Numbers>();
const error = ref("");

const options = computed(() => numbers.value?.scopes.map(({ value, label }) => ({ label, value: value || ALL })) ?? []);
const weeks = computed(
	() => numbers.value?.weeks.map(({ week, count }) => ({ week: formatDate(week, "week"), count: toChartValue(count) })) ?? [],
);

async function load(): Promise<void> {
	const asked = scope.value;
	error.value = "";
	try {
		const answer = await getNumbers(asked === ALL ? "" : asked);
		if (asked === scope.value) numbers.value = answer;
	} catch (failure) {
		if (asked === scope.value) error.value = (failure as Error).message;
	}
}

function getSparkline(total: NumberTotal) {
	return total.trend ? { data: total.trend.map(toChartValue), type: "bar" as const, color: GRAY } : undefined;
}

/** The width of a row's bar, in percent. "fewer than 5" draws no bar. */
function getShare(value: Count, total: Count): number {
	return typeof value === "number" && typeof total === "number" && total ? (value / total) * 100 : 0;
}

watch(scope, load, { immediate: true });
onRefresh(load);
</script>
