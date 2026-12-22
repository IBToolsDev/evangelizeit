<template>
	<template v-if="friend">
		<PageTop v-if="isMobile" title="" back="/people">
			<template #actions>
				<Dropdown :options="menu" align="end">
					<button class="flex size-11 items-center justify-center rounded-full text-ink-gray-8" :aria-label="__('More for {0}', [friend.first_name])">
						<span class="lucide-ellipsis size-6" aria-hidden="true" />
					</button>
				</Dropdown>
			</template>
		</PageTop>
		<div class="mx-auto w-full max-w-[40rem] px-5 pb-12 pt-4 lg:px-8 lg:pt-8">
			<div class="flex items-center gap-4">
				<Face :name="friend.first_name" :tone="friend.tone" :size="68" ring :done="hasPrayed" />
				<div class="min-w-0 flex-1">
					<h1 class="truncate text-4xl-semibold tracking-tight text-ink-gray-9">{{ friend.first_name }}</h1>
					<p class="mt-1 text-lg text-ink-gray-6">
						{{ friend.is_phone_only ? __("{0} · on this phone only", [friend.how_known]) : friend.how_known }}
					</p>
				</div>
				<Dropdown v-if="!isMobile" :options="menu" align="end">
					<Button variant="ghost" icon="lucide-ellipsis" :label="__('More for {0}', [friend.first_name])" />
				</Dropdown>
			</div>

			<div class="mt-6 grid grid-cols-3 gap-2">
				<button
					v-for="action in actions"
					:key="action.label"
					class="flex min-h-[72px] flex-col items-center justify-center gap-1.5 rounded-6 bg-surface-gray-2 text-lg-medium text-ink-gray-8 hover:bg-surface-gray-3 active:scale-95 disabled:text-ink-gray-6"
					style="transition: transform 0.12s"
					:disabled="action.off"
					@click="action.run()"
				>
					<span :class="[action.icon, action.on ? 'text-accent' : '']" class="size-6" aria-hidden="true" />{{ action.label }}
				</button>
			</div>

			<section class="mt-8" :aria-label="__('Next step')">
				<Head :title="__('Next')" />
				<div v-if="friend.next_step && friend.next_on" class="mt-2 flex items-center gap-3 rounded-6 border border-outline-gray-2 p-3 pe-4">
					<button class="flex size-11 shrink-0 items-center justify-center" :aria-label="__('Mark done: {0}', [friend.next_step])" @click="finish()">
						<span class="flex size-6 items-center justify-center rounded-full border-2 border-outline-gray-4" />
					</button>
					<span class="min-w-0 flex-1">
						<span class="block text-lg-medium text-ink-gray-9">{{ friend.next_step }}</span>
						<span class="mt-0.5 block text-lg text-ink-gray-6 lg:text-base">{{
							__("{0}, {1}. We will remind you that day.", [getDayLabel(friend.next_on), formatDate(friend.next_on, "dayMonth")])
						}}</span>
					</span>
				</div>
				<div v-else class="mt-2 flex flex-wrap gap-2">
					<Chip v-for="step in NEXT_STEPS" :key="step.key" @click="plan(step)">{{ step.label }}</Chip>
					<Chip @click="openSheet('edit', { friend })">{{ __("Your own words") }}</Chip>
				</div>
			</section>

			<section class="mt-8" :aria-label="__('What happened')">
				<Head :title="__('What happened')">
					<Button variant="ghost" size="lg" class="min-h-11" icon-left="lucide-plus" :label="__('Add')" @click="openSheet('log', { friend })" />
				</Head>
				<ol v-if="logs.length" class="mt-2">
					<li v-for="(entry, index) in logs" :key="entry.name" class="relative flex gap-3.5 pb-5 last:pb-0">
						<span v-if="index < logs.length - 1" class="absolute bottom-0 start-[17px] top-9 w-px bg-outline-gray-2" aria-hidden="true" />
						<span class="flex size-9 shrink-0 items-center justify-center rounded-full bg-surface-gray-2 text-ink-gray-7">
							<span :class="LOG_KINDS[entry.kind].icon" class="size-[18px]" aria-hidden="true" />
						</span>
						<span class="min-w-0 flex-1 pt-1">
							<span class="flex items-baseline justify-between gap-3">
								<span class="text-lg-medium text-ink-gray-9">{{
									entry.page_title ? __("{0}: {1}", [LOG_KINDS[entry.kind].label, entry.page_title]) : LOG_KINDS[entry.kind].label
								}}</span>
								<span class="shrink-0 text-lg text-ink-gray-6 lg:text-base">{{ getDayLabel(entry.occurred_at) }}</span>
							</span>
							<span v-if="entry.note" class="mt-1 block break-words text-p-lg text-ink-gray-7">{{ entry.note }}</span>
						</span>
					</li>
				</ol>
				<p v-else-if="!isAway" class="mt-2 text-p-lg text-ink-gray-6">{{ __("Nothing yet. When you talk, add one line so you remember next time.") }}</p>
				<p v-if="isAway" class="mt-2 text-p-lg text-ink-gray-6">{{ __("Older notes show when you have a signal.") }}</p>
			</section>

			<section class="mt-9 border-t border-outline-gray-2 pt-6" :aria-label="__('Ask the church to help')">
				<Alert
					v-if="isMinorMember"
					theme="gray"
					icon="lucide-smartphone"
					:title="__('Kept on this phone only')"
					:description="
						__('You are under {0}, so share links and church help are off. Bring {1} along with a parent, or tell a leader.', [
							boot.member.adult_age,
							friend.first_name,
						])
					"
				/>
				<template v-else-if="friend.is_with_team">
					<h2 class="text-xl-semibold text-ink-gray-9">{{ __("With the follow-up team") }}</h2>
					<p class="mt-1.5 text-p-lg text-ink-gray-6">{{ friend.help_status }}</p>
				</template>
				<template v-else>
					<h2 class="text-xl-semibold text-ink-gray-9">{{ __("Would {0} like someone from church to help?", [friend.first_name]) }}</h2>
					<p class="mt-1.5 text-p-lg text-ink-gray-6">
						{{ friend.help_status || __("{0} stays private. Your church sees a name only when {0} says yes.", [friend.first_name]) }}
					</p>
					<Button
						class="mt-4 min-h-12 w-full text-lg-medium lg:w-auto lg:px-6"
						size="lg"
						variant="outline"
						icon-left="lucide-church"
						:label="__('Ask the church to help')"
						@click="openSheet('help', { friend })"
					/>
				</template>
			</section>
		</div>
	</template>
	<div v-else-if="isLoading" class="mx-auto grid w-full max-w-[40rem] gap-4 px-5 py-8" aria-busy="true" :aria-label="__('Loading your list')">
		<Skeleton class="size-16 rounded-full" />
		<Skeleton class="h-24 w-full rounded-6" />
	</div>
	<div v-else class="mx-auto max-w-[32rem] px-5 py-16">
		<Empty art="people" :title="__('This person is not on your list')" :text="__('Add the people God has put near you. A first name is enough.')" />
	</div>
</template>

<script setup lang="ts">
import { Alert, Button, Dropdown, Skeleton, dayjs, dialog } from "frappe-ui";
import { computed, ref, watch } from "vue";
import { useRouter } from "vue-router";

import { isOffline } from "@/data/api";
import { boot } from "@/data/boot";
import { getFriend, hasPrayedToday, isLoading, isMinorMember, prayFor, removeFriend, setNextStep } from "@/data/friends";
import { LOG_KINDS, addLog, getLogs, loadLogs } from "@/data/logs";
import { onRefresh } from "@/data/refresh";
import { __ } from "@/data/translate";
import { formatDate, getDayLabel, getRemindLabel } from "@/dates";
import Chip from "@/parts/Chip.vue";
import Empty from "@/parts/Empty.vue";
import Face from "@/parts/Face.vue";
import Head from "@/parts/Head.vue";
import PageTop from "@/parts/PageTop.vue";
import { isMobile, openSheet, showError, showSaved } from "@/ui";

const props = defineProps<{ name: string }>();
const router = useRouter();

const friend = computed(() => getFriend(props.name));
const logs = computed(() => (friend.value ? getLogs(friend.value.name) : []));
const hasPrayed = computed(() => Boolean(friend.value && hasPrayedToday(friend.value)));
/** True when the older notes could not load. */
const isAway = ref(false);
const NEXT_STEPS = [
	{ key: "pray", label: __("Pray"), days: 1, text: (name: string) => __("Pray with {0}", [name]) },
	{ key: "care", label: __("Care"), days: 3, text: (name: string) => __("Do something kind for {0}", [name]) },
	{ key: "share", label: __("Share"), days: 7, text: (name: string) => __("Share the gospel with {0}", [name]) },
];

watch([() => friend.value?.name, isOffline], loadTimeline, { immediate: true });
onRefresh(loadTimeline);

const actions = computed(() => [
	{
		label: hasPrayed.value ? __("Prayed") : __("Pray"),
		icon: hasPrayed.value ? "lucide-check" : "lucide-heart",
		on: hasPrayed.value,
		run: () => !hasPrayed.value && run(prayFor(friend.value!)),
	},
	{ label: __("Add note"), icon: "lucide-pencil", run: () => openSheet("log", { friend: friend.value }) },
	{ label: __("Share"), icon: "lucide-send", off: isMinorMember.value, run: () => openSheet("share", { friend: friend.value }) },
]);

const menu = computed(() => [
	{ label: __("Change details"), icon: "lucide-pencil", onClick: () => openSheet("edit", { friend: friend.value }) },
	{ label: __("Remove from my list"), icon: "lucide-trash-2", theme: "red" as const, onClick: () => confirmRemove() },
]);

async function loadTimeline(): Promise<void> {
	const name = friend.value?.name;
	isAway.value = false;
	if (name) isAway.value = !(await loadLogs(name));
}

function confirmRemove(): void {
	const gone = friend.value!;
	dialog.danger({
		title: __("Remove {0}?", [gone.first_name]),
		message: __("This removes {0} and everything you wrote. It cannot be undone.", [gone.first_name]),
		confirmLabel: __("Remove"),
		onConfirm: async () => {
			await router.push("/people");
			try {
				await removeFriend(gone);
				showSaved("sent", __("{0} and everything you wrote are gone", [gone.first_name]));
			} catch (error) {
				showError(error);
			}
		},
	});
}

async function run(saving: Promise<unknown>, message?: string): Promise<void> {
	try {
		const state = await saving;
		if (message || state === "saved") showSaved(state === "saved" ? "saved" : "sent", message);
	} catch (error) {
		showError(error);
	}
}

function plan(step: (typeof NEXT_STEPS)[number]): void {
	const on = dayjs().add(step.days, "day").format("YYYY-MM-DD");
	run(setNextStep(friend.value!, step.text(friend.value!.first_name), on), getRemindLabel(on));
}

async function finish(): Promise<void> {
	const person = friend.value!;
	await run(addLog("Done", person.name, person.next_step ?? ""));
	run(setNextStep(person, null, null), __("Done. What comes next?"));
}
</script>
