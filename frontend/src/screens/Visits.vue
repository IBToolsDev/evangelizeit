<template>
	<PageTop :title="__('Visits')" />
	<div class="mx-auto w-full max-w-[40rem] px-5 pb-12 pt-5 lg:max-w-[64rem] lg:px-8 lg:pt-7">
		<div class="grid gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,24rem)] lg:gap-12">
			<div>
				<section class="rounded-8 bg-surface-gray-2 p-5" :aria-label="__('Next visits')">
					<p class="text-lg-medium text-accent-ink">{{ __("Next visits") }}</p>
					<h1 class="mt-1 text-3xl-semibold text-ink-gray-9">
						{{ __("{0}, {1}", [formatDate(visitDay.on, "full"), formatDate(visitDay.on, "time")]) }}
					</h1>
					<p class="mt-1.5 text-lg text-ink-gray-7">{{ visitDay.area }}. {{ visitDay.note }}.</p>
					<p class="mt-3 flex items-start gap-2 text-p-base text-ink-gray-6">
						<span class="lucide-calendar-check mt-0.5 size-4 shrink-0" aria-hidden="true" />{{
							__("Planned by {0}, your visit leader", [visitDay.planned_by])
						}}
					</p>
				</section>

				<section class="mt-8" :aria-label="__('Route')">
					<Head :title="__('Stops')"><span class="text-lg text-ink-gray-6 lg:text-base">{{ __("In walk order") }}</span></Head>
					<ol v-if="stops.length" class="mt-1 divide-y divide-outline-gray-1">
						<li v-for="(stop, index) in stops" :key="stop.name" class="flex min-h-[76px] items-center gap-3 py-2.5">
							<button
								class="flex size-11 shrink-0 items-center justify-center"
								:aria-label="stop.is_done ? __('{0}: mark not done', [stop.title]) : __('{0}: mark done', [stop.title])"
								@click="setStopDone(stop, !stop.is_done)"
							>
								<span v-if="stop.is_done" class="flex size-8 items-center justify-center rounded-full bg-accent text-white">
									<span class="lucide-check size-4" aria-hidden="true" />
								</span>
								<span
									v-else
									class="flex size-8 items-center justify-center rounded-full border-2 border-outline-gray-3 text-lg-semibold tabular-nums text-ink-gray-8"
									>{{ index + 1 }}</span
								>
							</button>
							<component
								:is="stop.kind === 'street' ? RouterLink : 'button'"
								:to="stop.kind === 'street' ? `/visits/${stop.name}` : undefined"
								class="min-w-0 flex-1 text-start"
								@click="openReply(stop)"
							>
								<span class="flex items-center gap-2">
									<span class="truncate text-lg-medium" :class="stop.is_done ? 'text-ink-gray-6 line-through' : 'text-ink-gray-9'">{{ stop.title }}</span>
									<Badge v-if="stop.kind === 'visit'" theme="amber" size="md" :label="__('Visit')" />
								</span>
								<span class="mt-0.5 block truncate text-lg text-ink-gray-6 lg:text-base">{{ getStopLine(stop) }}</span>
							</component>
							<Button
								variant="subtle"
								size="lg"
								class="min-h-11 min-w-11"
								icon="lucide-navigation"
								:label="__('Directions to {0}', [stop.address])"
								@click="openInMaps(stop.address)"
							/>
							<RouterLink
								v-if="stop.kind === 'street'"
								:to="`/visits/${stop.name}`"
								class="flex size-11 shrink-0 items-center justify-center text-ink-gray-6"
								:aria-label="__('Open the doors of {0}', [stop.title])"
							>
								<span class="lucide-chevron-right size-5 rtl:-scale-x-100" aria-hidden="true" />
							</RouterLink>
						</li>
					</ol>
					<Empty
						v-else
						class="mt-3"
						icon="lucide-map-pin"
						:title="__('No visits planned')"
						:text="__('Your church plans visit areas. You can also add a visit from a person who asked for one.')"
					/>
				</section>
			</div>

			<aside class="grid content-start gap-6" :aria-label="__('Before you go')">
				<div class="rounded-7 border border-outline-gray-2 p-5">
					<h2 class="text-xl-semibold text-ink-gray-9">{{ __("Before you go") }}</h2>
					<ul class="mt-3 grid gap-3.5">
						<li v-for="tip in TIPS" :key="tip.text" class="flex items-start gap-3 text-p-lg text-ink-gray-8 lg:text-p-base">
							<span :class="tip.icon" class="mt-1 size-4 shrink-0 text-ink-gray-6" aria-hidden="true" />{{ tip.text }}
						</li>
					</ul>
				</div>
				<Alert
					theme="gray"
					icon="lucide-ban"
					:title="__('Do not visit')"
					:description="__('Doors marked do not visit are struck through for every team. Only a leader can clear one.')"
				/>
			</aside>
		</div>
	</div>
</template>

<script setup lang="ts">
import { Alert, Badge, Button, toast } from "frappe-ui";
import { RouterLink } from "vue-router";

import { getReply } from "@/data/replies";
import { __ } from "@/data/translate";
import { type Stop, getDoors, getDoorsDone, setStopDone, stops, visitDay } from "@/data/visits";
import { formatDate } from "@/dates";
import Empty from "@/parts/Empty.vue";
import Head from "@/parts/Head.vue";
import PageTop from "@/parts/PageTop.vue";
import { openSheet } from "@/ui";

const TIPS = [
	{ icon: "lucide-users-round", text: __("Go two by two. Stay where your partner can see you.") },
	{ icon: "lucide-file-text", text: __("Take Romans Road cards and a few Christmas tracts.") },
	{ icon: "lucide-octagon-x", text: __("A “No callers” sign means do not knock. Mark the door and move on.") },
	{ icon: "lucide-cloud-off", text: __("Doors save on this phone. No signal is fine.") },
];

function getStopLine(stop: Stop): string {
	if (stop.kind === "visit") return `${stop.summary}, ${stop.address}`;
	const total = getDoors(stop.name).length;
	const done = getDoorsDone(stop.name);
	return done ? __("{0} of {1} doors, {2}", [done, total, stop.summary]) : __("{0} doors, {1}", [total, stop.summary]);
}

function openReply(stop: Stop): void {
	const reply = stop.reply ? getReply(stop.reply) : undefined;
	if (reply) openSheet("followup", { reply });
}

/** Mock: phase P4 opens the phone's map app with directions. */
function openInMaps(address: string): void {
	toast.success(__("Opens {0} in your map app", [address]));
}
</script>
