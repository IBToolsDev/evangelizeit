<template>
	<PageHeaderMobile v-if="isMobile">
		<template v-if="back" #prefix><PageHeaderBackButton class="tap" :label="__('Back')" :fallback-route="back" /></template>
		<!-- Frappe UI keeps each side under 35% of the header: at 320 px that holds two 44 px links, not three. -->
		<template v-else-if="boot.is_leader" #prefix>
			<RouterLink
				v-for="link in leaderLinks"
				:key="link.to"
				:to="link.to"
				class="relative flex size-11 shrink-0 items-center justify-center rounded-full text-ink-gray-7 active:bg-surface-gray-2"
				:aria-label="link.label"
			>
				<span :class="link.icon" class="size-5" aria-hidden="true" />
				<span
					v-if="link.count"
					class="absolute end-0.5 top-1 flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-accent px-1 text-xs-medium tabular-nums text-white"
					aria-hidden="true"
					>{{ link.count }}</span
				>
			</RouterLink>
		</template>
		<PageHeaderMobileTitle :title="title" />
		<template #suffix>
			<slot name="actions">
				<button
					class="flex size-11 items-center justify-center"
					:aria-label="__('{0}: settings and your church', [boot.user.full_name])"
					@click="openSheet('you')"
				>
					<Face :name="boot.user.full_name" :size="32" />
				</button>
			</slot>
		</template>
	</PageHeaderMobile>
	<PageHeader v-else>
		<div class="flex min-w-0 items-center gap-1">
			<PageHeaderBackButton v-if="back" :label="__('Back')" :fallback-route="back" />
			<PageHeaderTitle :title="title" />
		</div>
		<div class="flex items-center gap-2">
			<slot name="desktop" />
			<Button variant="solid" icon-left="lucide-plus" :label="__('Log')" @click="openSheet('log')" />
		</div>
	</PageHeader>
	<StatusLine />
</template>

<script setup lang="ts">
import { Button, PageHeader, PageHeaderBackButton, PageHeaderMobile, PageHeaderMobileTitle, PageHeaderTitle } from "frappe-ui";
import { computed } from "vue";
import { useRoute } from "vue-router";

import { boot } from "@/data/boot";
import { waitingCount } from "@/data/replies";
import { __ } from "@/data/translate";
import { isMobile, openSheet } from "@/ui";

import Face from "./Face.vue";
import StatusLine from "./StatusLine.vue";

defineProps<{ title: string; back?: string }>();

const route = useRoute();

/** A leader reaches Follow-up and Numbers with one tap from each main phone screen, at the start of the header. */
const leaderLinks = computed(() =>
	[
		{
			to: "/follow-up",
			icon: "lucide-message-circle-reply",
			count: waitingCount.value,
			label: waitingCount.value ? __("Follow-up, {0} waiting", [waitingCount.value]) : __("Follow-up"),
		},
		{ to: "/numbers", icon: "lucide-chart-no-axes-column", count: 0, label: __("Numbers") },
	].filter((link) => link.to !== route.path),
);
</script>
