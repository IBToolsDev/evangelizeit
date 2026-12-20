<template>
	<PageTop :title="__('Today')" />
	<div class="mx-auto w-full max-w-[40rem] px-5 pb-10 pt-5 lg:max-w-[64rem] lg:px-8 lg:pt-7">
		<p class="text-lg text-ink-gray-6 lg:text-base">{{ formatDate(today, "full") }}</p>
		<div class="mt-5 grid gap-10 xl:grid-cols-[minmax(0,1fr)_minmax(0,22rem)] xl:gap-12">
			<section v-if="todaysFriends.length" aria-labelledby="pray-title">
				<div class="flex items-end justify-between gap-3">
					<h1 id="pray-title" class="text-4xl-semibold tracking-tight text-ink-gray-9">
						{{ shown ? __("Pray") : __("You prayed for everyone") }}
					</h1>
					<span class="text-lg tabular-nums text-ink-gray-6 lg:text-base">{{ __("{0} of {1} today", [prayedCount, todaysFriends.length]) }}</span>
				</div>

				<ul class="mt-4 flex gap-1.5 lg:gap-4">
					<li v-for="friend in todaysFriends" :key="friend.name" class="min-w-0 flex-1 lg:w-16 lg:flex-none">
						<button
							class="flex w-full min-w-0 flex-col items-center gap-1.5 rounded-5 pb-1 active:opacity-70"
							:aria-label="hasPrayedToday(friend) ? __('{0}, prayed today', [friend.first_name]) : friend.first_name"
							@click="current = friend.name"
						>
							<Face
								:name="friend.first_name"
								:tone="friend.tone"
								:size="56"
								ring
								:done="hasPrayedToday(friend)"
								:class="shown?.name === friend.name ? 'scale-105' : ''"
							/>
							<span
								class="w-full truncate text-center text-base"
								:class="shown?.name === friend.name ? 'font-semibold text-ink-gray-9' : 'text-ink-gray-7'"
								>{{ friend.first_name }}</span
							>
						</button>
					</li>
				</ul>

				<div class="relative mt-4">
					<Transition name="card-swap">
						<article v-if="shown" :key="shown.name" class="rounded-8 bg-surface-gray-2 p-5 lg:p-7">
							<div class="flex items-center justify-between gap-3">
								<div class="min-w-0">
									<h2 class="truncate text-3xl-semibold text-ink-gray-9">{{ shown.first_name }}</h2>
									<p class="mt-1 text-lg text-ink-gray-6">{{ shown.how_known }}</p>
								</div>
								<RouterLink
									:to="`/people/${shown.name}`"
									class="flex size-11 shrink-0 items-center justify-center rounded-full text-ink-gray-7 hover:bg-surface-gray-3"
									:aria-label="__('Open {0}', [shown.first_name])"
								>
									<span class="lucide-chevron-right size-5 rtl:-scale-x-100" aria-hidden="true" />
								</RouterLink>
							</div>
							<blockquote class="mt-5 text-p-2xl text-ink-gray-8">{{ VERSES[shown.verse][0] }}</blockquote>
							<p class="mt-2 text-lg text-ink-gray-6">{{ VERSES[shown.verse][1] }}</p>
							<div class="mt-6 flex gap-2">
								<Button size="lg" variant="solid" class="min-h-12 flex-1 text-lg-medium" icon-left="lucide-check" :label="__('I prayed')" @click="pray()" />
								<Button size="lg" variant="outline" class="min-h-12 px-5 text-lg-medium" :label="__('Later')" @click="skip()" />
							</div>
						</article>
						<article v-else key="all" class="rounded-8 bg-surface-gray-2 p-5 lg:p-7">
							<p class="text-p-2xl text-ink-gray-8">{{ __("I have planted, Apollos watered; but God gave the increase.") }}</p>
							<p class="mt-2 text-lg text-ink-gray-6">{{ __("1 Corinthians 3:6") }}</p>
							<p class="mt-5 text-p-lg text-ink-gray-7">{{ __("Tomorrow you pray for {0}.", [tomorrow]) }}</p>
						</article>
					</Transition>
				</div>
				<RouterLink
					v-if="prayerList.length > todaysFriends.length"
					to="/people"
					class="mt-3 inline-flex min-h-11 items-center text-lg text-ink-gray-7 underline decoration-outline-gray-3 underline-offset-4"
					>{{ __("See all {0} on your list", [prayerList.length]) }}</RouterLink
				>
			</section>
			<section v-else :aria-label="__('Pray')">
				<Empty icon="lucide-users-round" :title="__('Who are you praying for?')" :text="__('Start with the people God has put near you. A first name is enough.')">
					<Button size="lg" variant="solid" class="mt-4 min-h-11 px-5" icon-left="lucide-user-round-plus" :label="__('Add someone')" @click="openSheet('add')" />
				</Empty>
			</section>

			<section :aria-label="__('Next')">
				<Head :title="__('Next')" />
				<ul v-if="next.length" class="mt-1 divide-y divide-outline-gray-1">
					<li v-for="item in next" :key="item.key">
						<button class="flex min-h-16 w-full items-center gap-3.5 py-3 text-start" @click="item.open()">
							<span
								class="flex size-10 shrink-0 items-center justify-center rounded-full"
								:class="item.hot ? 'bg-accent-wash text-accent-ink' : 'bg-surface-gray-2 text-ink-gray-7'"
							>
								<span :class="item.icon" class="size-5" aria-hidden="true" />
							</span>
							<span class="min-w-0 flex-1">
								<span class="block text-lg-medium text-ink-gray-9">{{ item.title }}</span>
								<span class="mt-0.5 block truncate text-lg text-ink-gray-6 lg:text-base">{{ item.summary }}</span>
							</span>
							<span
								v-if="item.when"
								class="shrink-0 text-end text-lg lg:text-base"
								:class="item.hot ? 'font-semibold text-accent-ink' : 'text-ink-gray-6'"
								>{{ item.when }}</span
							>
						</button>
					</li>
				</ul>
				<Empty v-else class="mt-3" icon="lucide-calendar-check" :title="__('Nothing due')" :text="__('Add a next step on a person, and it shows here on the day.')" />
			</section>
		</div>
	</div>
</template>

<script setup lang="ts">
import { Button, dayjs } from "frappe-ui";
import { computed, ref } from "vue";
import { useRouter } from "vue-router";

import { boot } from "@/data/boot";
import { VERSES, friends, hasPrayedToday, prayFor, prayerList, todaysFriends } from "@/data/friends";
import { replies, waitingCount } from "@/data/replies";
import { __ } from "@/data/translate";
import { stops, visitDay } from "@/data/visits";
import { formatDate, getAnsweredLabel, getDayLabel, getDaysFromToday, getLocale } from "@/dates";
import Empty from "@/parts/Empty.vue";
import Face from "@/parts/Face.vue";
import Head from "@/parts/Head.vue";
import PageTop from "@/parts/PageTop.vue";
import { openSheet, showError, showSaved } from "@/ui";

const router = useRouter();
const today = dayjs().format("YYYY-MM-DD");
const current = ref<string | null>(null);

const left = computed(() => todaysFriends.value.filter((friend) => !hasPrayedToday(friend)));
const shown = computed(() => left.value.find((friend) => friend.name === current.value) ?? left.value[0] ?? null);
const prayedCount = computed(() => todaysFriends.value.length - left.value.length);
const tomorrow = computed(() => {
	const list = prayerList.value;
	const count = todaysFriends.value.length;
	const names = [...list.slice(count), ...list].slice(0, count).map((friend) => friend.first_name);
	return new Intl.ListFormat(getLocale(), { type: "conjunction" }).format(names);
});

async function pray(): Promise<void> {
	const friend = shown.value;
	current.value = null;
	if (!friend) return;
	try {
		const state = await prayFor(friend);
		if (state === "saved") showSaved(state);
	} catch (error) {
		showError(error);
	}
}

function skip(): void {
	const index = shown.value ? left.value.indexOf(shown.value) : -1;
	current.value = left.value[(index + 1) % left.value.length]?.name ?? null;
}

interface NextItem {
	key: string;
	icon: string;
	title: string;
	summary: string;
	when?: string;
	hot?: boolean;
	open: () => void;
}

const next = computed<NextItem[]>(() => [...getWaiting(), ...getMyReplies(), ...getNextSteps(), ...getVisits()]);

function getWaiting(): NextItem[] {
	const count = waitingCount.value;
	if (!boot.is_leader || !count) return [];
	return [
		{
			key: "waiting",
			hot: true,
			icon: "lucide-users-round",
			title: count === 1 ? __("1 person waits for a first contact") : __("{0} people wait for a first contact", [count]),
			summary: __("They answered a page, a card or the website"),
			open: () => router.push("/follow-up"),
		},
	];
}

function getMyReplies(): NextItem[] {
	return replies
		.filter((reply) => reply.status === "Assigned" && reply.assigned_to === boot.user.name)
		.map((reply) => ({
			key: reply.name,
			icon: "lucide-message-circle-reply",
			title: __("Contact {0}", [reply.first_name]),
			summary: reply.source_label,
			when: getAnsweredLabel(reply.creation),
			open: () => openSheet("followup", { reply }),
		}));
}

function getNextSteps(): NextItem[] {
	return friends
		.filter((friend) => friend.next_step && friend.next_on && getDaysFromToday(friend.next_on) < 7)
		.sort((a, b) => dayjs(a.next_on).valueOf() - dayjs(b.next_on).valueOf())
		.map((friend) => ({
			key: friend.name,
			hot: getDaysFromToday(friend.next_on!) <= 0,
			icon: "lucide-calendar-check",
			title: friend.next_step!,
			summary: friend.first_name,
			when: getDayLabel(friend.next_on!),
			open: () => router.push(`/people/${friend.name}`),
		}));
}

function getVisits(): NextItem[] {
	if (!stops.length) return [];
	const names = stops.slice(0, 2).map((stop) => stop.title).join(", ");
	const more = stops.length - 2;
	return [
		{
			key: "visits",
			icon: "lucide-map-pin",
			title: more > 0 ? __("Visits: {0} and {1} more", [names, more]) : __("Visits: {0}", [names]),
			summary: `${visitDay.area}. ${visitDay.note}`,
			when: `${getDayLabel(visitDay.on)} ${formatDate(visitDay.on, "time")}`,
			open: () => router.push("/visits"),
		},
	];
}
</script>
