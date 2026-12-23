<template>
	<!-- A small drawing for a screen with nothing to show: gray lines, and one part in the accent color. -->
	<svg
		viewBox="0 12 96 56"
		class="text-ink-gray-5"
		fill="none"
		stroke="currentColor"
		stroke-width="2"
		stroke-linecap="round"
		stroke-linejoin="round"
		aria-hidden="true"
	>
		<template v-if="name === 'people'">
			<path d="M13 62c0-8 4-13 11.5-13 2.7 0 5 .7 6.9 2M83 62c0-8-4-13-11.5-13-2.7 0-5 .7-6.9 2" />
			<circle cx="24.5" cy="38" r="6" /><circle cx="71.5" cy="38" r="6" />
			<path d="M30 62c0-11 6.5-17.5 18-17.5S66 51 66 62" /><circle cx="48" cy="29" r="9" />
			<path fill="var(--accent)" stroke="var(--accent)" d="M48 60c-3.6-2.5-5.6-4.3-5.6-6.5a2.9 2.9 0 0 1 5.6-1.1 2.9 2.9 0 0 1 5.6 1.1c0 2.2-2 4-5.6 6.5Z" />
		</template>
		<template v-else-if="name === 'street'">
			<path d="M8 62h80M14 62V45l10-8 10 8v3M62 48v-3l10-8 10 8v17M34 62V34l14-12 14 12v28M21 50h6M69 50h6" />
			<path fill="var(--accent)" stroke="var(--accent)" d="M43 62V50a5 5 0 0 1 10 0v12Z" />
		</template>
		<template v-else-if="name === 'plane'">
			<path d="M82 14 27 32l18 10 10 18Z" />
			<path fill="var(--accent)" stroke="var(--accent)" d="M82 14 45 42l10 18Z" />
			<path stroke-dasharray="3 5.5" d="M8 62c11 1 18-2 22-8 2.5-3.7 5-6.5 8.5-8.5" />
		</template>
		<template v-else-if="name === 'cloud'">
			<path d="M32 58h35a13 13 0 0 0 2-25.8A20 20 0 0 0 31 30a14 14 0 0 0 1 28Z" />
			<path stroke="var(--surface-base)" stroke-width="8" d="m26 18 44 48" /><path stroke="var(--accent)" d="m26 18 44 48" />
		</template>
		<template v-else-if="name === 'map'">
			<path d="m15 26 22-8 22 8 22-8v36l-22 8-22-8-22 8ZM37 18v36M59 26v36" />
			<path fill="var(--accent)" stroke="var(--accent)" d="M48 49s-7-6.3-7-13a7 7 0 0 1 14 0c0 6.7-7 13-7 13Z" />
			<circle fill="var(--surface-base)" stroke="none" cx="48" cy="36" r="2.5" />
		</template>
		<template v-else-if="name === 'page'">
			<path d="M48 24c-8-6-20-7-32-4v38c12-3 24-2 32 4 8-6 20-7 32-4V20c-12-3-24-2-32 4ZM48 24v38M24 31c5-.8 10-.4 15 1.5M24 40c5-.8 10-.4 15 1.5" />
			<path stroke="var(--accent)" d="M64 29v19M57.5 35.5h13" />
		</template>
		<template v-else-if="name === 'sun'">
			<path d="M8 58h80M27 66h42M48 35v-7M61.5 39.4l4.1-5.7M34.5 39.4l-4.1-5.7M69.9 50.9l6.6-2.2M26.1 50.9l-6.6-2.2" />
			<path fill="var(--accent)" stroke="var(--accent)" d="M32 58a16 16 0 0 1 32 0Z" />
		</template>
		<template v-else-if="name === 'chart'">
			<path d="M12 62h72M20 62V48h12v14M42 62V38h12v24" />
			<path fill="var(--accent)" stroke="var(--accent)" d="M64 62V24h12v38Z" />
		</template>
		<template v-else>
			<path d="M19 24h58a4 4 0 0 1 4 4v30a4 4 0 0 1-4 4H19a4 4 0 0 1-4-4V28a4 4 0 0 1 4-4ZM17 27l31 21 31-21" />
			<circle stroke="var(--surface-base)" stroke-width="8" cx="78" cy="25" r="9" /><circle fill="var(--accent)" stroke="none" cx="78" cy="25" r="10" />
			<path stroke="var(--surface-base)" d="m74 25.5 3 3 5-6" />
		</template>
	</svg>
</template>

<script lang="ts">
export type ArtName = "people" | "street" | "plane" | "cloud" | "map" | "page" | "sun" | "chart" | "letter";
</script>

<script setup lang="ts">
defineProps<{ name: ArtName }>();
</script>
