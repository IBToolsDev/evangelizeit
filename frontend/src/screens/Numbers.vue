<template>
	<PageTop :title="__('Numbers')" :back="isMobile ? '/' : ''" />
	<div class="mx-auto w-full max-w-[40rem] px-5 pb-12 pt-4 lg:max-w-[64rem] lg:px-8 lg:pt-7">
		<figure class="rounded-8 bg-surface-gray-2 p-5 lg:p-7">
			<blockquote class="text-p-2xl text-ink-gray-8">{{ __("I have planted, Apollos watered; but God gave the increase.") }}</blockquote>
			<figcaption class="mt-2 text-lg text-ink-gray-6">{{ __("1 Corinthians 3:6") }}</figcaption>
		</figure>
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
				<Select v-model="team" size="md" :options="TEAMS" :aria-label="__('Whose totals')" />
				<p class="text-base text-ink-gray-6">{{ __("Teams under 5 members have no totals of their own.") }}</p>
			</div>
		</div>
		<div class="mt-5 grid grid-cols-2 gap-3 lg:grid-cols-3 lg:gap-4">
			<NumberCard
				v-for="total in numbers.totals"
				:key="total.title"
				:title="total.title"
				:value="total.value"
				:sparkline="total.trend ? { data: total.trend, type: 'bar', color: GRAY } : undefined"
			/>
		</div>
		<div class="mt-6 grid gap-6 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
			<BarChart
				:title="__('Conversations each week')"
				:subtitle="__('8 full weeks. A week counts when it ends on Sunday.')"
				:data="weeks"
				x="week"
				y="count"
				:series-config="{ count: { label: __('Conversations'), color: GRAY } }"
				:x-axis="{ type: 'category' }"
				:y-axis="{ min: 0, integer: true }"
				class="h-80"
			/>
			<div class="grid content-start gap-6">
				<section v-for="group in numbers.groups" :key="group.title" class="rounded-7 border border-outline-gray-2 p-5" :aria-label="group.title">
					<h2 class="text-lg-semibold text-ink-gray-9">{{ group.title }}</h2>
					<p class="mt-0.5 text-base text-ink-gray-6">{{ group.summary }}</p>
					<ul class="mt-4 space-y-3.5">
						<li v-for="row in group.rows" :key="row.label">
							<div class="flex items-baseline justify-between gap-3 text-lg lg:text-base">
								<span class="text-ink-gray-8">{{ row.label }}</span><span class="tabular-nums text-ink-gray-9">{{ showCount(row.value) }}</span>
							</div>
							<Progress class="mt-1.5" size="sm" :value="row.value < 5 || !group.total ? 0 : (row.value / group.total) * 100" :aria-label="row.label" />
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
	</div>
</template>

<script setup lang="ts">
import { Progress, Select } from "frappe-ui";
import { BarChart, NumberCard } from "frappe-ui/charts";
import { computed, ref } from "vue";

import { TEAMS, getNumbers, showCount } from "@/data/numbers";
import { __ } from "@/data/translate";
import { formatDate } from "@/dates";
import PageTop from "@/parts/PageTop.vue";
import { isMobile } from "@/ui";

const GRAY = "#9a9a9a";
const team = ref("all");
const numbers = computed(() => getNumbers(team.value));
const weeks = computed(() => numbers.value.weeks.map((week) => ({ week: formatDate(week.week, "week"), count: week.count })));
</script>
