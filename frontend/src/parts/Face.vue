<template>
	<!-- A ring that closes when you have prayed. -->
	<span class="relative inline-flex shrink-0 items-center justify-center" :style="{ width: `${size}px`, height: `${size}px` }">
		<svg v-if="ring" class="absolute inset-0 -rotate-90" :viewBox="`0 0 ${size} ${size}`" aria-hidden="true">
			<circle :cx="size / 2" :cy="size / 2" :r="radius" fill="none" stroke="var(--outline-gray-2)" stroke-width="2.5" />
			<circle
				:cx="size / 2"
				:cy="size / 2"
				:r="radius"
				fill="none"
				stroke="var(--accent)"
				stroke-width="2.5"
				stroke-linecap="round"
				:stroke-dasharray="circumference"
				:stroke-dashoffset="done ? 0 : circumference"
				style="transition: stroke-dashoffset 0.5s ease"
			/>
		</svg>
		<span
			class="flex items-center justify-center rounded-full font-semibold"
			:class="TONES[tone ?? 'gray']"
			:style="{ width: `${inner}px`, height: `${inner}px`, fontSize: `${inner * 0.36}px` }"
			>{{ initials }}</span
		>
		<Transition name="pop">
			<span
				v-if="done"
				class="absolute -bottom-0.5 -end-0.5 flex size-5 items-center justify-center rounded-full border-2 border-surface-base bg-accent text-white"
			>
				<span class="lucide-check size-3" aria-hidden="true" />
			</span>
		</Transition>
	</span>
</template>

<script setup lang="ts">
import { computed } from "vue";

import type { Tone } from "@/data/friends";

const props = withDefaults(defineProps<{ name: string; tone?: Tone; size?: number; ring?: boolean; done?: boolean }>(), { size: 44 });

const TONES: Record<Tone, string> = {
	gray: "bg-surface-gray-3 text-ink-gray-7",
	blue: "bg-surface-blue-2 text-ink-blue-7",
	green: "bg-surface-green-2 text-ink-green-7",
	amber: "bg-surface-amber-2 text-ink-amber-7",
	red: "bg-surface-red-2 text-ink-red-7",
	violet: "bg-surface-violet-2 text-ink-violet-7",
};
const inner = computed(() => (props.ring ? props.size - 10 : props.size));
const radius = computed(() => props.size / 2 - 1.5);
const circumference = computed(() => 2 * Math.PI * radius.value);
const initials = computed(() =>
	props.name
		.replace(/^(Mr|Mrs|Ms|Dr)\.\s*/, "")
		.split(" ")
		.map((word) => word[0])
		.slice(0, 2)
		.join(""),
);
</script>
