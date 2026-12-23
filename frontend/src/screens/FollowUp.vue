<template>
	<PageTop :title="__('Follow-up')" :back="isMobile ? '/' : ''" />
	<div class="mx-auto w-full max-w-[40rem] px-5 pb-12 pt-4 lg:max-w-[72rem] lg:px-8 lg:pt-7">
		<ConnectCard v-if="isConnectOffered" class="mb-5" />
		<section v-for="withdrawal in withdrawals" :key="withdrawal.name" class="mb-5 rounded-7 border border-outline-gray-2 p-4 lg:p-5">
			<h2 class="text-lg-semibold text-ink-gray-9">{{ __("Please tell the church") }}</h2>
			<p class="mt-1 text-p-base text-ink-gray-7 whitespace-pre-line [overflow-wrap:anywhere]">{{ withdrawal.text }}</p>
			<Button size="lg" class="mt-3 min-h-11" icon-left="lucide-check" :label="__('I told them')" @click="run(() => finishWithdrawal(withdrawal))" />
		</section>
		<p class="text-p-lg text-ink-gray-6">{{ intro }}</p>
		<Button size="md" class="mt-3 min-h-11" icon-left="lucide-plus" :label="__('Add a paper card')" @click="openSheet('papercard')" />

		<div v-if="isLoadingReplies" class="mt-5 grid gap-6 lg:grid-cols-3" aria-busy="true" :aria-label="__('Loading the replies')">
			<Skeleton v-for="index in 3" :key="index" class="h-28 w-full rounded-7" />
		</div>
		<Empty v-else-if="repliesError && !replies.length" class="mt-5" art="cloud" :title="__('The replies did not load')" :text="repliesError">
			<Button size="lg" class="mt-4 min-h-11" :label="__('Try again')" @click="loadReplies()" />
		</Empty>
		<template v-else>
			<TabButtons v-if="isMobile" v-model="tab" class="segments mt-5" size="md" fluid :options="tabOptions" />
			<div class="mt-5 grid gap-6 lg:grid-cols-3">
				<section v-for="column in COLUMNS" v-show="!isMobile || tab === column.status" :key="column.status" class="min-w-0" :aria-label="column.label">
					<h2 v-if="!isMobile" class="flex items-center gap-2 text-lg-semibold text-ink-gray-9">
						{{ column.label }}<span class="text-base tabular-nums text-ink-gray-6">{{ getReplies(column.status).length }}</span>
					</h2>
					<ul v-if="getReplies(column.status).length" class="space-y-2.5 lg:mt-3">
						<li v-for="reply in getReplies(column.status)" :key="reply.name">
							<button
								class="w-full rounded-7 border border-outline-gray-2 bg-surface-elevation-1 p-4 text-start hover:border-outline-gray-3 active:bg-surface-gray-1"
								@click="openSheet('followup', { reply })"
							>
								<span class="flex items-start gap-3.5">
									<Face :name="reply.first_name" :tone="reply.tone" :size="42" />
									<span class="min-w-0 flex-1">
										<span class="flex items-baseline justify-between gap-2">
											<span class="truncate text-lg-semibold text-ink-gray-9">{{ reply.first_name }}</span>
											<span class="shrink-0 text-lg text-ink-gray-6 lg:text-base">{{ getAgoLabel(reply.creation) }}</span>
										</span>
										<span class="mt-0.5 block text-lg text-ink-gray-8">{{ reply.wants.map((want) => WANTS[want]).join(". ") }}</span>
										<span class="mt-1 block truncate text-lg text-ink-gray-6 lg:text-base">{{ getWithLine(reply) }}</span>
										<span class="mt-2 flex flex-wrap gap-1.5 empty:hidden">
											<Badge v-if="!reply.is_adult" theme="amber" size="md" :label="__('Under {0}', [reply.adult_age])" />
											<Badge v-if="reply.status === 'Waiting' && isOverDay(reply)" theme="amber" size="md" :label="__('Waiting over a day')" />
											<Badge v-if="reply.hand_over === 'Failed'" theme="red" size="md" :label="__('Not sent to the church')" />
										</span>
									</span>
								</span>
							</button>
						</li>
					</ul>
					<p v-else class="rounded-7 border border-dashed border-outline-gray-3 px-4 py-6 text-center text-lg text-ink-gray-6 lg:mt-3">
						<Art v-if="column.status === 'Waiting'" name="letter" class="mx-auto mb-3 w-24" />{{ column.empty }}
					</p>
				</section>
			</div>
		</template>
	</div>
</template>

<script setup lang="ts">
import { Badge, Button, Skeleton, TabButtons, dayjs } from "frappe-ui";
import { computed, ref } from "vue";

import { boot } from "@/data/boot";
import { isConnectOffered } from "@/data/member";
import {
	type Reply,
	type ReplyStatus,
	WANTS,
	finishWithdrawal,
	getFullName,
	getReplies,
	isLoadingReplies,
	loadReplies,
	replies,
	repliesError,
	withdrawals,
} from "@/data/replies";
import { __ } from "@/data/translate";
import { getAgoLabel } from "@/dates";
import Art from "@/parts/Art.vue";
import ConnectCard from "@/parts/ConnectCard.vue";
import Empty from "@/parts/Empty.vue";
import Face from "@/parts/Face.vue";
import PageTop from "@/parts/PageTop.vue";
import { isMobile, openSheet, showError } from "@/ui";

const COLUMNS: { status: ReplyStatus; label: string; empty: string }[] = [
	{ status: "Waiting", label: __("Waiting"), empty: __("No one is waiting.") },
	{ status: "Assigned", label: __("Assigned"), empty: __("Nothing assigned.") },
	{ status: "Contacted", label: __("Contacted"), empty: __("No contacts yet.") },
];
const tab = ref<ReplyStatus>("Waiting");
const tabOptions = computed(() =>
	COLUMNS.map((column) => ({ label: `${column.label} ${getReplies(column.status).length}`, value: column.status })),
);
const intro = computed(() =>
	__("Everyone who answered a page, a card or a visit. Give each one to one person, who makes the first contact within {0} hours.", [
		boot.settings.first_contact_hours,
	]),
);

function isOverDay(reply: Reply): boolean {
	return dayjs().diff(dayjs(reply.creation), "hour") >= 24;
}

function getWithLine(reply: Reply): string {
	if (reply.is_with_church) return reply.church_title ? __("With {0}", [reply.church_title]) : __("With the church");
	if (!reply.assigned_to) return reply.source_label;
	return reply.assigned_to === boot.user.name ? __("With you") : __("With {0}", [getFullName(reply.assigned_to)]);
}

async function run(task: () => Promise<unknown>): Promise<void> {
	try {
		await task();
	} catch (error) {
		showError(error);
	}
}
</script>
