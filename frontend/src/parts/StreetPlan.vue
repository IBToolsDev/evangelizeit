<template>
	<!-- Drawn from the house numbers alone: no map tiles, no location. On a phone a long street scrolls. -->
	<svg
		:viewBox="`70 40 ${width} 290`"
		preserveAspectRatio="xMidYMid meet"
		class="block h-full w-auto min-w-full lg:w-full"
		role="img"
		:aria-label="__('Plan of {0}, one mark for each door: odd side above the street, even side below', [street])"
	>
		<rect x="-10" y="168" :width="width + 160" height="44" fill="var(--surface-base)" />
		<text x="100" y="197" font-size="18" font-weight="600" fill="var(--ink-gray-7)">{{ street }}</text>
		<template v-if="odd.length && even.length">
			<text x="100" y="72" font-size="17" fill="var(--ink-gray-6)">{{ __("Odd side: walk this way →") }}</text>
			<text x="100" y="318" font-size="17" fill="var(--ink-gray-6)">{{ __("← Even side: walk back") }}</text>
		</template>
		<g v-for="mark in marks" :key="mark.door.name">
			<rect :x="mark.x - 19" :y="mark.y - 25" width="38" height="50" rx="7" fill="var(--surface-base)" stroke="var(--outline-gray-2)" />
			<circle
				:cx="mark.x"
				:cy="mark.y"
				r="10"
				:fill="mark.door.outcome ? COLORS[mark.door.outcome] : 'none'"
				:stroke="mark.door.outcome ? 'none' : 'var(--outline-gray-4)'"
				stroke-width="2.5"
			/>
		</g>
	</svg>
</template>

<script setup lang="ts">
import { computed } from "vue";

import { __ } from "@/data/translate";
import type { Door, DoorOutcome } from "@/data/visits";

const props = defineProps<{ doors: Door[]; street: string }>();

const COLORS: Record<DoorOutcome, string> = {
	"No answer": "var(--ink-gray-4)",
	Talked: "var(--surface-green-7)",
	"Left a tract": "var(--surface-blue-6)",
	"Come back": "var(--surface-amber-7)",
	"Do not visit": "var(--surface-red-7)",
};
const SPACING = 44;

const odd = computed(() => props.doors.filter((door) => door.side === "odd"));
const even = computed(() => props.doors.filter((door) => door.side === "even"));
const slots = computed(() => Math.max(odd.value.length, even.value.length, 9));
const width = computed(() => 108 + (slots.value - 1) * SPACING);
/** The odd side runs out from left to right; with both sides, the even side is in walk order, so it runs back. */
const marks = computed(() => [
	...odd.value.map((door, index) => ({ door, x: 124 + index * SPACING, y: 119 })),
	...even.value.map((door, index) => ({ door, x: 124 + (odd.value.length ? even.value.length - 1 - index : index) * SPACING, y: 251 })),
]);
</script>
