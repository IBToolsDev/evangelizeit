<template>
	<!-- A library page has no picture: its cover is its title, in the colours of its kind. -->
	<span class="flex flex-col justify-between overflow-hidden rounded-3 p-1.5 shadow-sm" :class="COLOURS[item.kind] ?? GUIDE" aria-hidden="true">
		<span class="line-clamp-4 text-[0.6875rem] font-semibold leading-tight">{{ item.title }}</span>
		<span class="truncate text-[0.625rem] leading-tight">{{ item.author }}</span>
	</span>
</template>

<script setup lang="ts">
import type { LibraryItem } from "@/data/pages";

defineProps<{ item: LibraryItem }>();

const GUIDE = "bg-[#d8e7df] text-[#123f2c]";
const COLOURS: Partial<Record<LibraryItem["kind"], string>> = {
	Tract: "bg-[#ffd9bd] text-[#5c1d03]",
	Book: "bg-[#23313f] text-[#ffe9b8]",
	Scripture: "bg-[#1d2a4a] text-[#ffd27a]",
};
</script>
