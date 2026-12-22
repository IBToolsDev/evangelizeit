<template>
	<!-- One page of the library or for members. The row opens it, and the button shares it. -->
	<li class="flex items-center gap-1 rounded-7 border border-outline-gray-2 pe-2">
		<RouterLink :to="`/share/${item.name}`" class="flex min-w-0 flex-1 items-center gap-3.5 rounded-7 p-3">
			<img v-if="item.image" :src="item.image" alt="" class="h-[88px] w-16 shrink-0 rounded-3 object-cover shadow-sm" />
			<BookCover v-else :item="item" class="h-[88px] w-16 shrink-0" />
			<span class="min-w-0 flex-1">
				<span class="block text-lg-medium text-ink-gray-9">{{ item.title }}</span>
				<span v-if="item.author || item.summary" class="mt-0.5 line-clamp-2 text-lg text-ink-gray-6 lg:text-base">{{ item.author || item.summary }}</span>
				<span class="mt-1 flex flex-wrap items-center gap-x-2 text-base text-ink-gray-6">
					<span>{{ KINDS[item.kind] }}</span>
					<span aria-hidden="true">·</span>
					<span>{{ readingTime }}</span>
				</span>
			</span>
		</RouterLink>
		<Button size="lg" variant="ghost" class="min-h-11 min-w-11" icon="lucide-share" :label="__('Share {0}', [item.title])" @click="openSheet('share', { page: item })" />
	</li>
</template>

<script setup lang="ts">
import { Button } from "frappe-ui";
import { computed } from "vue";

import type { PageKind, SharePage } from "@/data/pages";
import { __ } from "@/data/translate";
import BookCover from "@/parts/BookCover.vue";
import { openSheet } from "@/ui";

const props = defineProps<{ item: SharePage }>();

const KINDS: Record<PageKind, string> = {
	Gospel: __("Gospel"),
	Card: __("Card"),
	Guide: __("Guide"),
	"Prayer guide": __("Prayer guide"),
	Invite: __("Invite"),
	Tract: __("Tract"),
	Book: __("Book"),
	Scripture: __("Scripture"),
};
const readingTime = computed(() => {
	const minutes = Math.max(props.item.reading_minutes, 1);
	if (minutes < 60) return __("{0} min read", [minutes]);
	return __("{0} h {1} min read", [Math.floor(minutes / 60), minutes % 60]);
});
</script>
