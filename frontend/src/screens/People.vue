<template>
	<PersonView v-if="isMobile && route.params.name" :name="String(route.params.name)" />
	<template v-else>
		<PageTop :title="__('People')">
			<template #actions>
				<button
					class="flex size-11 items-center justify-center rounded-full text-ink-gray-8 active:bg-surface-gray-2"
					:aria-label="__('Add someone')"
					@click="openSheet('add')"
				>
					<span class="lucide-user-round-plus size-6" aria-hidden="true" />
				</button>
			</template>
			<template #desktop>
				<Button variant="subtle" icon-left="lucide-user-round-plus" :label="__('Add someone')" @click="openSheet('add')" />
			</template>
		</PageTop>
		<div class="lg:grid lg:h-full lg:min-h-0 lg:grid-cols-[minmax(18rem,23rem)_minmax(0,1fr)]">
			<div class="mx-auto max-w-[40rem] px-5 pb-10 pt-4 lg:mx-0 lg:max-w-none lg:overflow-y-auto lg:border-e lg:border-outline-gray-1 lg:px-4">
				<p class="flex items-start gap-2 text-lg text-ink-gray-6 lg:text-base">
					<span class="lucide-lock mt-1 size-4 shrink-0" aria-hidden="true" />{{ __("Private to you. Church leaders cannot open it in the app.") }}
				</p>
				<Alert
					v-if="staleFriends.length"
					class="mt-4"
					theme="amber"
					icon="lucide-clock"
					:title="staleTitle"
					:description="__('Keep them on your list, or remove them. Old names do not stay here for ever.')"
					:primary-action="{ label: __('Review'), onClick: () => openSheet('review') }"
				/>
				<div v-for="group in groups" :key="group.label" class="mt-6">
					<h2 class="text-lg-medium text-ink-gray-7 lg:text-base-medium">{{ group.label }}</h2>
					<ul class="mt-1">
						<li v-for="friend in group.friends" :key="friend.name">
							<RouterLink
								:to="`/people/${friend.name}`"
								class="-mx-2 flex min-h-16 items-center gap-3.5 rounded-5 px-2 lg:min-h-14"
								:class="selected === friend.name && !isMobile ? 'bg-surface-gray-2' : 'hover:bg-surface-gray-1 active:bg-surface-gray-2'"
							>
								<Face :name="friend.first_name" :tone="friend.tone" :size="isMobile ? 46 : 38" />
								<span class="min-w-0 flex-1">
									<span class="block truncate text-lg-medium text-ink-gray-9">{{ friend.first_name }}</span>
									<span class="mt-0.5 block truncate text-lg text-ink-gray-6 lg:text-base">{{ friend.next_step || friend.how_known }}</span>
								</span>
								<span
									v-if="friend.next_on"
									class="shrink-0 text-lg lg:text-base"
									:class="getDaysFromToday(friend.next_on) <= 0 ? 'font-semibold text-accent-ink' : 'text-ink-gray-6'"
									>{{ getDayLabel(friend.next_on) }}</span
								>
							</RouterLink>
						</li>
					</ul>
				</div>
				<Empty
					v-if="!friends.length"
					class="mt-6"
					icon="lucide-users-round"
					:title="__('Who are you praying for?')"
					:text="__('Start with the people God has put near you. A first name is enough.')"
				/>
				<Button
					class="mt-6 min-h-12 w-full text-lg-medium lg:hidden"
					size="lg"
					variant="subtle"
					icon-left="lucide-user-round-plus"
					:label="__('Add someone')"
					@click="openSheet('add')"
				/>
			</div>
			<div v-if="!isMobile" class="min-h-0 overflow-y-auto"><PersonView :name="selected" /></div>
		</div>
	</template>
</template>

<script setup lang="ts">
import { Alert, Button } from "frappe-ui";
import { computed } from "vue";
import { useRoute } from "vue-router";

import { boot } from "@/data/boot";
import { type Friend, friends, staleFriends } from "@/data/friends";
import { __ } from "@/data/translate";
import { getDayLabel, getDaysFromToday } from "@/dates";
import Empty from "@/parts/Empty.vue";
import Face from "@/parts/Face.vue";
import PageTop from "@/parts/PageTop.vue";
import PersonView from "@/screens/PersonView.vue";
import { isMobile, openSheet } from "@/ui";

const route = useRoute();
const selected = computed(() => String(route.params.name || friends[0]?.name || ""));
const staleTitle = computed(() => {
	const count = staleFriends.value.length;
	const days = boot.settings.keep_friend_days;
	return count === 1 ? __("1 person not updated for {0} days", [days]) : __("{0} people not updated for {1} days", [count, days]);
});

const due = (friend: Friend) => (friend.next_on ? getDaysFromToday(friend.next_on) : null);
const groups = computed(() =>
	[
		{ label: __("Today"), friends: friends.filter((friend) => due(friend) !== null && due(friend)! <= 0) },
		{ label: __("This week"), friends: friends.filter((friend) => due(friend) !== null && due(friend)! > 0 && due(friend)! < 7) },
		{ label: __("Later"), friends: friends.filter((friend) => due(friend) !== null && due(friend)! >= 7) },
		{ label: __("No next step"), friends: friends.filter((friend) => due(friend) === null) },
	].filter((group) => group.friends.length),
);
</script>
