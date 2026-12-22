<template>
	<FormSheet :open="sheet.open === 'review'" :title="__('Keep or remove?')" size="sm" @close="closeSheet()">
		<p class="text-p-lg text-ink-gray-7">
			{{ __("You have not updated these people for a long time. Keep praying for them, or let them go from your list.") }}
		</p>
		<ul class="mt-4 divide-y divide-outline-gray-1">
			<li v-for="friend in staleFriends" :key="friend.name" class="flex min-h-16 items-center gap-3 py-2">
				<Face :name="friend.first_name" :tone="friend.tone" :size="40" />
				<span class="min-w-0 flex-1">
					<span class="block truncate text-lg-medium text-ink-gray-9">{{ friend.first_name }}</span>
					<span class="block text-base text-ink-gray-6">{{ __("Leaves your list {0}", [getLeaveLabel(friend.keep_until)]) }}</span>
				</span>
				<Button size="lg" variant="subtle" class="min-h-11" :label="__('Keep')" :aria-label="__('Keep {0}', [friend.first_name])" @click="keep(friend)" />
				<Button size="lg" variant="ghost" class="min-h-11" :label="__('Remove')" :aria-label="__('Remove {0}', [friend.first_name])" @click="remove(friend)" />
			</li>
		</ul>
		<p v-if="!staleFriends.length" class="mt-4 text-lg text-ink-gray-6">{{ __("All done.") }}</p>
	</FormSheet>
</template>

<script setup lang="ts">
import { Button } from "frappe-ui";

import { type Friend, keepFriend, removeFriend, staleFriends } from "@/data/friends";
import { __ } from "@/data/translate";
import { formatDate, getDaysFromToday } from "@/dates";
import Face from "@/parts/Face.vue";
import FormSheet from "@/parts/FormSheet.vue";
import { closeSheet, sheet, showError, showSaved } from "@/ui";

function getLeaveLabel(date: string): string {
	const days = getDaysFromToday(date);
	if (days <= 0) return __("today");
	if (days === 1) return __("tomorrow");
	return days < 7 ? formatDate(date, "weekday") : formatDate(date, "short");
}

async function keep(friend: Friend): Promise<void> {
	try {
		const state = await keepFriend(friend);
		if (state === "saved") showSaved(state);
	} catch (error) {
		showError(error);
	}
}

async function remove(friend: Friend): Promise<void> {
	try {
		await removeFriend(friend);
		showSaved("sent", __("{0} and everything you wrote are gone", [friend.first_name]));
	} catch (error) {
		showError(error);
	}
}
</script>
