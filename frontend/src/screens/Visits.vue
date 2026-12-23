<template>
	<PageTop :title="__('Visits')">
		<template v-if="boot.is_leader" #desktop>
			<Button icon-left="lucide-map" :label="__('Plan areas')" @click="router.push('/areas')" />
		</template>
	</PageTop>
	<div class="mx-auto w-full max-w-[40rem] px-5 pb-12 pt-5 lg:max-w-[64rem] lg:px-8 lg:pt-7">
		<div class="grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,24rem)] lg:gap-12">
			<div class="min-w-0">
				<Button
					v-if="boot.is_leader && isMobile"
					size="lg"
					class="mb-5 min-h-11 w-full"
					icon-left="lucide-map"
					:label="__('Plan areas')"
					@click="router.push('/areas')"
				/>
				<div v-if="isLoadingVisits && !stops.length" class="grid gap-3" :aria-label="__('Loading your visits')">
					<Skeleton class="h-32 rounded-8" />
					<Skeleton class="h-16 rounded-6" />
				</div>
				<Empty v-else-if="visitsError && !stops.length" art="cloud" :title="__('Your visits did not load')" :text="visitsError">
					<Button size="lg" class="mt-4 min-h-11" :label="__('Try again')" @click="loadVisits()" />
				</Empty>
				<template v-else-if="stops.length">
					<section class="rounded-8 bg-surface-gray-2 p-5" :aria-label="__('Next visits')">
						<p class="text-lg-medium text-accent-ink">{{ __("Next visits") }}</p>
						<h1 class="mt-1 text-3xl-semibold text-ink-gray-9">{{ formatDate(visitDay.on, "full") }}</h1>
						<p class="mt-1.5 break-words text-lg text-ink-gray-7">{{ [visitDay.area, visitDay.note].filter(Boolean).join(". ") }}</p>
						<p v-if="visitDay.planned_by" class="mt-3 flex items-start gap-2 text-p-base text-ink-gray-6">
							<span class="lucide-calendar-check mt-0.5 size-4 shrink-0" aria-hidden="true" />{{ __("Planned by {0}", [visitDay.planned_by]) }}
						</p>
					</section>

					<section class="mt-8" :aria-label="__('Route')">
						<Head :title="__('Stops')"><span class="text-lg text-ink-gray-6 lg:text-base">{{ __("In walk order") }}</span></Head>
						<ol class="mt-1 divide-y divide-outline-gray-1">
							<li v-for="(stop, index) in stops" :key="stop.name" class="flex min-h-[76px] items-center gap-2 py-2.5 sm:gap-3">
								<button
									class="flex size-11 shrink-0 items-center justify-center"
									:aria-label="stop.is_done ? __('{0}: mark not done', [stop.title]) : __('{0}: mark done', [stop.title])"
									:aria-pressed="stop.is_done"
									@click="setStopDone(stop, !stop.is_done)"
								>
									<Transition name="pop" mode="out-in">
										<span v-if="stop.is_done" class="flex size-8 items-center justify-center rounded-full bg-accent text-white">
											<span class="lucide-check size-4" aria-hidden="true" />
										</span>
										<span
											v-else
											class="flex size-8 items-center justify-center rounded-full border-2 border-outline-gray-3 text-lg-semibold tabular-nums text-ink-gray-8"
											>{{ index + 1 }}</span
										>
									</Transition>
								</button>
								<component
									:is="stop.kind === 'street' ? RouterLink : 'button'"
									:to="stop.kind === 'street' ? `/visits/${stop.name}` : undefined"
									class="flex min-h-11 min-w-0 flex-1 flex-col justify-center text-start"
									@click="openReply(stop)"
								>
									<span class="flex min-w-0 items-center gap-2">
										<span class="truncate text-lg-medium" :class="stop.is_done ? 'text-ink-gray-6 line-through' : 'text-ink-gray-9'">{{ stop.title }}</span>
										<Badge v-if="stop.kind === 'visit'" theme="amber" size="md" :label="__('Visit')" />
									</span>
									<span class="mt-0.5 block text-p-base text-ink-gray-6">{{ getStopLine(stop) }}</span>
								</component>
								<Button
									v-if="stop.address"
									variant="subtle"
									size="lg"
									class="min-h-11 min-w-11 shrink-0"
									icon="lucide-navigation"
									:label="__('Directions to {0}', [stop.address])"
									@click="openDirections(stop.address)"
								/>
								<RouterLink
									v-if="stop.kind === 'street'"
									:to="`/visits/${stop.name}`"
									class="hidden size-11 shrink-0 items-center justify-center text-ink-gray-6 sm:flex"
									:aria-label="__('Open the doors of {0}', [stop.title])"
								>
									<span class="lucide-chevron-right size-5 rtl:-scale-x-100" aria-hidden="true" />
								</RouterLink>
							</li>
						</ol>
					</section>
				</template>
				<Empty
					v-else
					art="street"
					:title="__('No visits planned')"
					:text="__('Your church plans visit areas. When a leader gives you one, or someone asks you for a visit, it shows here.')"
				/>

				<section v-if="later.length" class="mt-8" :aria-label="__('Other days')">
					<Head :title="__('Other days')" />
					<ul class="mt-1 divide-y divide-outline-gray-1">
						<li v-for="pack in later" :key="pack.name">
							<RouterLink :to="`/visits/${pack.name}`" class="flex min-h-16 items-center gap-3 py-2">
								<span class="min-w-0 flex-1">
									<span class="block truncate text-lg-medium text-ink-gray-9">{{ pack.area_name }}</span>
									<span class="block text-lg text-ink-gray-6 lg:text-base">{{ formatDate(pack.assignment!.on, "full") }}</span>
								</span>
								<span class="lucide-chevron-right size-5 shrink-0 text-ink-gray-6 rtl:-scale-x-100" aria-hidden="true" />
							</RouterLink>
						</li>
					</ul>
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
import { Alert, Badge, Button, Skeleton, toast } from "frappe-ui";
import { computed, onMounted } from "vue";
import { RouterLink, useRouter } from "vue-router";

import { boot } from "@/data/boot";
import { getReply, loadReplies } from "@/data/replies";
import { __ } from "@/data/translate";
import {
	type Stop,
	getDoors,
	getDoorsDone,
	isLoadingVisits,
	loadVisits,
	nextDay,
	openDirections,
	packs,
	setStopDone,
	stops,
	visitDay,
	visitsError,
} from "@/data/visits";
import { formatDate } from "@/dates";
import Empty from "@/parts/Empty.vue";
import Head from "@/parts/Head.vue";
import PageTop from "@/parts/PageTop.vue";
import { isMobile, openSheet } from "@/ui";

const TIPS = [
	{ icon: "lucide-users-round", text: __("Go two by two. Stay where your partner can see you.") },
	{ icon: "lucide-file-text", text: __("Take a few tracts.") },
	{ icon: "lucide-octagon-x", text: __("A “No callers” sign means do not knock. Mark the door and move on.") },
	{ icon: "lucide-cloud-off", text: __("Doors save on this phone. No signal is fine.") },
];

const router = useRouter();
const later = computed(() => packs.value.filter((pack) => pack.assignment && pack.assignment.on !== nextDay.value));

onMounted(loadVisits);

function getStopLine(stop: Stop): string {
	if (stop.kind === "visit") return [stop.summary, stop.address].filter(Boolean).join(", ");
	const total = getDoors(stop.name).length;
	const done = getDoorsDone(stop.name);
	return done ? __("{0} of {1} doors, {2}", [done, total, stop.summary]) : __("{0} doors, {1}", [total, stop.summary]);
}

async function openReply(stop: Stop): Promise<void> {
	if (!stop.reply) return;
	if (!getReply(stop.reply)) await loadReplies();
	const reply = getReply(stop.reply);
	if (reply) openSheet("followup", { reply });
	else toast.info(__("The answer opens when you have a signal."));
}
</script>
