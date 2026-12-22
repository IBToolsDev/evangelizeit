<template>
	<!--
		What was planted grows (1 Corinthians 3:6). It grows once by itself, or as far as *grown* says, from 0 to 1.
		It sways while something loads.
	-->
	<svg
		class="sprout text-ink-gray-5"
		:class="{ 'is-held': grown !== undefined, 'is-loading': isLoading }"
		:style="{ '--grown': grown }"
		:viewBox="isSmall ? '24 14 48 48' : '18 14 60 50'"
		:stroke-width="isSmall ? 3.5 : 2"
		fill="none"
		stroke="currentColor"
		stroke-linecap="round"
		stroke-linejoin="round"
		aria-hidden="true"
	>
		<path :d="isSmall ? 'M30 60h36' : 'M20 62h56M36 62c2-5 7-7 12-7s10 2 12 7'" />
		<g transform="translate(48 55)">
			<g class="plant">
				<path class="stem" pathLength="1" d="M0 0V-23" />
				<g transform="translate(0 -10)"><path class="leaf" d="M0 0c0-9-6-14-17-14 0 10 6 14 17 14Z" /></g>
				<g transform="translate(0 -21)"><path class="leaf is-last" fill="var(--accent)" stroke="var(--accent)" d="M0 0c0-10 7-16 19-16 0 11-7 16-19 16Z" /></g>
			</g>
		</g>
	</svg>
</template>

<script setup lang="ts">
defineProps<{ grown?: number; isLoading?: boolean; isSmall?: boolean }>();
</script>

<style scoped>
@property --grown {
	syntax: "<number>";
	inherits: true;
	initial-value: 1;
}

.sprout {
	animation: grow 1s ease-out;
}
.sprout.is-held {
	animation: none;
}
/* The stem comes first, then one leaf after the other. */
.stem {
	stroke-dasharray: 1;
	/* Firefox wants a length here. */
	stroke-dashoffset: calc((1 - min(1, var(--grown) * 2)) * 1px);
}
.leaf {
	transform: scale(clamp(0, (var(--grown) - 0.3) * 2.5, 1));
}
.leaf.is-last {
	transform: scale(clamp(0, (var(--grown) - 0.6) * 2.5, 1));
}
.is-loading .plant {
	animation: sway 2s ease-in-out infinite;
}

@keyframes grow {
	from {
		--grown: 0;
	}
}
@keyframes sway {
	25% {
		transform: rotate(-7deg);
	}
	75% {
		transform: rotate(7deg);
	}
}
</style>
